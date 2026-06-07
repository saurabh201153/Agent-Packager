#!/usr/bin/env bash
# Build + verify + export an Agent Bundle. Drop this into any CI/build system.
set -euo pipefail

AGENT="${AGENT:-../research_agent}"
REF="${REF:-research-agent:v1.0.0}"
STORE="${STORE:-.agentpkg/store}"
ARCHIVE="${ARCHIVE:-dist/research-agent.tar}"

agentpkg build "$AGENT" --tag "$REF" --store "$STORE" --output "$ARCHIVE"
agentpkg verify "$REF" --store "$STORE"

echo "bundle ready: $ARCHIVE"
