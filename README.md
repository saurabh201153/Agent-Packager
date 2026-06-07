# Agent Packager

**Build immutable, content-addressed Agent Bundles for any agent runtime.**

Production agents drift: code lives in Git, prompts in a hub, model config in
env vars, and dependencies wherever `pip` last resolved them. Six months later
nobody can reproduce what an agent actually did. The Agent Packager fixes this
by capturing all of it into one **Agent Bundle** — an immutable artifact whose
*identity is its content*:

- **Content-addressed identity** — a bundle's id is the SHA-256 of its
  contents (`agent@sha256:7f3a9b...`). Same inputs, same digest, on any machine,
  forever. Runs pin to a digest and replay byte-for-byte.
- **Atomic coupling** — code, prompts, model config, tools (with permission
  scopes), and a pinned dependency lock travel together as one versioned unit.
- **Integrity by construction** — every file is hashed into a sorted index; the
  index's digest *is* the bundle's identity. Tampering with any byte is caught
  by `verify`.
- **OCI-shaped** — bundles store and move like container images: a local
  content store today, OCI registries (GHCR/ECR/Artifactory) next, with the
  same `save`/`load`/`resolve`/`tag` surface.
- **Zero hard dependencies** — the core is stdlib-only (YAML manifests are an
  optional extra).

> Status: **v0.1 / pre-MVP.** Apache-2.0. Implements §5 (*Agent Bundle: The
> Versioning Model*) of [`agent-runtime-plan.md`](../agent-runtime-plan.md). The
> bundle is a standalone, executor-agnostic artifact — any agent runtime can
> consume it.

## Install

The project lives in the `Agent-Packager/` directory — install from there:

```bash
cd "Agent-Packager"
pip install -e ".[dev]"        # stdlib-only core
pip install -e ".[dev,yaml]"   # add YAML manifest support (PyYAML)
```

Python 3.10+.

## The bundle layout

A built bundle is the immutable artifact the runtime executes:

```
agent-bundle/
├── manifest.json        # behavioral core only (model, prompts, tools, ...); hashed
├── code/                # user Python code
├── prompts/             # extracted prompt templates
├── tools.json           # tool signatures + permission scopes
├── requirements.lock    # exact, pinned dependency versions
└── sbom.json            # CycloneDX software bill of materials
```

Identity = `sha256(sorted index of every behavioral file's content digest)`.

Non-behavioral metadata — `name`, `version`, `description`, `labels` — is
recorded as **annotations** in the bundle index, *not* in `manifest.json`, and is
deliberately **excluded from the digest**. Renaming an agent or editing its
description does not change its identity; only behavior does (this is what makes
"the digest changes only when behavior changes" literally true).

| Layer | Form | Use |
|---|---|---|
| Digest (immutable) | `research-agent@sha256:7f3a9b...` | what runs pin to |
| Tag (mutable pointer) | `research-agent:v1.2.3` | human-friendly deploy ref |

## How it helps

Today an agent's "version" is smeared across four+ systems that drift
independently — so six months later nobody can prove what actually ran. The
packager collapses all of it into **one hash that is a behavioral fingerprint**:
change anything that affects what the LLM does, and the digest changes.

```mermaid
flowchart LR
    subgraph Before["Today — drift across systems"]
        g["Git<br/>code"]
        p["Prompt hub<br/>prompts"]
        e["Env / config<br/>model + temperature"]
        l["Lockfile<br/>deps"]
        t["nowhere<br/>tool scopes"]
    end
    Before -->|"agentpkg build"| D["research-agent@sha256:7f3a9b…<br/><b>one immutable identity</b>"]
```

A Docker image digest changes for behavior-irrelevant reasons (a base-image
patch) and is blind to runtime config (temperature from an env var). The bundle
digest changes **only** when behavior inputs change — so nothing changes
silently. Those inputs can either be *declared* up front (`build`) or *captured*
from what actually ran (`record`, below).

### Where it sits in the lifecycle

