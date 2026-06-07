from __future__ import annotations

from pathlib import Path

import pytest

from agentpkg.cli import main


def _store_args(tmp_path: Path) -> list[str]:
    return ["--store", str(tmp_path / "store")]


def test_build_and_inspect(project: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    rc = main(["build", str(project), "--tag", "demo-agent:v1.0.0", *_store_args(tmp_path)])
    assert rc == 0
    assert "built sha256:" in capsys.readouterr().out

    rc = main(["inspect", "demo-agent:v1.0.0", "--files", *_store_args(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "demo-agent" in out
    assert "code/agent.py" in out


def test_ls(project: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    main(["build", str(project), "--tag", "demo-agent:v1", *_store_args(tmp_path)])
    capsys.readouterr()
    main(["ls", *_store_args(tmp_path)])
    assert "demo-agent:v1" in capsys.readouterr().out


def test_verify(project: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    main(["build", str(project), "--tag", "demo-agent:v1", *_store_args(tmp_path)])
    capsys.readouterr()
    rc = main(["verify", "demo-agent:v1", *_store_args(tmp_path)])
    assert rc == 0
    assert "verified" in capsys.readouterr().out


def test_tag(project: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    main(["build", str(project), "--tag", "demo-agent:v1", *_store_args(tmp_path)])
    capsys.readouterr()
    rc = main(["tag", "demo-agent:v1", "demo-agent:stable", *_store_args(tmp_path)])
    assert rc == 0
    main(["ls", *_store_args(tmp_path)])
    assert "demo-agent:stable" in capsys.readouterr().out


def test_save_and_load(project: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    main(["build", str(project), "--tag", "demo-agent:v1", *_store_args(tmp_path)])
    capsys.readouterr()
    archive = tmp_path / "demo.tar"
    rc = main(["save", "demo-agent:v1", "--output", str(archive), *_store_args(tmp_path)])
    assert rc == 0
    assert archive.is_file()

    other = tmp_path / "store2"
    rc = main(["load", str(archive), "--store", str(other)])
    assert rc == 0
    assert "loaded sha256:" in capsys.readouterr().out


def test_diff_reports_manifest_change(
    project: Path, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    import json

    main(["build", str(project), "--tag", "demo-agent:v1", *_store_args(tmp_path)])
    # v2: bump temperature in the manifest.
    manifest = json.loads((project / "agentpkg.json").read_text(encoding="utf-8"))
    manifest["model"]["parameters"]["temperature"] = 0.7
    (project / "agentpkg.json").write_text(json.dumps(manifest), encoding="utf-8")
    main(["build", str(project), "--tag", "demo-agent:v2", *_store_args(tmp_path)])
    capsys.readouterr()

    rc = main(["diff", "demo-agent:v1", "demo-agent:v2", *_store_args(tmp_path)])
    assert rc == 0
    out = capsys.readouterr().out
    assert "model.parameters.temperature: 0 -> 0.7" in out
    assert "manifest.json" in out  # the manifest file is reported modified


def test_diff_identical(project: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    main(["build", str(project), "--tag", "demo-agent:v1", *_store_args(tmp_path)])
    main(["tag", "demo-agent:v1", "demo-agent:copy", *_store_args(tmp_path)])
    capsys.readouterr()
    rc = main(["diff", "demo-agent:v1", "demo-agent:copy", *_store_args(tmp_path)])
    assert rc == 0
    assert "identical" in capsys.readouterr().out


def test_inspect_unknown_returns_error(tmp_path: Path) -> None:
    rc = main(["inspect", "ghost:latest", *_store_args(tmp_path)])
    assert rc == 1
