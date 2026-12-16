# Modbus TCP (Allen-Bradley) to RS-485 gateway: sample custom interface wrapper

A small reference gateway. An Allen-Bradley PLC talks **Modbus TCP** to the gateway,
and the gateway talks to a serial device on **RS-485 at 9600 baud, 8 data bits,
no parity, 1 stop bit** ("9600 0 1"). It is a sample/reference design, not a product.

## Interpretation of the request

"Create a sample custom interface wrapper from modbus tcp on an ab system to a rs 485a serial 9600 0 1" is read as:

- The **PLC is the Modbus TCP client**: a Micro800 uses its built-in Modbus TCP client
  (MSG_MODBUS2); CompactLogix/ControlLogix uses a Modbus TCP client AOI or a third-party
  module. The **gateway is the Modbus TCP server** (default port 1502).
- The serial side can be a standard **Modbus RTU** slave or a **custom** device protocol,
  so the serial protocol driver is pluggable:
  1. `modbus_rtu`: Modbus RTU master passthrough. Each Modbus TCP unit ID maps to one
     RTU slave address (`devices[].unit_id` -> `devices[].serial_address`).
  2. `ascii_custom`: an example custom ASCII request/response protocol with XOR
     checksum and timeouts, mapped onto the same process-value and setpoint registers.
- "9600 0 1" = 9600 baud, parity none ("0"), 1 stop bit; 8 data bits assumed.

## Architecture (system HAL composed from per-component drivers)

```
 AB PLC --Modbus TCP--> server.py (Modbus TCP server facade, pymodbus)
                              |
                          core.py  (cache, command handshake, heartbeats, watchdog,
                              |     safe state, CommFsm)
              +---------------+----------------+
     protocols.py                       serial_transport.py
     ModbusRtuDriver | AsciiCustomDriver   RS-485 byte pipe, 3.5-char gap, TX/RX direction
                              |
                        RS-485 device
```

- `config.py`: YAML loading with strict validation.
- `fsm.py`: bounded communication FSM.
- `regmap.py`: register map constants (single source for code, tests and this doc).
- `sim/`: fake RTU slave, fake custom ASCII device, end-to-end demo script.

Threading: the poll thread polls the serial devices and executes accepted commands.
The asyncio server thread answers the PLC from the cache. Setpoint writes are forwarded
to the device synchronously, so the Modbus write response is the device acknowledge.
One bus lock serializes all RS-485 transactions; one state lock protects shared data.

Software rules applied: bounded loops, checked return values and assertions (Power of 10
style), explicit FSM, graceful recovery after comm or power loss, no hidden automatic
actions, and a config file that rejects bad settings.

## Register map (per Modbus TCP unit ID)

All addresses are **0-based PDU addresses**. Some PLC tools show them 1-based, so
address 0 may appear as 30001/40001 (see PLC_SIDE.md).

### Input registers (FC04, read only)

| IR | Name | Meaning |
|---|---|---|
| 0..7 | PV0..PV7 | Process values read from the device (count set by config) |
| 8 | STATUS | Status word, see bits below |
| 9 | FSM_STATE | 0 INIT, 1 CONNECTING, 2 RUNNING, 3 DEGRADED, 4 FAULT, 5 RECOVERING |
| 10 | TIMEOUT_COUNT | Serial timeouts (and port errors), saturates at 65535 |
| 11 | CRC_ERR_COUNT | RTU CRC or ASCII checksum errors |
| 12 | LAST_ERROR | 0 none, 1 timeout, 2 CRC, 3 bad frame, 4 device exception, 5 port error, 6 ASCII checksum, 7 device answered ERR |
| 13 | GW_HEARTBEAT | Free-running gateway heartbeat, +1 every `heartbeat_period_s`, wraps at 65535 |
| 14 | PLC_HB_ECHO | Last PLC heartbeat value received |
| 15 | CMD_STATE | 0 IDLE, 1 PENDING, 2 WAIT_ACK |
| 16 | CMD_LAST_ACCEPTED | Sequence of the last accepted command |
| 17 | CMD_LAST_EXECUTED | Sequence of the last command actually sent to the device |
| 18 | CMD_RESULT | 0 none, 1 OK, 2 serial failed, 3 rejected (not RUNNING), 4 rejected code, 5 rejected arg, 6 interrupted by restart, 7 device error |
| 19 | CMD_DONE_SEQ | Sequence of the last completed command; ack pending while it differs from CMD_ACK_SEQ |
| 20 | CONSEC_FAIL | Consecutive failed polls for this device |
| 21 | PLC_WD_REMAIN | PLC watchdog time remaining, in 100 ms units |
| 22..23 | reserved | 0 |

Status word bits (IR 8):

