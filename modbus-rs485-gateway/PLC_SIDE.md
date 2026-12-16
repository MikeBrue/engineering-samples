# PLC side notes (Allen-Bradley)

Everything below is guidance for setting up the PLC as the Modbus TCP **client**.
Items marked **(assumption)** were not verified against Rockwell documentation for a
specific firmware version; check them in the tool before commissioning.

## Network

- Gateway listens on TCP port 1502 by default (`tcp.port`). Port 502 is the Modbus
  standard but needs root/privileges on Linux. Use the gateway's IP address.
- Each serial device is a Modbus TCP **unit ID** (`devices[].unit_id`).

## Micro800 (Micro820/Micro850/Micro870) built-in Modbus TCP client

- Use the **MSG_MODBUS2** instruction in Connected Components Workbench (CCW).
  **(assumption: exact parameter names vary slightly by CCW version.)**
- Typical settings to check:
  - Target IP address = gateway IP; port = gateway port.
  - Unit identifier / slave node address = the gateway unit ID for that device.
  - Function: Read Input Registers (FC04) for process values and status; Read Holding
    Registers (FC03); Write Single (FC06) or Write Multiple (FC16) holding registers.
  - Local data: an INT/UINT array sized to the register count.
  - Timeout and retry: set the message timeout longer than the gateway's worst-case
    setpoint write time (response timeout x (retries + 1) per register, about 0.3-1 s
    at 9600 baud). **(assumption)**
- Issue commands with a single FC16 write covering HR 16..19 (code, arg0, arg1, seq),
  then poll IR 15/18/19, then write HR 20 = IR 19 to acknowledge.
- Increment HR 21 periodically (for example every 1 s) for the PLC heartbeat, and
  monitor IR 13 for the gateway heartbeat.
- Address numbering: whether the MSG address is 0-based or 1-based depends on the
  instruction/version. **(assumption)** Compare a known register before trusting offsets.

## CompactLogix / ControlLogix

Logix controllers have no built-in Modbus TCP client. Two common routes:

1. **Modbus TCP client AOI** running in the Logix program, using socket services.
   Rockwell publishes sample code for EtherNet/IP to Modbus TCP in some knowledge base
   articles, and several third parties publish AOIs. Capabilities (socket support on
   the specific controller and firmware) differ. **(assumption: verify socket support
   for your controller/firmware.)**
2. **Third-party gateway module in the chassis or on the network**, for example a
   ProSoft module that acts as a Modbus TCP client and exchanges data with Logix over
   the backplane or EtherNet/IP. Part numbers and configuration depend on the chassis
   and firmware; none are listed here because they were not verified. **(assumption)**

In both cases the mapping is the same: read IR 0..21 with FC04, read/write HR 0..21
with FC03/06/16, use unit ID per device.

## Suggested PLC logic (sketch)

1. Read IR 0..21 cyclically (e.g. every 100-500 ms).
2. Check IR 13 changes; if not for a few periods, flag "gateway stale".
3. Write HR 21 with an incrementing counter each cycle or second.
4. Treat PV values as invalid when status bit 1 (STALE) is set or FSM state != RUNNING.
5. Command: build seq = last seq + 1 (skip 0), FC16 write HR 16..19, wait for
   IR 19 == seq and IR 15 == 2, evaluate IR 18, write HR 20 = seq, confirm IR 15 == 0.
6. After a PLC restart, read IR 15/19 first. If WAIT_ACK, acknowledge the outstanding
   command before issuing a new one. Do not resend an old sequence expecting it to run.
7. Returning to automatic operation after comm loss should require an operator
   acknowledgement (consistent with the standing power-loss rule).
