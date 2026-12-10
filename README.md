# vACC Ukraine ATIS Generator

A standalone Flask application for VATSIM simulation. It provides dynamic ATIS, synthetic METAR generation, EuroScope integration, automatic runway/approach recommendations, and shared per-airport ATIS settings with an edit lease. Not for real-world flight operations. Weather is derived from model/forecast data.

## Setup

Use Python 3.12 or 3.13 and SQLite 3.37+ (STRICT tables). From the project directory:

```sh
python -m venv .venv
# Linux/macOS:
source .venv/bin/activate
# Windows PowerShell instead:
# .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` (PowerShell: `Copy-Item .env.example .env`). Obtain the populated `atis.sqlite` file from the maintainer separately and place it in `databases/atis.sqlite`. `databases/schema.sql` is only a schema, not airport/runway seed data. The application reads the database without modifying it. Do not commit the database or `.env`.

### Local development

Set `ALLOW_DIRECT_API=1`, `ATIS_PUBLIC_BASE_URL=http://127.0.0.1:25436` (or leave it blank for automatic URL selection), `MET_NORWAY_USER_AGENT` with real operator/contact information and `METEOSOURCE_API_KEY` with a valid key for the fallback service. Then:

```sh
python main.py
```

Open `http://127.0.0.1:25436/generate`. The original default port is 25436. Local direct mode binds to loopback unless explicitly overridden; never expose this mode to untrusted users. The Flask development server is for local testing, not a production deployment recommendation.

### Environment variables

| Variable | Purpose |
|---|---|
| `ORIGIN_SECRET` | Shared secret between the existing gateway and API; required by protected endpoints unless local direct mode is enabled. |
| `ALLOW_DIRECT_API` | `1` disables the origin check for local testing; default `0`. |
| `ATIS_PUBLIC_BASE_URL` | Public base URL for generated EuroScope links; if unset, uses the incoming request URL. |
| `ATIS_DATABASE_PATH` | Optional SQLite path; defaults to `databases/atis.sqlite` in the project directory. Relative overrides are resolved from the working directory. |
| `MET_NORWAY_USER_AGENT` | Identifiable MET Norway User-Agent including operator contact. |
| `METEOSOURCE_API_KEY` | Meteosource key for the original fallback flow. Required when an Open-Meteo code cannot be decoded. |
| `HOST`, `PORT` | Bind address and port for `python main.py`. Host defaults to `0.0.0.0` in normal mode and `127.0.0.1` in direct mode; port defaults to 25436. |
| `API_READ_LIMIT_PER_MINUTE`, `API_WRITE_LIMIT_PER_MINUTE` | Protected API request limits (defaults 120 read and 30 write per minute per IP). |
| `DISABLE_BACKGROUND_WEATHER` | `1` disables weather worker and memory monitor at import/startup (offline tests only). |
| `DISABLE_MEMORY_MONITOR` | `1` disables periodic memory diagnostics. |

### Application behavior

- Supported airports: UKBB, UKKK, UKLL, UKOO, UKHH, UKDD.
- MET Norway and Open-Meteo are the primary weather sources; Meteosource is used only when the Open-Meteo precipitation code is not decoded and is not one of 0–3. Weather refreshes at startup and at :00/:30 UTC. Failed refreshes retain the last successful cached snapshot; a cold cache may be unavailable. Configure the fallback key to retain the original behavior.
- The UI and EuroScope use the shared active airport configuration when available. Airport control leases and revision checks coordinate concurrent editing.
- Weather cache, previous rendered ATIS, active configuration, control leases and rate-limit counters are process-local memory. Restarting the process clears them. Independent worker processes/replicas do not share these values. Keep this in mind when deciding on the server architecture.

### Integration notes for the portal developer

This repository preserves the original API access model: protected API routes expect `X-ATIS-Origin-Key` matching `ORIGIN_SECRET`. The existing gateway is responsible for inserting it and for providing trusted client IP headers. Do not expose the origin secret to browser code or allow untrusted clients to bypass the gateway. The public EuroScope endpoint (`/`), `/generate` and `/api/health` do not require this header. The API does not authenticate a controller's real identity; an edit lease only coordinates access. Portal authentication, authorization, CSRF protections where needed, reverse proxy, public hosting and deployment design are left to the portal developer. The original frame-denial header remains in place, and the frontend uses root-relative API URLs. Adapt those only if required by the chosen integration. No portal-specific auth headers, Docker configuration or Nginx setup are required by this code.

See [API.md](API.md) for endpoint details. The original multi-purpose Cloudflare Worker is not part of this repository. Use the portal's chosen gateway configuration, or adapt the existing ATIS-only proxy setup.

Before publishing: review staged files and scan for secrets; keep personal credentials, database, virtual environment and private Git history out of the repository. Verify data redistribution rights and licensing separately. For deployment, test the live weather providers, UI, control/heartbeat/update workflow and the actual EuroScope client in the chosen environment.
