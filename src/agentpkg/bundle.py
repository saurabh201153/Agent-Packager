"""The Agent Bundle: assembly, identity, and integrity.

A bundle is the immutable artifact the runtime executes. On disk it is the
layout from the plan::

    agent-bundle/
    ├── manifest.json        # normalized AgentManifest (hashed)
    ├── code/                # user Python code
    ├── prompts/             # extracted prompt templates
    ├── tools.json           # tool signatures + scopes
    ├── requirements.lock    # exact dep versions
    └── sbom.json            # software bill of materials

Identity is content, not location. Every file is hashed; those hashes form a
sorted **index**; the digest of the index *is* the bundle's identity
(``sha256:...``). Rebuilding the same inputs anywhere yields the same digest,
and :meth:`Bundle.verify` re-derives it to detect any tampering.
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import sbom as sbom_mod
from .digest import canonical_json, digest_bytes, digest_json
from .errors import BundleError, DigestMismatch
from .manifest import AgentManifest, load_manifest

INDEX_MEDIA_TYPE = "application/vnd.agent.bundle.index.v1+json"
INDEX_SCHEMA_VERSION = 1

MANIFEST_FILE = "manifest.json"
TOOLS_FILE = "tools.json"
LOCK_FILE = "requirements.lock"
SBOM_FILE = "sbom.json"

# Authoring-manifest filenames the build looks for, in order. Namespaced to the
# tool (``agentpkg.*``) rather than the generic ``agent.*`` so it doesn't collide
# with the many unrelated files teams already call ``agent.yaml``/``agent.json``.
MANIFEST_CANDIDATES = ("agentpkg.yaml", "agentpkg.yml", "agentpkg.json")

# Directory entries never carried into a bundle (noise that would also make the
# digest depend on the build machine's caches).
_IGNORE_DIRS = {"__pycache__", ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv"}
_IGNORE_SUFFIXES = (".pyc", ".pyo")


@dataclass(frozen=True)
class FileEntry:
    """One content-addressed file inside the bundle."""

    path: str  # POSIX, bundle-relative (e.g. "code/agent.py")
    size: int
    digest: str

    def to_canonical(self) -> dict[str, Any]:
        return {"path": self.path, "size": self.size, "digest": self.digest}


class Bundle:
    """An assembled, content-addressed bundle.

    Construct via :meth:`from_files` (during build) or :func:`build`. Files are
    addressed by their digest through a ``blob_reader`` so the same object works
    whether the bytes live in a staging dir, a store, or an archive.
    """

    def __init__(
        self,
        *,
        index: dict[str, Any],
        manifest: AgentManifest,
        blob_reader: Callable[[str], bytes],
    ) -> None:
        self._index = index
        self._manifest = manifest
        self._blob_reader = blob_reader
        self._digest = _identity_digest(index)

    @property
    def digest(self) -> str:
        """The bundle's immutable identity, ``sha256:<hex>``."""
        return self._digest

    @property
    def manifest(self) -> AgentManifest:
        return self._manifest

    @property
    def index(self) -> dict[str, Any]:
        return dict(self._index)

    @property
    def entries(self) -> list[FileEntry]:
        return [
            FileEntry(path=e["path"], size=e["size"], digest=e["digest"])
            for e in self._index["files"]
        ]

    @property
    def size(self) -> int:
        """Total size of all content files in bytes."""
        return sum(e["size"] for e in self._index["files"])

    def read(self, path: str) -> bytes:
        """Read a bundle file by its POSIX-relative path."""
        for e in self._index["files"]:
            if e["path"] == path:
                return self._blob_reader(e["digest"])
        raise BundleError(f"no such file in bundle: {path!r}")

    def iter_blobs(self) -> list[tuple[FileEntry, bytes]]:
        """Yield (entry, bytes) for every file — used by stores and archives."""
        return [(e, self._blob_reader(e.digest)) for e in self.entries]

    def verify(self) -> None:
        """Recompute every digest and the index digest; raise on any mismatch.

        This is the payoff of content addressing: corruption or tampering in
        any byte of any file changes a file digest, which changes the index,
        which changes the identity — and is caught here.
        """
        for entry in self.entries:
            data = self._blob_reader(entry.digest)
            actual = digest_bytes(data)
            if actual != entry.digest:
                raise DigestMismatch(entry.digest, actual, what=f"file {entry.path!r}")
            if len(data) != entry.size:
                raise BundleError(
                    f"file {entry.path!r} size mismatch: "
                    f"index says {entry.size}, blob is {len(data)}"
                )
        recomputed = _identity_digest(self._index)
        if recomputed != self._digest:
            raise DigestMismatch(self._digest, recomputed, what="index")

    @classmethod
    def from_files(
        cls,
        manifest: AgentManifest,
        files: Mapping[str, bytes],
        *,
        annotations: Mapping[str, Any] | None = None,
    ) -> Bundle:
        """Build a bundle from a complete ``path -> bytes`` mapping.

        ``files`` must already include ``manifest.json`` (the behavioral core).
        Entries are sorted by path so the index — and thus the digest — is
        order-independent. ``annotations`` (name/version/description/labels) are
        recorded in the index but excluded from the identity digest; if omitted
        they default to ``manifest.to_annotations()``.
        """
        blobs: dict[str, bytes] = {}
        entries: list[dict[str, Any]] = []
        for path in sorted(files):
            data = files[path]
            d = digest_bytes(data)
            blobs[d] = data
            entries.append({"path": path, "size": len(data), "digest": d})

        index = {
            "schemaVersion": INDEX_SCHEMA_VERSION,
            "mediaType": INDEX_MEDIA_TYPE,
            "files": entries,
            "annotations": dict(annotations)
            if annotations is not None
            else manifest.to_annotations(),
        }
        return cls(index=index, manifest=manifest, blob_reader=lambda d: blobs[d])

    @classmethod
    def from_index(
        cls,
        index: Mapping[str, Any],
        blob_reader: Callable[[str], bytes],
    ) -> Bundle:
        """Reconstruct a bundle from a stored/imported index + a blob reader."""
        idx = dict(index)
        if "files" not in idx:
            raise BundleError("bundle index has no 'files' list")
        try:
            raw_manifest = blob_reader(_find_digest(idx, MANIFEST_FILE))
        except KeyError as exc:
            raise BundleError("bundle index has no manifest.json entry") from exc
        import json

        # manifest.json holds only the behavioral core; merge the (un-hashed)
        # annotations back in so the in-memory manifest is complete again.
        behavioral = json.loads(raw_manifest)
        annotations = idx.get("annotations", {})
        manifest = AgentManifest.from_obj({**behavioral, **annotations})
        return cls(index=idx, manifest=manifest, blob_reader=blob_reader)


