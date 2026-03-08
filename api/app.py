"""
AUIN FastAPI Application.

Endpoints:
  POST /events/submit          — Submit a city event for negotiation
  GET  /negotiations/{id}      — Get negotiation state by thread_id
  POST /operator/decision      — Submit operator decision for escalated negotiation
  GET  /health                 — Health check
  GET  /zones                  — List all city zone profiles
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.middleware.auth import APIKeyMiddleware
from api.routes.events import router as events_router
from api.routes.negotiations import router as negotiations_router
from api.routes.operator import router as operator_router
from config.logging_config import configure_logging, get_logger
from config.settings import settings

configure_logging()
logger = get_logger(__name__)

app = FastAPI(
    title="AUIN — Adaptive Urban Infrastructure Negotiator",
    description=(
        "Production-grade multi-agent AI system for autonomous city infrastructure "
        "coordination with fairness-aware resource allocation."
    ),
    version="2.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "development" else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Key auth (skip in development)
if settings.app_env != "development":
    app.add_middleware(APIKeyMiddleware)

# Routers
app.include_router(events_router, prefix="/events", tags=["Events"])
app.include_router(negotiations_router, prefix="/negotiations", tags=["Negotiations"])
app.include_router(operator_router, prefix="/operator", tags=["Operator"])


@app.get("/health", tags=["System"])
async def health_check():
    return {"status": "healthy", "version": "2.0.0", "env": settings.app_env}


@app.on_event("startup")
async def startup_event():
    logger.info("AUIN API starting up", env=settings.app_env, port=settings.api_port)


@app.on_event("shutdown")
async def shutdown_event():
    from db.connection import close_pool
    close_pool()
    logger.info("AUIN API shut down cleanly")
