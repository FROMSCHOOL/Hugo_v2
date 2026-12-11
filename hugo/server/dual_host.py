"""Dual-localhost launcher: Stomach Tablet (:8000) + Laptop Admin Monitor (:8001) sharing one brain."""

from __future__ import annotations

import asyncio
import logging
import os

import uvicorn

from hugo.config import HugoSettings
from hugo.server.app import ConnectionManager, create_admin_app, create_tablet_app
from hugo.server.orchestrator import HugoOrchestrator

logger = logging.getLogger(__name__)


async def run_dual_servers() -> None:
    cfg = HugoSettings.from_env()
    tablet_port = cfg.port
    admin_port = int(os.environ.get("HUGO_ADMIN_PORT", str(tablet_port + 1)))

    tablet_manager = ConnectionManager()
    admin_manager = ConnectionManager()
    orchestrator = HugoOrchestrator(
        cfg,
        broadcaster=tablet_manager.broadcast,
        admin_broadcaster=admin_manager.broadcast,
    )

    tablet_app = create_tablet_app(orchestrator, tablet_manager, cfg, manage_lifecycle=False)
    admin_app = create_admin_app(orchestrator, admin_manager, tablet_manager, cfg, manage_lifecycle=False)

    await orchestrator.start()
    logger.info("Hugo Stomach Tablet (blank):  http://%s:%d", cfg.host, tablet_port)
    logger.info("Hugo Laptop Admin Monitor:    http://%s:%d", cfg.host, admin_port)

    srv_tablet = uvicorn.Server(uvicorn.Config(tablet_app, host=cfg.host, port=tablet_port, log_level="info"))
    srv_admin = uvicorn.Server(uvicorn.Config(admin_app, host=cfg.host, port=admin_port, log_level="info"))

    try:
        await asyncio.gather(srv_tablet.serve(), srv_admin.serve())
    finally:
        await orchestrator.stop()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(run_dual_servers())


if __name__ == "__main__":
    main()
