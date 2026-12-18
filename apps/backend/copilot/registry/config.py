"""The list of MCP servers the copilot connects to.

Servers are declared in a JSON file, not in code, so adding a server is a
configuration change. The file names environment variables for the URL and
the token; it never contains a secret itself.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class ServerConfigError(Exception):
    """The server configuration file is missing or malformed."""


@dataclass(frozen=True, slots=True)
class McpServerConfig:
    """How to reach one MCP server."""

    name: str
    url: str
    token: str

    def __repr__(self) -> str:
        """Leave the token out, so a config can be logged or shown in a traceback."""
        return f"McpServerConfig(name={self.name!r}, url={self.url!r})"


def load_server_configs(path: Path, environment: Mapping[str, str]) -> list[McpServerConfig]:
    """Read the server list and resolve URLs and tokens from the environment.

    Raises:
        ServerConfigError: If the file cannot be read or does not have the
            expected shape, or two servers share a name.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        entries = document["servers"]
        configs = [_to_config(entry, environment) for entry in entries]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ServerConfigError(f"invalid MCP server configuration in {path}: {error}") from error
    names = [config.name for config in configs]
    if len(set(names)) != len(names):
        raise ServerConfigError(f"duplicate MCP server names in {path}")
    return configs


def _to_config(entry: dict[str, Any], environment: Mapping[str, str]) -> McpServerConfig:
    url = environment.get(entry["url_env"]) or entry["default_url"]
    token = environment.get(entry.get("token_env", ""), "")
    return McpServerConfig(name=str(entry["name"]), url=str(url), token=token)
