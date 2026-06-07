"""Diff two bundles — what changed between two versions.

A digest is one-way: you can't decode ``sha256:...`` back into source. You don't
need to. The content each digest points to is stored, so two bundles can be
compared directly. The digest tells you *that* two versions differ; this tells
you *what* — at two levels:

  - **files** — which bundle files were added, removed, or modified (by their
    content digests),
  - **manifest** — which declared fields changed (``model.parameters.temperature:
    0 -> 0.7``), drilled down by dotted path.

This is a pure build-time, artifact-to-artifact comparison — squarely the
packager's job.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .bundle import Bundle

_MISSING = object()


@dataclass(frozen=True)
class FileDelta:
    """A bundle file that differs between two versions."""

    path: str
    change: str  # "added" | "removed" | "modified"
    before: str | None  # content digest on the left, or None if added
    after: str | None  # content digest on the right, or None if removed

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "change": self.change,
            "before": self.before,
            "after": self.after,
        }


@dataclass(frozen=True)
class FieldDelta:
    """A manifest field that differs between two versions."""

    path: str  # dotted, e.g. "model.parameters.temperature"
    before: Any
    after: Any

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "before": self.before, "after": self.after}


@dataclass(frozen=True)
class BundleDiff:
    """The structured difference between two bundles."""

    left: str  # left bundle digest
    right: str  # right bundle digest
    files: tuple[FileDelta, ...]
    manifest: tuple[FieldDelta, ...]

    @property
    def identical(self) -> bool:
        return self.left == self.right

    def to_dict(self) -> dict[str, Any]:
        return {
            "left": self.left,
            "right": self.right,
            "files": [d.to_dict() for d in self.files],
            "manifest": [d.to_dict() for d in self.manifest],
        }


def diff_bundles(left: Bundle, right: Bundle) -> BundleDiff:
    """Compute the file-level and manifest-level diff of ``left`` vs ``right``."""
    return BundleDiff(
        left=left.digest,
        right=right.digest,
        files=tuple(_diff_files(left, right)),
        manifest=tuple(_diff_manifest(left, right)),
    )


def _diff_files(left: Bundle, right: Bundle) -> list[FileDelta]:
    lmap = {e.path: e.digest for e in left.entries}
    rmap = {e.path: e.digest for e in right.entries}
    out: list[FileDelta] = []
    for path in sorted(set(lmap) | set(rmap)):
        ld = lmap.get(path)
        rd = rmap.get(path)
        if ld == rd:
            continue
        if ld is None:
            out.append(FileDelta(path, "added", None, rd))
        elif rd is None:
            out.append(FileDelta(path, "removed", ld, None))
        else:
            out.append(FileDelta(path, "modified", ld, rd))
    return out


def _diff_manifest(left: Bundle, right: Bundle) -> list[FieldDelta]:
    out: list[FieldDelta] = []
    _deep_diff(left.manifest.to_canonical(), right.manifest.to_canonical(), "", out)
    return out


def _deep_diff(
    left: Mapping[str, Any],
    right: Mapping[str, Any],
    prefix: str,
    out: list[FieldDelta],
) -> None:
    for key in sorted(set(left) | set(right)):
        path = f"{prefix}{key}"
        lv = left.get(key, _MISSING)
        rv = right.get(key, _MISSING)
        if isinstance(lv, Mapping) and isinstance(rv, Mapping):
            _deep_diff(lv, rv, f"{path}.", out)
        elif lv is _MISSING:
            out.append(FieldDelta(path=path, before=None, after=rv))
        elif rv is _MISSING:
            out.append(FieldDelta(path=path, before=lv, after=None))
        elif lv != rv:
            out.append(FieldDelta(path=path, before=lv, after=rv))
