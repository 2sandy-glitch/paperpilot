"""The web page and its API: uvicorn paperpilot.web:app"""

import hashlib
import hmac
import ipaddress
import os
import secrets
import sqlite3
import tempfile
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sarvamai import SarvamAI
from sarvamai.core.api_error import ApiError

from paperpilot.chat import BadReply
from paperpilot.desk import Desk, NotAllowed
from paperpilot.pipeline import make_plan
from paperpilot.planner import draft_reply
from paperpilot.reader import Paper, ReadError
from paperpilot.translate import LANGUAGES, translate

STATIC = Path(__file__).parent / "static"
COOKIE = "paperpilot"
MAX_BYTES = 5 * 1024 * 1024
MAX_BODY = MAX_BYTES + 16 * 1024  # the photo and the rest of the form
MAGIC = {b"\x89PNG\r\n\x1a\n": ".png", b"\xff\xd8\xff": ".jpg"}

USAGE = """
CREATE TABLE IF NOT EXISTS salts (day TEXT PRIMARY KEY, salt BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS usage (
    id INTEGER PRIMARY KEY, owner TEXT NOT NULL, network TEXT NOT NULL,
    day TEXT NOT NULL, kind TEXT NOT NULL
);
"""


class Answer(BaseModel):
    value: str = Field(min_length=1, max_length=200)


class Language(BaseModel):
    language: str


def photo_suffix(data: bytes) -> str:
    for magic, suffix in MAGIC.items():
        if data.startswith(magic):
            return suffix
    raise HTTPException(415, "Please use a PNG or JPEG photo.")


def network_of(request: Request) -> str:
    """The visitor's address, or its /64 for IPv6, where one home has many addresses."""
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if address.version == 6 and address.ipv4_mapped:
        return str(address.ipv4_mapped)
    if address.version == 6:
        return str(ipaddress.ip_network((address, 64), strict=False))
    return host


