"""Entry point: python -m gateway --config config/gateway_rtu.yaml"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys

from .config import ConfigError, load_config
from .core import Gateway
from .server import run_server


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Modbus TCP to RS-485 gateway (sample)")
    ap.add_argument("--config", required=True, help="YAML configuration file")
    ap.add_argument("--log-level", default="INFO")
    args = ap.parse_args(argv)
    logging.basicConfig(level=args.log_level.upper(),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"config rejected: {exc}", file=sys.stderr)
        return 2
    gw = Gateway(cfg)
    gw.start()

    async def runner() -> None:
        loop = asyncio.get_running_loop()
        task = asyncio.current_task()
        assert task is not None
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, task.cancel)
        try:
            await run_server(gw)
        except asyncio.CancelledError:
            pass

    try:
        asyncio.run(runner())
    finally:
        gw.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
