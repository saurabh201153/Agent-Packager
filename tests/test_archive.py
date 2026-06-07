from __future__ import annotations

from pathlib import Path

import pytest

from agentpkg.archive import export_bundle, import_bundle
from agentpkg.bundle import build
from agentpkg.errors import ArchiveError


def test_export_import_roundtrip(project: Path, tmp_path: Path) -> None:
    b = build(project)
    dest = tmp_path / "demo.tar"
    export_bundle(b, dest, ref="demo-agent:v1.0.0")

    imported = import_bundle(dest)
    assert imported.bundle.digest == b.digest
    assert imported.ref == "demo-agent:v1.0.0"
    imported.bundle.verify()


def test_export_is_deterministic(tmp_path: Path) -> None:
    from conftest import write_project

    a = build(write_project(tmp_path / "a"))
    b = build(write_project(tmp_path / "b"))
    pa = tmp_path / "a.tar"
    pb = tmp_path / "b.tar"
    export_bundle(a, pa, ref="demo-agent:v1")
    export_bundle(b, pb, ref="demo-agent:v1")
    assert pa.read_bytes() == pb.read_bytes()


def test_import_missing_file() -> None:
    with pytest.raises(ArchiveError):
        import_bundle("does-not-exist.tar")
