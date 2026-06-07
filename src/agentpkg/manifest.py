"""The agent manifest — the typed heart of a bundle.

The manifest is the *atomic coupling* the plan describes: code entrypoint, model
configuration, prompts, tools, and dependency lock identity travel together as
one versioned unit instead of drifting across Git, a prompt hub, and config
files.

Three representations matter:

  - **Authoring manifest** — what a developer writes (``agentpkg.yaml`` /
    ``agentpkg.json``). Loose, human-friendly, may omit defaults.
  - **Behavioral core** — the normalized, deterministic subset written into the
    bundle as ``manifest.json`` and folded into the content digest
    (:meth:`AgentManifest.to_behavioral`): entrypoint, model, tools, prompts,
    runtime. Changing any of it changes the bundle's identity.
  - **Annotations** — non-behavioral metadata (name, version, description,
    labels) recorded *alongside* the bundle but kept out of the digest
    (:meth:`AgentManifest.to_annotations`), so identity tracks behavior only.

:class:`AgentManifest` is the in-memory form; :meth:`to_behavioral` produces the
exact dict that gets hashed, and :meth:`to_canonical` the full view for display.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ManifestError

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ModelConfig:
    """Pinned model configuration for the agent.

    Pinning the provider/model/params is what lets a replay six months later use
    the same decoding settings the original run did.
    """

    provider: str
    model: str
    parameters: dict[str, Any] = field(default_factory=dict)

    def to_canonical(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "parameters": dict(self.parameters),
        }

    @classmethod
    def from_obj(cls, obj: Mapping[str, Any]) -> ModelConfig:
        if not isinstance(obj, Mapping):
            raise ManifestError("'model' must be a mapping")
        try:
            provider = str(obj["provider"])
            model = str(obj["model"])
        except KeyError as exc:
            raise ManifestError(f"model is missing required field {exc}") from exc
        params = obj.get("parameters", {})
        if not isinstance(params, Mapping):
            raise ManifestError("'model.parameters' must be a mapping")
        return cls(provider=provider, model=model, parameters=dict(params))


@dataclass(frozen=True)
class ToolSpec:
    """A typed tool the agent may invoke, with its permission scopes.

    ``scopes`` are coarse capability grants (e.g. ``http:read``, ``fs:write``)
    that the runtime's policy engine enforces. They are part of the bundle's
    identity: changing what an agent is allowed to do changes its digest.
    """

    name: str
    description: str = ""
    signature: str = ""
    scopes: tuple[str, ...] = ()

    def to_canonical(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "signature": self.signature,
            "scopes": sorted(self.scopes),
        }

    @classmethod
    def from_obj(cls, obj: Mapping[str, Any]) -> ToolSpec:
        if not isinstance(obj, Mapping):
            raise ManifestError("each tool must be a mapping")
        name = obj.get("name")
        if not name or not isinstance(name, str):
            raise ManifestError("each tool requires a non-empty string 'name'")
        scopes = obj.get("scopes", [])
        if not isinstance(scopes, (list, tuple)):
            raise ManifestError(f"tool {name!r} scopes must be a list")
        return cls(
            name=name,
            description=str(obj.get("description", "")),
            signature=str(obj.get("signature", "")),
            scopes=tuple(str(s) for s in scopes),
        )


@dataclass(frozen=True)
class AgentManifest:
    """The complete, validated description of an agent bundle."""

    name: str
    version: str
    entrypoint: str
    model: ModelConfig
    runtime: str = ">=3.10"
    description: str = ""
    tools: tuple[ToolSpec, ...] = ()
    prompts: tuple[str, ...] = ()
    code_dir: str = "code"
    labels: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name:
            raise ManifestError("manifest requires a 'name'")
        if not self.version:
            raise ManifestError("manifest requires a 'version'")
        if ":" not in self.entrypoint:
            raise ManifestError(
                "entrypoint must be 'module:attribute' (e.g. 'agent:research_agent')"
            )

    def to_behavioral(self) -> dict[str, Any]:
        """The behavior-defining core written as ``manifest.json`` and hashed.

        This is the part of the manifest that determines *what the agent does*:
        entrypoint, model + decoding params, tools (with scopes), prompts, and
        the runtime constraint. The bundle's identity is derived from this (plus
        the code/prompt/lock file contents) — so the digest moves only when
        behavior moves.

        Deliberately excludes anything non-reproducible (timestamps, absolute
        paths, build host) *and* non-behavioral identity metadata (see
        :meth:`to_annotations`). Tools and prompts are sorted so ordering in the
        source file never changes the digest.
        """
        return {
            "schemaVersion": SCHEMA_VERSION,
            "runtime": self.runtime,
            "entrypoint": self.entrypoint,
            "codeDir": self.code_dir,
            "model": self.model.to_canonical(),
            "tools": sorted((t.to_canonical() for t in self.tools), key=lambda t: t["name"]),
            "prompts": sorted(self.prompts),
        }

    def to_annotations(self) -> dict[str, Any]:
        """Non-behavioral metadata: recorded with the bundle but NOT hashed.

        ``name``/``version`` are mutable identity *pointers* (a digest is the
        real identity); ``description``/``labels`` are documentation. None of
        them change what the LLM does, so changing them must not change the
        bundle digest — keeping them out of :meth:`to_behavioral` is what makes
        "the digest changes only when behavior changes" literally true.
        """
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "labels": dict(sorted(self.labels.items())),
        }

    def to_canonical(self) -> dict[str, Any]:
        """The full canonical view (behavioral core + annotations).

        Used for human display and bundle-to-bundle diffing — *not* for hashing.
        The hashed artifact is :meth:`to_behavioral`; the digest is computed by
        the bundle over that plus file contents.
        """
        return {**self.to_behavioral(), **self.to_annotations()}

    @classmethod
    def from_obj(cls, obj: Mapping[str, Any]) -> AgentManifest:
        """Build and validate a manifest from a loosely-typed mapping."""
        if not isinstance(obj, Mapping):
            raise ManifestError("manifest must be a mapping (object)")

        version = obj.get("schemaVersion", SCHEMA_VERSION)
        if version != SCHEMA_VERSION:
            raise ManifestError(
                f"unsupported manifest schemaVersion {version!r}; this packager "
                f"understands version {SCHEMA_VERSION}"
            )

        required = ("name", "version", "entrypoint", "model")
        missing = [k for k in required if k not in obj]
        if missing:
            raise ManifestError(f"manifest is missing required field(s): {', '.join(missing)}")

        prompts = obj.get("prompts", [])
        if not isinstance(prompts, (list, tuple)):
            raise ManifestError("'prompts' must be a list of paths")

        tools_raw = obj.get("tools", [])
        if not isinstance(tools_raw, (list, tuple)):
            raise ManifestError("'tools' must be a list")

        labels = obj.get("labels", {})
        if not isinstance(labels, Mapping):
            raise ManifestError("'labels' must be a mapping")

        return cls(
            name=str(obj["name"]),
            version=str(obj["version"]),
            entrypoint=str(obj["entrypoint"]),
            model=ModelConfig.from_obj(obj["model"]),
            runtime=str(obj.get("runtime", ">=3.10")),
            description=str(obj.get("description", "")),
            tools=tuple(ToolSpec.from_obj(t) for t in tools_raw),
            prompts=tuple(str(p) for p in prompts),
            code_dir=str(obj.get("codeDir", obj.get("code_dir", "code"))),
            labels={str(k): str(v) for k, v in labels.items()},
        )


def load_manifest(path: str | Path) -> AgentManifest:
    """Load an authoring manifest from ``.json``, ``.yaml``, or ``.yml``.

    YAML requires the optional ``[yaml]`` extra (PyYAML); JSON is stdlib-only so
    the packager has zero hard runtime dependencies.
    """
    p = Path(path)
    if not p.is_file():
        raise ManifestError(f"manifest file not found: {p}")
    text = p.read_text(encoding="utf-8")
    suffix = p.suffix.lower()

    if suffix in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise ManifestError(
                "reading YAML manifests requires the 'yaml' extra: "
                "pip install 'agent-packager[yaml]'"
            ) from exc
        data = yaml.safe_load(text)
    elif suffix == ".json":
        import json

        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"invalid JSON in {p}: {exc}") from exc
    else:
        raise ManifestError(f"unsupported manifest extension {suffix!r} (use .json/.yaml)")

    return AgentManifest.from_obj(data)


def asdict(manifest: AgentManifest) -> dict[str, Any]:
    """Return the canonical dict form (convenience wrapper)."""
    return manifest.to_canonical()


# Re-exported so callers can introspect dataclass fields without importing
# ``dataclasses`` themselves.
fields = dataclasses.fields