| Bit | Name | Meaning |
|---|---|---|
| 0 | COMM_OK | Last poll of this device succeeded |
| 1 | STALE | Process values are not fresh |
| 2 | SERIAL_OPEN | Serial port is open |
| 3 | PLC_ALIVE | PLC heartbeat seen within the watchdog time |
| 4 | PLC_WD_EXPIRED | PLC heartbeat stale or never seen |
| 5 | CMD_PENDING | Command accepted, not finished |
| 6 | CMD_WAIT_ACK | Command finished, PLC has not acknowledged |
| 7 | SAFE_APPLIED | Safe state applied since last good comms |
| 8 | DEGRADED | FSM in DEGRADED |
| 9 | FAULT | FSM in FAULT |
| 10 | RECOVERING | FSM in RECOVERING |
| 11 | WRITES_BLOCKED | PLC writes currently rejected (FSM not RUNNING) |

### Holding registers (FC03 read, FC06/FC16 write)

| HR | Name | Access | Meaning |
|---|---|---|---|
| 0..7 | SP0..SP7 | RW | Setpoints, forwarded to the device; write response = device acknowledged |
| 8 | SP_SEQ | R | Increments after each setpoint successfully written to the device |
| 9..15 | reserved | R | |
| 16 | CMD_CODE | W | 1 = write device register (ARG0 = device register, ARG1 = value), 2 = clear timeout/CRC counters |
| 17 | CMD_ARG0 | W | |
| 18 | CMD_ARG1 | W | |
| 19 | CMD_SEQ | W | Nonzero sequence, changed for every new command; writing it submits the command |
| 20 | CMD_ACK_SEQ | RW | PLC writes the CMD_DONE_SEQ it has seen to acknowledge |
| 21 | PLC_HEARTBEAT | RW | PLC increments this periodically (a changed value counts as alive) |
| 22..23 | reserved | R | |

HR 0..15 and HR 16..23 are separate blocks; HR 8..15 beyond the setpoints are read only.
A write must stay inside one block.

## Command handshake (PLC must actively acknowledge)

1. PLC writes CMD_CODE, CMD_ARG0, CMD_ARG1 and CMD_SEQ together with **FC16**
   (HR 16..19). The code must be in the same write as the sequence.
2. Gateway accepts it (CMD_STATE = PENDING) and executes it on the serial bus.
3. When finished, CMD_DONE_SEQ = seq, CMD_RESULT is set, CMD_STATE = WAIT_ACK, and
   status bit 6 is set.
4. PLC reads the result, then writes **CMD_ACK_SEQ = CMD_DONE_SEQ**. Only then does
   CMD_STATE return to IDLE and a new command can be accepted.
5. A new sequence while a command is pending or unacknowledged is rejected with
   exception 06 (device busy).
6. Re-writing the **same** sequence as the last accepted one is ignored (never run
   twice). This is what stops replays after a reconnect.

Recovery rules:
- Commands are never re-executed after a reconnect or restart without a fresh PLC
  action. The command bookkeeping is kept in `state_file`. After a gateway restart an
  unacknowledged command stays in WAIT_ACK, and a command that was in flight at power
  loss is reported as result 6 (INTERRUPTED, outcome unknown) and waits for the ack.
- If the gateway leaves RUNNING before a pending command runs, the command is dropped
  with result 3 and still needs an acknowledgement.
- Nothing is re-sent to the device automatically after recovery. Returning to normal
  operation needs the PLC to write again.

## Heartbeats and watchdog

- **Gateway heartbeat** (IR 13) increments every `heartbeat_period_s` while the gateway
  runs. The PLC should alarm if it stops changing (stale gateway).
- **PLC heartbeat** (HR 21): the PLC increments it periodically. If it does not change
  for `plc_timeout_s`, status bit 4 (PLC_WD_EXPIRED) is set and bit 3 cleared, and
  IR 21 shows the remaining time. The gateway only reports this; it takes no automatic
  action on the device (assumption: the PLC owns the reaction).

## Communication FSM

States: INIT(0), CONNECTING(1), RUNNING(2), DEGRADED(3), FAULT(4), RECOVERING(5).
Events: START, PORT_OPENED, PORT_FAILED, POLL_OK, POLL_FAIL (a cycle fails if any
configured device fails), RECOVERED. Undefined combinations are ignored.

| From | Event | To |
|---|---|---|
| INIT | START | CONNECTING |
| CONNECTING | PORT_OPENED | RECOVERING |
| CONNECTING | PORT_FAILED | FAULT |
| RECOVERING | POLL_OK x `recover_after` consecutive | RUNNING |
| RECOVERING | POLL_FAIL or PORT_FAILED | FAULT |
| RUNNING | POLL_FAIL (`degraded_after` reached) | DEGRADED |
| RUNNING | POLL_FAIL (`fault_after` reached) or PORT_FAILED | FAULT |
| DEGRADED | POLL_OK | RUNNING |
| DEGRADED | POLL_FAIL (`fault_after` reached) | FAULT |
| DEGRADED | PORT_FAILED | FAULT |
| FAULT | POLL_OK | RECOVERING |

