"""Fake Modbus RTU slave for the end-to-end test (no hardware).

Holds 16 registers (used as holding registers, FC03/FC06).  Register 0
increments once per second so reads can be seen changing.  Fault injection via
a control file (one word): "crc" = corrupt response CRC, "silent" = no reply.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import serial

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gateway.protocols import add_crc, crc_ok  # noqa: E402

N_REGS = 16


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--address", type=int, default=1)
    ap.add_argument("--control", default="")
    args = ap.parse_args()
    regs = [0] * N_REGS
    regs[1] = 111
    ser = serial.Serial(args.port, 9600, bytesize=8, parity="N", stopbits=1, timeout=0.002)
    buf = bytearray()
    last_rx = time.monotonic()
    last_tick = time.monotonic()
    gap = 0.004
    while True:
        chunk = ser.read(64)
        now = time.monotonic()
        if now - last_tick >= 1.0:
            regs[0] = (regs[0] + 1) & 0xFFFF
            last_tick = now
        if chunk:
            buf += chunk
            last_rx = now
            continue
        if not buf or now - last_rx < gap:
            continue
        frame = bytes(buf)
        buf.clear()
        mode = ""
        if args.control and Path(args.control).is_file():
            mode = Path(args.control).read_text().strip()
        resp = handle(frame, args.address, regs)
        if resp is None or mode == "silent":
            continue
        if mode == "crc":
            resp = resp[:-1] + bytes((resp[-1] ^ 0xFF,))
        ser.write(resp)
        ser.flush()


def handle(frame: bytes, addr: int, regs: list[int]) -> bytes | None:
    if len(frame) < 4 or not crc_ok(frame) or frame[0] != addr:
        return None
    fc = frame[1]
    if len(frame) != 8:
        return None
    reg = (frame[2] << 8) | frame[3]
    val = (frame[4] << 8) | frame[5]
    if fc == 0x03:
        if reg + val > N_REGS or val == 0 or val > 16:
            return add_crc(bytes((addr, 0x83, 0x02)))
        body = bytes((addr, 0x03, 2 * val))
        for i in range(val):
            body += bytes((regs[reg + i] >> 8, regs[reg + i] & 0xFF))
        return add_crc(body)
    if fc == 0x06:
        if reg >= N_REGS:
            return add_crc(bytes((addr, 0x86, 0x02)))
        regs[reg] = val
        return frame
    return add_crc(bytes((addr, fc | 0x80, 0x01)))


if __name__ == "__main__":
    sys.exit(main())
