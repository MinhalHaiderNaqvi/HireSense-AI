# HireSense AI 2.0 — Architecture

## 1. Presentation layer

A single responsive HTML/CSS/JavaScript frontend provides role-aware workspaces:

- Candidate: overview, job discovery/search, resume studio/version history, applications, saved jobs, profile, skill-gap analysis and interview practice.
- Recruiter: overview, job management, job creation, applicant pipeline, applicant screening/comparison, company profile and hiring analytics.
- Admin: platform overview, user management, recruiter verification, job moderation and audit log review.

The browser communicates with the backend through JSON REST APIs. JWT bearer tokens are held in browser local storage in this student-project implementation. For a public production deployment, prefer secure HttpOnly cookies and add CSRF protection.

## 2. API/application layer

FastAPI exposes `/api/*` routes. `get_current_user` validates the JWT and `require_role` enforces candidate/recruiter/admin access. Pydantic validates incoming payloads. API modules currently live in `app/api/routes.py` and can be split into routers as the codebase grows.

## 3. Domain/data layer

SQLAlchemy models:

- `User`, `CandidateProfile`, `RecruiterProfile`
- `Job`, `ResumeAnalysis`, `SavedJob`, `Application`
- `Interview`, `Notification`, `AuditLog`

SQLite is the default local database. PostgreSQL is configured for Docker. A small additive migration adds columns introduced after the starter release so an existing SQLite database can be reused. Back up the database before upgrading.

## 4. AI/NLP layer

`app/services/resume_ai.py` provides:

- PDF/DOCX text extraction
- Skill extraction from a transparent taxonomy
- ATS estimate with visible component breakdown (skills, section completeness, resume length and optional target-skill match)
- Hybrid role matching: TF-IDF similarity plus explicit skill overlap
- Optional sentence-transformer embedding similarity when explicitly enabled
- Rule-based skill-gap actions, resume-writing suggestions and interview practice feedback

The default implementation does not call a hosted LLM. Optional sentence-transformer mode requires installing `sentence-transformers` and downloading a model on first run. AI outputs are estimates; they must not automatically reject candidates or make final hiring decisions.

## 5. Workflow summary

1. Candidate/recruiter registers and signs in.
2. Candidate maintains profile and uploads one or more resume versions.
3. Resume analysis extracts skills and calculates an explainable ATS estimate.
4. Candidate searches jobs, saves roles, sees recommendations and applies using a selected resume.
5. Recruiter posts jobs, reviews applications sorted by match estimate, screens resumes, compares candidates and changes hiring stages.
6. Interview schedules and application-stage notifications are stored in the platform.
7. Admin verifies recruiter profiles, moderates jobs, manages accounts and reviews audit activity.

## 6. Trust, privacy and deployment

- Passwords are hashed; APIs are protected by JWT and role checks.
- Uploaded documents are parsed in memory; extracted text is stored for analysis. Add private object storage, malware scanning and retention/deletion policies before public launch.
- Avoid protected characteristics in ranking. Keep a human reviewer in control.
- Configure HTTPS, secrets, trusted CORS origins, backups, rate limiting, email verification and monitoring before production use.
