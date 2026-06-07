"""A local content-addressed bundle store — a mini registry.

The plan's end state is OCI registries (GHCR/ECR/Artifactory); this is the
local-first stepping stone with the same shape, so the OCI backend can later
implement the identical surface (``save`` / ``load`` / ``resolve`` / ``tag``).

On-disk layout::

    <root>/
    ├── blobs/sha256/<hex>     # content-addressed file blobs (deduplicated)
    ├── index/sha256/<hex>     # bundle index docs, keyed by bundle digest
    └── tags/<name>/<tag>      # mutable pointer: text file holding a digest

Blobs are shared across bundles by digest, so two versions that differ in one
prompt store the unchanged code only once.
"""

from __future__ import annotations

import json
from pathlib import Path

from .bundle import Bundle
from .digest import digest_bytes
from .errors import DigestMismatch, StoreError
from .reference import Reference, parse

DEFAULT_STORE_DIR = ".agentpkg/store"


def _split_digest(digest: str) -> tuple[str, str]:
    if ":" not in digest:
        raise StoreError(f"malformed digest: {digest!r}")
    algo, hexpart = digest.split(":", 1)
    return algo, hexpart


class BundleStore:
    """Filesystem-backed content store with mutable tag pointers."""

    def __init__(self, root: str | Path = DEFAULT_STORE_DIR) -> None:
        self.root = Path(root)
        self._blobs = self.root / "blobs"
        self._index = self.root / "index"
        self._tags = self.root / "tags"

    def initialize(self) -> None:
        """Create the store directory tree (idempotent)."""
        for d in (self._blobs, self._index, self._tags):
            d.mkdir(parents=True, exist_ok=True)

    # -- blob helpers ------------------------------------------------------

    def _blob_path(self, digest: str) -> Path:
        algo, hexpart = _split_digest(digest)
        return self._blobs / algo / hexpart

    def _index_path(self, digest: str) -> Path:
        algo, hexpart = _split_digest(digest)
        return self._index / algo / hexpart

    def read_blob(self, digest: str) -> bytes:
        """Read a content blob, verifying it still matches its digest."""
        path = self._blob_path(digest)
        if not path.is_file():
            raise StoreError(f"blob not found: {digest}")
        data = path.read_bytes()
        actual = digest_bytes(data)
        if actual != digest:
            raise DigestMismatch(digest, actual, what="stored blob")
        return data

    def _write_blob(self, digest: str, data: bytes) -> None:
        path = self._blob_path(digest)
        if path.is_file():
            return  # content-addressed: identical bytes already present.
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)

    # -- bundle operations -------------------------------------------------

    def save(self, bundle: Bundle, ref: str | Reference | None = None) -> str:
        """Persist a bundle's blobs + index; optionally point a tag at it.

        Returns the bundle's content digest. Safe to call repeatedly — content
        addressing makes writes idempotent.
        """
        self.initialize()
        for entry, data in bundle.iter_blobs():
            self._write_blob(entry.digest, data)

        index_path = self._index_path(bundle.digest)
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_bytes(json.dumps(bundle.index).encode("utf-8"))

        if ref is not None:
            self.tag(bundle.digest, ref)
        return bundle.digest

    def has(self, digest: str) -> bool:
        """Whether a bundle with this digest is present."""
        return self._index_path(digest).is_file()

    def load(self, ref: str | Reference) -> Bundle:
        """Resolve a reference and reconstruct the bundle from the store."""
        digest = self.resolve(ref)
        index_path = self._index_path(digest)
        if not index_path.is_file():
            raise StoreError(f"bundle not found: {digest}")
        index = json.loads(index_path.read_text(encoding="utf-8"))
        return Bundle.from_index(index, blob_reader=self.read_blob)

    # -- tags --------------------------------------------------------------

    def _tag_path(self, reference: Reference) -> Path:
        tag = reference.tag or "latest"
        return self._tags / reference.name / tag

    def tag(self, digest: str, ref: str | Reference) -> None:
        """Point ``name:tag`` at a bundle digest."""
        reference = parse(ref) if isinstance(ref, str) else ref
        if not self.has(digest):
            raise StoreError(f"cannot tag unknown bundle {digest}")
        path = self._tag_path(reference)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(digest, encoding="utf-8")

    def resolve(self, ref: str | Reference) -> str:
        """Resolve a reference to a concrete bundle digest."""
        reference = parse(ref) if isinstance(ref, str) else ref
        if reference.is_digest:
            assert reference.digest is not None
            return reference.digest
        path = self._tag_path(reference)
        if not path.is_file():
            raise StoreError(f"no such tag: {reference}")
        return path.read_text(encoding="utf-8").strip()

    def list_bundles(self) -> list[str]:
        """All bundle digests present in the store."""
        if not self._index.is_dir():
            return []
        out: list[str] = []
        for algo_dir in sorted(self._index.iterdir()):
            if algo_dir.is_dir():
                for blob in sorted(algo_dir.iterdir()):
                    out.append(f"{algo_dir.name}:{blob.name}")
        return out

    def list_tags(self) -> dict[str, str]:
        """Map every ``name:tag`` to the digest it points at."""
        out: dict[str, str] = {}
        if not self._tags.is_dir():
            return out
        for name_dir in sorted(self._tags.rglob("*")):
            if name_dir.is_file():
                rel = name_dir.relative_to(self._tags)
                name = "/".join(rel.parts[:-1])
                tag = rel.parts[-1]
                out[f"{name}:{tag}"] = name_dir.read_text(encoding="utf-8").strip()
        return out
