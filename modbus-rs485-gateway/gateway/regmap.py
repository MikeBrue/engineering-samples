"""Gateway register map (per Modbus TCP unit ID = one serial device).

All addresses are 0-based PDU addresses.  PLC conventions differ: a Micro800
MSG_MODBUS2 or a Logix AOI may show them 1-based, so address 0 can appear as
40001 / 30001.  Check the tool (assumption, see PLC_SIDE.md).

Input registers (FC04, read only)             Holding registers (FC03/06/16)
------------------------------------------   ------------------------------------------
IR 0..7    process values PV0..PV7           HR 0..7    setpoints SP0..SP7 (RW, passthrough)
IR 8       status word                       HR 8      last setpoint seq written OK
IR 9       FSM state                         HR 16     CMD_CODE
IR 10      serial timeout count              HR 17     CMD_ARG0
IR 11      CRC / checksum error count        HR 18     CMD_ARG1
IR 12      last error code                   HR 19     CMD_SEQ   (nonzero, changes per command)
IR 13      gateway heartbeat (free running)  HR 20     CMD_ACK_SEQ (PLC acknowledges)
IR 14      echoed PLC heartbeat              HR 21     PLC_HEARTBEAT (PLC increments)
IR 15      command state
IR 16      last accepted command seq
IR 17      last executed command seq
IR 18      last command result
IR 19      last completed command seq (ack pending if != CMD_ACK_SEQ)
IR 20      consecutive serial failures
IR 21      PLC watchdog remaining, 100 ms units
"""

from __future__ import annotations

# --- Input registers -------------------------------------------------------
IR_PV_START = 0
IR_STATUS = 8
IR_FSM_STATE = 9
IR_TIMEOUT_COUNT = 10
IR_CRC_ERR_COUNT = 11
IR_LAST_ERROR = 12
IR_GW_HEARTBEAT = 13
IR_PLC_HEARTBEAT_ECHO = 14
IR_CMD_STATE = 15
IR_CMD_LAST_ACCEPTED = 16
IR_CMD_LAST_EXECUTED = 17
IR_CMD_RESULT = 18
IR_CMD_DONE_SEQ = 19
IR_CONSEC_FAIL = 20
IR_PLC_WD_REMAINING = 21
IR_COUNT = 24  # IR 0..23 defined; 22..23 reserved (0)

# --- Holding registers -----------------------------------------------------
HR_SP_START = 0
HR_SP_SEQ = 8
HR_COUNT_BLOCK_A = 16  # HR 0..15 (9..15 reserved)
HR_CMD_CODE = 16
HR_CMD_ARG0 = 17
HR_CMD_ARG1 = 18
HR_CMD_SEQ = 19
HR_CMD_ACK = 20
HR_PLC_HEARTBEAT = 21
HR_BLOCK_B_START = 16
HR_BLOCK_B_COUNT = 8  # HR 16..23 (22..23 reserved)

MAX_POINTS = 8  # PV and SP arrays are fixed size (no growth in the hot path)

# --- Status word bits (IR 8) -----------------------------------------------
ST_COMM_OK = 1 << 0  # last poll of this device succeeded
ST_STALE = 1 << 1  # process values are not fresh
ST_SERIAL_OPEN = 1 << 2
ST_PLC_ALIVE = 1 << 3  # PLC heartbeat seen within watchdog time
ST_PLC_WD_EXPIRED = 1 << 4
ST_CMD_PENDING = 1 << 5  # command accepted, not yet finished
ST_CMD_WAIT_ACK = 1 << 6  # command finished, PLC has not acknowledged
ST_SAFE_APPLIED = 1 << 7  # safe state applied since last good comms
ST_DEGRADED = 1 << 8
ST_FAULT = 1 << 9
ST_RECOVERING = 1 << 10
ST_WRITES_BLOCKED = 1 << 11  # PLC writes currently rejected (not RUNNING)

# --- Last error codes (IR 12) ----------------------------------------------
ERR_NONE = 0
ERR_TIMEOUT = 1
ERR_CRC = 2
ERR_BAD_FRAME = 3
ERR_DEVICE_EXCEPTION = 4
ERR_PORT = 5
ERR_ASCII_CHECKSUM = 6
ERR_DEVICE_ERROR = 7  # custom device answered "ERR <code>"

# --- Command codes ---------------------------------------------------------
CMD_NOP = 0
CMD_WRITE_DEVICE_REG = 1  # ARG0 = device register 0..7, ARG1 = value
CMD_CLEAR_COUNTERS = 2  # reset timeout / CRC counters (gateway only)
CMD_MAX = 2

# --- Command state (IR 15) -------------------------------------------------
CS_IDLE = 0
CS_PENDING = 1
CS_WAIT_ACK = 2

# --- Command results (IR 18) -----------------------------------------------
CR_NONE = 0
CR_OK = 1
CR_SERIAL_FAILED = 2
CR_REJECTED_STATE = 3  # dropped: gateway not RUNNING when it was due
CR_REJECTED_CODE = 4
CR_REJECTED_ARG = 5
CR_INTERRUPTED = 6  # gateway restarted while the command was in flight
CR_DEVICE_ERROR = 7


def check_map() -> bool:
    """Static self-check of the map layout (called at startup)."""
    assert IR_PV_START + MAX_POINTS <= IR_STATUS
    assert HR_SP_START + MAX_POINTS <= HR_SP_SEQ
    assert HR_SP_SEQ < HR_COUNT_BLOCK_A <= HR_BLOCK_B_START
    assert HR_CMD_CODE == HR_BLOCK_B_START
    assert HR_PLC_HEARTBEAT < HR_BLOCK_B_START + HR_BLOCK_B_COUNT
    assert IR_PLC_WD_REMAINING < IR_COUNT
    return True
