# Security Policy — OncoLab Studio: Cell Cycle & Apoptosis Profiler

## Local-First Enterprise Security Posture

- **Localhost Binding Only**: The backend server binds strictly to `127.0.0.1` by default (`ONCOLAB_HOST=127.0.0.1`).
- **Origin Header Enforcement**: HTTP middleware rejects any request carrying a non-localhost `Origin` header with `HTTP 403 Forbidden`.
- **Safe Filesystem Access**: All storage paths are validated via `backend.core.config.validate_safe_path` to prevent path traversal outside configured storage directories.
- **No Cloud Telemetry or External AI**: Zero analytics, zero update pings, zero external CDN fetches at runtime, and zero external AI API calls.
- **No Hard-Coded Credentials**: No tokens, passwords, or API keys exist anywhere in the repository.
- **Immutable Experimental Data**: Raw source TXT/CSV/Excel/Parquet files are archived read-only with SHA-256 checksums and are never modified in place.
- **Confidential Data Exclusion**: `.gitignore` excludes local SQLite databases, Parquet caches, raw microscopy exports, Excel workbooks, logs, and `.env` files so confidential research data is never committed accidentally.

## Vulnerability Management & Dependency Locking

- Python dependencies are pinned in `uv.lock`.
- Frontend dependencies are pinned in `frontend/package-lock.json`.
- GitHub Actions runs automated linting, testing, and `pip-audit` dependency checks.
- Generate a CycloneDX SBOM locally at any time using `uv run pip-audit --format cyclonedx-json` (or `cyclonedx-py`).

## Licensing Notice

No open-source license has been selected or applied without explicit enterprise authorization. Treat this repository as internal evaluation software until authorized licensing is finalized.
