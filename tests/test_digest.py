from __future__ import annotations

from agentpkg.digest import canonical_json, digest_bytes, digest_json, short


def test_digest_format() -> None:
    d = digest_bytes(b"hello")
    assert d.startswith("sha256:")
    assert len(d.split(":", 1)[1]) == 64


def test_canonical_json_is_key_order_independent() -> None:
    a = canonical_json({"b": 1, "a": 2})
    b = canonical_json({"a": 2, "b": 1})
    assert a == b == b'{"a":2,"b":1}'


def test_digest_json_stable() -> None:
    assert digest_json({"x": [1, 2, 3]}) == digest_json({"x": [1, 2, 3]})
    assert digest_json({"x": 1}) != digest_json({"x": 2})


def test_short() -> None:
    d = digest_bytes(b"data")
    assert short(d, 8) == "sha256:" + d.split(":", 1)[1][:8]
