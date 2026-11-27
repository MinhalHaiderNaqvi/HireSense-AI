# HireSense AI 2.1 — Release notes

## Security and operations
- Production configuration now rejects default/short JWT secrets, wildcard CORS, and SQLite.
- Disabled users are denied when validating JWT access tokens.
- Candidate registration requires a 10-character minimum password; admin setup requires 12.
- Resume upload now checks the file extension, PDF signature / DOCX package structure, and configurable upload size.
- Verified recruiter profile is required to create or update jobs; new jobs enter `pending` moderation until an admin approves them.
- Security response headers and database readiness endpoint added; API docs are disabled in production mode.
- Docker image runs as a non-root user and includes a health check; Compose binds web to localhost for reverse-proxy deployment.

## AI transparency
- Clarified hybrid matching explanation for optional embedding mode.
- Added AI model card describing current heuristics, TF-IDF fallback, optional sentence embeddings, limitations, and human oversight.

## Quality and documentation
- Added unit tests for skills extraction, ATS breakdown, match score bounds, and mock interview feedback.
- Added deployment and security guides.
- Added optional `requirements-ai.txt` for Sentence Transformers.

## Existing project compatibility
- Existing API paths and database entities are retained. Additive SQLite migration remains in place. Back up the database before replacing files and test migration on a copy first.

## Not included / requires external operational setup
- Managed email delivery, password-reset/email-verification flows, malware scanning, object storage, OCR, distributed rate limiting, and production monitoring are not implemented as active services. Configure these before public employment-platform launch.
