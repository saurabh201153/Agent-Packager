# Build-system integration example

A complete, runnable walk-through of wiring the Agent Packager into a real
build pipeline. It packages the sibling
[`../research_agent`](../research_agent) project, verifies it, exports a
portable archive, and shows how to diff two versions.

```
build (CI)                              inspect
──────────                              ───────
agentpkg build  ──► bundle@sha256       agentpkg diff v1 v2
agentpkg verify ──► integrity gate      → what changed (files + manifest)
agentpkg --output dist/*.tar
```

## Files

| File | Role |
|---|---|
| `Makefile` | `make bundle` / `make clean` |
| `build.sh` / `build.ps1` | the same build → verify → export, for any shell/CI |
| `ci/github-actions.yml` | GitHub Actions pipeline (build on release tags) |
| `ci/gitlab-ci.yml` | GitLab CI pipeline equivalent |

## Try it

From this directory (after `pip install -e "..[dev]"` at the package root):

```bash
# BUILD — what CI does: produce an immutable, verified, exported bundle
make bundle            # or: ./build.sh   (PowerShell: ./build.ps1)
```

### Diff two versions

A digest is one-way — you can't decode it back to source. You don't need to: the
bundles are stored, so you can diff them directly to see exactly what changed.

```bash
# v1 is already built above; now make a v2 with a different temperature
agentpkg build ../research_agent --tag research-agent:v2.0.0 --store .agentpkg/store
# (edit ../research_agent/agentpkg.json first, e.g. temperature 0 -> 0.7)

agentpkg diff research-agent:v1.0.0 research-agent:v2.0.0 --store .agentpkg/store
```

```
- research-agent:v1.0.0         sha256:dd0a8d75c330
+ research-agent:v2.0.0         sha256:91c3b9f9ed7a

files:
  ~ manifest.json

manifest:
  model.parameters.temperature: 0 -> 0.7
```

## How it maps to your stack

- **Build system** — `build.sh` / `Makefile` / the CI files drop straight into
  GitHub Actions, GitLab CI, Jenkins, or a `make` target. The job is always
  *build → verify → publish the `.tar`*.
- **Release review** — `agentpkg diff` answers "what actually changed between
  v1 and v2" at the file and manifest-field level — useful in PRs and change
  logs.
- **Deploy gate** — `agentpkg verify` returns non-zero on a corrupted bundle, so
  it doubles as a pre-deploy integrity check.