def _find_digest(index: Mapping[str, Any], path: str) -> str:
    for e in index["files"]:
        if e["path"] == path:
            return str(e["digest"])
    raise KeyError(path)


def _identity_digest(index: Mapping[str, Any]) -> str:
    """Digest the identity-bearing part of an index — everything but annotations.

    The bundle's identity is the SHA-256 of its behavioral content (the file
    index over code/prompts/tools/lock/sbom + the behavioral ``manifest.json``).
    The ``annotations`` block (name/version/description/labels) is deliberately
    excluded so non-behavioral metadata can change without changing the digest.
    """
    core = {k: v for k, v in index.items() if k != "annotations"}
    return digest_json(core)


def _collect_dir(root: Path, prefix: str) -> dict[str, bytes]:
    """Read every (non-ignored) file under ``root`` into ``prefix/<relpath>``."""
    if not root.is_dir():
        raise BundleError(f"directory not found: {root}")
    out: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in _IGNORE_DIRS for part in rel_parts):
            continue
        if path.suffix in _IGNORE_SUFFIXES:
            continue
        rel = posixpath.join(prefix, *rel_parts)
        out[rel] = path.read_bytes()
    return out


def build(
    project_dir: str | Path,
    *,
    manifest_file: str | None = None,
    lock_file: str | None = None,
) -> Bundle:
    """Build an immutable :class:`Bundle` from a project directory.

    Layout expected in ``project_dir``:
      - an authoring manifest (``agentpkg.yaml``/``agentpkg.json``, or ``manifest_file``),
      - the code directory named by ``manifest.code_dir`` (default ``code/``),
      - any prompt files listed in ``manifest.prompts``,
      - optionally ``requirements.lock`` (or ``lock_file``) to pin deps + SBOM.

    Returns a fully-assembled bundle whose ``.digest`` is its identity.
    """
    root = Path(project_dir)
    if not root.is_dir():
        raise BundleError(f"project directory not found: {root}")

    manifest_path = _resolve_manifest_path(root, manifest_file)
    manifest = load_manifest(manifest_path)

    # 1. Code tree.
    code_root = root / manifest.code_dir
    code_files = _collect_dir(code_root, manifest.code_dir)
    if not code_files:
        raise BundleError(f"code directory {manifest.code_dir!r} is empty")

    # 2. Prompts (each listed path, relative to the project root).
    prompt_files: dict[str, bytes] = {}
    for rel in manifest.prompts:
        prompt_path = root / rel
        if not prompt_path.is_file():
            raise BundleError(f"prompt file listed in manifest not found: {rel}")
        prompt_files[posixpath.normpath(rel.replace("\\", "/"))] = prompt_path.read_bytes()

    # 3. Dependency lock (optional).
    lock_path = _resolve_lock_path(root, lock_file)
    lock_text = lock_path.read_text(encoding="utf-8") if lock_path is not None else None

    files = _assemble_files(
        manifest, code_files=code_files, prompt_files=prompt_files, lock_text=lock_text
    )
    return Bundle.from_files(manifest, files, annotations=manifest.to_annotations())


