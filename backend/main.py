import json
import os
import logging

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from fastapi.concurrency import run_in_threadpool

from auth_utils import resolve_socket_identity
from database import ping_database
from db_migrations import migrate
from websocket_manager import manager
from routers import admin, auth, checkin, patient, doctor, reception, reports, schedule, tokens, visits

logger = logging.getLogger(__name__)

app = FastAPI(title="Smart Hospital Management System")
startup_state = {
    "db_ready": False,
    "db_error": None,
}

cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
origins = [origin.strip() for origin in cors_origins.split(",") if origin.strip()]
# Any local dev server (Vite moves to 5174, 5175, ... when 5173 is busy).
# Set CORS_ORIGIN_REGEX to an empty value to turn this off.
cors_origin_regex = os.getenv(
    "CORS_ORIGIN_REGEX", r"http://(localhost|127\.0\.0\.1)(:\d+)?"
) or None

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins if origins else ["*"],
    allow_origin_regex=cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets the frontend read the file name of CSV downloads.
    expose_headers=["Content-Disposition"],
)

app.include_router(auth.router)
app.include_router(patient.router)
app.include_router(doctor.router)
app.include_router(reception.router)
app.include_router(tokens.router)
app.include_router(admin.router)
app.include_router(schedule.router)
app.include_router(visits.router)
app.include_router(checkin.router)
app.include_router(reports.router)


@app.on_event("startup")
def initialize_database():
    try:
        revision = migrate()
        logger.info("Database schema at revision %s", revision)
        startup_state["db_ready"] = True
        startup_state["db_error"] = None
    except Exception as exc:
        startup_state["db_ready"] = False
        startup_state["db_error"] = str(exc)
        logger.exception("Database initialization failed")


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "message": str(exc.detail),
                "code": exc.status_code,
            }
        },
        headers=getattr(exc, "headers", None),  # e.g. Retry-After, WWW-Authenticate
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError):
    # Keep only JSON-safe fields: a validator's error carries the raw ValueError
    # in "ctx", which JSONResponse cannot serialize (it crashed with a 500).
    details = [
        {
            "loc": list(err.get("loc", ())),
            "msg": str(err.get("msg", "")),
            "type": str(err.get("type", "")),
        }
        for err in exc.errors()
    ]
    first = details[0]["msg"].removeprefix("Value error, ") if details else ""
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "message": first or "Validation failed",
                "code": 422,
                "details": details,
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, __: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "message": "Internal server error",
                "code": 500,
            }
        },
    )


@app.get("/")
def read_root():
    return {"message": "Smart Hospital Management API"}


@app.get("/health/db")
def database_health():
    try:
        health = ping_database()
        startup_state["db_ready"] = True
        startup_state["db_error"] = None
        return health
    except Exception as exc:
        startup_state["db_ready"] = False
        startup_state["db_error"] = str(exc)
        return JSONResponse(
            status_code=503,
            content={
                "status": "error",
                "database": "postgresql",
                "detail": str(exc),
            },
        )


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    # Anyone may connect (the public waiting screen needs updates). A logged-in
    # client sends {"type": "auth", "token": "<jwt>"} to receive full event
    # details it is allowed to see; anything else (e.g. "ping") is ignored.
    await manager.connect(websocket)
    try:
        while True:
            text = await websocket.receive_text()
            try:
                message = json.loads(text)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("type") == "auth":
                # Checks the session and account too, so a signed-out or disabled user gets only public data.
                claims = await run_in_threadpool(resolve_socket_identity, str(message.get("token") or ""))
                await manager.identify(
                    websocket,
                    user_id=(claims or {}).get("user_id"),
                    role=(claims or {}).get("role"),
                )
    except WebSocketDisconnect:
        pass
    finally:
        await manager.disconnect(websocket)
