"""Shared fixtures: a minimal, self-contained agent project on disk."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

MANIFEST = {
    "schemaVersion": 1,
    "name": "demo-agent",
    "version": "1.0.0",
    "description": "A demo agent.",
    "entrypoint": "agent:run",
    "model": {"provider": "openai", "model": "gpt-4o", "parameters": {"temperature": 0}},
    "prompts": ["prompts/system.txt"],
    "tools": [
        {"name": "search", "signature": "(q: str) -> list", "scopes": ["http:read"]},
        {"name": "write", "signature": "(s: str) -> None", "scopes": ["fs:write"]},
    ],
    "labels": {"team": "research"},
}

CODE = "def run(ctx, query):\n    return query\n"
PROMPT = "You are a helpful assistant.\n"
LOCK = "# deps\nopenai==1.40.0\nhttpx==0.27.0\n"


def write_project(root: Path, *, manifest: dict | None = None) -> Path:
    """Create a complete agent project under ``root`` and return it."""
    (root / "code").mkdir(parents=True, exist_ok=True)
    (root / "prompts").mkdir(parents=True, exist_ok=True)
    (root / "agentpkg.json").write_text(json.dumps(manifest or MANIFEST), encoding="utf-8")
    (root / "code" / "agent.py").write_text(CODE, encoding="utf-8")
    (root / "prompts" / "system.txt").write_text(PROMPT, encoding="utf-8")
    (root / "requirements.lock").write_text(LOCK, encoding="utf-8")
    return root


@pytest.fixture
def project(tmp_path: Path) -> Path:
    return write_project(tmp_path / "demo")
