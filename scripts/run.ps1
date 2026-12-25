#!/usr/bin/env pwsh
param(
    [string]$Transport = "stdio",
    [int]$Port
)
$ErrorActionPreference = "Stop"
# Usage: scripts\run.ps1            # stdio
#        scripts\run.ps1 http       # http on MCP_HTTP_PORT (default 8765)
#        scripts\run.ps1 http 9000  # http on that port
if ($Transport -eq "http") {
    $portArgs = @(if ($Port) { "--port", $Port })
    uv run checkpoint-harmony-mcp --transport http @portArgs
} else {
    uv run checkpoint-harmony-mcp
}
