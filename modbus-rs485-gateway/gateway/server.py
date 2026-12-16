"""Modbus TCP server facade: exposes the gateway register map to the PLC.

pymodbus (3.x) owns the TCP sockets and PDU decoding.  Every request is routed
to Gateway.action(), which serves reads from the cache and validates writes.
"""

from __future__ import annotations

import functools
import logging

from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

from . import regmap as rm
from .core import Gateway

logging.getLogger("pymodbus").setLevel(logging.ERROR)


def build_devices(gw: Gateway) -> list[SimDevice]:
    devices: list[SimDevice] = []
    for unit_id in sorted(gw.units):
        coils = [SimData(0, count=1, values=False, datatype=DataType.BITS)]
        discrete = [SimData(0, count=1, values=False, datatype=DataType.BITS)]
        holding = [
            SimData(0, count=rm.HR_COUNT_BLOCK_A, values=0, datatype=DataType.REGISTERS),
            SimData(rm.HR_BLOCK_B_START, count=rm.HR_BLOCK_B_COUNT, values=0,
                    datatype=DataType.REGISTERS),
        ]
        inputs = [SimData(0, count=rm.IR_COUNT, values=0, datatype=DataType.REGISTERS)]
        action = functools.partial(gw.action, unit_id)
        devices.append(SimDevice(id=unit_id, simdata=(coils, discrete, holding, inputs),
                                 action=action))
    assert devices
    return devices


async def run_server(gw: Gateway) -> None:
    server = ModbusTcpServer(build_devices(gw), address=(gw.cfg.tcp.host, gw.cfg.tcp.port))
    await server.serve_forever()
