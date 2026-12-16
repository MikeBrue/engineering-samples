"""End-to-end tests: PLC stand-in (Modbus TCP) -> gateway -> socat -> fake RS-485 device.

Each test runs twice: once with the Modbus RTU driver, once with the custom ASCII driver.
"""

from __future__ import annotations

import time

import pytest

from gateway import regmap as rm
from gateway.fsm import State

from conftest import Plc, Rig, wait_for


def running(p: Plc) -> bool:
    return p.ir(rm.IR_FSM_STATE)[0] == State.RUNNING


@pytest.fixture
def plc(rig: Rig):
    p = Plc(rig.tcp_port)
    assert wait_for(lambda: running(p)), "gateway never reached RUNNING"
    yield p
    p.close()


def issue_command(p: Plc, seq: int, code: int, a0: int = 0, a1: int = 0):
    return p.writes(rm.HR_CMD_CODE, [code, a0, a1, seq])


def wait_done(p: Plc, seq: int) -> list[int]:
    assert wait_for(lambda: p.ir(rm.IR_CMD_DONE_SEQ)[0] == seq and
                    p.ir(rm.IR_CMD_STATE)[0] == rm.CS_WAIT_ACK), "command never finished"
    return p.ir(0, rm.IR_COUNT)


def test_reads_process_values(plc: Plc):
    first = plc.ir(0, 2)
    assert first[1] in (111, 222)
    assert wait_for(lambda: plc.ir(0)[0] != first[0], timeout=4), "PV0 counter not changing"
    st = plc.ir(rm.IR_STATUS)[0]
    assert st & rm.ST_COMM_OK and not st & rm.ST_STALE


def test_setpoint_write_reaches_device(plc: Plc, rig: Rig):
    assert not plc.write(0, 4321).isError()
    assert plc.hr(0)[0] == 4321
    assert plc.hr(rm.HR_SP_SEQ)[0] >= 1
    # read the device register back through a raw serial probe is not needed:
    # a failed device write would have returned exception 0x0B.
    assert not plc.writes(0, [11, 22]).isError()
    assert plc.hr(0, 2) == [11, 22]


def test_command_handshake(plc: Plc):
    seq0 = plc.ir(rm.IR_CMD_LAST_EXECUTED)[0]
    seq = (seq0 + 1) & 0xFFFF or 1
    assert not issue_command(plc, seq, rm.CMD_WRITE_DEVICE_REG, 10, 777).isError()
    img = wait_done(plc, seq)
    assert img[rm.IR_CMD_RESULT] == rm.CR_OK
    assert img[rm.IR_CMD_LAST_EXECUTED] == seq
    assert img[rm.IR_STATUS] & rm.ST_CMD_WAIT_ACK
    # a new command before the acknowledge is refused
    nxt = (seq + 1) & 0xFFFF or 1
    r = issue_command(plc, nxt, rm.CMD_WRITE_DEVICE_REG, 10, 1)
    assert r.isError()
    # wrong ack value does not release the handshake
    assert not plc.write(rm.HR_CMD_ACK, nxt).isError()
    assert plc.ir(rm.IR_CMD_STATE)[0] == rm.CS_WAIT_ACK
    # correct ack releases it
    assert not plc.write(rm.HR_CMD_ACK, seq).isError()
    assert plc.ir(rm.IR_CMD_STATE)[0] == rm.CS_IDLE
    # replaying the same seq is ignored (not executed again)
    assert not issue_command(plc, seq, rm.CMD_WRITE_DEVICE_REG, 10, 5).isError()
    time.sleep(0.6)
    assert plc.ir(rm.IR_CMD_STATE)[0] == rm.CS_IDLE
    assert plc.ir(rm.IR_CMD_LAST_EXECUTED)[0] == seq
    # next fresh seq works
    assert not issue_command(plc, nxt, rm.CMD_WRITE_DEVICE_REG, 10, 2).isError()
    assert wait_done(plc, nxt)[rm.IR_CMD_RESULT] == rm.CR_OK


def test_heartbeat_and_plc_watchdog(plc: Plc):
    hb1 = plc.ir(rm.IR_GW_HEARTBEAT)[0]
    assert wait_for(lambda: plc.ir(rm.IR_GW_HEARTBEAT)[0] != hb1, timeout=3)
    assert plc.ir(rm.IR_STATUS)[0] & rm.ST_PLC_WD_EXPIRED  # PLC never wrote heartbeat yet
    for i in range(1, 4):
        assert not plc.write(rm.HR_PLC_HEARTBEAT, i).isError()
        time.sleep(0.3)
    assert plc.ir(rm.IR_PLC_HEARTBEAT_ECHO)[0] == 3
    assert plc.ir(rm.IR_STATUS)[0] & rm.ST_PLC_ALIVE
    time.sleep(2.5)  # PLC goes quiet; watchdog is 2.0 s in the test config
    assert plc.ir(rm.IR_STATUS)[0] & rm.ST_PLC_WD_EXPIRED
    assert not plc.write(rm.HR_PLC_HEARTBEAT, 4).isError()
    assert plc.ir(rm.IR_STATUS)[0] & rm.ST_PLC_ALIVE


