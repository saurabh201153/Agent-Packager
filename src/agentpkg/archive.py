"""Portable bundle archives — the thing you push and pull.

Until a true OCI-registry backend lands, a bundle travels as a single
deterministic ``.tar`` laid out in the OCI image-layout style::

    oci-layout            # {"imageLayoutVersion": "1.0.0"}
    index.json            # references the bundle index blob + a human tag
    blobs/sha256/<hex>    # every file blob, plus the bundle index blob itself

A neat consequence of content addressing: the bundle's digest *is* the digest of
its canonical index blob, so the archive is self-verifying. The tar is written
deterministically (sorted members, zeroed mtime/owner) so identical bundles
produce byte-identical archives.
"""

from __future__ import annotations

import io
import json
import tarfile
from dataclasses import dataclass
from pathlib import Path

from .bundle import INDEX_MEDIA_TYPE, Bundle
from .digest import canonical_json, digest_bytes
from .errors import ArchiveError, DigestMismatch

LAYOUT_VERSION = "1.0.0"
REF_ANNOTATION = "org.agentpkg.ref"
DIGEST_ANNOTATION = "org.agentpkg.bundleDigest"


@dataclass(frozen=True)
class ImportedBundle:
    """Result of importing an archive: the bundle plus its embedded tag (if any)."""

    bundle: Bundle
    ref: str | None


def _blob_name(digest: str) -> str:
    algo, hexpart = digest.split(":", 1)
    return f"blobs/{algo}/{hexpart}"


def _add(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name=name)
    info.size = len(data)
    info.mtime = 0  # deterministic: no build-time leakage into the archive bytes
    info.mode = 0o644
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    tar.addfile(info, io.BytesIO(data))


def export_bundle(bundle: Bundle, dest: str | Path, *, ref: str | None = None) -> str:
    """Write ``bundle`` to a ``.tar`` archive at ``dest``; return its digest.

    ``ref`` is stored as an annotation so the receiver learns the intended
    ``name:tag`` on import.
    """
    members: dict[str, bytes] = {}
    for entry, data in bundle.iter_blobs():
        members[_blob_name(entry.digest)] = data

    # The index blob carries non-identity annotations too, so its own digest is
    # not the bundle identity. Address the blob by its own digest (OCI-style);
    # the bundle identity travels as an annotation and is recomputed on import.
    index_blob = canonical_json(bundle.index)
    index_digest = digest_bytes(index_blob)
    members[_blob_name(index_digest)] = index_blob

    annotations = {DIGEST_ANNOTATION: bundle.digest}
    if ref is not None:
        annotations[REF_ANNOTATION] = ref
    oci_index = {
        "schemaVersion": 2,
        "manifests": [
            {
                "mediaType": INDEX_MEDIA_TYPE,
                "digest": index_digest,
                "size": len(index_blob),
                "annotations": annotations,
            }
        ],
    }
    members["index.json"] = canonical_json(oci_index)
    members["oci-layout"] = canonical_json({"imageLayoutVersion": LAYOUT_VERSION})

    dest_path = Path(dest)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(dest_path, "w") as tar:
        for name in sorted(members):
            _add(tar, name, members[name])
    return bundle.digest


def import_bundle(src: str | Path) -> ImportedBundle:
    """Read an archive written by :func:`export_bundle` and verify integrity."""
    src_path = Path(src)
    if not src_path.is_file():
        raise ArchiveError(f"archive not found: {src_path}")

    blobs: dict[str, bytes] = {}
    raw_index: bytes | None = None
    with tarfile.open(src_path, "r") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            fh = tar.extractfile(member)
            if fh is None:
                continue
            data = fh.read()
            if member.name == "index.json":
                raw_index = data
            elif member.name.startswith("blobs/"):
                parts = member.name.split("/")
                if len(parts) == 3:
                    blobs[f"{parts[1]}:{parts[2]}"] = data

    if raw_index is None:
        raise ArchiveError("archive has no index.json")
    oci_index = json.loads(raw_index)
    try:
        descriptor = oci_index["manifests"][0]
        index_digest = descriptor["digest"]
    except (KeyError, IndexError) as exc:
        raise ArchiveError("archive index.json has no bundle descriptor") from exc

    index_blob = blobs.get(index_digest)
    if index_blob is None:
        raise ArchiveError(f"archive missing index blob {index_digest}")
    actual = digest_bytes(index_blob)
    if actual != index_digest:
        raise DigestMismatch(index_digest, actual, what="archived index")

    index_doc = json.loads(index_blob)

    def blob_reader(digest: str) -> bytes:
        data = blobs.get(digest)
        if data is None:
            raise ArchiveError(f"archive missing blob {digest}")
        return data

    bundle = Bundle.from_index(index_doc, blob_reader=blob_reader)
    ref = descriptor.get("annotations", {}).get(REF_ANNOTATION)
    return ImportedBundle(bundle=bundle, ref=ref)
