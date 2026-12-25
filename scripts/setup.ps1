#!/usr/bin/env pwsh
$ErrorActionPreference = "Stop"
uv venv
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Setup complete. Copy .env.example to .env and fill in credentials."
