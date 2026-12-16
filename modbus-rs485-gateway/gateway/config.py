"""YAML configuration loader with strict validation.

Bad configs are rejected with ConfigError before anything is opened.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

VALID_BAUDS = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)
VALID_PARITY = ("N", "E", "O")
VALID_STOPBITS = (1, 2)
VALID_BYTESIZE = (7, 8)
VALID_PROTOCOLS = ("modbus_rtu", "ascii_custom")
VALID_DIRECTION = ("auto", "rts")
VALID_SAFE_MODES = ("hold_last", "zero")
MAX_POINTS = 8
MAX_DEVICES = 8


class ConfigError(Exception):
    """Raised when the configuration is missing, malformed or inconsistent."""


@dataclass(frozen=True)
class TcpConfig:
    host: str = "0.0.0.0"
    port: int = 1502


@dataclass(frozen=True)
class SerialConfig:
    port: str
    baudrate: int = 9600
    bytesize: int = 8
    parity: str = "N"
    stopbits: int = 1
    direction_control: str = "auto"
    rts_tx_level: bool = True
    turnaround_s: float = 0.001


@dataclass(frozen=True)
class ProtocolConfig:
    type: str = "modbus_rtu"
    response_timeout_s: float = 0.5
    retries: int = 1


@dataclass(frozen=True)
class Point:
    name: str
    device_register: int


@dataclass(frozen=True)
class DeviceConfig:
    unit_id: int
    serial_address: int
    process_values: tuple[Point, ...]
    setpoints: tuple[Point, ...]


@dataclass(frozen=True)
class PollConfig:
    interval_s: float = 0.25
    degraded_after: int = 1
    fault_after: int = 3
    recover_after: int = 3


@dataclass(frozen=True)
class WatchdogConfig:
    plc_timeout_s: float = 5.0
    heartbeat_period_s: float = 0.5


@dataclass(frozen=True)
class SafeStateConfig:
    mode: str = "hold_last"


@dataclass(frozen=True)
class GatewayConfig:
    tcp: TcpConfig
    serial: SerialConfig
    protocol: ProtocolConfig
    devices: tuple[DeviceConfig, ...]
    poll: PollConfig = field(default_factory=PollConfig)
    watchdog: WatchdogConfig = field(default_factory=WatchdogConfig)
    safe_state: SafeStateConfig = field(default_factory=SafeStateConfig)
    state_file: str | None = None


def _section(raw: dict[str, Any], name: str, allowed: set[str]) -> dict[str, Any]:
    sec = raw.get(name, {})
    if sec is None:
        sec = {}
    if not isinstance(sec, dict):
        raise ConfigError(f"{name}: must be a mapping")
    unknown = set(sec) - allowed
    if unknown:
        raise ConfigError(f"{name}: unknown keys {sorted(unknown)}")
    return sec


def _int(sec: dict[str, Any], key: str, default: int, lo: int, hi: int, where: str) -> int:
    val = sec.get(key, default)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ConfigError(f"{where}.{key}: must be an integer, got {val!r}")
    if not lo <= val <= hi:
        raise ConfigError(f"{where}.{key}: {val} outside {lo}..{hi}")
    return val


def _num(sec: dict[str, Any], key: str, default: float, lo: float, hi: float, where: str) -> float:
    val = sec.get(key, default)
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ConfigError(f"{where}.{key}: must be a number, got {val!r}")
    if not lo <= float(val) <= hi:
        raise ConfigError(f"{where}.{key}: {val} outside {lo}..{hi}")
    return float(val)


def _choice(sec: dict[str, Any], key: str, default: Any, choices: tuple, where: str) -> Any:
    val = sec.get(key, default)
    if val not in choices:
        raise ConfigError(f"{where}.{key}: {val!r} not in {list(choices)}")
    return val


def _parse_tcp(raw: dict[str, Any]) -> TcpConfig:
    sec = _section(raw, "tcp", {"host", "port"})
    host = sec.get("host", "0.0.0.0")
    if not isinstance(host, str) or not host:
        raise ConfigError("tcp.host: must be a non-empty string")
    return TcpConfig(host=host, port=_int(sec, "port", 1502, 1, 65535, "tcp"))


def _parse_serial(raw: dict[str, Any]) -> SerialConfig:
    keys = {"port", "baudrate", "bytesize", "parity", "stopbits",
            "direction_control", "rts_tx_level", "turnaround_s"}
    sec = _section(raw, "serial", keys)
    port = sec.get("port")
    if not isinstance(port, str) or not port:
        raise ConfigError("serial.port: required, must be a device path string")
    parity = sec.get("parity", "N")
    if isinstance(parity, str):
        parity = parity.upper()
    if parity in ("NONE", "0"):
        parity = "N"  # accept the "9600 8 N 1" / "9600 0 1" spellings
    if parity not in VALID_PARITY:
        raise ConfigError(f"serial.parity: {parity!r} not in {list(VALID_PARITY)}")
    rts = sec.get("rts_tx_level", True)
    if not isinstance(rts, bool):
        raise ConfigError("serial.rts_tx_level: must be true or false")
    return SerialConfig(
        port=port,
        baudrate=_choice(sec, "baudrate", 9600, VALID_BAUDS, "serial"),
        bytesize=_choice(sec, "bytesize", 8, VALID_BYTESIZE, "serial"),
        parity=parity,
        stopbits=_choice(sec, "stopbits", 1, VALID_STOPBITS, "serial"),
        direction_control=_choice(sec, "direction_control", "auto", VALID_DIRECTION, "serial"),
        rts_tx_level=rts,
        turnaround_s=_num(sec, "turnaround_s", 0.001, 0.0, 0.1, "serial"),
    )


def _parse_protocol(raw: dict[str, Any]) -> ProtocolConfig:
    sec = _section(raw, "protocol", {"type", "response_timeout_s", "retries"})
    return ProtocolConfig(
        type=_choice(sec, "type", "modbus_rtu", VALID_PROTOCOLS, "protocol"),
        response_timeout_s=_num(sec, "response_timeout_s", 0.5, 0.02, 10.0, "protocol"),
        retries=_int(sec, "retries", 1, 0, 3, "protocol"),
    )


def _parse_points(items: Any, where: str) -> tuple[Point, ...]:
    if items is None:
        return ()
    if not isinstance(items, list):
        raise ConfigError(f"{where}: must be a list")
    if len(items) > MAX_POINTS:
        raise ConfigError(f"{where}: at most {MAX_POINTS} points")
    pts: list[Point] = []
    for i, it in enumerate(items):
        if not isinstance(it, dict) or set(it) - {"name", "device_register"}:
            raise ConfigError(f"{where}[{i}]: must be {{name, device_register}}")
        name = it.get("name", f"P{i}")
        reg = it.get("device_register")
        if not isinstance(name, str) or isinstance(reg, bool) or not isinstance(reg, int):
            raise ConfigError(f"{where}[{i}]: bad name or device_register")
        if not 0 <= reg <= 65535:
            raise ConfigError(f"{where}[{i}].device_register: {reg} outside 0..65535")
        pts.append(Point(name=name, device_register=reg))
    return tuple(pts)


def _parse_devices(raw: dict[str, Any]) -> tuple[DeviceConfig, ...]:
    items = raw.get("devices")
    if not isinstance(items, list) or not items:
        raise ConfigError("devices: required non-empty list")
    if len(items) > MAX_DEVICES:
        raise ConfigError(f"devices: at most {MAX_DEVICES}")
    devs: list[DeviceConfig] = []
    units: set[int] = set()
    serials: set[int] = set()
    for i, it in enumerate(items):
        where = f"devices[{i}]"
        if not isinstance(it, dict):
            raise ConfigError(f"{where}: must be a mapping")
        unknown = set(it) - {"unit_id", "serial_address", "process_values", "setpoints"}
        if unknown:
            raise ConfigError(f"{where}: unknown keys {sorted(unknown)}")
        unit = _int(it, "unit_id", -1, 1, 247, where)
        saddr = _int(it, "serial_address", unit, 1, 247, where)
        if unit in units:
            raise ConfigError(f"{where}.unit_id: duplicate unit id {unit}")
        if saddr in serials:
            raise ConfigError(f"{where}.serial_address: duplicate serial address {saddr}")
        units.add(unit)
        serials.add(saddr)
        pvs = _parse_points(it.get("process_values"), f"{where}.process_values")
        sps = _parse_points(it.get("setpoints"), f"{where}.setpoints")
        if not pvs:
            raise ConfigError(f"{where}.process_values: at least one point required")
        _check_overlaps(pvs, sps, where)
        devs.append(DeviceConfig(unit, saddr, pvs, sps))
    return tuple(devs)


def _check_overlaps(pvs: tuple[Point, ...], sps: tuple[Point, ...], where: str) -> None:
    """Reject duplicate device registers and duplicate point names."""
    seen: dict[int, str] = {}
    names: set[str] = set()
    for kind, pts in (("process_values", pvs), ("setpoints", sps)):
        local: set[int] = set()
        for p in pts:
            if p.device_register in local:
                raise ConfigError(
                    f"{where}.{kind}: register map overlap, device register "
                    f"{p.device_register} listed twice")
            local.add(p.device_register)
            if p.name in names:
                raise ConfigError(f"{where}: duplicate point name {p.name!r}")
            names.add(p.name)
            if kind == "setpoints" and p.device_register in seen:
                raise ConfigError(
                    f"{where}: register map overlap, device register {p.device_register} "
                    f"is both process value {seen[p.device_register]!r} and setpoint {p.name!r}")
        if kind == "process_values":
            seen = {p.device_register: p.name for p in pts}


def _parse_poll(raw: dict[str, Any]) -> PollConfig:
    sec = _section(raw, "poll", {"interval_s", "degraded_after", "fault_after", "recover_after"})
    p = PollConfig(
        interval_s=_num(sec, "interval_s", 0.25, 0.02, 60.0, "poll"),
        degraded_after=_int(sec, "degraded_after", 1, 1, 100, "poll"),
        fault_after=_int(sec, "fault_after", 3, 1, 1000, "poll"),
        recover_after=_int(sec, "recover_after", 3, 1, 100, "poll"),
    )
    if p.degraded_after > p.fault_after:
        raise ConfigError("poll: degraded_after must be <= fault_after")
    return p


def parse_config(raw: Any) -> GatewayConfig:
    """Validate a parsed YAML document and return a GatewayConfig."""
    if not isinstance(raw, dict):
        raise ConfigError("top level must be a mapping")
    allowed = {"tcp", "serial", "protocol", "devices", "poll", "watchdog",
               "safe_state", "state_file"}
    unknown = set(raw) - allowed
    if unknown:
        raise ConfigError(f"unknown top-level keys {sorted(unknown)}")
    wd = _section(raw, "watchdog", {"plc_timeout_s", "heartbeat_period_s"})
    ss = _section(raw, "safe_state", {"mode"})
    state_file = raw.get("state_file")
    if state_file is not None and not isinstance(state_file, str):
        raise ConfigError("state_file: must be a path string")
    cfg = GatewayConfig(
        tcp=_parse_tcp(raw),
        serial=_parse_serial(raw),
        protocol=_parse_protocol(raw),
        devices=_parse_devices(raw),
        poll=_parse_poll(raw),
        watchdog=WatchdogConfig(
            plc_timeout_s=_num(wd, "plc_timeout_s", 5.0, 0.5, 3600.0, "watchdog"),
            heartbeat_period_s=_num(wd, "heartbeat_period_s", 0.5, 0.05, 60.0, "watchdog"),
        ),
        safe_state=SafeStateConfig(mode=_choice(ss, "mode", "hold_last", VALID_SAFE_MODES, "safe_state")),
        state_file=state_file,
    )
    if cfg.protocol.type == "modbus_rtu" and cfg.serial.bytesize != 8:
        raise ConfigError("serial.bytesize: Modbus RTU requires 8 data bits")
    return cfg


def load_config(path: str | Path) -> GatewayConfig:
    """Read and validate a YAML config file."""
    p = Path(path)
    if not p.is_file():
        raise ConfigError(f"config file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML: {exc}") from exc
    return parse_config(raw)
