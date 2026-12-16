"""Gateway core: per-unit cache, command handshake, heartbeats, watchdog, safe state.

Threading model (simple on purpose):
- the poll thread polls the devices and executes accepted commands
- the asyncio server thread serves the PLC; reads come from the cache, setpoint
  writes are forwarded to the serial device synchronously (the Modbus write
  response is the device acknowledge), serialized on the bus lock
- shared state is protected by one lock; the bus lock is always taken first
"""

from __future__ import annotations

import json
import logging
import os
import asyncio
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from pymodbus.constants import ExcCodes

from . import regmap as rm
from .config import DeviceConfig, GatewayConfig
from .fsm import CommFsm, Event, State
from .protocols import ProtocolFailure, make_driver
from .serial_transport import SerialTransport

log = logging.getLogger("gateway")

WRITE_QUEUE_LEN = 4  # bounded per unit
CMD_QUEUE_LEN = 2


@dataclass
class UnitState:
    cfg: DeviceConfig
    pv: list[int] = field(default_factory=lambda: [0] * rm.MAX_POINTS)
    sp: list[int] = field(default_factory=lambda: [0] * rm.MAX_POINTS)
    sp_seq: int = 0
    fresh: bool = False
    safe_applied: bool = False
    timeouts: int = 0
    crc_errors: int = 0
    last_error: int = rm.ERR_NONE
    consec_fail: int = 0
    # command handshake
    cmd_state: int = rm.CS_IDLE
    cmd_last_accepted: int = 0
    cmd_last_executed: int = 0
    cmd_result: int = rm.CR_NONE
    cmd_done_seq: int = 0
    cmd_ack: int = 0
    cmd_pending: tuple[int, int, int, int] | None = None  # seq, code, arg0, arg1

    def command_unacked(self) -> bool:
        return self.cmd_state == rm.CS_WAIT_ACK and self.cmd_ack != self.cmd_done_seq


