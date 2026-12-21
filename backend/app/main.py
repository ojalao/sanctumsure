from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api import admin, auth, billing, support, churches, compliance, denominations, documents, governance, notifications, orgs, regulatory, registration, rules
from app.config import get_settings
from app.security.rbac import ROLE_LABELS

settings = get_settings()
app = FastAPI(title=f"{settings.product_name} API", version="0.1.0",
              description=settings.product_tagline,
              docs_url=None if settings.is_production else "/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(GZipMiddleware, minimum_size=2048)  # large denomination dashboards shrink ~10x
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):  # noqa: ANN001
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Cache-Control", "no-store")
    # API responses are data, never pages: nothing in them may run or be framed.
    resp.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if settings.is_production:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
    return resp


for r in (auth.router, orgs.router, churches.router, denominations.router, denominations.imports_router, rules.router, documents.router, registration.router,
          compliance.router, governance.router, notifications.router, regulatory.router,
          billing.router, admin.router, support.router):
    app.include_router(r)


@app.get("/api/meta")
def meta() -> dict:
    from app.seed.rules import CONNECTION_CONDITIONS, EXCEPTED_BODIES, FORMERLY_EXCEPTED
    return {"product_name": settings.product_name, "tagline": settings.product_tagline,
            "environment": settings.environment,
            "roles": {k.value: v for k, v in ROLE_LABELS.items()},
            # Option lists for forms; the engine itself reads the approved rule set.
            "denomination_bodies": EXCEPTED_BODIES + [{"key": b["key"], "name": b["name"].removeprefix("the "),
                                                       "family": "other"} for b in FORMERLY_EXCEPTED],
            "affiliation_conditions": CONNECTION_CONDITIONS}


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}
