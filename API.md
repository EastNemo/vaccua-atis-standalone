# ATIS HTTP endpoints

Base: configured ATIS hostname. Paths are preserved from the original application. JSON errors generally use `status` and `message`. The EuroScope root returns the original ATIS string (Flask default string response, `text/html; charset=utf-8`), including legacy error strings. The existing gateway injects `X-ATIS-Origin-Key` on protected API requests; do not put this secret in browser JS. No separate portal authorization header is required by the application. The gateway/portal developer decides how user access is controlled. Examples below are client-facing paths, not direct origin calls.

| Method | Path | Purpose |
|---|---|---|
| GET | `/generate` | Frontend |
| GET | `/?icao=UKBB&code=A` | EuroScope ATIS text |
| GET | `/api/health` | Liveness (not weather readiness) |
| GET | `/api/airports/UKBB/approaches/` | Operational data, runway recommendations, revision, shared config, control status |
| GET | `/api/atis-preview/?icao=UKBB&code=A` | JSON rendered ATIS (503 if weather warming) |
| POST | `/api/airports/UKBB/control/` | Acquire or renew ownership of edit lease |
| POST | `/api/airports/UKBB/control/heartbeat/` | Maintain lease |
| DELETE | `/api/airports/UKBB/control/` | Release lease |
| POST | `/api/airports/UKBB/active-atis/` | Set shared config |
| DELETE | `/api/airports/UKBB/active-atis/` | Clear shared config |

EuroScope template: `https://YOUR-HOST/?icao=$atisairport&code=$atiscode`. Root and preview accept optional `appr`, `rwy`, `rwycond`, `info`. Shared configuration takes precedence when present. Code must be A–Z. Supported approaches: `ils`, `vor`, `ndb`, `visual`, `parallel`; runway conditions `dry`, `wet`, `contaminated`; info max 500 chars. Actual runway/approach compatibility is checked by application logic.

## Access model

- Public: `GET /`, `GET /generate`, `GET /api/health`.
- Other listed endpoints use `worker_only`: missing or incorrect origin key returns HTTP 403; an unset `ORIGIN_SECRET` returns HTTP 503 (unless `ALLOW_DIRECT_API=1`, local testing only). Read/write rate limits default to 120/30 requests per minute per client IP; exceeding them returns HTTP 429 with `Retry-After`.
- Active-ATIS writes and release also require the appropriate airport control lease. The heartbeat sends its lease credentials in JSON. The lease is not user identity authentication.
- Request bodies are capped at 16 KiB. The original per-route parameter validation and revision handling are retained; clients should submit the documented JSON types.

## Lease and update sequence

1. Read airport state and `configuration_revision` (0 when absent).
2. POST to `/api/airports/UKBB/control/`, JSON `{"controller_id":"unique-session-id"}`. On success retain returned `lease_token` in that session. A different session trying to take a held lease receives 409.
3. For lease-owned state reads, active-ATIS writes and release, send `X-ATIS-Controller-ID: unique-session-id` and `X-ATIS-Control-Token: <lease_token>`. Keep lease token private. Heartbeat takes JSON `{"controller_id":"unique-session-id","lease_token":"<lease_token>","user_activity":true}`. Lease technical timeout 90 seconds; idle timeout 10 minutes. Send periodic heartbeats sooner, set `user_activity` true only on real interaction.
4. POST JSON to active-atis, including current revision. Example: `{"code":"A","runway":"36R","approach":"ils","runway_condition":"dry","info":"","expected_revision":0}`. Use returned revision in subsequent update. 409 indicates a revision or ownership conflict; reload server state rather than overwrite blindly.
5. DELETE active-atis with JSON `{"expected_revision":1}` to clear configuration while retaining lease. DELETE control with lease headers and no body to release.

JSON-bearing POST and DELETE requests use `Content-Type: application/json`. Access via HTTPS. No controller identity is asserted by a lease itself. `ALLOW_DIRECT_API=1` bypasses origin authentication only; the lease and rate limits still apply. Database does not persist these settings; restart resets leases and revision state.