It's a **build-time** tool (the `docker build` of agents): it manufactures the
immutable unit, then gets out of the way. The runtime consumes it later.

```mermaid
flowchart LR
    A["Author<br/>code + agentpkg.yaml<br/>+ prompts + lock"]
    B["CI / build<br/><b>agentpkg build · verify · save</b>"]
    R["Artifact store / OCI registry<br/>bundle@sha256"]
    D["Deploy / runtime<br/>pull by digest → durable run"]
    P["Replay · audit<br/>run pinned to digest"]
    A --> B --> R --> D --> P
```

| Use case | How the bundle helps |
|---|---|
| **Reproduce a past run** | the run is pinned to a digest; rebuild that exact behavior byte-for-byte |
| **Audit / compliance** (EU AI Act) | inspect model, params, prompts, and tool scopes *without running the agent* |
| **Safe rollback** | re-tag a previous digest; it is guaranteed identical to what ran before |
| **Promote an experiment** | freeze a good runtime-tuned config into a new immutable version |
| **Tamper detection** | `verify` re-derives every digest; corruption changes identity and is caught |

## Authoring a bundle

Drop an `agentpkg.yaml` (or `agentpkg.json`) beside your code — the filename is
namespaced to the tool so it won't collide with the many unrelated `agent.yaml`
files teams already have:

```yaml
schemaVersion: 1
name: research-agent
version: 1.0.0
entrypoint: agent:research_agent     # module:attribute the runtime imports
model:
  provider: openai
  model: gpt-4o
  parameters:                        # part of the hash → temp change = new version
    temperature: 0
    max_tokens: 1024
prompts:
  - prompts/system.txt
tools:
  - name: web_search
    signature: "(q: str) -> list"
    scopes: [http:read]              # governed capability, also hashed
```

JSON works too (`agentpkg.json`). A complete, buildable example lives in
[`examples/research_agent/`](examples/research_agent/).

### Capturing config from Helm (instead of restating it)

Teams already keep config in a Helm chart and shouldn't have to copy behavioral
fields into `agentpkg.yaml` by hand — that creates two sources of truth that
drift. Instead, a `sources:` block lets the manifest **capture** those fields
from the files where they already live, so each value is authored once and still
folded into the digest:

```yaml
# read as  <manifest field to fill>: <path within that file>
sources:
  helm/values-prod.yaml:
    model.provider:               agent.model.provider
    model.model:                  agent.model.name
    model.parameters.temperature: agent.model.temperature
    model.parameters.max_tokens:  agent.model.maxTokens
```

Infra config (replicas, resources, secrets) stays in Helm and is ignored; only
the declared behavioral fields are captured and hashed. Capture the **rendered**
output (`helm template`), not a raw chart default, and keep paths inside the
project root so the build stays reproducible. A full walk-through —
values file, integration steps, and trade-offs — lives in
[`examples/helm_capture/`](examples/helm_capture/).

> The `sources:` capture block is a **proposed** capability (see Roadmap); it is
> not implemented yet. Author config inline (as in `examples/research_agent/`)
> to build today.

## Quickstart (CLI)

```bash
# build an immutable bundle and tag it
agentpkg build ./examples/research_agent --tag research-agent:v1.0.0

# list what's in the local store
agentpkg ls

# inspect the manifest and every content-addressed file
agentpkg inspect research-agent:v1.0.0 --files

# re-derive every digest and check integrity
agentpkg verify research-agent:v1.0.0

# move it as a portable, self-verifying OCI-style archive
agentpkg save research-agent:v1.0.0 --output research-agent.tar
agentpkg load research-agent.tar          # import elsewhere
```

## Quickstart (Python)

```python
from agentpkg import build, BundleStore

bundle = build("./examples/research_agent")
print(bundle.digest)                       # sha256:7f3a9b...
bundle.verify()                            # raises DigestMismatch on tampering

store = BundleStore()
store.save(bundle, ref="research-agent:v1.0.0")

same = store.load("research-agent:v1.0.0")
assert same.digest == bundle.digest
```

