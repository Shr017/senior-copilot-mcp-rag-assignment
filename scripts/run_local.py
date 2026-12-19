"""Start the simulator, the three MCP servers and the backend on this machine.

    python scripts/run_local.py

This is the no-Docker way to run the system. Each service is a child process
with the same environment the Compose file gives it. Values come from `.env`
when it exists, otherwise from the demonstration defaults below. Press Ctrl+C
to stop everything.

The GUI is started separately with `npm run dev` in apps/frontend.
"""

import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
STARTUP_TIMEOUT_SECONDS = 180.0
POLL_INTERVAL_SECONDS = 0.5

# Used when .env does not set a value. Suitable for a local demonstration only.
DEFAULTS = {
    "ALARM_API_BASE_URL": "http://127.0.0.1:8000",
    "ALARM_API_TOKEN": "demo-token",
    "REFERENCE_TIME": "2026-07-01T00:00:00Z",
    "SIMULATOR_ENABLE_FAULTS": "true",
    "ALARM_MCP_URL": "http://127.0.0.1:9000/mcp",
    "ALARM_MCP_AUTH_TOKEN": "demo-alarm-mcp-token",
    "MAINTENANCE_MCP_URL": "http://127.0.0.1:9001/mcp",
    "MAINTENANCE_MCP_AUTH_TOKEN": "demo-maintenance-mcp-token",
    "ISSUES_MCP_URL": "http://127.0.0.1:9002/mcp",
    "ISSUES_MCP_AUTH_TOKEN": "demo-issues-mcp-token",
    "APPROVAL_SIGNING_KEY": "demo-approval-signing-key-change-me",
    "LLM_PROVIDER": "offline",
    "COPILOT_PORT": "8080",
}
PLACEHOLDER_PREFIX = "replace-me"


@dataclass(frozen=True, slots=True)
class Service:
    """One child process and how to tell that it is ready."""

    name: str
    module: str
    health_url: str
    environment: dict[str, str]


def read_env_file(path: Path) -> dict[str, str]:
    """Read KEY=VALUE lines; blank lines, comments and placeholders are skipped."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        value = value.strip().strip('"').strip("'")
        if value and not value.startswith(PLACEHOLDER_PREFIX):
            values[key.strip()] = value
    return values


def build_services(config: dict[str, str]) -> list[Service]:
    """Describe the five services with the settings each one reads."""
    data = ROOT / "data"
    return [
        Service(
            "alarm-api",
            "alarm_simulator",
            "http://127.0.0.1:8000/health",
            {
                "SIMULATOR_PORT": "8000",
                "SIMULATOR_API_TOKEN": config["ALARM_API_TOKEN"],
                "SIMULATOR_REFERENCE_TIME": config["REFERENCE_TIME"],
                "SIMULATOR_ENABLE_FAULTS": config["SIMULATOR_ENABLE_FAULTS"],
            },
        ),
        Service(
            "alarm-mcp",
            "alarm_mcp",
            "http://127.0.0.1:9000/health",
            {"ALARM_MCP_PORT": "9000"},
        ),
        Service(
            "maintenance-mcp",
            "maintenance_mcp",
            "http://127.0.0.1:9001/health",
            {
                "MAINTENANCE_MCP_PORT": "9001",
                "MAINTENANCE_DB_PATH": str(data / "maintenance.sqlite3"),
                "MAINTENANCE_REFERENCE_TIME": config["REFERENCE_TIME"],
            },
        ),
        Service(
            "issues-mcp",
            "issues_mcp",
            "http://127.0.0.1:9002/health",
            {"ISSUES_MCP_PORT": "9002", "ISSUES_LOCAL_STORE_PATH": str(data / "issues.json")},
        ),
        Service(
            "backend",
            "copilot",
            f"http://127.0.0.1:{config['COPILOT_PORT']}/health",
            {"COPILOT_DB_PATH": str(data / "copilot.sqlite3")},
        ),
    ]


def wait_until_healthy(service: Service, process: subprocess.Popen[bytes]) -> None:
    """Block until the service answers its health route, or fail."""
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{service.name} exited with code {process.returncode}")
        try:
            with urllib.request.urlopen(service.health_url, timeout=2):  # noqa: S310 - fixed localhost URL
                return
        except (urllib.error.URLError, OSError):
            time.sleep(POLL_INTERVAL_SECONDS)
    raise RuntimeError(f"{service.name} did not become healthy in time")


def main() -> int:
    """Start every service in dependency order and wait until interrupted."""
    config = {**DEFAULTS, **read_env_file(ENV_FILE)}
    environment = {**os.environ, **config}
    processes: list[tuple[Service, subprocess.Popen[bytes]]] = []
    try:
        for service in build_services(config):
            print(f"starting {service.name} ...", flush=True)
            process = subprocess.Popen(  # noqa: S603 - fixed interpreter and module names
                [sys.executable, "-m", service.module],
                cwd=ROOT,
                env={**environment, **service.environment},
            )
            processes.append((service, process))
            wait_until_healthy(service, process)
            print(f"  {service.name} is healthy at {service.health_url}", flush=True)
        print(
            "\nAll services are running.\n"
            f"  Backend API  http://127.0.0.1:{config['COPILOT_PORT']}\n"
            "  GUI          cd apps/frontend && npm run dev   (http://localhost:5173)\n"
            "Press Ctrl+C to stop.",
            flush=True,
        )
        while all(process.poll() is None for _service, process in processes):
            time.sleep(1.0)
        stopped = next(service.name for service, process in processes if process.poll() is not None)
        print(f"{stopped} stopped unexpectedly; shutting down.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nstopping ...")
        return 0
    except RuntimeError as error:
        print(f"start-up failed: {error}", file=sys.stderr)
        return 1
    finally:
        for _service, process in reversed(processes):
            if process.poll() is None:
                process.terminate()
        for _service, process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    sys.exit(main())
