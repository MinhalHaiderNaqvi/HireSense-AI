# Deployment guide

## Local development (Windows PowerShell)

```powershell
py -3.13 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
# Paste the generated value into SECRET_KEY in .env
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000` and `/docs`. Create an administrator from a second terminal with `python scripts_create_admin.py`.

## Docker + PostgreSQL

1. Install Docker Desktop and start it.
2. Copy `.env.example` to `.env`.
3. Set `APP_ENV=production`, a strong `SECRET_KEY`, a strong `POSTGRES_PASSWORD`, and your real HTTPS frontend origin in `CORS_ORIGINS`.
4. The compose file supplies PostgreSQL `DATABASE_URL` to the web container. The production config rejects SQLite and wildcard CORS.
5. Run:

```bash
docker compose up --build -d
docker compose exec web python scripts_create_admin.py
docker compose logs -f web
```

6. Put the service behind HTTPS reverse proxy. Do not expose Postgres publicly. Back up the `postgres_data` volume and test restore procedures.

## Smoke checks

- `GET /health` should return status `ok`.
- `GET /docs` should load API documentation.
- Register candidate and recruiter test users; create admin out-of-band.
- Admin verifies recruiter; verified recruiter posts a job; admin approves it.
- Candidate uploads PDF/DOCX, saves job, applies, and tracks status.
- Recruiter reviews only their own applicants, schedules interview, and exports report.
- Verify disabled users cannot access protected APIs.

## Database note

The project currently uses lightweight additive SQLite migrations for the original starter database. For production PostgreSQL schema evolution and zero-downtime releases, adopt Alembic revisions before making further schema changes.