def create_app(make_client: Callable[[], Any], database: str, secure_cookie: bool = True,
               per_user: int = 10, per_network: int = 20, per_day: int = 60) -> FastAPI:
    """The limits are on paid requests, because the page is open to anyone.

    A visitor can drop the cookie to become a new user, so the network is counted as well.
    """
    app = FastAPI(title="PaperPilot", docs_url=None, redoc_url=None, openapi_url=None)

    def owner(request: Request, response: Response) -> str:
        token = request.cookies.get(COOKIE, "")
        if len(token) != 43:
            token = secrets.token_urlsafe(32)
            response.set_cookie(COOKIE, token, max_age=7 * 24 * 3600, httponly=True,
                                samesite="strict", secure=secure_cookie)
        return token

    Owner = Annotated[str, Depends(owner)]

    def spend(request: Request, user: str, kind: str, times: int = 1) -> None:
        """Count a paid request, or refuse it when one of today's limits is reached."""
        day = datetime.now(timezone.utc).date().isoformat()
        db = sqlite3.connect(database, isolation_level=None)
        try:
            db.executescript(USAGE)
            db.execute("BEGIN IMMEDIATE")
            # Addresses are stored only as hashes. The salt is shared by all workers and kept over
            # a restart, then deleted the next day, so old hashes cannot be traced back.
            db.execute("DELETE FROM salts WHERE day < ?", (day,))
            db.execute("INSERT OR IGNORE INTO salts VALUES (?, ?)", (day, secrets.token_bytes(32)))
            salt = db.execute("SELECT salt FROM salts WHERE day = ?", (day,)).fetchone()[0]
            network = hmac.new(salt, network_of(request).encode(), hashlib.sha256).hexdigest()
            used = db.execute(
                "SELECT COALESCE(SUM(owner = ?), 0), COALESCE(SUM(network = ?), 0), COUNT(*)"
                " FROM usage WHERE day = ? AND kind = ?", (user, network, day, kind)).fetchone()
            limits = (per_user * times, per_network * times, per_day * times)
            if any(count >= limit for count, limit in zip(used, limits)):
                db.execute("ROLLBACK")
                raise HTTPException(429, "Today's limit is reached. Please try again tomorrow.")
            db.execute("INSERT INTO usage (owner, network, day, kind) VALUES (?, ?, ?, ?)",
                       (user, network, day, kind))
            db.execute("COMMIT")
        finally:
            db.close()

    def open_desk(request: Request, user: str) -> Desk:
        def write_reply(paper: Paper) -> str:
            spend(request, user, "reply", times=5)  # counted only when a draft is really written
            return draft_reply(make_client(), paper)
        return Desk(database, user, write_reply)

    def refuse_body(request: Request) -> Response | None:
        """Refuse a large body before any of it is read. The server enforces the stated length."""
        if request.method in ("GET", "HEAD"):
            return None
        length = request.headers.get("content-length", "")
        if "transfer-encoding" in request.headers or not length.isdecimal():
            return JSONResponse({"detail": "The request must state its length."}, 411)
        if int(length) > MAX_BODY:
            return JSONResponse({"detail": "Please use a photo under 5 MB."}, 413)
        return None

    @app.middleware("http")
    async def limits_and_headers(request: Request, call_next: Callable) -> Response:
        response = refuse_body(request) or await call_next(request)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(NotAllowed)
    def not_allowed(request: Request, error: NotAllowed) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(ReadError)
    @app.exception_handler(BadReply)
    @app.exception_handler(ApiError)
    def upstream(request: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": "Sarvam could not finish this. Please try again."}, 502)

    @app.get("/api/tasks")
    def tasks(request: Request, user: Owner) -> list[dict]:
        box = open_desk(request, user)
        try:
            return [asdict(task) for task in box.tasks()]
        finally:
            box.close()

    @app.post("/api/papers")
    def add_paper(request: Request, user: Owner, file: UploadFile, language: Annotated[str, Form()] = "") -> dict:
        if language and language not in LANGUAGES:
            raise HTTPException(422, "Please choose a language from the list.")
        data = file.file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Please use a photo under 5 MB.")
        suffix = photo_suffix(data)
        spend(request, user, "paper")
        with tempfile.TemporaryDirectory() as folder:  # the photo is not kept
            path = Path(folder) / f"paper{suffix}"
            path.write_bytes(data)
            plan = make_plan(make_client(), path, language or None)
        box = open_desk(request, user)
        try:
            added = [box.add(step, plan.paper, plan.likely[step.action]) for step in plan.steps]
        finally:
            box.close()
        return {"paper": {name: asdict(field) for name, field in plan.paper.items()},
                "tasks": [asdict(task) for task in added]}

    def act(request: Request, user: str, action: Callable[[Desk], Any]) -> dict:
        box = open_desk(request, user)
        try:
            return asdict(action(box))
        finally:
            box.close()

    @app.post("/api/tasks/{task_id}/answer")
    def answer(request: Request, user: Owner, task_id: int, body: Answer) -> dict:
        return act(request, user, lambda box: box.answer(task_id, body.value.strip()))

    @app.post("/api/tasks/{task_id}/confirm")
    def confirm(request: Request, user: Owner, task_id: int) -> dict:
        return act(request, user, lambda box: box.confirm(task_id))

    @app.post("/api/tasks/{task_id}/approve")
    def approve(request: Request, user: Owner, task_id: int) -> dict:
        return act(request, user, lambda box: box.approve(task_id))

    @app.post("/api/tasks/{task_id}/decline")
    def decline(request: Request, user: Owner, task_id: int) -> dict:
        return act(request, user, lambda box: box.decline(task_id))

    @app.post("/api/tasks/{task_id}/undo")
    def undo(request: Request, user: Owner, task_id: int) -> dict:
        return act(request, user, lambda box: box.undo(task_id))

    @app.get("/api/tasks/{task_id}/log")
    def log(request: Request, user: Owner, task_id: int) -> list[dict]:
        box = open_desk(request, user)
        try:
            return box.history(task_id)
        finally:
            box.close()

    @app.post("/api/tasks/{task_id}/translate")
    def translate_output(request: Request, user: Owner, task_id: int, body: Language) -> dict:
        if body.language not in LANGUAGES:
            raise HTTPException(422, "Please choose a language from the list.")
        box = open_desk(request, user)
        try:
            output = box.get(task_id).output or {}
        finally:
            box.close()
        text = output.get("text") or output.get("request")
        if not text:
            raise HTTPException(409, "There is nothing to translate here.")
        spend(request, user, "translate", times=5)
        return {"text": translate(make_client(), text, body.language)}

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def _client() -> SarvamAI:
    key = os.environ.get("SARVAM_API_KEY")
    if not key:
        raise HTTPException(503, "The Sarvam API key is not set on the server.")
    return SarvamAI(api_subscription_key=key)


load_dotenv()
app = create_app(_client, os.environ.get("PAPERPILOT_DB", "paperpilot.db"),
                 secure_cookie=os.environ.get("PAPERPILOT_INSECURE_COOKIE") != "1")
