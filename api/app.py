"""The HTTP service. Questions are never stored, logged or repeated in a reply."""

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api import reply
from assistant.prompt import EmptyQuestion, QuestionTooLong, clean_question
from assistant.retrieval import SearchUnavailable
from assistant.systems import Kind, Outcome

# A name that resolves to this computer but is not in the list is refused (DNS rebinding).
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
STATIC = Path(__file__).with_name("static")
PAGE_FILES = {"/": "page.html", "/page.css": "page.css", "/page.js": "page.js"}
# Enough for 500 characters, however they are escaped
MAX_BODY_BYTES = 8192
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}

log = logging.getLogger("uvicorn.error")


class _Refused(Exception):
    def __init__(self, status: int, reason: str) -> None:
        self.status = status
        self.reason = reason


def create_app(answer: Callable[[str], Outcome], check_index: Callable[[], str | None]) -> FastAPI:
    """`check_index` gives the date of the sheets, or raises SearchUnavailable."""
    # The generated documentation pages load scripts from elsewhere: none of them
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)
    # One question at a time: the model serves one, and a queue would only time out.
    model_free = threading.Lock()

    def answer_alone(question: str) -> Outcome:
        # Taken and released in the same thread, even if the client goes away
        if not model_free.acquire(blocking=False):
            raise _Refused(503, "busy")
        try:
            return answer(question)
        finally:
            model_free.release()

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    for path, name in PAGE_FILES.items():
        app.get(path)(_file(STATIC / name))

    @app.get("/api/health")
    async def health():
        try:
            await run_in_threadpool(check_index)
        except SearchUnavailable:
            return JSONResponse({"status": "not_ready"}, 503)
        return {"status": "ok"}

    @app.post("/api/questions")
    async def questions(request: Request):
        snapshot = None
        try:
            question = await _question(request)
            try:
                snapshot = await run_in_threadpool(check_index)
            except SearchUnavailable:
                raise _Refused(503, "not_ready") from None
            outcome = await run_in_threadpool(answer_alone, question)
            body = reply.from_outcome(outcome, snapshot)
        except _Refused as refused:
            headers = {"Retry-After": "10"} if refused.reason == "busy" else None
            return JSONResponse(reply.error(refused.reason, snapshot), refused.status, headers)
        except Exception as error:  # noqa: BLE001
            # Only the type: the text of the exception may hold the question or a secret.
            log.error("a question failed: %s", type(error).__name__)
            return JSONResponse(reply.error("internal_error", snapshot), 500)
        return JSONResponse(body, 503 if outcome.kind is Kind.ERROR else 200)

    return app


def _file(path: Path) -> Callable[[], FileResponse]:
    return lambda: FileResponse(path)


async def _question(request: Request) -> str:
    # Another site cannot send this type without asking first, and nothing allows it to.
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        raise _Refused(415, "invalid_request")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise _Refused(413, "request_too_large")
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        raise _Refused(400, "invalid_request") from None
    if not isinstance(data, dict) or data.keys() != {"question"}:
        raise _Refused(422, "invalid_request")
    if not isinstance(data["question"], str):
        raise _Refused(422, "invalid_request")
    try:
        return clean_question(data["question"])
    except EmptyQuestion:
        raise _Refused(422, "empty_question") from None
    except QuestionTooLong:
        raise _Refused(422, "question_too_long") from None