PLC writes and commands are accepted **only in RUNNING**. A closed or lost serial port
is reopened about once per second; after reopening, the gateway goes through
RECOVERING and needs `recover_after` good cycles before RUNNING.

Safe state on comm loss (after `fault_after` consecutive failures): process values
either **hold last** with the STALE flag (default) or go to **zero**, set by
`safe_state.mode`. STALE is set from the first failed poll.

## Serial protocols

**Modbus RTU** (`modbus_rtu`): FC03 reads holding registers, FC06 writes one register.
Contiguous process values are read in one block. CRC16 is checked on every response.

**Custom ASCII** (`ascii_custom`), an example grammar:

```
request   @<AA> RD <RR>*<CS>\r          read register RR
request   @<AA> WR <RR> <V>*<CS>\r       write value V (decimal 0..65535)
response  @<AA> OK <V>*<CS>\r            value read, or value written (echo)
response  @<AA> ERR <EE>*<CS>\r          device refused (02 = bad register, 01 = bad command)
```
AA, RR, EE are two hex digits. CS is the XOR of all bytes between `@` and `*`, as two
hex digits. Frames end with CR. A response must arrive before `response_timeout_s`.

## RS-485 timing and direction

- The transport waits for a silent gap of **3.5 character times** before each request.
  At 9600 8N1 a character is 10 bits, so the gap is 3.5 x 10 / 9600 = **3.65 ms**
  (about 4 ms if 11 bit times are counted). Above 19200 baud the Modbus fixed value
  of 1.75 ms is used.
- `direction_control: auto` (default) suits **USB-RS485 adapters, which switch TX/RX
  automatically**. `direction_control: rts` drives RTS around each transmission for
  UARTs with manual direction control; `rts_tx_level` sets the polarity and
  `turnaround_s` adds a delay after the last transmitted bit before releasing the driver.
- The input buffer is flushed before each request, and responses are read until the
  frame is complete (RTU length / ASCII CR) or the response timeout expires.

## Configuration

See `config/gateway_rtu.yaml` and `config/gateway_ascii.yaml`. The loader rejects:
unknown keys, missing serial port, baud rates outside the standard list, parity other
than N/E/O (also accepts "0"/"none"), stop bits other than 1 or 2, data bits other
than 7 or 8 (RTU requires 8), unknown protocol or safe-state mode, duplicate unit IDs
or serial addresses, more than 8 points or devices, register map overlaps (a device
register listed twice, or used as both process value and setpoint), duplicate point
names, and out-of-range timings. A rejected config exits with code 2.

## Running

```bash
cd modbus_rs485_gateway
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
# or: python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt

.venv/bin/python -m gateway --config config/gateway_rtu.yaml      # real serial port in config
.venv/bin/python -m pytest -q                                     # unit + end-to-end tests
bash sim/run_e2e.sh                                               # demo on a virtual serial pair
```
The tests and demo need `socat` (`apt-get install socat`). They create a virtual serial
pair with socat, start a fake RS-485 device and the gateway, and use a pymodbus TCP
client as the PLC stand-in. Both protocol drivers are exercised.

## Test coverage

Unit tests: config validation (bad baud/parity/stop bits/overlaps/duplicates), FSM
paths, CRC and ASCII checksum, inter-frame gap, map layout.
End-to-end tests (each run for RTU and ASCII): reads, setpoint writes, command
handshake including duplicate and premature-command rejection, heartbeats and PLC
watchdog, device kill and restart (timeout, FAULT, recovery), counter clearing,
corrupt checksum and silent device, gateway hard kill and restart (no command replay),
and serial adapter unplug/replug.

## Assumptions

- "0 1" means no parity and 1 stop bit; 8 data bits.
- The PLC is the Modbus TCP client and the gateway the server.
- Register addresses in this document are 0-based.
- Setpoint values read back from HR 0..7 are the last values the gateway wrote
  successfully, not a read-back from the device.
- A multi-register setpoint write is sent as separate device writes; if one fails the
  PLC gets exception 0B, and earlier registers in that write may already be written.
- The PLC watchdog only reports; it does not change device outputs.
- Command CMD 1 can address any device register 0..65535 (not limited to configured points).
- Setpoints and process values map to device holding registers for RTU.
- Gateway TCP port defaults to 1502 (502 needs privileges).

## Limitations

- Sample only: no TLS, no authentication, no multi-client arbitration beyond what
  pymodbus provides.
- Coils and discrete inputs are not mapped (requests return exception).
- One serial bus, up to 8 devices, up to 8 process values and 8 setpoints per device.
- The RTU passthrough maps process values to holding registers (FC03) only; FC04 on
  the serial side is not used.
- The state file protects against command replay; it does not persist setpoints.
- Only tested on virtual serial ports (socat ptys) on Linux, not on real RS-485 hardware.
- pymodbus 3.16 `SimDevice` action hooks are used for the server facade.
