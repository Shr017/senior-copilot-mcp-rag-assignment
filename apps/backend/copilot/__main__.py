"""Run the copilot backend: ``python -m copilot``."""

import uvicorn

from copilot import APP_NAME
from copilot.api.app import create_app
from copilot.settings import CopilotSettings
from opskit.logging import configure_logging


def main() -> None:
    """Read settings from the environment and serve until stopped."""
    settings = CopilotSettings()
    configure_logging(APP_NAME, settings.log_level)
    uvicorn.run(
        create_app(settings),
        host=settings.copilot_host,
        port=settings.copilot_port,
        log_config=None,
        access_log=False,
    )


if __name__ == "__main__":
    main()