def record(
    manifest: AgentManifest,
    *,
    code: Mapping[str, bytes],
    prompts: Mapping[str, bytes] | None = None,
    lock: str | None = None,
) -> Bundle:
    """Record a content-addressed bundle from already-resolved, in-memory inputs.

    Where :func:`build` reads a project directory and freezes what is *declared*
    up front, ``record`` captures what was *actually resolved* — the same
    behavioral fingerprint, sourced from live values instead of files on disk.
    This is the packager-side primitive an agent runtime calls to record the
    behavioral inputs of a run (model/params/prompts/tools/code/deps it really
    used) into a verifiable digest.

    The packager stays decoupled from any runtime: the caller passes the
    resolved :class:`AgentManifest` and file bytes; nothing here imports or
    depends on a specific executor.

    Args:
        manifest: the resolved manifest (model, params, tools, prompts, ...).
        code: ``bundle-relative path -> bytes`` for the code tree (must be
            non-empty; paths are typically under ``manifest.code_dir``).
        prompts: optional ``bundle-relative path -> bytes`` for prompt files.
        lock: optional pinned-dependency text (``name==version`` lines).
    """
    code_files = dict(code)
    if not code_files:
        raise BundleError("record() requires at least one code file")
    files = _assemble_files(
        manifest,
        code_files=code_files,
        prompt_files=dict(prompts or {}),
        lock_text=lock,
    )
    return Bundle.from_files(manifest, files, annotations=manifest.to_annotations())


def _assemble_files(
    manifest: AgentManifest,
    *,
    code_files: Mapping[str, bytes],
    prompt_files: Mapping[str, bytes],
    lock_text: str | None,
) -> dict[str, bytes]:
    """Assemble the hashed file set shared by :func:`build` and :func:`record`.

    Produces only behavioral content: code, prompts, ``tools.json`` (derived
    from the manifest so it can't drift), the normalized lock + SBOM, and the
    behavioral ``manifest.json``. Non-behavioral metadata is carried as index
    annotations, not here, so it never enters the digest.
    """
    files: dict[str, bytes] = {}
    files.update(code_files)
    files.update(prompt_files)

    tools_doc = {"schemaVersion": 1, "tools": [t.to_canonical() for t in manifest.tools]}
    files[TOOLS_FILE] = canonical_json(tools_doc)

    if lock_text is not None:
        normalized = sbom_mod.normalize_lock(lock_text)
        components = sbom_mod.parse_lock(normalized)
    else:
        normalized = ""
        components = []
    files[LOCK_FILE] = normalized.encode("utf-8")
    # Subject is a fixed label, not the (non-behavioral) agent name, so renaming
    # the agent does not perturb the SBOM blob and therefore the digest.
    files[SBOM_FILE] = canonical_json(sbom_mod.build_sbom(components))

    # The behavioral core (added last; it does not reference the other files'
    # digests, so ordering here is irrelevant to identity).
    files[MANIFEST_FILE] = canonical_json(manifest.to_behavioral())
    return files


def _resolve_manifest_path(root: Path, manifest_file: str | None) -> Path:
    if manifest_file is not None:
        p = root / manifest_file
        if not p.is_file():
            raise BundleError(f"manifest file not found: {p}")
        return p
    for candidate in MANIFEST_CANDIDATES:
        p = root / candidate
        if p.is_file():
            return p
    raise BundleError(
        f"no manifest found in {root} "
        f"(expected one of {', '.join(MANIFEST_CANDIDATES)} or --manifest)"
    )


def _resolve_lock_path(root: Path, lock_file: str | None) -> Path | None:
    if lock_file is not None:
        p = root / lock_file
        if not p.is_file():
            raise BundleError(f"lock file not found: {p}")
        return p
    for candidate in ("requirements.lock", "requirements.txt"):
        p = root / candidate
        if p.is_file():
            return p
    return None
