import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.routers import account, ai, commute, community, groups, health, materials, me, part3, prescriptions, reports, study

logger = logging.getLogger("gochano")

app = FastAPI(
    title="Gochano API",
    version="1.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

settings = get_settings()
origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Always return JSON instead of Starlette's plain-text 500 body.

    The full exception still goes to Render logs. Flutter receives a stable
    message and no longer crashes while trying to jsonDecode("Internal Server Error").
    """
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    detail = "Internal server error"
    if settings.app_env.lower() != "production":
        detail = f"{type(exc).__name__}: {exc}"
    return JSONResponse(status_code=500, content={"detail": detail})


app.include_router(health.router, prefix="/api", tags=["Health"])
app.include_router(me.router, prefix="/api", tags=["Account"])
app.include_router(groups.router, prefix="/api/groups", tags=["Groups"])
app.include_router(community.router, prefix="/api/community", tags=["Community"])
app.include_router(materials.router, prefix="/api/materials", tags=["Materials"])
app.include_router(ai.router, prefix="/api/ai", tags=["AI"])
app.include_router(prescriptions.router, prefix="/api/prescriptions", tags=["Prescriptions"])
app.include_router(study.router, prefix="/api/study", tags=["Study"])
app.include_router(part3.router, prefix="/api", tags=["PART3"])
app.include_router(reports.router, prefix="/api/reports", tags=["Moderation"])
app.include_router(account.router, prefix="/api", tags=["Account"])
app.include_router(commute.router, prefix="/api/commute", tags=["CommuteBD"])
