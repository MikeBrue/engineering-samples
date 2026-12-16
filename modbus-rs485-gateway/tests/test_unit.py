"""Unit tests: config validation, FSM transition table, protocol framing, timing."""

from __future__ import annotations

import copy

import pytest
import yaml

from gateway import regmap as rm
from gateway.config import ConfigError, SerialConfig, parse_config
from gateway.fsm import TRANSITIONS, CommFsm, Event, State
from gateway.protocols import add_crc, ascii_checksum, ascii_frame, crc16_modbus, crc_ok
from gateway.serial_transport import inter_frame_gap_s

BASE = yaml.safe_load("""
serial: {port: /dev/ttyUSB0, baudrate: 9600, parity: N, stopbits: 1}
devices:
  - unit_id: 1
    serial_address: 1
    process_values: [{name: PV0, device_register: 0}]
    setpoints: [{name: SP0, device_register: 8}]
""")


def cfg_with(**changes):
    c = copy.deepcopy(BASE)
    for dotted, value in changes.items():
        sec, _, key = dotted.partition("__")
        if key:
            c.setdefault(sec, {})[key] = value
        else:
            c[sec] = value
    return c


def test_valid_config():
    cfg = parse_config(cfg_with())
    assert cfg.serial.baudrate == 9600 and cfg.serial.parity == "N"
    assert parse_config(cfg_with(serial__parity="0")).serial.parity == "N"


@pytest.mark.parametrize("changes,text", [
    ({"serial__baudrate": 1234}, "baudrate"),
    ({"serial__parity": "X"}, "parity"),
    ({"serial__stopbits": 3}, "stopbits"),
    ({"serial__bytesize": 9}, "bytesize"),
    ({"protocol__type": "profibus"}, "protocol.type"),
    ({"safe_state__mode": "freeze"}, "safe_state.mode"),
    ({"serial__prot": 1}, "unknown"),
    ({"mystery": 1}, "unknown"),
])
def test_bad_config_rejected(changes, text):
    with pytest.raises(ConfigError, match=text):
        parse_config(cfg_with(**changes))


def test_register_overlap_rejected():
    c = cfg_with()
    c["devices"][0]["setpoints"].append({"name": "SP1", "device_register": 0})
    with pytest.raises(ConfigError, match="overlap"):
        parse_config(c)
    c = cfg_with()
    c["devices"][0]["process_values"].append({"name": "PV1", "device_register": 0})
    with pytest.raises(ConfigError, match="overlap"):
        parse_config(c)


def test_duplicate_unit_rejected():
    c = cfg_with()
    c["devices"].append(copy.deepcopy(c["devices"][0]))
    with pytest.raises(ConfigError, match="duplicate"):
        parse_config(c)


def test_missing_serial_port_rejected():
    c = cfg_with()
    del c["serial"]["port"]
    with pytest.raises(ConfigError, match="serial.port"):
        parse_config(c)


def test_fsm_nominal_path():
    f = CommFsm(1, 3, 3)
    assert f.state == State.INIT
    assert f.handle(Event.START) == State.CONNECTING
    assert f.handle(Event.PORT_OPENED) == State.RECOVERING
    f.handle(Event.POLL_OK)
    f.handle(Event.POLL_OK)
    assert f.state == State.RECOVERING and not f.writes_allowed
    assert f.handle(Event.POLL_OK) == State.RUNNING and f.writes_allowed


def test_fsm_degrade_fault_recover():
    f = CommFsm(1, 3, 2)
    f.handle(Event.START)
    f.handle(Event.PORT_OPENED)
    f.handle(Event.POLL_OK)
    f.handle(Event.POLL_OK)
    assert f.handle(Event.POLL_FAIL) == State.DEGRADED
    assert f.handle(Event.POLL_OK) == State.RUNNING
    f.handle(Event.POLL_FAIL)
    f.handle(Event.POLL_FAIL)
    assert f.handle(Event.POLL_FAIL) == State.FAULT
    assert not f.writes_allowed
    assert f.handle(Event.POLL_OK) == State.RECOVERING
    assert f.handle(Event.POLL_FAIL) == State.FAULT  # recovery interrupted
    f.handle(Event.POLL_OK)
    assert f.handle(Event.POLL_OK) == State.RUNNING
    assert f.handle(Event.PORT_FAILED) == State.FAULT


def test_fsm_table_is_bounded_and_closed():
    for (s, e), n in TRANSITIONS.items():
        assert s in State and e in Event and n in State
    f = CommFsm(1, 3, 3)
    assert f.handle(Event.POLL_OK) == State.INIT  # undefined transition ignored


def test_crc16_known_vector():
    # Modbus example: 01 03 00 00 00 0A -> CRC C5 CD (low byte first)
    assert crc16_modbus(bytes.fromhex("0103000000 0A".replace(" ", ""))) == 0xCDC5
    frame = add_crc(bytes.fromhex("010300000A".replace("0A", "0A")))
    assert crc_ok(frame) and not crc_ok(frame[:-1] + b"\x00")


def test_ascii_frame_and_checksum():
    f = ascii_frame("01 RD 02")
    assert f.startswith(b"@01 RD 02*") and f.endswith(b"\r")
    cs = int(f[-3:-1], 16)
    assert cs == ascii_checksum(b"01 RD 02")


def test_inter_frame_gap():
    assert abs(inter_frame_gap_s(SerialConfig(port="x")) - 3.5 * 10 / 9600) < 1e-9  # 3.65 ms
    assert inter_frame_gap_s(SerialConfig(port="x", baudrate=115200)) == 0.00175


def test_register_map_layout():
    assert rm.check_map()
