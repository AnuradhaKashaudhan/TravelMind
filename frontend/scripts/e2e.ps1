$ErrorActionPreference = "Stop"

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $repoRoot
$env:USE_FAKE_PROVIDERS = "true"
try {
  docker compose up -d
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
}
finally {
  Remove-Item Env:USE_FAKE_PROVIDERS -ErrorAction SilentlyContinue
  Pop-Location
}

Push-Location (Join-Path $repoRoot "frontend")
try {
  npm run test:e2e
  exit $LASTEXITCODE
}
finally {
  Pop-Location
}
