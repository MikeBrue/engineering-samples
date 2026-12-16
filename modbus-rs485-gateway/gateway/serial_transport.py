"""Serial transport driver: RS-485 half-duplex byte pipe with turnaround timing.

Responsibilities (transport only, no protocol knowledge):
- open / close the port with the configured 9600 8 N 1 (or other) framing
- explicit TX/RX direction handling when direction_control = "rts"
  (USB-RS485 adapters normally switch direction automatically: use "auto")
- enforce the 3.5-character silent inter-frame gap before each request
- read a response until a caller-supplied end condition, bounded by a timeout
"""

from __future__ import annotations

import time
from collections.abc import Callable

import termios

import serial

from .config import SerialConfig

MAX_FRAME = 256  # fixed upper bound for one received frame
READ_SLICE_S = 0.002  # bounded polling slice while waiting for bytes


class TransportError(Exception):
    """Serial port could not be opened or failed during I/O."""


def char_time_s(cfg: SerialConfig) -> float:
    """Seconds per character on the wire (start + data + parity + stop bits)."""
    bits = 1 + cfg.bytesize + (0 if cfg.parity == "N" else 1) + cfg.stopbits
    assert cfg.baudrate > 0
    return bits / cfg.baudrate


def inter_frame_gap_s(cfg: SerialConfig) -> float:
    """3.5 character times; Modbus fixes this at 1.75 ms above 19200 baud."""
    if cfg.baudrate > 19200:
        return 0.00175
    return 3.5 * char_time_s(cfg)


class SerialTransport:
    def __init__(self, cfg: SerialConfig) -> None:
        self.cfg = cfg
        self.ser: serial.Serial | None = None
        self.gap_s = inter_frame_gap_s(cfg)
        self.last_rx_end = 0.0

    @property
    def is_open(self) -> bool:
        return self.ser is not None and self.ser.is_open

    def open(self) -> bool:
        self.close()
        try:
            self.ser = serial.Serial(
                port=self.cfg.port,
                baudrate=self.cfg.baudrate,
                bytesize=self.cfg.bytesize,
                parity=self.cfg.parity,
                stopbits=self.cfg.stopbits,
                timeout=READ_SLICE_S,
                write_timeout=1.0,
            )
        except (serial.SerialException, OSError, ValueError):
            self.ser = None
            return False
        self._set_direction(transmit=False)
        self.last_rx_end = time.monotonic()
        return True

    def close(self) -> None:
        if self.ser is not None:
            try:
                self.ser.close()
            except (serial.SerialException, OSError):
                pass
        self.ser = None

    def _set_direction(self, transmit: bool) -> None:
        """Drive RTS for adapters that need manual direction control."""
        if self.cfg.direction_control != "rts" or self.ser is None:
            return
        level = self.cfg.rts_tx_level if transmit else not self.cfg.rts_tx_level
        try:
            self.ser.rts = level
        except (serial.SerialException, OSError, termios.error) as exc:
            raise TransportError(str(exc)) from exc

    def _wait_gap(self) -> None:
        wait = self.gap_s - (time.monotonic() - self.last_rx_end)
        if wait > 0:
            time.sleep(min(wait, 0.1))

    def transact(
        self,
        request: bytes,
        is_complete: Callable[[bytes], bool],
        timeout_s: float,
    ) -> bytes:
        """Send request, receive one response frame.  Empty bytes means timeout.

        Raises TransportError on port failure.
        """
        if not self.is_open or self.ser is None:
            raise TransportError("serial port not open")
        assert 0 < len(request) <= MAX_FRAME
        assert timeout_s > 0
        ser = self.ser
        try:
            self._wait_gap()
            ser.reset_input_buffer()
            self._set_direction(transmit=True)
            written = ser.write(request)
            if written != len(request):
                raise TransportError("short serial write")
            ser.flush()  # blocks until the last byte has left the UART
            if self.cfg.direction_control == "rts":
                time.sleep(self.cfg.turnaround_s)
            self._set_direction(transmit=False)
            return self._receive(is_complete, timeout_s)
        except (serial.SerialException, OSError, termios.error) as exc:
            self.close()
            raise TransportError(str(exc)) from exc

    def _receive(self, is_complete: Callable[[bytes], bool], timeout_s: float) -> bytes:
        assert self.ser is not None
        buf = bytearray()
        deadline = time.monotonic() + timeout_s
        max_slices = int(timeout_s / READ_SLICE_S) + MAX_FRAME + 2
        for _ in range(max_slices):  # bounded loop
            chunk = self.ser.read(1)
            if chunk:
                buf += chunk
                if len(buf) >= MAX_FRAME or is_complete(bytes(buf)):
                    break
            elif time.monotonic() >= deadline:
                break
            if time.monotonic() >= deadline and not chunk:
                break
        self.last_rx_end = time.monotonic()
        return bytes(buf)
