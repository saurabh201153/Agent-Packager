from __future__ import annotations

import json
from pathlib import Path

from agentpkg.bundle import build
from agentpkg.diff import diff_bundles
from conftest import MANIFEST, write_project


def test_identical_bundles(project: Path, tmp_path: Path) -> None:
    a = build(project)
    b = build(write_project(tmp_path / "copy"))
    d = diff_bundles(a, b)
    assert d.identical
    assert d.files == ()
    assert d.manifest == ()


def test_manifest_field_change(tmp_path: Path) -> None:
    p1 = write_project(tmp_path / "v1")
    a = build(p1)

    warm = json.loads(json.dumps(MANIFEST))
    warm["model"]["parameters"]["temperature"] = 0.7
    p2 = write_project(tmp_path / "v2", manifest=warm)
    b = build(p2)

    d = diff_bundles(a, b)
    assert not d.identical
    fields = {f.path: f for f in d.manifest}
    assert fields["model.parameters.temperature"].before == 0
    assert fields["model.parameters.temperature"].after == 0.7
    # The manifest.json file is reported modified at the file level too.
    assert any(f.path == "manifest.json" and f.change == "modified" for f in d.files)


def test_file_added_and_removed(tmp_path: Path) -> None:
    p1 = write_project(tmp_path / "v1")
    a = build(p1)

    p2 = write_project(tmp_path / "v2")
    (p2 / "code" / "helper.py").write_text("X = 1\n", encoding="utf-8")
    b = build(p2)

    d = diff_bundles(a, b)
    changes = {f.path: f.change for f in d.files}
    assert changes.get("code/helper.py") == "added"

    # Reverse direction: the file now looks removed.
    d_rev = diff_bundles(b, a)
    changes_rev = {f.path: f.change for f in d_rev.files}
    assert changes_rev.get("code/helper.py") == "removed"


def test_to_dict_is_serializable(tmp_path: Path) -> None:
    a = build(write_project(tmp_path / "v1"))
    warm = json.loads(json.dumps(MANIFEST))
    warm["model"]["model"] = "gpt-4o-mini"
    b = build(write_project(tmp_path / "v2", manifest=warm))
    payload = json.dumps(diff_bundles(a, b).to_dict())  # must not raise
    assert "gpt-4o-mini" in payload
