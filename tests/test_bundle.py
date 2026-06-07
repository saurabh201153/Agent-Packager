from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentpkg.bundle import LOCK_FILE, MANIFEST_FILE, SBOM_FILE, TOOLS_FILE, build, record
from agentpkg.errors import BundleError, DigestMismatch
from agentpkg.manifest import AgentManifest
from conftest import MANIFEST, write_project


def test_build_produces_digest_and_files(project: Path) -> None:
    b = build(project)
    assert b.digest.startswith("sha256:")
    paths = {e.path for e in b.entries}
    assert {MANIFEST_FILE, TOOLS_FILE, LOCK_FILE, SBOM_FILE} <= paths
    assert "code/agent.py" in paths
    assert "prompts/system.txt" in paths


def test_build_is_deterministic(tmp_path: Path) -> None:
    a = build(write_project(tmp_path / "a"))
    b = build(write_project(tmp_path / "b"))
    assert a.digest == b.digest


def test_changing_code_changes_digest(tmp_path: Path) -> None:
    p1 = write_project(tmp_path / "a")
    base = build(p1).digest
    (p1 / "code" / "agent.py").write_text("def run(ctx, q):\n    return q\n", encoding="utf-8")
    assert build(p1).digest != base


def test_changing_behavior_changes_digest(tmp_path: Path) -> None:
    base = build(write_project(tmp_path / "a")).digest
    warm = json.loads(json.dumps(MANIFEST))
    warm["model"]["parameters"]["temperature"] = 0.7
    assert build(write_project(tmp_path / "b", manifest=warm)).digest != base


def test_annotations_do_not_change_digest(tmp_path: Path) -> None:
    base = build(write_project(tmp_path / "a")).digest
    for field, value in (
        ("name", "renamed-agent"),
        ("version", "9.9.9"),
        ("description", "totally different prose"),
        ("labels", {"team": "platform", "owner": "someone-else"}),
    ):
        variant = {**json.loads(json.dumps(MANIFEST)), field: value}
        b = build(write_project(tmp_path / field, manifest=variant))
        assert b.digest == base, f"{field} must not affect the digest"
        # the metadata is still recorded as an annotation, just not hashed
        assert b.index["annotations"][field] == value


def test_record_matches_build(project: Path) -> None:
    built = build(project)
    # Read the exact on-disk bytes so the comparison is byte-for-byte (avoids
    # platform newline translation differences in the fixture).
    rec = record(
        AgentManifest.from_obj(MANIFEST),
        code={"code/agent.py": (project / "code" / "agent.py").read_bytes()},
        prompts={"prompts/system.txt": (project / "prompts" / "system.txt").read_bytes()},
        lock=(project / "requirements.lock").read_text(encoding="utf-8"),
    )
    # Same behavioral inputs -> identical content fingerprint, regardless of
    # whether they came from disk (build) or live values (record).
    assert rec.digest == built.digest
    rec.verify()


def test_record_requires_code() -> None:
    with pytest.raises(BundleError):
        record(AgentManifest.from_obj(MANIFEST), code={})


def test_manifest_file_is_behavioral_only(project: Path) -> None:
    b = build(project)
    doc = json.loads(b.read(MANIFEST_FILE))
    # Behavioral fields are present and sorted.
    assert doc["entrypoint"] == "agent:run"
    assert [t["name"] for t in doc["tools"]] == ["search", "write"]
    # Non-behavioral metadata is NOT in the hashed manifest.json ...
    assert "name" not in doc
    assert "description" not in doc
    assert "labels" not in doc
    # ... it lives as index annotations, and the in-memory manifest still has it.
    assert b.index["annotations"]["name"] == "demo-agent"
    assert b.manifest.name == "demo-agent"


def test_sbom_and_lock_pinned(project: Path) -> None:
    b = build(project)
    lock = b.read(LOCK_FILE).decode()
    assert "openai==1.40.0" in lock
    sbom = json.loads(b.read(SBOM_FILE))
    names = {c["name"] for c in sbom["components"]}
    assert {"openai", "httpx"} <= names


def test_verify_passes(project: Path) -> None:
    build(project).verify()


def test_verify_detects_corruption(project: Path) -> None:
    b = build(project)
    good_reader = b._blob_reader  # type: ignore[attr-defined]
    target = next(e for e in b.entries if e.path == "code/agent.py")

    def bad(d: str) -> bytes:
        return b"corrupt" if d == target.digest else good_reader(d)

    b._blob_reader = bad  # type: ignore[attr-defined]
    with pytest.raises(DigestMismatch):
        b.verify()


def test_empty_code_dir_fails(tmp_path: Path) -> None:
    proj = write_project(tmp_path / "demo")
    (proj / "code" / "agent.py").unlink()
    with pytest.raises(BundleError):
        build(proj)


def test_missing_prompt_fails(tmp_path: Path) -> None:
    proj = write_project(tmp_path / "demo")
    (proj / "prompts" / "system.txt").unlink()
    with pytest.raises(BundleError):
        build(proj)
