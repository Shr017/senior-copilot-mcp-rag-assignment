"""Replay a Postman collection (format v2.1) through an HTTP client.

The collections under ``postman/`` are the contract supplied for the Alarm
API. This module reads one, walks its folders in order and sends every request
the way Postman would: ``{{variable}}`` placeholders are substituted in URLs,
headers and bodies, and the collection's bearer token is attached unless a
request opts out with ``noauth``.

Postman chains requests with JavaScript test scripts that copy values from a
response into collection variables. Scripts are not executed here. The caller
states the same copies as ``VariableRule`` objects, each a JMESPath expression
over the response body, and the runner applies them after the request.
"""

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import jmespath

SUPPORTED_SCHEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"
FOLDER_SEPARATOR = " / "
_PLACEHOLDER = re.compile(r"\{\{\s*([\w.-]+)\s*\}\}")
_MAX_SUBSTITUTION_PASSES = 10


class UnresolvedVariableError(KeyError):
    """A ``{{placeholder}}`` names a variable that has no value."""


class ExtractionError(LookupError):
    """A required value was not present in a response body."""


@dataclass(frozen=True, slots=True)
class PostmanRequest:
    """One request of a collection, with its placeholders still in place."""

    name: str
    folders: tuple[str, ...]
    method: str
    url: str
    headers: tuple[tuple[str, str], ...]
    body: str | None
    uses_collection_auth: bool

    @property
    def qualified_name(self) -> str:
        """The request name prefixed with the names of its folders."""
        return FOLDER_SEPARATOR.join((*self.folders, self.name))


@dataclass(frozen=True, slots=True)
class PostmanCollection:
    """A parsed collection: its variables, its bearer token and its requests in order."""

    name: str
    variables: Mapping[str, str]
    bearer_token: str | None
    requests: tuple[PostmanRequest, ...]


@dataclass(frozen=True, slots=True)
class VariableRule:
    """How a collection variable is set from a response body.

    Attributes:
        expression: JMESPath expression evaluated over the JSON body.
        fallback_variable: Variable whose value is used when the expression
            finds nothing, as in a script's ``else`` branch.
        required: Whether finding nothing is an error. When it is not, the
            variable simply keeps its previous value, as in a script that
            guards the assignment with ``if``.
    """

    expression: str
    fallback_variable: str | None = None
    required: bool = False


@dataclass(frozen=True, slots=True)
class Exchange:
    """A request as it was sent, after substitution, and the response to it."""

    request: PostmanRequest
    url: str
    headers: Mapping[str, str]
    body: str | None
    response: httpx.Response


def load_collection(path: Path) -> PostmanCollection:
    """Parse the collection file at ``path``.

    Raises:
        ValueError: If the file is not a v2.1 collection or uses a feature
            this replayer does not implement.
    """
    document = json.loads(path.read_text(encoding="utf-8"))
    schema = document["info"].get("schema")
    if schema != SUPPORTED_SCHEMA:
        raise ValueError(f"{path.name}: unsupported collection schema {schema!r}")
    return PostmanCollection(
        name=document["info"]["name"],
        variables={entry["key"]: entry.get("value", "") for entry in document.get("variable", [])},
        bearer_token=_bearer_token(document.get("auth")),
        requests=tuple(_walk(document["item"], ())),
    )


def _bearer_token(auth: Mapping[str, Any] | None) -> str | None:
    """Return the token template of a collection-level bearer auth block."""
    if auth is None or auth["type"] == "noauth":
        return None
    if auth["type"] != "bearer":
        raise ValueError(f"unsupported collection auth type {auth['type']!r}")
    for entry in auth["bearer"]:
        if entry["key"] == "token":
            return str(entry["value"])
    raise ValueError("bearer auth block has no token")


def _walk(items: Sequence[Mapping[str, Any]], folders: tuple[str, ...]) -> Iterator[PostmanRequest]:
    """Yield the requests under ``items`` depth first, in document order."""
    for item in items:
        if "item" in item:
            yield from _walk(item["item"], (*folders, item["name"]))
        else:
            yield _parse_request(item, folders)


