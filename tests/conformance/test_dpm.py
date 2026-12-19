"""Shared DPM conformance fixtures across the LinkML connectors.

The fixtures in ``dpm/`` are the canonical DPM wire documents, routing tables
and store transcripts. Every LinkML connector must produce byte-for-byte
equivalent JSON values from the same inputs — the DPM contract is a wire
contract, so a divergence between connectors is a bug even when each
connector's own unit suite is green.

The store fixture is verdict-bearing: ``allowed`` / ``no-grant`` /
``unknown-scope`` and the failure classes pinned there are the shared
expectations for all three languages.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "cross_connector"))

from run_matrix import OURS  # noqa: E402
from runner import run_adapter  # noqa: E402

DPM_DIR = Path(__file__).parent / "dpm"
CONNECTORS = [c for c in OURS if not c.startswith("official-")]


def load_fixture(name: str) -> dict:
    return json.loads((DPM_DIR / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("connector", CONNECTORS)
@pytest.mark.parametrize("fixture_name", ["assignment.json", "collection.json"])
def test_dpm_model(connector: str, fixture_name: str) -> None:
    fixture = load_fixture(fixture_name)
    raw = run_adapter(connector, "dpm-model", str(DPM_DIR / fixture_name))
    actual = json.loads(raw)
    assert actual == fixture["expected"], f"{connector} diverged on {fixture_name}"


@pytest.mark.parametrize("connector", CONNECTORS)
def test_dpm_routes(connector: str) -> None:
    fixture = load_fixture("routes.json")
    raw = run_adapter(connector, "dpm-routes", str(DPM_DIR / "routes.json"))
    actual = json.loads(raw)
    assert actual == fixture["expected"], f"{connector} diverged on DPM routes"


@pytest.mark.parametrize("connector", CONNECTORS)
def test_dpm_store(connector: str) -> None:
    fixture = load_fixture("store.json")
    raw = run_adapter(connector, "dpm-store", str(DPM_DIR / "store.json"))
    actual = json.loads(raw)
    assert actual == {
        "memory": fixture["expected"],
        "file": fixture["expected"],
    }, f"{connector} diverged on DPM store transcript"


def test_php_pdo_store() -> None:
    fixture = load_fixture("store.json")
    raw = run_adapter("our-php", "dpm-store-pdo", str(DPM_DIR / "store.json"))
    payload = json.loads(raw)
    if not payload.get("available"):
        pytest.skip("pdo_sqlite extension is not available in this PHP runtime")
    assert payload["transcript"] == fixture["expected"]
