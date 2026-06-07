from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentpkg.errors import ManifestError
from agentpkg.manifest import AgentManifest, load_manifest
from conftest import MANIFEST


def test_from_obj_roundtrip() -> None:
    m = AgentManifest.from_obj(MANIFEST)
    assert m.name == "demo-agent"
    assert m.model.provider == "openai"
    assert {t.name for t in m.tools} == {"search", "write"}


def test_canonical_is_deterministic_and_sorted() -> None:
    m = AgentManifest.from_obj(MANIFEST)
    canon = m.to_canonical()
    # Tools sorted by name regardless of source order.
    assert [t["name"] for t in canon["tools"]] == ["search", "write"]
    # No non-reproducible fields leak in.
    assert "created" not in canon
    assert canon == AgentManifest.from_obj(MANIFEST).to_canonical()


def test_missing_required_field() -> None:
    bad = {k: v for k, v in MANIFEST.items() if k != "entrypoint"}
    with pytest.raises(ManifestError):
        AgentManifest.from_obj(bad)


def test_bad_entrypoint() -> None:
    bad = {**MANIFEST, "entrypoint": "noseparator"}
    with pytest.raises(ManifestError):
        AgentManifest.from_obj(bad)


def test_unsupported_schema_version() -> None:
    with pytest.raises(ManifestError):
        AgentManifest.from_obj({**MANIFEST, "schemaVersion": 99})


def test_load_manifest_json(tmp_path: Path) -> None:
    p = tmp_path / "agentpkg.json"
    p.write_text(json.dumps(MANIFEST), encoding="utf-8")
    assert load_manifest(p).name == "demo-agent"


def test_load_manifest_unknown_extension(tmp_path: Path) -> None:
    p = tmp_path / "agent.toml"
    p.write_text("x = 1", encoding="utf-8")
    with pytest.raises(ManifestError):
        load_manifest(p)