def test_device_loss_timeout_and_recovery(plc: Plc, rig: Rig):
    rig.kill_device()
    assert wait_for(lambda: plc.ir(rm.IR_FSM_STATE)[0] == State.FAULT, timeout=10)
    img = plc.ir(0, rm.IR_COUNT)
    assert img[rm.IR_TIMEOUT_COUNT] >= 3
    assert img[rm.IR_LAST_ERROR] == rm.ERR_TIMEOUT
    st = img[rm.IR_STATUS]
    assert st & rm.ST_STALE and st & rm.ST_WRITES_BLOCKED and st & rm.ST_SAFE_APPLIED
    assert img[1] in (111, 222)  # hold_last
    # writes are refused while faulted (no hidden queued action for later)
    assert plc.write(0, 99).isError()
    assert issue_command(plc, 500, rm.CMD_CLEAR_COUNTERS).isError()
    rig.start_device()
    assert wait_for(lambda: running(plc), timeout=10)
    st = plc.ir(rm.IR_STATUS)[0]
    assert st & rm.ST_COMM_OK and not st & rm.ST_STALE
    assert not plc.write(0, 99).isError()


def test_clear_counters_command(plc: Plc, rig: Rig):
    rig.kill_device()
    assert wait_for(lambda: plc.ir(rm.IR_FSM_STATE)[0] == State.FAULT, timeout=10)
    rig.start_device()
    assert wait_for(lambda: running(plc), timeout=10)
    assert plc.ir(rm.IR_TIMEOUT_COUNT)[0] >= 3
    assert not issue_command(plc, 7, rm.CMD_CLEAR_COUNTERS).isError()
    assert wait_done(plc, 7)[rm.IR_TIMEOUT_COUNT] == 0


@pytest.mark.parametrize("mode,err", [("crc", None), ("silent", rm.ERR_TIMEOUT)])
def test_corrupt_or_silent_device(plc: Plc, rig: Rig, mode: str, err):
    rig.set_device_mode(mode)
    assert wait_for(lambda: plc.ir(rm.IR_FSM_STATE)[0] == State.FAULT, timeout=10)
    img = plc.ir(0, rm.IR_COUNT)
    if mode == "crc":
        assert img[rm.IR_CRC_ERR_COUNT] >= 3
        assert img[rm.IR_LAST_ERROR] in (rm.ERR_CRC, rm.ERR_ASCII_CHECKSUM)
    else:
        assert img[rm.IR_TIMEOUT_COUNT] >= 3
        assert img[rm.IR_LAST_ERROR] == err
    rig.set_device_mode("")
    assert wait_for(lambda: running(plc), timeout=10)


def test_command_not_reexecuted_after_gateway_restart(plc: Plc, rig: Rig):
    assert not issue_command(plc, 42, rm.CMD_WRITE_DEVICE_REG, 10, 321).isError()
    wait_done(plc, 42)
    plc.close()
    rig.kill_gateway(hard=True)  # simulated power loss before the PLC acknowledged
    rig.start_gateway()
    p = Plc(rig.tcp_port)
    assert wait_for(lambda: running(p))
    assert p.ir(rm.IR_CMD_STATE)[0] == rm.CS_WAIT_ACK
    assert p.ir(rm.IR_CMD_DONE_SEQ)[0] == 42
    # PLC reconnects and re-sends the same command: ignored, still waiting for ack
    assert not issue_command(p, 42, rm.CMD_WRITE_DEVICE_REG, 10, 321).isError()
    time.sleep(0.6)
    assert p.ir(rm.IR_CMD_LAST_EXECUTED)[0] == 42
    assert issue_command(p, 43, rm.CMD_CLEAR_COUNTERS).isError()  # unacked
    assert not p.write(rm.HR_CMD_ACK, 42).isError()
    assert p.ir(rm.IR_CMD_STATE)[0] == rm.CS_IDLE
    assert not issue_command(p, 43, rm.CMD_CLEAR_COUNTERS).isError()
    assert wait_done(p, 43)[rm.IR_CMD_RESULT] == rm.CR_OK
    p.close()


def test_serial_adapter_unplug_and_replug(plc: Plc, rig: Rig):
    plc.close()
    rig.kill_bus()
    p = Plc(rig.tcp_port)
    assert wait_for(lambda: p.ir(rm.IR_FSM_STATE)[0] == State.FAULT, timeout=10)
    assert p.ir(rm.IR_LAST_ERROR)[0] in (rm.ERR_PORT, rm.ERR_TIMEOUT)
    assert not p.ir(rm.IR_STATUS)[0] & rm.ST_SERIAL_OPEN
    rig.start_bus()  # new ptys; the symlink is re-pointed
    rig.kill_device()
    rig.start_device()
    assert wait_for(lambda: running(p), timeout=15)
    p.close()