class Gateway:
    def __init__(self, cfg: GatewayConfig) -> None:
        assert rm.check_map()
        self.cfg = cfg
        self.lock = threading.Lock()
        self.bus_lock = threading.Lock()  # one transaction at a time on RS-485
        self.transport = SerialTransport(cfg.serial)
        self.driver = make_driver(cfg.protocol.type, self.transport, cfg.protocol.response_timeout_s)
        self.fsm = CommFsm(cfg.poll.degraded_after, cfg.poll.fault_after, cfg.poll.recover_after)
        self.units: dict[int, UnitState] = {d.unit_id: UnitState(d) for d in cfg.devices}
        self.gw_heartbeat = 0
        self.plc_heartbeat = 0
        self.plc_hb_seen = False
        self.plc_last_change = time.monotonic()
        self.stop_evt = threading.Event()
        self.poll_thread: threading.Thread | None = None
        self.hb_thread: threading.Thread | None = None
        self._load_state()

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self.fsm.handle(Event.START)
        self.poll_thread = threading.Thread(target=self._poll_loop, name="poll", daemon=True)
        self.hb_thread = threading.Thread(target=self._hb_loop, name="heartbeat", daemon=True)
        self.poll_thread.start()
        self.hb_thread.start()

    def stop(self) -> None:
        self.stop_evt.set()
        for th in (self.poll_thread, self.hb_thread):
            if th is not None:
                th.join(timeout=3.0)
        self.transport.close()
        self._save_state()

    # ------------------------------------------------------------------ persistence
    def _load_state(self) -> None:
        """Restore command bookkeeping so a restart never re-executes a command."""
        if not self.cfg.state_file or not Path(self.cfg.state_file).is_file():
            return
        try:
            data = json.loads(Path(self.cfg.state_file).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.warning("state file unreadable; starting with empty command history")
            return
        for key, saved in data.get("units", {}).items():
            u = self.units.get(int(key))
            if u is None:
                continue
            u.cmd_last_accepted = int(saved.get("last_accepted", 0)) & 0xFFFF
            u.cmd_last_executed = int(saved.get("last_executed", 0)) & 0xFFFF
            u.cmd_done_seq = int(saved.get("done_seq", 0)) & 0xFFFF
            u.cmd_ack = int(saved.get("ack", 0)) & 0xFFFF
            u.cmd_result = int(saved.get("result", 0)) & 0xFFFF
            was_pending = bool(saved.get("pending", False))
            if was_pending:  # in flight at power loss: outcome unknown, never replay
                u.cmd_done_seq = u.cmd_last_accepted
                u.cmd_result = rm.CR_INTERRUPTED
            if u.cmd_done_seq != u.cmd_ack:
                u.cmd_state = rm.CS_WAIT_ACK

    def _save_state(self) -> None:
        if not self.cfg.state_file:
            return
        with self.lock:
            data = {"units": {}}
            for uid, u in self.units.items():
                data["units"][str(uid)] = {
                    "last_accepted": u.cmd_last_accepted,
                    "last_executed": u.cmd_last_executed,
                    "done_seq": u.cmd_done_seq,
                    "ack": u.cmd_ack,
                    "result": u.cmd_result,
                    "pending": u.cmd_state == rm.CS_PENDING,
                }
        tmp = f"{self.cfg.state_file}.tmp"
        try:
            Path(tmp).write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, self.cfg.state_file)
        except OSError:
            log.warning("could not write state file")

    # ------------------------------------------------------------------ heartbeat
    def _hb_loop(self) -> None:
        period = self.cfg.watchdog.heartbeat_period_s
        while not self.stop_evt.wait(period):
            with self.lock:
                self.gw_heartbeat = (self.gw_heartbeat + 1) & 0xFFFF

    def plc_alive_locked(self) -> bool:
        if not self.plc_hb_seen:
            return False
        return (time.monotonic() - self.plc_last_change) <= self.cfg.watchdog.plc_timeout_s

    # ------------------------------------------------------------------ poll thread
    def _poll_loop(self) -> None:
        reopen_at = 0.0
        while not self.stop_evt.is_set():
            if not self.transport.is_open:
                if time.monotonic() >= reopen_at:
                    opened = self.transport.open()
                    with self.lock:
                        if opened and self.fsm.state in (State.CONNECTING, State.FAULT):
                            if self.fsm.state == State.CONNECTING:
                                self.fsm.handle(Event.PORT_OPENED)
                        elif not opened:
                            self.fsm.handle(Event.PORT_FAILED)
                    reopen_at = time.monotonic() + 1.0
                self.stop_evt.wait(0.1)
                continue
            self._service_writes_and_commands()
            self._poll_once()
            self.stop_evt.wait(self.cfg.poll.interval_s)

    def _poll_once(self) -> None:
        cycle_ok = True
        port_lost = False
        for uid, u in self.units.items():
            regs = [p.device_register for p in u.cfg.process_values]
            try:
                with self.bus_lock:
                    values = self._with_retries(
                        lambda: self.driver.read_points(u.cfg.serial_address, regs))
                ok, kind = True, rm.ERR_NONE
            except ProtocolFailure as exc:
                values, ok, kind = [], False, exc.kind
                port_lost = port_lost or kind == rm.ERR_PORT
            with self.lock:
                self._apply_poll_result(u, ok, kind, values)
            cycle_ok = cycle_ok and ok
        with self.lock:
            if port_lost:
                self.fsm.handle(Event.PORT_FAILED)
            else:
                self.fsm.handle(Event.POLL_OK if cycle_ok else Event.POLL_FAIL)
            if self.fsm.state == State.FAULT and port_lost:
                pass
        if port_lost:
            self.transport.close()

    def _with_retries(self, fn):
        attempts = self.cfg.protocol.retries + 1
        last: ProtocolFailure | None = None
        for _ in range(attempts):  # bounded
            try:
                return fn()
            except ProtocolFailure as exc:
                last = exc
                if exc.kind == rm.ERR_PORT:
                    break
        assert last is not None
        raise last

    def _apply_poll_result(self, u: UnitState, ok: bool, kind: int, values: list[int]) -> None:
        if ok:
            assert len(values) == len(u.cfg.process_values)
            for i, v in enumerate(values[: rm.MAX_POINTS]):
                u.pv[i] = v & 0xFFFF
            u.fresh = True
            u.safe_applied = False
            u.consec_fail = 0
            u.last_error = rm.ERR_NONE
            return
        u.fresh = False
        u.consec_fail = min(u.consec_fail + 1, 0xFFFF)
        u.last_error = kind
        if kind in (rm.ERR_TIMEOUT, rm.ERR_PORT):
            u.timeouts = min(u.timeouts + 1, 0xFFFF)
        elif kind in (rm.ERR_CRC, rm.ERR_ASCII_CHECKSUM):
            u.crc_errors = min(u.crc_errors + 1, 0xFFFF)
        if u.consec_fail >= self.cfg.poll.fault_after and self.cfg.safe_state.mode == "zero":
            for i in range(rm.MAX_POINTS):
                u.pv[i] = 0
        if u.consec_fail >= self.cfg.poll.fault_after:
            u.safe_applied = True

    # ------------------------------------------------------------------ queued work
    def _service_writes_and_commands(self) -> None:
        for uid, u in self.units.items():
            with self.lock:
                cmd = None
                if u.cmd_state == rm.CS_PENDING and u.cmd_pending is not None:
                    cmd = u.cmd_pending
                    u.cmd_pending = None
                    if self.fsm.state != State.RUNNING:
                        self._finish_command(u, cmd[0], rm.CR_REJECTED_STATE, executed=False)
                        cmd = None
            if cmd is None:
                continue
            seq, code, a0, a1 = cmd
            with self.bus_lock:
                result, executed = self._execute_command(u, code, a0, a1)
            with self.lock:
                self._finish_command(u, seq, result, executed)
            self._save_state()

    def _forward_setpoints(self, unit_id: int, items: list[tuple[int, int]]) -> bool:
        """Write setpoints to the serial device (called from a worker thread)."""
        u = self.units[unit_id]
        ok = True
        with self.bus_lock:
            for idx, value in items[: rm.MAX_POINTS]:
                reg = u.cfg.setpoints[idx].device_register
                try:
                    self._with_retries(lambda: self.driver.write_point(u.cfg.serial_address, reg, value))
                except ProtocolFailure as exc:
                    ok = False
                    with self.lock:
                        u.last_error = exc.kind
                        if exc.kind in (rm.ERR_TIMEOUT, rm.ERR_PORT):
                            u.timeouts = min(u.timeouts + 1, 0xFFFF)
                        elif exc.kind in (rm.ERR_CRC, rm.ERR_ASCII_CHECKSUM):
                            u.crc_errors = min(u.crc_errors + 1, 0xFFFF)
                    break
                with self.lock:
                    u.sp[idx] = value
                    u.sp_seq = (u.sp_seq + 1) & 0xFFFF
        return ok

    def _execute_command(self, u: UnitState, code: int, a0: int, a1: int) -> tuple[int, bool]:
        if code == rm.CMD_CLEAR_COUNTERS:
            with self.lock:
                u.timeouts = 0
                u.crc_errors = 0
            return rm.CR_OK, True
        if code == rm.CMD_WRITE_DEVICE_REG:
            try:
                self._with_retries(lambda: self.driver.write_point(u.cfg.serial_address, a0, a1))
                return rm.CR_OK, True
            except ProtocolFailure as exc:
                with self.lock:
                    u.last_error = exc.kind
                if exc.kind in (rm.ERR_DEVICE_ERROR, rm.ERR_DEVICE_EXCEPTION):
                    return rm.CR_DEVICE_ERROR, True
                return rm.CR_SERIAL_FAILED, True
        return rm.CR_REJECTED_CODE, False

    def _finish_command(self, u: UnitState, seq: int, result: int, executed: bool) -> None:
        u.cmd_result = result
        u.cmd_done_seq = seq
        if executed:
            u.cmd_last_executed = seq
        u.cmd_state = rm.CS_WAIT_ACK  # stays here until the PLC writes CMD_ACK_SEQ = seq

    def _maybe_save(self, changed: bool) -> None:
        """Persist command bookkeeping (tiny file, only on command/ack changes). Lock held."""
        if not changed or not self.cfg.state_file:
            return
        data: dict = {"units": {}}
        for uid, uu in self.units.items():
            data["units"][str(uid)] = {
                "last_accepted": uu.cmd_last_accepted,
                "last_executed": uu.cmd_last_executed,
                "done_seq": uu.cmd_done_seq,
                "ack": uu.cmd_ack,
                "result": uu.cmd_result,
                "pending": uu.cmd_state == rm.CS_PENDING,
            }
        tmp = f"{self.cfg.state_file}.tmp"
        try:
            Path(tmp).write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, self.cfg.state_file)
        except OSError:
            log.warning("could not write state file")

    # ------------------------------------------------------------------ server facade hooks
    async def action(self, unit_id: int, fc: int, start: int, address: int, count: int,
                     regs: list[int], set_values):
        """SimDevice action: refresh read data / validate and accept writes."""
        with self.lock:
            u = self.units.get(unit_id)
            if u is None:
                return ExcCodes.GATEWAY_PATH_UNAVIABLE
            if set_values is None:
                self._refresh_locked(unit_id, u, fc, start, regs)
                return None
            if fc not in (6, 16):
                return ExcCodes.ILLEGAL_FUNCTION
            plan = self._write_locked(u, address, list(set_values))
        if isinstance(plan, list):  # setpoint write: forward to the device now
            ok = await asyncio.to_thread(self._forward_setpoints, unit_id, plan)
            return None if ok else ExcCodes.GATEWAY_NO_RESPONSE
        return plan

    def _refresh_locked(self, unit_id: int, u: UnitState, fc: int, start: int, regs: list[int]) -> None:
        alive = self.plc_alive_locked()
        if fc == 4:
            block = self._input_image(u, alive)
        else:
            block = [0] * rm.HR_COUNT_BLOCK_A + [0] * rm.HR_BLOCK_B_COUNT
            for i in range(rm.MAX_POINTS):
                block[rm.HR_SP_START + i] = u.sp[i]
            block[rm.HR_SP_SEQ] = u.sp_seq
            block[rm.HR_CMD_ACK] = u.cmd_ack
            block[rm.HR_PLC_HEARTBEAT] = self.plc_heartbeat
        for i in range(len(block)):
            if start + i < start + len(regs):
                regs[i] = block[i]

    def _input_image(self, u: UnitState, alive: bool) -> list[int]:
        img = [0] * rm.IR_COUNT
        for i in range(rm.MAX_POINTS):
            img[rm.IR_PV_START + i] = u.pv[i]
        st = self.fsm.state
        s = 0
        s |= rm.ST_COMM_OK if u.fresh else 0
        s |= 0 if u.fresh else rm.ST_STALE
        s |= rm.ST_SERIAL_OPEN if self.transport.is_open else 0
        s |= rm.ST_PLC_ALIVE if alive else 0
        s |= 0 if alive else rm.ST_PLC_WD_EXPIRED
        s |= rm.ST_CMD_PENDING if u.cmd_state == rm.CS_PENDING else 0
        s |= rm.ST_CMD_WAIT_ACK if u.command_unacked() else 0
        s |= rm.ST_SAFE_APPLIED if u.safe_applied else 0
        s |= rm.ST_DEGRADED if st == State.DEGRADED else 0
        s |= rm.ST_FAULT if st == State.FAULT else 0
        s |= rm.ST_RECOVERING if st == State.RECOVERING else 0
        s |= 0 if self.fsm.writes_allowed else rm.ST_WRITES_BLOCKED
        img[rm.IR_STATUS] = s
        img[rm.IR_FSM_STATE] = int(st)
        img[rm.IR_TIMEOUT_COUNT] = u.timeouts
        img[rm.IR_CRC_ERR_COUNT] = u.crc_errors
        img[rm.IR_LAST_ERROR] = u.last_error
        img[rm.IR_GW_HEARTBEAT] = self.gw_heartbeat
        img[rm.IR_PLC_HEARTBEAT_ECHO] = self.plc_heartbeat
        img[rm.IR_CMD_STATE] = u.cmd_state
        img[rm.IR_CMD_LAST_ACCEPTED] = u.cmd_last_accepted
        img[rm.IR_CMD_LAST_EXECUTED] = u.cmd_last_executed
        img[rm.IR_CMD_RESULT] = u.cmd_result
        img[rm.IR_CMD_DONE_SEQ] = u.cmd_done_seq
        img[rm.IR_CONSEC_FAIL] = u.consec_fail
        if alive:
            remain = self.cfg.watchdog.plc_timeout_s - (time.monotonic() - self.plc_last_change)
            img[rm.IR_PLC_WD_REMAINING] = max(0, min(0xFFFF, int(remain * 10)))
        return img

    def _write_locked(self, u: UnitState, address: int, values: list[int]):
        end = address + len(values) - 1
        in_a = address >= rm.HR_SP_START and end < rm.HR_COUNT_BLOCK_A
        in_b = address >= rm.HR_BLOCK_B_START and end < rm.HR_BLOCK_B_START + rm.HR_BLOCK_B_COUNT
        if not (in_a or in_b):
            return ExcCodes.ILLEGAL_ADDRESS
        if any((not isinstance(v, int)) or v < 0 or v > 0xFFFF for v in values):
            return ExcCodes.ILLEGAL_VALUE
        if in_a:
            return self._write_setpoints(u, address, values)
        return self._write_commands(u, address, values)

    def _write_setpoints(self, u: UnitState, address: int, values: list[int]):
        n_sp = len(u.cfg.setpoints)
        for i in range(len(values)):
            a = address + i
            if a >= n_sp:  # SP_SEQ and reserved registers are read-only
                return ExcCodes.ILLEGAL_ADDRESS
        if not self.fsm.writes_allowed:
            return ExcCodes.DEVICE_FAILURE  # comm lost: no writes forwarded
        return [(address + i - rm.HR_SP_START, v) for i, v in enumerate(values)]

    def _write_commands(self, u: UnitState, address: int, values: list[int]):
        new = dict(zip(range(address, address + len(values)), values))
        # Heartbeat and acknowledge are always accepted (they are how the PLC recovers).
        if rm.HR_PLC_HEARTBEAT in new:
            hb = new[rm.HR_PLC_HEARTBEAT]
            if not self.plc_hb_seen or hb != self.plc_heartbeat:
                self.plc_last_change = time.monotonic()
            self.plc_hb_seen = True
            self.plc_heartbeat = hb
        if rm.HR_CMD_ACK in new:
            ack = new[rm.HR_CMD_ACK]
            if u.cmd_state == rm.CS_WAIT_ACK and ack == u.cmd_done_seq:
                u.cmd_ack = ack
                u.cmd_state = rm.CS_IDLE
        seq_written = rm.HR_CMD_SEQ in new
        if not seq_written:
            self._maybe_save(rm.HR_CMD_ACK in new)
            return None
        rc = self._accept_command(u, new)
        self._maybe_save(True)
        return rc

    def _accept_command(self, u: UnitState, new: dict[int, int]):
        seq = new[rm.HR_CMD_SEQ]
        if seq == 0 or seq == u.cmd_last_accepted:
            return None  # duplicate / replay: ignored, never executed again
        if u.cmd_state != rm.CS_IDLE or u.command_unacked():
            return ExcCodes.DEVICE_BUSY  # previous command not finished or not acknowledged
        if not self.fsm.writes_allowed:
            return ExcCodes.DEVICE_FAILURE
        code = new.get(rm.HR_CMD_CODE)
        a0 = new.get(rm.HR_CMD_ARG0, 0)
        a1 = new.get(rm.HR_CMD_ARG1, 0)
        if code is None:
            return ExcCodes.ILLEGAL_VALUE  # code must be written together with the seq
        if code == rm.CMD_NOP or code > rm.CMD_MAX:
            return ExcCodes.ILLEGAL_VALUE
        if code == rm.CMD_WRITE_DEVICE_REG and a0 > 0xFFFF:
            return ExcCodes.ILLEGAL_VALUE
        u.cmd_last_accepted = seq
        u.cmd_pending = (seq, code, a0, a1)
        u.cmd_state = rm.CS_PENDING
        return None
