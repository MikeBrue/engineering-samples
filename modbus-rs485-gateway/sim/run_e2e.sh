#!/usr/bin/env bash
# End-to-end demo without hardware: socat virtual serial pair + fake RS-485 device +
# gateway + pymodbus TCP client standing in for the AB PLC.
# Usage: bash sim/run_e2e.sh [rtu|ascii]     (default: both)
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
MODE="${1:-both}"
command -v socat >/dev/null || { echo "socat not installed"; exit 1; }

run_one() {
  local proto="$1" cfg port dev
  if [ "$proto" = rtu ]; then cfg=config/gateway_rtu.yaml; dev=sim/fake_rtu_device.py; port=1502
  else cfg=config/gateway_ascii.yaml; dev=sim/fake_ascii_device.py; port=1503; fi
  echo "=== $proto ==="
  local log; log=$(mktemp)
  socat -d -d pty,raw,echo=0 pty,raw,echo=0 2>"$log" & local sp=$!
  sleep 1
  local a b
  a=$(grep -o '/dev/pts/[0-9]*' "$log" | sed -n 1p); b=$(grep -o '/dev/pts/[0-9]*' "$log" | sed -n 2p)
  ln -sf "$a" /tmp/gw_serial
  rm -f /tmp/gw_state_rtu.json /tmp/gw_state_ascii.json /tmp/gw_devctl
  $PY "$dev" --port "$b" --control /tmp/gw_devctl & local dp=$!
  $PY -m gateway --config "$cfg" --log-level WARNING & local gp=$!
  sleep 3
  PORT=$port $PY - <<'PYEOF'
import os, time
from pymodbus.client import ModbusTcpClient
c = ModbusTcpClient("127.0.0.1", port=int(os.environ["PORT"]), timeout=3, retries=0)
assert c.connect(), "cannot connect"
ir = lambda a, n=1: c.read_input_registers(a, count=n, device_id=1).registers
print("FSM state (2=RUNNING):", ir(9), " PV:", ir(0, 2), " status: 0x%04X" % ir(8)[0])
print("setpoint write SP0=1234:", not c.write_register(0, 1234, device_id=1).isError())
print("heartbeat write:", not c.write_register(21, 1, device_id=1).isError())
seq = (ir(16)[0] + 1) or 1
print("command write reg 10 = 555:", not c.write_registers(16, [1, 10, 555, seq], device_id=1).isError())
time.sleep(1.0)
print("cmd state (2=WAIT_ACK):", ir(15)[0], " result:", ir(18)[0], " done seq:", ir(19)[0])
print("new command before ack rejected:", c.write_registers(16, [2, 0, 0, seq + 1], device_id=1).isError())
print("ack:", not c.write_register(20, seq, device_id=1).isError(), " cmd state (0=IDLE):", ir(15)[0])
print("gateway heartbeat:", ir(13)[0]); time.sleep(1.1); print("gateway heartbeat:", ir(13)[0])
c.close()
PYEOF
  echo "--- killing fake device"
  kill $dp; sleep 3
  PORT=$port $PY - <<'PYEOF'
import os
from pymodbus.client import ModbusTcpClient
c = ModbusTcpClient("127.0.0.1", port=int(os.environ["PORT"]), timeout=3, retries=0); c.connect()
ir = lambda a, n=1: c.read_input_registers(a, count=n, device_id=1).registers
print("FSM state (4=FAULT):", ir(9), " timeouts:", ir(10), " status: 0x%04X" % ir(8)[0],
      " write refused:", c.write_register(0, 1, device_id=1).isError())
c.close()
PYEOF
  echo "--- restarting fake device"
  $PY "$dev" --port "$b" --control /tmp/gw_devctl & dp=$!
  sleep 3
  PORT=$port $PY - <<'PYEOF'
import os
from pymodbus.client import ModbusTcpClient
c = ModbusTcpClient("127.0.0.1", port=int(os.environ["PORT"]), timeout=3, retries=0); c.connect()
ir = lambda a, n=1: c.read_input_registers(a, count=n, device_id=1).registers
print("FSM state (2=RUNNING):", ir(9), " PV:", ir(0, 2), " status: 0x%04X" % ir(8)[0])
c.close()
PYEOF
  kill $gp $dp $sp 2>/dev/null; wait 2>/dev/null
  rm -f "$log"
}

case "$MODE" in
  rtu) run_one rtu ;;
  ascii) run_one ascii ;;
  both) run_one rtu; run_one ascii ;;
  *) echo "usage: $0 [rtu|ascii|both]"; exit 1 ;;
esac
