"""Fake custom ASCII device for the end-to-end test (no hardware).

Protocol (see README):
  request   @<AA> RD <RR>*<CS>\r
  request   @<AA> WR <RR> <VVVVV>*<CS>\r
  response  @<AA> OK <VVVVV>*<CS>\r   |   @<AA> ERR <EE>*<CS>\r
Register 0 increments once per second.  Control file word "crc" corrupts the
response checksum, "silent" suppresses the reply.

Received bytes are accumulated in a persistent buffer and only complete
'\r'-terminated lines are parsed, so a frame split across reads is never lost.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import serial

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gateway.protocols import ascii_checksum, ascii_frame  # noqa: E402

N_REGS = 16
MAX_LINE = 64  # longer unterminated garbage is discarded (bounded buffer)


def extract_lines(buf: bytearray) -> list[bytes]:
    """Remove and return every complete '\r'-terminated line from buf."""
    lines: list[bytes] = []
    for _ in range(MAX_LINE * 4):  # bounded
        idx = buf.find(b"\r")
        if idx < 0:
            break
        lines.append(bytes(buf[: idx + 1]))
        del buf[: idx + 1]
    if len(buf) > MAX_LINE:
        buf.clear()
    return lines


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--address", type=int, default=1)
    ap.add_argument("--control", default="")
    args = ap.parse_args()
    regs = [0] * N_REGS
    regs[1] = 222
    ser = serial.Serial(args.port, 9600, bytesize=8, parity="N", stopbits=1, timeout=0.01)
    buf = bytearray()
    last_tick = time.monotonic()
    while True:
        chunk = ser.read(max(1, ser.in_waiting))
        now = time.monotonic()
        if now - last_tick >= 1.0:
            regs[0] = (regs[0] + 1) & 0xFFFF
            last_tick = now
        if not chunk:
            continue
        buf += chunk
        for line in extract_lines(buf):
            mode = ""
            if args.control and Path(args.control).is_file():
                mode = Path(args.control).read_text().strip()
            resp = handle(line, args.address, regs)
            if resp is None or mode == "silent":
                continue
            if mode == "crc":
                i = resp.index(b"*")
                bad = b"00" if resp[i + 1:i + 3] != b"00" else b"FF"
                resp = resp[: i + 1] + bad + resp[i + 3:]
            ser.write(resp)
            ser.flush()


def handle(line: bytes, addr: int, regs: list[int]) -> bytes | None:
    if not line.startswith(b"@") or b"*" not in line:
        return None
    body, _, tail = line[1:-1].partition(b"*")
    try:
        if int(tail, 16) != ascii_checksum(body):
            return None
    except ValueError:
        return None
    parts = body.decode("ascii", errors="replace").split(" ")
    me = f"{addr:02X}"
    if parts[0] != me:
        return None
    if len(parts) < 3 or parts[1] not in ("RD", "WR"):
        return ascii_frame(f"{me} ERR 01")
    try:
        reg = int(parts[2], 16)
    except ValueError:
        return ascii_frame(f"{me} ERR 02")
    if reg >= N_REGS:
        return ascii_frame(f"{me} ERR 02")
    if parts[1] == "RD" and len(parts) == 3:
        return ascii_frame(f"{me} OK {regs[reg]}")
    if parts[1] == "WR" and len(parts) == 4 and parts[3].isdigit() and int(parts[3]) <= 65535:
        regs[reg] = int(parts[3])
        return ascii_frame(f"{me} OK {regs[reg]}")
    return ascii_frame(f"{me} ERR 01")


if __name__ == "__main__":
    sys.exit(main())
