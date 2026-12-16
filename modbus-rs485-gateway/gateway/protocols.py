"""Pluggable serial protocol drivers.

Every driver offers the same small interface to the gateway core:
    read_points(serial_address, registers)  -> list of register values
    write_point(serial_address, register, value) -> None
and raises ProtocolFailure(kind, message) on any error.

Drivers:
- ModbusRtuDriver:   Modbus RTU master passthrough (FC03 read, FC06 write).
- AsciiCustomDriver: example custom ASCII request/response protocol.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import regmap as rm
from .serial_transport import SerialTransport, TransportError

MAX_READ = 16


class ProtocolFailure(Exception):
    def __init__(self, kind: int, message: str) -> None:
        super().__init__(message)
        self.kind = kind  # one of rm.ERR_*


@dataclass
class Counters:
    timeouts: int = 0
    crc_errors: int = 0


def crc16_modbus(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):  # bounded
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def add_crc(frame: bytes) -> bytes:
    crc = crc16_modbus(frame)
    return frame + bytes((crc & 0xFF, crc >> 8))


def crc_ok(frame: bytes) -> bool:
    if len(frame) < 4:
        return False
    return crc16_modbus(frame[:-2]) == (frame[-2] | (frame[-1] << 8))


class ModbusRtuDriver:
    name = "modbus_rtu"

    def __init__(self, transport: SerialTransport, timeout_s: float) -> None:
        self.t = transport
        self.timeout_s = timeout_s

    @staticmethod
    def _complete(buf: bytes) -> bool:
        if len(buf) < 2:
            return False
        fc = buf[1]
        if fc & 0x80:
            return len(buf) >= 5
        if fc == 0x03:
            return len(buf) >= 3 and len(buf) >= 3 + buf[2] + 2
        if fc == 0x06:
            return len(buf) >= 8
        return len(buf) >= 5

    def _exchange(self, req: bytes, addr: int, fc: int) -> bytes:
        try:
            resp = self.t.transact(req, self._complete, self.timeout_s)
        except TransportError as exc:
            raise ProtocolFailure(rm.ERR_PORT, str(exc)) from exc
        if not resp:
            raise ProtocolFailure(rm.ERR_TIMEOUT, "no response")
        if not crc_ok(resp):
            raise ProtocolFailure(rm.ERR_CRC, "bad CRC")
        if resp[0] != addr:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "wrong slave address")
        if resp[1] == (fc | 0x80):
            raise ProtocolFailure(rm.ERR_DEVICE_EXCEPTION, f"exception {resp[2]}")
        if resp[1] != fc:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "unexpected function code")
        return resp

    def _read_block(self, addr: int, start: int, count: int) -> list[int]:
        assert 1 <= count <= MAX_READ
        req = add_crc(bytes((addr, 0x03, start >> 8, start & 0xFF, count >> 8, count & 0xFF)))
        resp = self._exchange(req, addr, 0x03)
        if len(resp) != 5 + 2 * count or resp[2] != 2 * count:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "bad byte count")
        return [(resp[3 + 2 * i] << 8) | resp[4 + 2 * i] for i in range(count)]

    def read_points(self, addr: int, registers: list[int]) -> list[int]:
        """Read registers; one block read when they are contiguous, else singles."""
        assert 0 < len(registers) <= MAX_READ
        contiguous = all(registers[i] + 1 == registers[i + 1] for i in range(len(registers) - 1))
        if contiguous:
            return self._read_block(addr, registers[0], len(registers))
        out: list[int] = []
        for r in registers[:MAX_READ]:
            out.append(self._read_block(addr, r, 1)[0])
        return out

    def write_point(self, addr: int, register: int, value: int) -> None:
        assert 0 <= value <= 0xFFFF
        body = bytes((addr, 0x06, register >> 8, register & 0xFF, value >> 8, value & 0xFF))
        resp = self._exchange(add_crc(body), addr, 0x06)
        if resp[:-2] != body:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "write echo mismatch")


def ascii_checksum(payload: bytes) -> int:
    """XOR of all payload bytes (between the leading '@' and the '*')."""
    cs = 0
    for b in payload:
        cs ^= b
    return cs


def ascii_frame(payload: str) -> bytes:
    body = payload.encode("ascii")
    return b"@" + body + b"*" + f"{ascii_checksum(body):02X}".encode("ascii") + b"\r"


class AsciiCustomDriver:
    """Example custom ASCII protocol (see README for the full grammar).

    Request :  @<AA> RD <RR>*<CS>\r        read register RR of device AA
               @<AA> WR <RR> <VVVVV>*<CS>\r write value VVVVV to register RR
    Response:  @<AA> OK <VVVVV>*<CS>\r      value (read) or echoed value (write)
               @<AA> ERR <EE>*<CS>\r        device refused
    AA, RR, EE are 2 hex digits, VVVVV is decimal 0..65535, CS is the XOR checksum.
    """

    name = "ascii_custom"

    def __init__(self, transport: SerialTransport, timeout_s: float) -> None:
        self.t = transport
        self.timeout_s = timeout_s

    @staticmethod
    def _complete(buf: bytes) -> bool:
        return buf.endswith(b"\r")

    def _exchange(self, addr: int, payload: str) -> int:
        req = ascii_frame(f"{addr:02X} {payload}")
        try:
            resp = self.t.transact(req, self._complete, self.timeout_s)
        except TransportError as exc:
            raise ProtocolFailure(rm.ERR_PORT, str(exc)) from exc
        if not resp:
            raise ProtocolFailure(rm.ERR_TIMEOUT, "no response")
        return self._parse(resp, addr)

    @staticmethod
    def _parse(resp: bytes, addr: int) -> int:
        if not resp.startswith(b"@") or not resp.endswith(b"\r") or b"*" not in resp:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "malformed ASCII frame")
        body, _, tail = resp[1:-1].partition(b"*")
        try:
            rx_cs = int(tail.decode("ascii"), 16)
        except ValueError as exc:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "bad checksum field") from exc
        if len(tail) != 2 or rx_cs != ascii_checksum(body):
            raise ProtocolFailure(rm.ERR_ASCII_CHECKSUM, "checksum mismatch")
        parts = body.decode("ascii", errors="replace").split(" ")
        if len(parts) != 3 or parts[0] != f"{addr:02X}":
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "wrong address or field count")
        if parts[1] == "ERR":
            raise ProtocolFailure(rm.ERR_DEVICE_ERROR, f"device error {parts[2]}")
        if parts[1] != "OK" or not parts[2].isdigit():
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "unexpected response")
        value = int(parts[2])
        if value > 0xFFFF:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "value out of range")
        return value

    def read_points(self, addr: int, registers: list[int]) -> list[int]:
        assert 0 < len(registers) <= MAX_READ
        return [self._exchange(addr, f"RD {r:02X}") for r in registers[:MAX_READ]]

    def write_point(self, addr: int, register: int, value: int) -> None:
        assert 0 <= value <= 0xFFFF
        echoed = self._exchange(addr, f"WR {register:02X} {value}")
        if echoed != value:
            raise ProtocolFailure(rm.ERR_BAD_FRAME, "write echo mismatch")


def make_driver(kind: str, transport: SerialTransport, timeout_s: float):
    if kind == "modbus_rtu":
        return ModbusRtuDriver(transport, timeout_s)
    if kind == "ascii_custom":
        return AsciiCustomDriver(transport, timeout_s)
    raise ValueError(f"unknown protocol {kind}")
