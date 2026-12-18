"""Command line entry point: ``python -m alarm_simulator``."""

import uvicorn

from alarm_simulator import SERVICE_NAME
from alarm_simulator.app import create_app
from alarm_simulator.settings import Settings
from opskit.logging import configure_logging


def main() -> None:
    """Read the settings from the environment and serve until interrupted."""
    settings = Settings()
    configure_logging(SERVICE_NAME, settings.log_level)
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
