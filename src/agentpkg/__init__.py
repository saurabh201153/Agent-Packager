"""Agent Packager — build immutable, content-addressed Agent Bundles.

A bundle couples an agent's code, prompts, model config, tools, and pinned
dependencies into one versioned, content-addressed artifact that the runtime
executes. Identity is the SHA-256 of its contents, so a run can be pinned to an
exact ``sha256:...`` and reproduced byte-for-byte later.

Quickstart::

    from agentpkg import build, BundleStore

    bundle = build("./my-agent")
    print(bundle.digest)            # sha256:7f3a9b...

    store = BundleStore()
    store.save(bundle, ref="research-agent:v1.0.0")
"""

from __future__ import annotations

from .archive import ImportedBundle, export_bundle, import_bundle
from .bundle import Bundle, FileEntry, build, record
from .diff import BundleDiff, FieldDelta, FileDelta, diff_bundles
from .digest import digest_bytes, digest_file, digest_json
from .errors import (
    ArchiveError,
    BundleError,
    DigestMismatch,
    ManifestError,
    PackagerError,
    ReferenceError,
    StoreError,
)
from .manifest import AgentManifest, ModelConfig, ToolSpec, load_manifest
from .reference import Reference, parse
from .store import BundleStore
from .version import __version__

__all__ = [
    "AgentManifest",
    "ArchiveError",
    "Bundle",
    "BundleDiff",
    "BundleError",
    "BundleStore",
    "DigestMismatch",
    "FieldDelta",
    "FileDelta",
    "FileEntry",
    "ImportedBundle",
    "ManifestError",
    "ModelConfig",
    "PackagerError",
    "Reference",
    "ReferenceError",
    "StoreError",
    "ToolSpec",
    "__version__",
    "build",
    "diff_bundles",
    "digest_bytes",
    "digest_file",
    "digest_json",
    "export_bundle",
    "import_bundle",
    "load_manifest",
    "parse",
    "record",
]
