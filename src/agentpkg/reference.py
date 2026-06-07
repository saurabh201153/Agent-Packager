"""Bundle references: the two ways to name a bundle.

Mirroring the Docker model the plan calls for:

  - an **immutable** digest ref, ``name@sha256:<hex>`` — what runs pin to;
  - a **mutable** tag ref, ``name:tag`` (e.g. ``research-agent:v1.2.3``) — a
    human-friendly pointer that a registry resolves to a digest.

A reference always has a ``name`` and carries a tag, a digest, or both. The
parser is deliberately strict so that a typo fails loudly instead of silently
addressing the wrong artifact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .errors import ReferenceError

# Lowercase, ``/``-separated path components (a conservative subset of OCI
# repository names). A registry host travels as a dotted leading component
# (e.g. ``ghcr.io/org/research-agent``). Ports are intentionally unsupported in
# v0.1 to keep the ``name:tag`` split unambiguous.
_NAME_RE = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*$")
_TAG_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,127}$")
_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")

DEFAULT_TAG = "latest"


@dataclass(frozen=True)
class Reference:
    """A parsed bundle reference.

    Exactly one of ``tag``/``digest`` is guaranteed present after parsing
    (``tag`` defaults to :data:`DEFAULT_TAG` when neither is given).
    """

    name: str
    tag: str | None = None
    digest: str | None = None

    def __str__(self) -> str:
        if self.digest is not None:
            return f"{self.name}@{self.digest}"
        return f"{self.name}:{self.tag or DEFAULT_TAG}"

    @property
    def is_digest(self) -> bool:
        """True if this reference pins an immutable digest."""
        return self.digest is not None


def parse(ref: str) -> Reference:
    """Parse a reference string into a :class:`Reference`.

    Accepts ``name``, ``name:tag``, ``name@sha256:...``, and the combined
    ``name:tag@sha256:...``. Raises :class:`ReferenceError` on anything else.
    """
    if not ref or not isinstance(ref, str):
        raise ReferenceError("reference must be a non-empty string")

    rest, _, digest = ref.partition("@")
    if digest:
        if not _DIGEST_RE.match(digest):
            raise ReferenceError(f"invalid digest in reference: {digest!r}")
    else:
        digest = ""

    name, sep, tag = rest.partition(":")
    if sep and not tag:
        raise ReferenceError(f"empty tag in reference: {ref!r}")
    if tag and not _TAG_RE.match(tag):
        raise ReferenceError(f"invalid tag: {tag!r}")
    if not _NAME_RE.match(name):
        raise ReferenceError(f"invalid bundle name: {name!r}")

    if digest:
        return Reference(name=name, tag=tag or None, digest=digest)
    return Reference(name=name, tag=tag or DEFAULT_TAG, digest=None)


def is_valid_name(name: str) -> bool:
    """Return whether ``name`` is a syntactically valid bundle name."""
    return bool(_NAME_RE.match(name))
