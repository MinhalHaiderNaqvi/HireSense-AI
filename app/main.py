from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from sqlalchemy import text

from app.core.config import settings
from app.db.session import Base, engine
from app.db.migrate import migrate_additive
from app import models  # noqa: F401
from app.api.routes import router


# Create database tables and apply additive migrations.
Base.metadata.create_all(bind=engine)
migrate_additive()

app = FastAPI(
    title=settings.app_name,
    version="2.1.0",
    description="AI-assisted recruitment and talent intelligence platform",
    docs_url=None if settings.app_env.lower() == "production" else "/docs",
    redoc_url=None if settings.app_env.lower() == "production" else "/redoc",
)

origins = [item.strip() for item in settings.cors_origins.split(",") if item.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

    if settings.app_env.lower() == "production":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )

    return response


app.include_router(router)

FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": "2.1.0",
    }


@app.get("/health/ready", include_in_schema=False)
def readiness():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ready", "database": "connected"}


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    # A 204 response must not contain a response body.
    return Response(status_code=204)


@app.get("/")
def home():
    return FileResponse(FRONTEND / "index.html")
