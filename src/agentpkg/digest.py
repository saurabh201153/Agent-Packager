"""Content addressing: deterministic digests over bytes and JSON values.

The entire versioning model rests on one idea — a bundle's *identity is its
content*. Two builds of the same inputs must produce the same digest on any
machine, forever. That requires:

  - a fixed hash (SHA-256), formatted as an OCI-style ``sha256:<hex>`` string,
  - a *canonical* JSON encoding (sorted keys, no insignificant whitespace,
    UTF-8) so logically-equal structures serialize to identical bytes.

Everything hashable in the packager flows through :func:`canonical_json` so the
digest of a manifest, a file list, or an index is reproducible by construction.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

ALGORITHM = "sha256"
_CHUNK = 1 << 20  # 1 MiB streaming reads keep large code files off the heap.


def canonical_json(value: Any) -> bytes:
    """Encode ``value`` as canonical UTF-8 JSON bytes.

    Canonical means: keys sorted, compact separators, ``ensure_ascii=False``.
    The result is stable across processes and platforms, which is what makes a
    digest computed over it meaningful.
    """
    import json

    text = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return text.encode("utf-8")


def digest_bytes(data: bytes) -> str:
    """Return the ``sha256:<hex>`` digest of ``data``."""
    return f"{ALGORITHM}:{hashlib.sha256(data).hexdigest()}"


def digest_json(value: Any) -> str:
    """Return the digest of ``value``'s canonical JSON encoding."""
    return digest_bytes(canonical_json(value))


def digest_file(path: str | Path) -> str:
    """Stream a file from disk and return its ``sha256:<hex>`` digest."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(_CHUNK):
            h.update(chunk)
    return f"{ALGORITHM}:{h.hexdigest()}"


def short(digest: str, length: int = 12) -> str:
    """Abbreviate a digest's hex for human-facing output (``sha256:7f3a9b...``)."""
    if ":" not in digest:
        return digest[:length]
    algo, hexpart = digest.split(":", 1)
    return f"{algo}:{hexpart[:length]}"
