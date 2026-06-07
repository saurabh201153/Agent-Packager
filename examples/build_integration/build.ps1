# Build + verify + export an Agent Bundle (Windows / PowerShell).
#   ./build.ps1 -Ref research-agent:v2.0.0
param(
    [string]$Agent   = "../research_agent",
    [string]$Ref     = "research-agent:v1.0.0",
    [string]$Store   = ".agentpkg/store",
    [string]$Archive = "dist/research-agent.tar"
)
$ErrorActionPreference = "Stop"

agentpkg build $Agent --tag $Ref --store $Store --output $Archive
agentpkg verify $Ref --store $Store

Write-Host "bundle ready: $Archive"
