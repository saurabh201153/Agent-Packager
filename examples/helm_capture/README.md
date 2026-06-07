# Capturing config from Helm (no double-entry)

Most teams already keep deployment config in a Helm chart and won't move it. So
instead of re-authoring the agent's behavioral config inside `agentpkg.yaml`,
this example **captures it from the Helm values** the platform team already
maintains. Each value is written **once** (in Helm) and still folded into the
bundle's content digest.

> **Status: partly available.** The declarative `sources:` block shown here
> (auto-resolving fields from a Helm file at build time) is not implemented yet
> — tracked in the root README's Roadmap. What *is* available today is the
> runtime-capture primitive `record()`, which builds the same content-addressed
> digest from already-resolved, in-memory values (see "Recording what actually
> ran" in the root README). The buildable inline example is
> [`../research_agent`](../research_agent). This folder shows the *intended*
> declarative Helm-capture workflow end to end.

## The idea

`agentpkg.yaml` keeps the agent's identity (name, entrypoint, prompts, tools)
but does **not** restate the model config. A `sources:` block points at the
fields in the rendered Helm values instead:

```yaml
# agentpkg.yaml — read as  <manifest field>: <path within that file>
sources:
  helm/values-prod.yaml:
    model.provider:               agent.model.provider
    model.model:                  agent.model.name
    model.parameters.temperature: agent.model.temperature
    model.parameters.max_tokens:  agent.model.maxTokens
```

```yaml
# helm/values-prod.yaml — the team's existing source of truth
replicaCount: 3                 # infra config — packager ignores it
resources: { limits: { cpu: "1", memory: 512Mi } }
agent:
  model:
    provider: openai            # behavioral config — captured into the bundle
    name: gpt-4o
    temperature: 0
    maxTokens: 1024
```

Infra config (`replicaCount`, `resources`) stays in Helm and is ignored. Only
the declared behavioral fields are captured and hashed.

## Files

| File | Role |
|---|---|
| `agentpkg.yaml` | Agent identity + a `sources:` block that captures model config from Helm |
| `helm/values-prod.yaml` | The (rendered) Helm values the team already maintains |
| `code/`, `prompts/`, `requirements.lock` | The usual bundle inputs |

## Integration steps

```bash
# 1. Render the chart so you capture what ACTUALLY deploys (not raw defaults).
#    Real charts merge values files + --set + parent charts; only the rendered
#    output is the truth.
helm template . -f values-prod.yaml > helm/values-prod.yaml

# 2. Build. The packager resolves every `sources:` reference against the
#    rendered file, folds the values into manifest.json, and hashes them.
agentpkg build . --tag research-agent:v1.0.0 --store .agentpkg/store

# 3. Verify integrity, then deploy by digest.
agentpkg verify research-agent:v1.0.0 --store .agentpkg/store
```

When someone bumps `agent.model.temperature` in `values-prod.yaml`, the next
build produces a new digest — and `agentpkg diff` shows the field-level change,
exactly as if it had been authored inline.

## Advantages

- **No double-entry.** Behavioral config is authored once, in the Helm chart you
  already maintain. `agentpkg.yaml` references it instead of copying it.
- **Single source of truth.** Helm stays the place teams edit config; the bundle
  is *derived* from it, so the two can never silently disagree.
- **Truthful digest.** Because the captured values are hashed, a temperature or
  model change in Helm still changes the bundle id — reproducibility and
  `diff`/audit keep working.
- **Meets teams where they are.** No workflow migration: drop a `sources:` block
  into the manifest and keep shipping with Helm.
- **Clean separation.** Infra config (replicas, resources, secrets) stays in
  Helm; only behavior-defining fields enter the bundle.

## Caveats (why this is a careful design, not a shortcut)

- **Capture the rendered output, not the raw chart.** A bare `values.yaml` is
  only defaults; `--set` flags and per-env values files override it. Hashing the
  raw file can make the digest *confidently wrong*. Always capture
  `helm template` output.
- **The selector can omit fields.** If a new override (e.g. `top_p`) is added to
  Helm but not to `sources:`, the digest won't move even though behavior changed.
  The intended packager guard is a warning when behaviorally-relevant keys in the
  resolved config are not captured — opt-in capture, loud omissions.
- **Paths must stay inside the project root.** No `../`, no absolute paths, so
  the build context is self-contained and reproducible on any machine/CI.
