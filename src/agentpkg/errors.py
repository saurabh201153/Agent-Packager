"""Exception hierarchy for the packager.

A single base (`PackagerError`) lets callers catch everything from the library
with one `except`, while specific subclasses allow precise handling.
"""

from __future__ import annotations


class PackagerError(Exception):
    """Base class for all packager errors."""


class ManifestError(PackagerError):
    """The agent manifest is missing required fields or otherwise invalid."""


class BundleError(PackagerError):
    """A bundle could not be built, read, or interpreted."""


class DigestMismatch(PackagerError):
    """A bundle's recomputed content digest does not match its recorded one.

    Raised by integrity checks (``verify``) when a stored or imported bundle has
    been tampered with or corrupted — the central promise of content addressing.
    """

    def __init__(self, expected: str, actual: str, *, what: str = "bundle") -> None:
        super().__init__(f"{what} digest mismatch: expected {expected}, got {actual}")
        self.expected = expected
        self.actual = actual


class ReferenceError(PackagerError):
    """A bundle reference string could not be parsed."""


class StoreError(PackagerError):
    """A bundle store operation failed (missing bundle, unknown tag, ...)."""


class ArchiveError(PackagerError):
    """An exported/imported bundle archive is malformed."""