### Recording what actually ran (`record`)

`build` freezes what's *declared* on disk. `record` is the mirror image: it
builds the **same content-addressed digest** from already-resolved, in-memory
inputs — the model/params/prompts/tools/code/deps a runtime *actually used*. It
is the packager-side primitive for runtime capture, and stays fully decoupled
(it imports no runtime):

```python
from agentpkg import AgentManifest, record

bundle = record(
    AgentManifest.from_obj(resolved_manifest),   # what really ran (e.g. temp from Helm)
    code={"code/agent.py": code_bytes},
    prompts={"prompts/system.txt": prompt_bytes},
    lock="openai==1.40.0\nhttpx==0.27.0\n",
)
print(bundle.digest)        # identical to build() for identical behavioral inputs
```

Same behavioral inputs → same digest, whether they came from a project directory
(`build`) or a live run (`record`).

## Integrating into your build & deploy

`agentpkg` is a single CLI with predictable exit codes (`0` ok, `1` on a
packager error), so it drops into any pipeline. The pattern is always the same:
**build → verify → publish** in CI, then **pull by digest → run** at deploy.

A complete, runnable version of everything below — `Makefile`, `build.sh` /
`build.ps1`, and GitHub Actions + GitLab CI pipelines — lives in
[`examples/build_integration/`](examples/build_integration/).

### Helm-based teams (capture, don't duplicate)

