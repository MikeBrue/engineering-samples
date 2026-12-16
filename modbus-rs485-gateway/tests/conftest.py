"""Shared fixtures: socat virtual serial pair, fake device, gateway process, PLC stand-in."""

from __future__ import annotations

import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from pymodbus.client import ModbusTcpClient

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Rig:
    """One virtual RS-485 bus (socat), one fake device, one gateway."""

    def __init__(self, tmp: Path, protocol: str, safe_mode: str = "hold_last") -> None:
        self.tmp = tmp
        self.protocol = protocol
        self.safe_mode = safe_mode
        self.tcp_port = free_port()
        self.control = tmp / "devctl"
        self.state = tmp / "state.json"
        self.link = tmp / "serial_link"
        self.socat: subprocess.Popen | None = None
        self.device: subprocess.Popen | None = None
        self.gateway: subprocess.Popen | None = None
        self.pty_gw = ""
        self.pty_dev = ""

    # --- bus ---------------------------------------------------------------
    def start_bus(self) -> None:
        self.socat = subprocess.Popen(
            ["socat", "-d", "-d", "pty,raw,echo=0", "pty,raw,echo=0"],
            stderr=subprocess.PIPE, text=True)
        ptys: list[str] = []
        assert self.socat.stderr is not None
        for _ in range(20):
            line = self.socat.stderr.readline()
            m = re.search(r"PTY is (/dev/pts/\d+)", line)
            if m:
                ptys.append(m.group(1))
            if len(ptys) == 2:
                break
        assert len(ptys) == 2, "socat did not create a pty pair"
        self.pty_gw, self.pty_dev = ptys
        if self.link.is_symlink():
            self.link.unlink()
        self.link.symlink_to(self.pty_gw)

    def kill_bus(self) -> None:
        """Simulate unplugging the RS-485 adapter."""
        if self.socat is not None:
            self.socat.kill()
            self.socat.wait(timeout=5)

    # --- device ------------------------------------------------------------
    def start_device(self) -> None:
        script = "fake_rtu_device.py" if self.protocol == "modbus_rtu" else "fake_ascii_device.py"
        self.device = subprocess.Popen(
            [PY, str(ROOT / "sim" / script), "--port", self.pty_dev, "--control", str(self.control)])

    def kill_device(self) -> None:
        if self.device is not None:
            self.device.kill()
            self.device.wait(timeout=5)
            self.device = None

    def set_device_mode(self, mode: str) -> None:
        self.control.write_text(mode)

    # --- gateway -----------------------------------------------------------
    def write_config(self) -> Path:
        cfg = self.tmp / "gw.yaml"
        cfg.write_text(f"""
tcp: {{host: 127.0.0.1, port: {self.tcp_port}}}
serial: {{port: {self.link}, baudrate: 9600, bytesize: 8, parity: N, stopbits: 1}}
protocol: {{type: {self.protocol}, response_timeout_s: 0.3, retries: 0}}
devices:
  - unit_id: 1
    serial_address: 1
    process_values:
      - {{name: PV0, device_register: 0}}
      - {{name: PV1, device_register: 1}}
    setpoints:
      - {{name: SP0, device_register: 8}}
      - {{name: SP1, device_register: 9}}
poll: {{interval_s: 0.2, degraded_after: 1, fault_after: 3, recover_after: 3}}
watchdog: {{plc_timeout_s: 2.0, heartbeat_period_s: 0.2}}
safe_state: {{mode: {self.safe_mode}}}
state_file: {self.state}
""")
        return cfg

    def start_gateway(self) -> None:
        cfg = self.write_config()
        self.gateway = subprocess.Popen(
            [PY, "-m", "gateway", "--config", str(cfg), "--log-level", "WARNING"], cwd=ROOT)

    def kill_gateway(self, hard: bool = True) -> None:
        if self.gateway is not None:
            (self.gateway.kill if hard else self.gateway.terminate)()
            self.gateway.wait(timeout=5)
            self.gateway = None

    def close(self) -> None:
        self.kill_gateway()
        self.kill_device()
        if self.socat is not None and self.socat.poll() is None:
            self.socat.kill()
            self.socat.wait(timeout=5)


class Plc:
    """Stand-in for the Allen-Bradley Modbus TCP client."""

    def __init__(self, port: int) -> None:
        self.c = ModbusTcpClient("127.0.0.1", port=port, timeout=3, retries=0)
        for _ in range(50):
            if self.c.connect():
                return
            time.sleep(0.1)
        raise RuntimeError("cannot connect to gateway")

    def ir(self, addr: int, count: int = 1, unit: int = 1) -> list[int]:
        r = self.c.read_input_registers(addr, count=count, device_id=unit)
        assert not r.isError(), r
        return list(r.registers)

    def hr(self, addr: int, count: int = 1, unit: int = 1) -> list[int]:
        r = self.c.read_holding_registers(addr, count=count, device_id=unit)
        assert not r.isError(), r
        return list(r.registers)

    def write(self, addr: int, value: int, unit: int = 1):
        return self.c.write_register(addr, value, device_id=unit)

    def writes(self, addr: int, values: list[int], unit: int = 1):
        return self.c.write_registers(addr, values, device_id=unit)

    def close(self) -> None:
        self.c.close()


def wait_for(pred, timeout: float = 8.0, step: float = 0.1) -> bool:
    end = time.monotonic() + timeout
    for _ in range(int(timeout / step) + 1):
        if pred():
            return True
        if time.monotonic() > end:
            return False
        time.sleep(step)
    return False


@pytest.fixture(params=["modbus_rtu", "ascii_custom"])
def rig(request, tmp_path):
    r = Rig(tmp_path, request.param)
    r.start_bus()
    r.start_device()
    r.start_gateway()
    yield r
    r.close()
