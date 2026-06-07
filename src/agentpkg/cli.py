"""Command-line interface for the Agent Packager.

Mirrors the ergonomics of common artifact tools (docker/oras): build an
immutable bundle from a project, store it under a ``name:tag``, inspect or
verify it, and move it around as a portable archive.

Examples::

    agentpkg build ./my-agent --tag research-agent:v1.0.0
    agentpkg ls
    agentpkg inspect research-agent:v1.0.0 --files
    agentpkg verify research-agent:v1.0.0
    agentpkg diff research-agent:v1.0.0 research-agent:v2.0.0
    agentpkg save research-agent:v1.0.0 --output research-agent.tar
    agentpkg load research-agent.tar
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import archive as archive_mod
from . import bundle as bundle_mod
from .diff import diff_bundles
from .digest import short
from .errors import PackagerError
from .store import DEFAULT_STORE_DIR, BundleStore


def _store(args: argparse.Namespace) -> BundleStore:
    return BundleStore(getattr(args, "store", None) or DEFAULT_STORE_DIR)


def _print_manifest(b: bundle_mod.Bundle) -> None:
    m = b.manifest
    print(f"digest:      {b.digest}")
    print(f"name:        {m.name}")
    print(f"version:     {m.version}")
    print(f"entrypoint:  {m.entrypoint}")
    print(f"runtime:     {m.runtime}")
    print(f"model:       {m.model.provider}/{m.model.model}")
    if m.description:
        print(f"description: {m.description}")
    if m.tools:
        scopes = sorted({s for t in m.tools for s in t.scopes})
        print(f"tools:       {len(m.tools)} ({', '.join(t.name for t in m.tools)})")
        if scopes:
            print(f"scopes:      {', '.join(scopes)}")
    print(f"files:       {len(b.entries)} ({b.size} bytes)")


def _cmd_build(args: argparse.Namespace) -> int:
    b = bundle_mod.build(args.project_dir, manifest_file=args.manifest, lock_file=args.lock)
    store = _store(args)
    store.save(b, ref=args.tag)
    print(f"built {short(b.digest)}")
    _print_manifest(b)
    if args.tag:
        print(f"tagged:      {args.tag}")
    if args.output:
        archive_mod.export_bundle(b, args.output, ref=args.tag)
        print(f"exported:    {args.output}")
    return 0


def _cmd_inspect(args: argparse.Namespace) -> int:
    b = _store(args).load(args.ref)
    if args.json:
        print(json.dumps(b.index, indent=2))
        return 0
    _print_manifest(b)
    if args.files:
        print("\nfiles:")
        for e in b.entries:
            print(f"  {short(e.digest):<22} {e.size:>9}  {e.path}")
    return 0


def _cmd_ls(args: argparse.Namespace) -> int:
    store = _store(args)
    tags = store.list_tags()
    bundles = store.list_bundles()
    if not bundles:
        print("no bundles in store")
        return 0
    by_digest: dict[str, list[str]] = {}
    for ref, digest in tags.items():
        by_digest.setdefault(digest, []).append(ref)
    print(f"{'REFERENCE':<32} {'DIGEST':<22}")
    for digest in bundles:
        refs = by_digest.get(digest) or ["<untagged>"]
        for ref in sorted(refs):
            print(f"{ref:<32} {short(digest):<22}")
    return 0


def _cmd_tag(args: argparse.Namespace) -> int:
    store = _store(args)
    digest = store.resolve(args.source)
    store.tag(digest, args.target)
    print(f"{args.target} -> {short(digest)}")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    b = _store(args).load(args.ref)
    b.verify()
    print(f"ok: {args.ref} verified ({short(b.digest)})")
    return 0


def _cmd_save(args: argparse.Namespace) -> int:
    store = _store(args)
    b = store.load(args.ref)
    archive_mod.export_bundle(b, args.output, ref=args.ref)
    print(f"saved {short(b.digest)} -> {args.output}")
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    store = _store(args)
    left = store.load(args.left)
    right = store.load(args.right)
    d = diff_bundles(left, right)
    if args.json:
        print(json.dumps(d.to_dict(), indent=2, default=str))
        return 0
    print(f"- {args.left:<28} {short(d.left)}")
    print(f"+ {args.right:<28} {short(d.right)}")
    if d.identical:
        print("\nbundles are identical")
        return 0
    if d.files:
        print("\nfiles:")
        symbol = {"added": "+", "removed": "-", "modified": "~"}
        for f in d.files:
            print(f"  {symbol.get(f.change, '?')} {f.path}")
    if d.manifest:
        print("\nmanifest:")
        for m in d.manifest:
            before = "<unset>" if m.before is None else json.dumps(m.before, default=str)
            after = "<unset>" if m.after is None else json.dumps(m.after, default=str)
            print(f"  {m.path}: {before} -> {after}")
    return 0


def _cmd_load(args: argparse.Namespace) -> int:
    imported = archive_mod.import_bundle(args.archive)
    imported.bundle.verify()
    store = _store(args)
    ref = args.tag or imported.ref
    store.save(imported.bundle, ref=ref)
    print(f"loaded {short(imported.bundle.digest)}")
    if ref:
        print(f"tagged: {ref}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentpkg",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--store", help=f"bundle store directory (default {DEFAULT_STORE_DIR})")

    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", parents=[common], help="build a bundle from a project")
    p_build.add_argument("project_dir")
    p_build.add_argument("--tag", help="tag the result, e.g. research-agent:v1.0.0")
    p_build.add_argument(
        "--manifest", help="manifest filename (default agentpkg.yaml/agentpkg.json)"
    )
    p_build.add_argument("--lock", help="lock filename (default requirements.lock)")
    p_build.add_argument("--output", help="also export the bundle to this .tar archive")
    p_build.set_defaults(func=_cmd_build)

    p_inspect = sub.add_parser("inspect", parents=[common], help="show a bundle's manifest")
    p_inspect.add_argument("ref")
    p_inspect.add_argument("--files", action="store_true", help="list every file + digest")
    p_inspect.add_argument("--json", action="store_true", help="dump the raw bundle index")
    p_inspect.set_defaults(func=_cmd_inspect)

    sub.add_parser("ls", parents=[common], help="list bundles and tags").set_defaults(
        func=_cmd_ls
    )

    p_tag = sub.add_parser("tag", parents=[common], help="point a new tag at a bundle")
    p_tag.add_argument("source", help="existing ref (name:tag or name@sha256:...)")
    p_tag.add_argument("target", help="new name:tag")
    p_tag.set_defaults(func=_cmd_tag)

    p_verify = sub.add_parser("verify", parents=[common], help="recompute + check integrity")
    p_verify.add_argument("ref")
    p_verify.set_defaults(func=_cmd_verify)

    p_diff = sub.add_parser(
        "diff",
        parents=[common],
        help="show what changed between two bundles (files + manifest fields)",
    )
    p_diff.add_argument("left", help="the older/base ref")
    p_diff.add_argument("right", help="the newer ref")
    p_diff.add_argument("--json", action="store_true", help="print the diff as JSON")
    p_diff.set_defaults(func=_cmd_diff)

    p_save = sub.add_parser("save", parents=[common], help="export a bundle to a .tar archive")
    p_save.add_argument("ref")
    p_save.add_argument("--output", required=True, help="destination .tar path")
    p_save.set_defaults(func=_cmd_save)

    p_load = sub.add_parser("load", parents=[common], help="import a bundle from a .tar archive")
    p_load.add_argument("archive")
    p_load.add_argument("--tag", help="override the tag recorded in the archive")
    p_load.set_defaults(func=_cmd_load)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result: Any = args.func(args)
        return int(result)
    except PackagerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
