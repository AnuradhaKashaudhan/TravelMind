# Security

## Threat model

TravelMind handles account credentials, trip details, preference memories,
provider credentials, and AI-generated research. The main risks are account
takeover, cross-user data exposure, unsafe trip mutations, prompt injection in
retrieved content, leaked provider credentials, malicious URLs, and denial of
service through oversized or expensive planning requests.

The current deployment assumes a trusted private network between the backend,
PostgreSQL, and Redis. The reverse proxy is the only internet-facing service.
Operators must protect the host, TLS private keys, environment files, backups,
and container-runtime access.

## Controls

- Passwords use Argon2id. Access tokens are short-lived JWTs; refresh tokens
  rotate and are revoked on logout.
- Trip/run/version/approval lookups use owner/editor/viewer checks and conceal
  inaccessible resources. Viewers are read-only; booking and payment require
  explicit approval.
- Login and planning endpoints use bounded rate limits. Request bodies have a
  configured byte limit. Background work, provider calls, and WebSocket queues
  have explicit limits/timeouts.
- CORS origins are explicit. WebSocket connections require an access token and
  an allowed Origin. API responses include request IDs, `nosniff`, frame
  protection, and referrer restrictions; production adds HSTS.
- Production startup rejects short/default JWT secrets, wildcard CORS,
  enabled docs, fake providers, and default database/Redis credentials.
- Logs are structured JSON and redact credential-like fields and query
  parameters. Never add authorization headers, tokens, prompts containing
  personal data, or provider request secrets to logs.
- Memory and tool output are untrusted context. Keep it bounded and do not let
  it override explicit user requirements. Only grounded places are represented
  as verified.
- The production Compose file runs application processes as non-root, removes
  Linux capabilities, uses read-only root filesystems where practical, and
  keeps provider secrets out of build arguments and image layers.
- `/metrics` is loopback-only and the production proxy returns 404 for it.

## Operator key rotation

1. Generate a new high-entropy JWT secret (at least 32 bytes) and update the
   deployment secret store. Existing access and refresh tokens will become
   invalid; schedule a re-login window.
2. Rotate provider keys in the provider console, update the secret store, then
   restart application containers. Do not pass keys as Docker build arguments.
3. Rotate PostgreSQL and Redis credentials, update their URLs and service
   configuration together, then restart services in a maintenance window.
4. Verify `/health`, `/ready`, authentication, and a fake-provider plan before
   enabling live planning again. Remove old keys from the provider and secret
   store.
5. If a key was committed or logged, treat it as compromised. Rotation does
   not erase Git history or backups; follow the repository's incident process.

## Responsible-use notes

Transport/accommodation prices and ungrounded data may be estimates. Users must
confirm current conditions and accessibility with providers. Do not use
TravelMind for emergency, medical, immigration, financial, or guaranteed
booking advice. A human must approve every booking/payment action.

## Reporting

Report suspected vulnerabilities privately to the repository maintainers. Do
not include live credentials or personal trip data in issue reports. Include a
reproduction that uses fake providers and synthetic accounts where possible.
