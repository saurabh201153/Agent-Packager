"""Dependency lock + software bill of materials.

Reproducibility needs the dependency set pinned, and compliance (the EU AI Act
angle in the plan) needs a machine-readable inventory of what's inside the
bundle. Two artifacts cover both:

  - ``requirements.lock`` — exact, pinned dependency versions.
  - ``sbom.json`` — a minimal CycloneDX-style component list derived from the
    lock, suitable for audit tooling.

Both are produced deterministically (sorted, no timestamps) so they don't perturb
the bundle digest between otherwise-identical builds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# ``name==version`` with optional environment markers/extras we ignore for the
# component inventory. Lines starting with ``#`` or ``-`` (pip flags) are skipped.
_PIN_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;#]+)")


@dataclass(frozen=True)
class Component:
    """One pinned dependency in the bill of materials."""

    name: str
    version: str

    @property
    def purl(self) -> str:
        """Package URL identifier (CycloneDX ``purl``)."""
        return f"pkg:pypi/{self.name.lower()}@{self.version}"


def parse_lock(text: str) -> list[Component]:
    """Parse pinned ``name==version`` lines from a lock/requirements file."""
    seen: dict[str, Component] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "-")):
            continue
        m = _PIN_RE.match(stripped)
        if m:
            comp = Component(name=m.group(1), version=m.group(2))
            seen[comp.name.lower()] = comp
    return sorted(seen.values(), key=lambda c: c.name.lower())


def normalize_lock(text: str) -> str:
    """Return a canonical lock body: pinned lines, sorted, one per line.

    Normalizing means a reordered or recommented requirements file still yields
    the same ``requirements.lock`` content, and therefore the same digest.
    """
    comps = parse_lock(text)
    return "".join(f"{c.name}=={c.version}\n" for c in comps)


def build_sbom(components: list[Component], *, subject: str | None = None) -> dict[str, Any]:
    """Build a minimal CycloneDX-style SBOM document.

    Intentionally free of timestamps/serial numbers so the document is a pure
    function of its inputs (a requirement for content addressing).
    """
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "metadata": {"component": {"type": "application", "name": subject or "agent-bundle"}},
        "components": [
            {
                "type": "library",
                "name": c.name,
                "version": c.version,
                "purl": c.purl,
            }
            for c in components
        ],
    }
