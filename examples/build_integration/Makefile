# Build-system integration for an Agent Bundle.
#
#   make bundle   # build → verify → export an immutable, content-addressed bundle
#   make clean    # remove the local store and archive
#
# Override any variable, e.g.:  make bundle REF=research-agent:v2.0.0

AGENT   ?= ../research_agent
REF     ?= research-agent:v1.0.0
STORE   ?= .agentpkg/store
ARCHIVE ?= dist/research-agent.tar

.PHONY: bundle clean

bundle:           ## build, verify, and export the bundle
	agentpkg build $(AGENT) --tag $(REF) --store $(STORE) --output $(ARCHIVE)
	agentpkg verify $(REF) --store $(STORE)
	@echo "bundle ready: $(ARCHIVE)"

clean:            ## remove generated artifacts
	rm -rf $(STORE) dist