def _parse_request(item: Mapping[str, Any], folders: tuple[str, ...]) -> PostmanRequest:
    request = item["request"]
    url = request["url"]
    auth = request.get("auth")
    if auth is not None and auth["type"] != "noauth":
        raise ValueError(f"{item['name']}: unsupported request auth type {auth['type']!r}")
    body = request.get("body")
    if body is not None and body.get("mode") != "raw":
        raise ValueError(f"{item['name']}: unsupported body mode {body.get('mode')!r}")
    return PostmanRequest(
        name=item["name"],
        folders=folders,
        method=request["method"],
        url=url if isinstance(url, str) else url["raw"],
        headers=tuple(
            (header["key"], header["value"])
            for header in request.get("header", [])
            if not header.get("disabled", False)
        ),
        body=None if body is None else body["raw"],
        uses_collection_auth=auth is None,
    )


def substitute(template: str, variables: Mapping[str, str]) -> str:
    """Replace every ``{{name}}`` in ``template`` with the variable's value.

    A value may itself contain placeholders, as Postman allows, so the
    substitution is repeated until none are left.

    Raises:
        UnresolvedVariableError: If a placeholder names an unknown variable,
            or the variables refer to each other in a cycle.
    """

    def replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in variables:
            raise UnresolvedVariableError(name)
        return variables[name]

    text = template
    for _ in range(_MAX_SUBSTITUTION_PASSES):
        if _PLACEHOLDER.search(text) is None:
            return text
        text = _PLACEHOLDER.sub(replace, text)
    raise UnresolvedVariableError(f"placeholders in {template!r} never resolve")


class CollectionRunner:
    """Sends the requests of a collection in order, chaining variables between them."""

    def __init__(
        self,
        collection: PostmanCollection,
        client: httpx.Client,
        variables: Mapping[str, str] | None = None,
    ) -> None:
        """Prepare a run.

        Args:
            collection: The collection to replay.
            client: The HTTP client that sends the requests.
            variables: Values that override the collection's own variables,
                typically ``baseUrl``; the equivalent of newman's ``--env-var``.
        """
        self._collection = collection
        self._client = client
        self._variables = {**collection.variables, **(variables or {})}

    @property
    def variables(self) -> Mapping[str, str]:
        """The current values of the collection variables."""
        return dict(self._variables)

    def run(self, rules: Mapping[str, Mapping[str, VariableRule]]) -> list[Exchange]:
        """Send every request and return the exchanges in order.

        Args:
            rules: For each request that chains values, by qualified name, the
                variables to set from its response.

        Raises:
            KeyError: If ``rules`` names a request the collection does not have.
        """
        known = {request.qualified_name for request in self._collection.requests}
        unknown = set(rules) - known
        if unknown:
            raise KeyError(f"rules given for unknown requests: {sorted(unknown)}")
        exchanges: list[Exchange] = []
        for request in self._collection.requests:
            exchange = self._send(request)
            exchanges.append(exchange)
            self._apply(rules.get(request.qualified_name, {}), exchange)
        return exchanges

    def _send(self, request: PostmanRequest) -> Exchange:
        url = substitute(request.url, self._variables)
        headers = {name: substitute(value, self._variables) for name, value in request.headers}
        token = self._collection.bearer_token
        if request.uses_collection_auth and token is not None:
            headers["Authorization"] = f"Bearer {substitute(token, self._variables)}"
        body = None if request.body is None else substitute(request.body, self._variables)
        response = self._client.request(request.method, url, headers=headers, content=body)
        return Exchange(request=request, url=url, headers=headers, body=body, response=response)

    def _apply(self, rules: Mapping[str, VariableRule], exchange: Exchange) -> None:
        if not rules:
            return
        document = exchange.response.json()
        for variable, rule in rules.items():
            value = jmespath.search(rule.expression, document)
            if value is None and rule.fallback_variable is not None:
                value = self._variables[rule.fallback_variable]
            if value is None:
                if rule.required:
                    raise ExtractionError(
                        f"{exchange.request.qualified_name}: {rule.expression!r} found nothing"
                    )
                continue
            self._variables[variable] = str(value)
