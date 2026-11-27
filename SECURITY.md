# Security and privacy notes

## Required before public launch
- Set `APP_ENV=production`, a unique `SECRET_KEY` of at least 32 characters, PostgreSQL `DATABASE_URL`, and explicit trusted `CORS_ORIGINS`.
- Terminate TLS at a trusted reverse proxy/load balancer. Do not expose the development server directly to the public internet.
- Use unique admin credentials and provision administrators only with `scripts_create_admin.py`.
- Keep `.env`, database files, backups, and resume files out of source control. Restrict access to resume data and define a retention/deletion policy.
- Configure database backups, monitoring, dependency patching, malware scanning, and rate limiting at the reverse proxy/API gateway.
- Restrict recruiter access to their own job applicants. The API enforces ownership checks; verify them in regression tests after changes.

## Implemented safeguards
- JWT authentication and role-based API dependencies.
- Disabled accounts are rejected when validating bearer tokens.
- Password minimum length is 10 characters at registration; admin provisioning requires 12.
- Resume upload size limit, extension allowlist, PDF signature validation, and DOCX ZIP-content validation.
- Resume records are scoped to their owner for candidate-facing operations.
- Recruiter job publishing requires verified recruiter profile; newly created jobs require admin moderation.
- Production configuration refuses development secret keys, wildcard CORS, and SQLite.
- Basic browser security headers are set by the application.

## Known operational controls to add for a real public service
- Rate limiting / bot protection for authentication and upload endpoints.
- Email verification and password reset with single-use expiring tokens.
- Antivirus/sandbox scanning for uploaded documents.
- Private object storage with encryption-at-rest, signed access, and automated deletion.
- Formal privacy notice, consent, access/deletion request workflows, and incident response process.

AI-generated scores are estimates for decision support. They must not be used as the sole basis for hiring, rejection, or any employment decision. Human review is required; do not infer protected characteristics.
