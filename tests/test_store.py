from __future__ import annotations

from pathlib import Path

import pytest

from agentpkg.bundle import build
from agentpkg.errors import StoreError
from agentpkg.store import BundleStore


def test_save_and_load_by_tag(project: Path, tmp_path: Path) -> None:
    store = BundleStore(tmp_path / "store")
    b = build(project)
    store.save(b, ref="demo-agent:v1.0.0")

    loaded = store.load("demo-agent:v1.0.0")
    assert loaded.digest == b.digest
    loaded.verify()


def test_load_by_digest(project: Path, tmp_path: Path) -> None:
    store = BundleStore(tmp_path / "store")
    b = build(project)
    store.save(b)
    loaded = store.load(f"demo-agent@{b.digest}")
    assert loaded.digest == b.digest


def test_resolve_unknown_tag(tmp_path: Path) -> None:
    store = BundleStore(tmp_path / "store")
    store.initialize()
    with pytest.raises(StoreError):
        store.resolve("nope:latest")


def test_tag_and_list(project: Path, tmp_path: Path) -> None:
    store = BundleStore(tmp_path / "store")
    b = build(project)
    store.save(b, ref="demo-agent:v1.0.0")
    store.tag(b.digest, "demo-agent:stable")

    tags = store.list_tags()
    assert tags["demo-agent:v1.0.0"] == b.digest
    assert tags["demo-agent:stable"] == b.digest
    assert b.digest in store.list_bundles()


def test_save_is_idempotent(project: Path, tmp_path: Path) -> None:
    store = BundleStore(tmp_path / "store")
    b = build(project)
    d1 = store.save(b)
    d2 = store.save(b)
    assert d1 == d2
    assert len(store.list_bundles()) == 1


def test_blob_dedup_across_versions(project: Path, tmp_path: Path) -> None:
    store = BundleStore(tmp_path / "store")
    b1 = build(project)
    store.save(b1, ref="demo-agent:v1")

    # New version: change only one prompt; code blob is reused.
    (project / "prompts" / "system.txt").write_text("changed\n", encoding="utf-8")
    b2 = build(project)
    store.save(b2, ref="demo-agent:v2")

    assert b1.digest != b2.digest
    code_digest = next(e.digest for e in b1.entries if e.path == "code/agent.py")
    blob_files = list((tmp_path / "store" / "blobs" / "sha256").iterdir())
    # The shared code blob exists exactly once on disk.
    assert sum(1 for f in blob_files if f.name == code_digest.split(":", 1)[1]) == 1
