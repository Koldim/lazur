"""LAZUR core server entry point."""

import logging
import uvicorn
from core.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)

if __name__ == "__main__":
    uvicorn.run(
        "core.app:app",
        host=settings.server_host,
        port=settings.server_port,
        reload=False,
        log_level="info",
    )
