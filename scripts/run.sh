#!/usr/bin/env bash
set -euo pipefail
# Usage: scripts/run.sh            # stdio
#        scripts/run.sh http       # http on MCP_HTTP_PORT (default 8765)
#        scripts/run.sh http 9000  # http on that port
if [ "${1:-stdio}" = "http" ]; then
  exec uv run checkpoint-harmony-mcp --transport http ${2:+--port "$2"}
fi
exec uv run checkpoint-harmony-mcp