If behavioral config lives in a Helm chart, render it first and let the build
capture the resolved values — so the same value is never typed twice (see the
[`sources:` block](#capturing-config-from-helm-instead-of-restating-it) and the
[`examples/helm_capture/`](examples/helm_capture/) walk-through):

```bash
# render what ACTUALLY deploys (values files + --set + parent charts merged),
# not a raw default — otherwise the digest can be confidently wrong
helm template . -f values-prod.yaml > helm/values-prod.yaml

agentpkg build . --tag research-agent:${VERSION}     # captures + hashes the values
agentpkg verify research-agent:${VERSION}            # integrity gate before deploy
```

**Why teams adopt this rather than moving config:**

- **No double-entry** — behavioral config stays in the Helm chart they already
  maintain; the manifest references it instead of copying it.
- **Single source of truth** — the bundle is *derived* from Helm, so the two
  can't silently disagree.
- **Truthful digest** — captured values are hashed, so a temperature/model
  change in Helm still changes the bundle id and shows up in `diff`.
- **No workflow migration** — drop a `sources:` block in and keep shipping with
  Helm; infra config (replicas, resources, secrets) stays exactly where it is.

### GitHub Actions

```yaml
name: package-agent
on:
  push:
    tags: ["v*"]            # build a bundle on every release tag
jobs:
  bundle:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install agent-packager
      - name: Build, verify, export
        run: |
          agentpkg build . --tag research-agent:${GITHUB_REF_NAME} --output bundle.tar
          agentpkg verify research-agent:${GITHUB_REF_NAME}
      - uses: actions/upload-artifact@v4
        with: { name: agent-bundle, path: bundle.tar }
```

### GitLab CI

```yaml
package-agent:
  image: python:3.12
  rules:
    - if: $CI_COMMIT_TAG
  script:
    - pip install agent-packager
    - agentpkg build . --tag research-agent:$CI_COMMIT_TAG --output bundle.tar
    - agentpkg verify research-agent:$CI_COMMIT_TAG
  artifacts:
    paths: [bundle.tar]
```

### Makefile

```makefile
TAG ?= research-agent:dev

.PHONY: bundle
bundle:                       ## build + verify an agent bundle
	agentpkg build . --tag $(TAG) --output bundle.tar
	agentpkg verify $(TAG)
```

### Deploy-time role

*Executing* a bundle is the job of whatever agent runtime / executor you use —
that is out of scope for the packager. What the packager contributes at deploy
time is an **integrity gate**: import the published artifact and re-verify its
digest before anything runs, so a corrupted or tampered bundle fails the deploy
instead of executing.

```bash
agentpkg load bundle.tar               # import the published artifact
agentpkg verify research-agent:v1.0.0  # exit 1 if any byte changed → blocks deploy
# hand the verified bundle off to your executor to run
```

Baking it into a deploy image is just `pip install agent-packager` plus the two
commands above; the bundle then sits in the local store for your executor to
resolve by digest.

## Diffing two bundles

A digest is one-way — you can't decode `sha256:...` back into source. You don't
need to: the content each digest points to is stored, so two versions can be
compared directly. The digest tells you *that* they differ; `diff` tells you
*what*, at the file and manifest-field level.

```bash
agentpkg diff research-agent:v1.0.0 research-agent:v2.0.0
```

```
- research-agent:v1.0.0         sha256:dd0a8d75c330
+ research-agent:v2.0.0         sha256:91c3b9f9ed7a

files:
  ~ manifest.json

manifest:
  model.parameters.temperature: 0 -> 0.7
```

Or programmatically:

```python
from agentpkg import BundleStore, diff_bundles

store = BundleStore()
d = diff_bundles(store.load("research-agent:v1.0.0"),
                 store.load("research-agent:v2.0.0"))
d.identical        # False
d.manifest         # (FieldDelta(path="model.parameters.temperature", before=0, after=0.7),)
d.to_dict()        # JSON-serializable, e.g. for a PR comment or changelog
```

## Architecture

```
project dir (agentpkg.yaml + code/ + prompts/ + requirements.lock)
      │  build()  (or record() from resolved, in-memory values)
      ▼
  AgentManifest ──► behavioral manifest.json + tools.json + sbom.json
      │              (+ non-hashed annotations: name/version/description/labels)
      │
      ▼
  Bundle ──────────► sorted file index ──► sha256 digest = identity
      │  save()                              │ verify()
      ▼                                       ▼
  BundleStore (CAS blobs + tag pointers) ── DigestMismatch on corruption
      │  export_bundle()
      ▼
  portable .tar (OCI image layout)
```

| Module | Responsibility |
|---|---|
| `agentpkg.manifest` | Typed `AgentManifest`/`ModelConfig`/`ToolSpec`, validation, JSON/YAML load |
| `agentpkg.digest` | Canonical JSON + SHA-256 content addressing |
| `agentpkg.bundle` | Bundle assembly, file index, identity, `verify()` |
| `agentpkg.sbom` | `requirements.lock` normalization + CycloneDX SBOM |
| `agentpkg.reference` | Parse `name:tag` and `name@sha256:...` |
| `agentpkg.store` | Local content-addressed store + mutable tag pointers |
| `agentpkg.archive` | Deterministic OCI-style `.tar` export/import |
| `agentpkg.diff` | `diff_bundles` — file-level + manifest-field diff of two bundles |
| `agentpkg.cli` | `build` / `inspect` / `ls` / `tag` / `verify` / `diff` / `save` / `load` |

## Why this is defensible

The bundle enforces **atomic coupling** of code, prompts, model config, deps,
and tools — what today lives across four separately-versioned systems. It turns
reproducibility from a *team discipline* into a *system property*: if the digest
matches, the agent is, byte-for-byte, the one that ran.

## Develop

```bash
pytest            # test suite
ruff check .      # lint
mypy              # type-check
```

## Roadmap

- **Config capture (`sources:`)** — the runtime-capture primitive
  [`record()`](#recording-what-actually-ran-record) already builds a digest from
  resolved, in-memory values. Still ahead: a declarative `sources:` block that
  auto-resolves behavioral fields from rendered Helm values / config files, with
  a warning when behaviorally-relevant keys go uncaptured. See
  [`examples/helm_capture/`](examples/helm_capture/).
- Push/pull to real OCI registries (GHCR/ECR/Artifactory) behind the same store
  surface — bundles as standard OCI artifacts.
- Bundle signing (cosign) and attestation.
- Tool-signature extraction directly from decorated `@tool` functions.
- Dependency-lock generation (resolve + pin) rather than copy-only.
