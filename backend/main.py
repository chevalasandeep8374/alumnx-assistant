"""The backend. Start it from the project root:

backend\\.venv\\Scripts\\python -m uvicorn main:app --app-dir backend
"""

import os
from uuid import UUID

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import agent
import chats
from settings import COOKIE_SECONDS

COOKIE = "visitor"

app = FastAPI(title="Alumnx Assistant")


class NewMessage(BaseModel):
    text: str
    chat_id: UUID | None = None  # empty for a new chat


@app.middleware("http")
async def friendly_errors(request, call_next):
    """Without this, the server would print the whole error, which can hold private text."""
    try:
        return await call_next(request)
    except Exception as error:
        agent.log.error("%s %s failed: %s", request.method, request.url.path, agent.reason(error))
        return refusal(*agent.TRY_AGAIN)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/messages")
def send_message(new: NewMessage, request: Request, response: Response):
    state = agent.run(new.text, visitor_of(request), new.chat_id, address_of(request))
    if "ids" in state:  # the visitor and the chat exist now, also when the answer failed
        response.set_cookie(
            COOKIE, str(state["visitor"]), max_age=COOKIE_SECONDS, httponly=True, secure=in_production(), samesite="lax"
        )
    if "error" in state:
        response.status_code, text = state["error"]
        return {"error": text, "chat_id": state["chat"] if "ids" in state else None}
    return {
        "chat_id": state["chat"],
        "message_id": state["answer_id"],
        "answer": state["text"],
        "answered": state.get("answered"),  # null: no question about Alumnx, or we could not check
        "sources": state.get("sources", []),
        "steps": state["steps"],
        "total": chats.total_of(state["steps"]),
    }


@app.get("/api/chats")
def list_chats(request: Request):
    return chats.list_chats(visitor_of(request))


@app.get("/api/chats/{chat_id}")
def read_chat(chat_id: UUID, request: Request):
    chat = chats.read_chat(visitor_of(request), chat_id)
    return chat or refusal(*agent.NO_SUCH_CHAT)


def refusal(status, text):
    return JSONResponse({"error": text}, status)


def in_production():
    return os.environ.get("APP_ENV") == "production"


def visitor_of(request):
    try:
        return UUID(request.cookies.get(COOKIE, ""))
    except ValueError:
        return None


def address_of(request):
    """Online, the request comes from a proxy, which puts the visitor's address first in this header."""
    forwarded = request.headers.get("x-forwarded-for", "") if in_production() else ""
    return forwarded.split(",")[0].strip() or request.client.host
