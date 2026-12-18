"""Contract tests: replay the supplied Postman collections against the simulator.

The collections under ``postman/`` are the reference contract. Every request
in them must succeed, in order, with the values each request needs taken from
earlier responses exactly as the collections' test scripts take them.

The scripts are JavaScript, so they are restated here as two tables:
``*_RULES`` holds every ``pm.collectionVariables.set`` and ``*_ASSERTIONS``
holds every ``pm.expect``. A comment above each entry quotes the script line
it mirrors.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jmespath
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from alarm_simulator.app import create_app
from alarm_simulator.settings import Settings
from support.postman import (
    CollectionRunner,
    Exchange,
    ExtractionError,
    PostmanCollection,
    UnresolvedVariableError,
    VariableRule,
    load_collection,
    substitute,
)

POSTMAN_DIRECTORY = Path(__file__).resolve().parents[2] / "postman"
SIMULATOR_COLLECTION = POSTMAN_DIRECTORY / "Alarm-API-Simulator.postman_collection.json"
SCENARIOS_COLLECTION = (
    POSTMAN_DIRECTORY / "scenarios" / "Alarm-API-Scenarios.postman_collection.json"
)
CHAINING_COLLECTION = POSTMAN_DIRECTORY / "chaining" / "Alarm-API-Chaining.postman_collection.json"
BASE_URL = "http://testserver"
TRACE_HEADERS = ("trace_id", "x-client-id", "x-metadata-tag")

CHAIN_01 = "CHAIN-01 Asset -> Summary -> Rationalization"
CHAIN_02 = "CHAIN-02 Flood -> Alarms -> Summary"
CHAIN_03 = "CHAIN-03 Root Cause + Recommendations"
CHAIN_04 = "CHAIN-04 Critical Density KPI -> Execute -> Summary"
CHAIN_05 = "CHAIN-05 Asset Active -> Recommendation"
CHAIN_06 = "CHAIN-06 Stale + Severity Context"
CHAIN_07 = "CHAIN-07 Response Efficiency + Trend"
CHAIN_08 = "CHAIN-08 Motor Correlation"
CHAIN_09 = "CHAIN-09 East Active -> Priority -> Recommendation"
CHAIN_10 = "CHAIN-10 Nuisance KPI -> Execute -> Candidates"

# pm.collectionVariables.set('asset_id', r[0].asset_id);
# pm.collectionVariables.set('asset_id_2', (r[1] || r[0]).asset_id);
# pm.collectionVariables.set('asset_id_3', (r[2] || r[0]).asset_id);
THREE_ASSETS = {
    "asset_id": VariableRule("results[0].asset_id", required=True),
    "asset_id_2": VariableRule("(results[1] || results[0]).asset_id", required=True),
    "asset_id_3": VariableRule("(results[2] || results[0]).asset_id", required=True),
}
# pm.collectionVariables.set('asset_id', body.results[0].asset_id);
FIRST_ASSET = {"asset_id": VariableRule("results[0].asset_id", required=True)}
# if (rows.length > 0) pm.collectionVariables.set('alarm_id', rows[0].alarm_id);
FIRST_ALARM_IF_ANY = {"alarm_id": VariableRule("data[0].alarm_id")}
# pm.collectionVariables.set('calculation_id', pm.response.json().calculation_id);
CALCULATION = {"calculation_id": VariableRule("calculation_id", required=True)}

SIMULATOR_RULES: Mapping[str, Mapping[str, VariableRule]] = {
    "01 - Search Asset (sets asset_id)": FIRST_ASSET,
    "03 - Get Alarms (sets alarm_id)": FIRST_ALARM_IF_ANY,
    "12 - Generate Calculation Code (sets calculation_id)": CALCULATION,
}

CHAINING_RULES: Mapping[str, Mapping[str, VariableRule]] = {
    f"{CHAIN_01} / 1) Search Boiler Feed Pump 101": FIRST_ASSET,
    # if (ws.length > 0) { set('window_start', ws[0].start); set('window_end', ws[0].end); }
    # else { set('window_start', get('start_time')); set('window_end', get('end_time')); }
    f"{CHAIN_02} / 1) Flood Analysis Unit 2": {
        "window_start": VariableRule("flood_windows[0].start", fallback_variable="start_time"),
        "window_end": VariableRule("flood_windows[0].end", fallback_variable="end_time"),
    },
    f"{CHAIN_03} / 1) Search Compressor Assets": THREE_ASSETS,
    f"{CHAIN_03} / 3) Get Latest Alarm on Asset": FIRST_ALARM_IF_ANY,
    f"{CHAIN_04} / 1) Generate Calculation": CALCULATION,
    f"{CHAIN_05} / 1) Search Boiler Feed Pump 102": FIRST_ASSET,
    f"{CHAIN_05} / 2) Get Active Alarms": FIRST_ALARM_IF_ANY,
    f"{CHAIN_07} / 1) Generate Efficiency Calc": CALCULATION,
    f"{CHAIN_08} / 1) Search Motor Assets Unit 5": THREE_ASSETS,
    # pm.collectionVariables.set('alarm_id', rows[0].alarm_id);
    f"{CHAIN_09} / 1) Get EastRefinery Active Alarms": {
        "alarm_id": VariableRule("data[0].alarm_id", required=True)
    },
    f"{CHAIN_10} / 1) Generate Nuisance Calculation": CALCULATION,
}

# pm.expect(body.results.length).to.be.above(0); and pm.expect(rows.length).to.be.above(0);
CHAINING_ASSERTIONS: Mapping[str, str] = {
    f"{CHAIN_01} / 1) Search Boiler Feed Pump 101": "length(results) > `0`",
    f"{CHAIN_03} / 1) Search Compressor Assets": "length(results) > `0`",
    f"{CHAIN_08} / 1) Search Motor Assets Unit 5": "length(results) > `0`",
    f"{CHAIN_09} / 1) Get EastRefinery Active Alarms": "length(data) > `0`",
}


@pytest.fixture(scope="module")
def client() -> TestClient:
    """A client for a simulator configured as the collections expect."""
    settings = Settings(
        api_token=SecretStr("demo-token"),
        reference_time="2026-07-01T00:00:00Z",
        seed=20260701,
        enable_faults=False,
    )
    return TestClient(create_app(settings))


def replay(
    path: Path, client: TestClient, rules: Mapping[str, Mapping[str, VariableRule]]
) -> tuple[PostmanCollection, dict[str, Exchange]]:
    """Replay a collection and return it with its exchanges by qualified name."""
    collection = load_collection(path)
    runner = CollectionRunner(collection, client, variables={"baseUrl": BASE_URL})
    exchanges = runner.run(rules)
    by_name = {exchange.request.qualified_name: exchange for exchange in exchanges}
    assert len(by_name) == len(exchanges), "request names must be unique within a collection"
    return collection, by_name


def body_of(exchanges: Mapping[str, Exchange], name: str) -> dict[str, Any]:
    body = exchanges[name].response.json()
    assert isinstance(body, dict)
    return body


def assert_all_succeeded(exchanges: Mapping[str, Exchange]) -> None:
    failures = {
        name: (exchange.response.status_code, exchange.response.text)
        for name, exchange in exchanges.items()
        if exchange.response.status_code != 200
    }
    assert failures == {}


def assert_trace_metadata_echoed(exchanges: Mapping[str, Exchange]) -> None:
    """Check the trace headers on every exchange and count those that sent them."""
    for name, exchange in exchanges.items():
        meta = exchange.response.json()["meta"]
        sent = {header: exchange.headers.get(header) for header in TRACE_HEADERS}
        if sent["trace_id"] is None:
            assert exchange.response.headers["trace_id"].startswith("trace-"), name
            assert meta["client_id"] is None, name
            continue
        for header, value in sent.items():
            assert exchange.response.headers[header] == value, name
        assert (meta["trace_id"], meta["client_id"], meta["metadata_tag"]) == (
            sent["trace_id"],
            sent["x-client-id"],
            sent["x-metadata-tag"],
        ), name


@pytest.fixture(scope="module")
def simulator_run(client: TestClient) -> tuple[PostmanCollection, dict[str, Exchange]]:
    return replay(SIMULATOR_COLLECTION, client, SIMULATOR_RULES)


@pytest.fixture(scope="module")
def chaining_run(client: TestClient) -> tuple[PostmanCollection, dict[str, Exchange]]:
    return replay(CHAINING_COLLECTION, client, CHAINING_RULES)


def test_simulator_collection_every_request_returns_200(
    simulator_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    collection, exchanges = simulator_run

    assert len(exchanges) == len(collection.requests) == 15
    assert_all_succeeded(exchanges)


def test_simulator_collection_trace_headers_are_echoed(
    simulator_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = simulator_run
    with_trace = [name for name, exchange in exchanges.items() if "trace_id" in exchange.headers]

    assert_trace_metadata_echoed(exchanges)
    assert with_trace == [
        "05 - Alarm Summary (trace headers)",
        "07 - Alarm Correlation (trace headers)",
        "11 - Operator Recommendations (trace headers)",
        "13 - Execute Calculation Code (trace headers)",
    ]
    assert exchanges[with_trace[0]].response.headers["trace_id"] == "trace-postman-001"
    assert exchanges[with_trace[0]].response.headers["x-client-id"] == "postman-client"
    assert exchanges[with_trace[0]].response.headers["x-metadata-tag"] == "manual-test"


def test_simulator_collection_health_is_sent_without_credentials(
    simulator_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = simulator_run

    assert "Authorization" not in exchanges["00 - Health"].headers
    assert all(
        exchange.headers["Authorization"] == "Bearer demo-token"
        for name, exchange in exchanges.items()
        if name != "00 - Health"
    )


def test_simulator_collection_chains_the_boiler_feed_pump_story(
    simulator_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = simulator_run
    alarm_id = body_of(exchanges, "03 - Get Alarms (sets alarm_id)")["data"][0]["alarm_id"]

    assert body_of(exchanges, "02 - Asset Metadata")["tag"] == "BFP-101"
    assert exchanges["04 - Get Alarm by ID"].url == f"{BASE_URL}/alarms/{alarm_id}"
    assert body_of(exchanges, "04 - Get Alarm by ID")["alarm_name"] == "Low Suction Pressure"
    summary = body_of(exchanges, "05 - Alarm Summary (trace headers)")
    assert summary["groups"][0]["key"] == {"alarm_name": "Low Suction Pressure"}
    assert set(summary["groups"][0]["kpis"]) == {"alarm_count", "recurring_rate", "avg_ack_delay"}
    assert len(body_of(exchanges, "06 - Alarm Trends")["series"]) == 61
    correlation = body_of(exchanges, "07 - Alarm Correlation (trace headers)")
    assert correlation["pairs"][0]["target"]["alarm_name"] == "High Vibration"
    assert body_of(exchanges, "08 - Flood Analysis")["flood_windows"][0]["alarm_count"] >= 35
    candidates = body_of(exchanges, "09 - Rationalization Candidates")["candidates"]
    assert candidates[0]["alarm_name"] == "Low Suction Pressure"
    assert body_of(exchanges, "10 - Priority Score")["alarm_id"] == alarm_id
    recommendations = body_of(exchanges, "11 - Operator Recommendations (trace headers)")
    assert recommendations["alarm_id"] == alarm_id
    assert recommendations["related_alarms"] is not None
    assert recommendations["asset_context"]["parent_system"] == "Boiler Feedwater System"
    assert recommendations["historical_pattern"]["most_common_co_alarm"] == "High Vibration"
    generated = body_of(exchanges, "12 - Generate Calculation Code (sets calculation_id)")
    executed = body_of(exchanges, "13 - Execute Calculation Code (trace headers)")
    assert executed["calculation_id"] == generated["calculation_id"]
    assert executed["status"] == "completed"
    assert len(body_of(exchanges, "14 - KPI Definitions")["kpis"]) == 11


def test_scenarios_collection_is_the_simulator_collection(client: TestClient) -> None:
    _, exchanges = replay(SCENARIOS_COLLECTION, client, SIMULATOR_RULES)

    assert SCENARIOS_COLLECTION.read_bytes() == SIMULATOR_COLLECTION.read_bytes()
    assert_all_succeeded(exchanges)


def test_chaining_collection_every_request_returns_200(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    collection, exchanges = chaining_run

    assert len(exchanges) == len(collection.requests) == 32
    assert_all_succeeded(exchanges)


def test_chaining_collection_script_assertions_hold(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run

    for name, expression in CHAINING_ASSERTIONS.items():
        assert jmespath.search(expression, body_of(exchanges, name)) is True, name


def test_chaining_collection_trace_headers_are_echoed(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run
    with_trace = [exchange for exchange in exchanges.values() if "trace_id" in exchange.headers]

    assert_trace_metadata_echoed(exchanges)
    assert len(with_trace) == 9
    assert {exchange.response.headers["trace_id"] for exchange in with_trace} == {"trace-chain-001"}
    assert {exchange.response.headers["x-client-id"] for exchange in with_trace} == {
        "postman-chain"
    }
    assert {exchange.response.headers["x-metadata-tag"] for exchange in with_trace} == {
        "chain-test"
    }


def test_chain_02_lists_exactly_the_alarms_of_the_flood_window(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run
    flood = body_of(exchanges, f"{CHAIN_02} / 1) Flood Analysis Unit 2")["flood_windows"][0]
    listing = exchanges[f"{CHAIN_02} / 2) Get Alarms for Window"]

    assert f"start_time={flood['start']}" in listing.url
    assert f"end_time={flood['end']}" in listing.url
    assert listing.response.json()["pagination"]["total_items"] == flood["alarm_count"] >= 35


def test_chain_03_and_08_correlate_three_distinct_assets(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run
    compressors = exchanges[f"{CHAIN_03} / 2) Correlation"]
    motors = exchanges[f"{CHAIN_08} / 2) Correlation"]

    assert '["AST-2003", "AST-2004", "AST-3001"]' in (compressors.body or "")
    assert '["AST-5001", "AST-5002", "AST-5003"]' in (motors.body or "")
    surge = compressors.response.json()["pairs"][0]
    assert (surge["source"]["alarm_name"], surge["target"]["alarm_name"]) == (
        "Surge Detected",
        "High Discharge Temperature",
    )
    assert motors.response.json()["pairs"][0]["source"]["alarm_name"] == "Bearing Vibration High"
    recommended = body_of(exchanges, f"{CHAIN_03} / 5) Operator Recommendations")
    assert recommended["asset_id"] == "AST-2003"
    assert recommended["related_alarms"] is not None


def test_chain_05_recommends_for_the_active_alarm_of_the_standby_pump(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run
    active = body_of(exchanges, f"{CHAIN_05} / 2) Get Active Alarms")["data"]
    recommended = body_of(exchanges, f"{CHAIN_05} / 3) Recommendations")

    assert len(active) == 1
    assert recommended["alarm_id"] == active[0]["alarm_id"]
    assert recommended["asset_name"] == "Boiler Feed Pump 102"


def test_chain_06_finds_the_stale_alarms_of_unit_1(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run
    candidates = body_of(exchanges, f"{CHAIN_06} / 1) Rationalization Candidates")["candidates"]
    summary = body_of(exchanges, f"{CHAIN_06} / 2) Summary by Severity")

    stale = {c["alarm_name"] for c in candidates if "stale" in c["reasons"]}
    assert {"Level Transmitter Fault", "Valve Position Deviation"} <= stale
    assert all("suppression_candidate_rate" in group["kpis"] for group in summary["groups"])


def test_chain_07_and_10_execute_the_calculation_they_generated(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run
    efficiency = body_of(exchanges, f"{CHAIN_07} / 2) Execute Efficiency Calc")
    nuisance = body_of(exchanges, f"{CHAIN_10} / 2) Execute Nuisance Calculation")
    density = body_of(exchanges, f"{CHAIN_04} / 2) Execute Calculation")

    assert efficiency["calculation_type"] == "operator_response_efficiency"
    assert 75.0 <= efficiency["result"]["value"] <= 85.0
    assert nuisance["calculation_type"] == "nuisance_alarm_score"
    assert nuisance["result"]["breakdown"][0]["key"] == "RD-402 High Level Switch"
    assert density["calculation_type"] == "critical_alarm_density"
    top_candidate = body_of(exchanges, f"{CHAIN_10} / 3) Rationalization Candidates")["candidates"]
    assert top_candidate[0]["alarm_name"] == "High Level Switch"


def test_chain_09_follows_the_newest_active_east_refinery_alarm(
    chaining_run: tuple[PostmanCollection, dict[str, Exchange]],
) -> None:
    _, exchanges = chaining_run
    newest = body_of(exchanges, f"{CHAIN_09} / 1) Get EastRefinery Active Alarms")["data"][0]

    assert body_of(exchanges, f"{CHAIN_09} / 2) Alarm Detail")["alarm_id"] == newest["alarm_id"]
    assert body_of(exchanges, f"{CHAIN_09} / 3) Priority Score")["priority_band"] == "P1"
    assert body_of(exchanges, f"{CHAIN_09} / 4) Recommendations")["alarm_id"] == newest["alarm_id"]


def test_substitute_resolves_nested_placeholders() -> None:
    variables = {"start_time": "2026-05-01T00:00:00Z", "window_start": "{{start_time}}"}

    assert substitute("from={{window_start}}&to={{ start_time }}", variables) == (
        "from=2026-05-01T00:00:00Z&to=2026-05-01T00:00:00Z"
    )


def test_substitute_rejects_unknown_and_cyclic_variables() -> None:
    with pytest.raises(UnresolvedVariableError):
        substitute("{{missing}}", {})
    with pytest.raises(UnresolvedVariableError):
        substitute("{{a}}", {"a": "{{b}}", "b": "{{a}}"})


def test_load_collection_reads_folders_auth_and_variables() -> None:
    collection = load_collection(CHAINING_COLLECTION)
    first, health = collection.requests[0], load_collection(SIMULATOR_COLLECTION).requests[0]

    assert collection.name == "Alarm API Simulator - Chaining Flows"
    assert collection.bearer_token == "{{auth_token}}"
    assert collection.variables["window_start"] == "{{start_time}}"
    assert first.qualified_name == f"{CHAIN_01} / 1) Search Boiler Feed Pump 101"
    assert first.folders == (CHAIN_01,)
    assert first.uses_collection_auth is True
    assert health.uses_collection_auth is False


def test_runner_reports_a_required_value_that_is_missing(client: TestClient) -> None:
    collection = load_collection(SIMULATOR_COLLECTION)
    runner = CollectionRunner(collection, client, variables={"baseUrl": BASE_URL})

    with pytest.raises(ExtractionError, match="00 - Health"):
        runner.run({"00 - Health": {"asset_id": VariableRule("no_such_field", required=True)}})


def test_runner_rejects_rules_for_requests_that_do_not_exist(client: TestClient) -> None:
    runner = CollectionRunner(load_collection(SIMULATOR_COLLECTION), client)

    with pytest.raises(KeyError, match="unknown requests"):
        runner.run({"99 - Not In The Collection": FIRST_ASSET})
