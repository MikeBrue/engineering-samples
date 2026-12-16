"""Gateway communication FSM (bounded states, explicit transition table)."""

from __future__ import annotations

from enum import IntEnum


class State(IntEnum):
    INIT = 0
    CONNECTING = 1
    RUNNING = 2
    DEGRADED = 3
    FAULT = 4
    RECOVERING = 5


class Event(IntEnum):
    START = 0  # gateway started, config valid
    PORT_OPENED = 1  # serial port opened
    PORT_FAILED = 2  # serial port could not be opened / lost
    POLL_OK = 3  # every configured device answered the poll cycle
    POLL_FAIL = 4  # at least one device failed the poll cycle
    RECOVERED = 5  # recover_after consecutive good cycles while RECOVERING


# (state, event) -> next state.  Anything not listed is ignored (no transition).
TRANSITIONS: dict[tuple[State, Event], State] = {
    (State.INIT, Event.START): State.CONNECTING,
    (State.CONNECTING, Event.PORT_OPENED): State.RECOVERING,
    (State.CONNECTING, Event.PORT_FAILED): State.FAULT,
    (State.RECOVERING, Event.RECOVERED): State.RUNNING,
    (State.RECOVERING, Event.POLL_FAIL): State.FAULT,
    (State.RECOVERING, Event.PORT_FAILED): State.FAULT,
    (State.RUNNING, Event.POLL_FAIL): State.DEGRADED,
    (State.RUNNING, Event.PORT_FAILED): State.FAULT,
    (State.DEGRADED, Event.POLL_OK): State.RUNNING,
    (State.DEGRADED, Event.POLL_FAIL): State.DEGRADED,  # counted; may become FAULT
    (State.DEGRADED, Event.PORT_FAILED): State.FAULT,
    (State.FAULT, Event.POLL_OK): State.RECOVERING,
    (State.FAULT, Event.PORT_FAILED): State.FAULT,
}


class CommFsm:
    """Tracks serial link health.  PLC writes and commands are allowed only in RUNNING."""

    def __init__(self, degraded_after: int, fault_after: int, recover_after: int) -> None:
        assert 1 <= degraded_after <= fault_after
        assert recover_after >= 1
        self.state = State.INIT
        self.degraded_after = degraded_after
        self.fault_after = fault_after
        self.recover_after = recover_after
        self.consec_fail = 0
        self.consec_ok = 0
        self.transitions = 0

    def handle(self, event: Event) -> State:
        assert isinstance(event, Event)
        if event == Event.POLL_OK:
            self.consec_ok = min(self.consec_ok + 1, 0xFFFF)
            self.consec_fail = 0
        elif event == Event.POLL_FAIL:
            self.consec_fail = min(self.consec_fail + 1, 0xFFFF)
            self.consec_ok = 0
        nxt = TRANSITIONS.get((self.state, event))
        if self.state == State.DEGRADED and event == Event.POLL_FAIL:
            nxt = State.FAULT if self.consec_fail >= self.fault_after else State.DEGRADED
        if self.state == State.RUNNING and event == Event.POLL_FAIL:
            nxt = State.FAULT if self.consec_fail >= self.fault_after else State.DEGRADED
            if self.consec_fail < self.degraded_after:
                nxt = State.RUNNING
        if self.state == State.RECOVERING and event == Event.POLL_OK:
            nxt = State.RUNNING if self.consec_ok >= self.recover_after else State.RECOVERING
        if nxt is not None and nxt != self.state:
            self.state = nxt
            self.transitions += 1
        elif nxt is not None:
            self.state = nxt
        assert self.state in State
        return self.state

    @property
    def writes_allowed(self) -> bool:
        return self.state == State.RUNNING
