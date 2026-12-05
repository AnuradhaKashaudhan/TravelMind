$ErrorActionPreference = "Stop"
$compose = @("-f", "docker-compose.prod.yml")
$previousComposeProjectName = $env:COMPOSE_PROJECT_NAME
$env:COMPOSE_PROJECT_NAME = "travelmind-smoke-$PID"
$bytes = New-Object byte[] 48
[System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
$ephemeralSecret = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
$env:JWT_SECRET = $ephemeralSecret
$env:POSTGRES_PASSWORD = $ephemeralSecret
$env:DB_URL = "postgresql+asyncpg://travelmind:$($env:POSTGRES_PASSWORD)@postgres:5432/travelmind"
$env:REDIS_PASSWORD = $ephemeralSecret
$env:REDIS_URL = "redis://:$($env:REDIS_PASSWORD)@redis:6379/0"
$env:CORS_ORIGINS = "https://localhost"
$env:ENVIRONMENT = "staging"
$env:USE_FAKE_PROVIDERS = "true"
$env:LLM_PROVIDER = "fake"
$env:GEMINI_API_KEY = ""
$env:OPENAI_API_KEY = ""
$env:GOOGLE_MAPS_API_KEY = ""
$env:WEATHER_API_KEY = ""
$env:DOCS_ENABLED = "false"
$env:NEXT_PUBLIC_API_URL = "https://localhost"

try {
    & docker compose @compose up --build -d
    if ($LASTEXITCODE -ne 0) { throw "Production Compose stack did not start" }
    & docker compose @compose exec -T backend python scripts/smoke_prod.py
    if ($LASTEXITCODE -ne 0) { throw "Production smoke checks failed" }
}
finally {
    & docker compose @compose down --remove-orphans
    if ($LASTEXITCODE -ne 0) { throw "Production Compose teardown failed" }
    Remove-Item Env:JWT_SECRET, Env:POSTGRES_PASSWORD, Env:REDIS_PASSWORD, Env:DB_URL, Env:REDIS_URL `
        , Env:CORS_ORIGINS, Env:ENVIRONMENT, Env:USE_FAKE_PROVIDERS, Env:LLM_PROVIDER `
        , Env:GEMINI_API_KEY, Env:OPENAI_API_KEY, Env:GOOGLE_MAPS_API_KEY, Env:WEATHER_API_KEY `
        , Env:DOCS_ENABLED, Env:NEXT_PUBLIC_API_URL -ErrorAction SilentlyContinue
    if ($null -eq $previousComposeProjectName) {
        Remove-Item Env:COMPOSE_PROJECT_NAME -ErrorAction SilentlyContinue
    } else {
        $env:COMPOSE_PROJECT_NAME = $previousComposeProjectName
    }
}
