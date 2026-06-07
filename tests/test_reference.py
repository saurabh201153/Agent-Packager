from __future__ import annotations

import pytest

from agentpkg.errors import ReferenceError
from agentpkg.reference import DEFAULT_TAG, parse

DIGEST = "sha256:" + "a" * 64


def test_name_only_defaults_to_latest() -> None:
    ref = parse("research-agent")
    assert ref.name == "research-agent"
    assert ref.tag == DEFAULT_TAG
    assert not ref.is_digest


def test_name_tag() -> None:
    ref = parse("research-agent:v1.2.3")
    assert ref.tag == "v1.2.3"
    assert str(ref) == "research-agent:v1.2.3"


def test_name_digest() -> None:
    ref = parse(f"research-agent@{DIGEST}")
    assert ref.is_digest
    assert ref.digest == DIGEST
    assert str(ref) == f"research-agent@{DIGEST}"


def test_registry_path_name() -> None:
    ref = parse("ghcr.io/org/research-agent:v1")
    assert ref.name == "ghcr.io/org/research-agent"
    assert ref.tag == "v1"


def test_name_tag_and_digest() -> None:
    ref = parse(f"agent:v1@{DIGEST}")
    assert ref.tag == "v1"
    assert ref.digest == DIGEST


@pytest.mark.parametrize(
    "bad",
    ["", "Bad-Upper", "name:", "name@sha256:short", "name@md5:abc", "name:bad tag"],
)
def test_invalid_references(bad: str) -> None:
    with pytest.raises(ReferenceError):
        parse(bad)
