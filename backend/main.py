"""The backend. Start it from the project root:

backend\\.venv\\Scripts\\python -m uvicorn main:app --app-dir backend
"""

import hmac
import os
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import agent
import chats
import dashboard
import feedback
import gemini
import guard
import login
import profiles
from gemini import GeminiError
from resume import TOO_LARGE, ResumeError
from settings import COOKIE_SECONDS, LOGIN_SECONDS, MAX_RESUME_BYTES
from understand import SENTIMENTS

COOKIE = "visitor"
TEAM_COOKIE = "dashboard"
TEAM_PATH = "/api/dashboard"  # the browser sends the cookie of the team only to these addresses
HEALTH = "/api/health"
NO_SUCH_ANSWER = (404, "This answer does not exist.")
NOT_FROM_THE_PAGE = (403, "Please use the web page of the Alumnx Assistant.")
ONE_FILE = {"requestBody": {"required": True, "content": {  # so that /docs shows a button to choose a file
    "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
}}}

app = FastAPI(title="Alumnx Assistant")


class NewMessage(BaseModel):
    text: str
    chat_id: UUID | None = None  # empty for a new chat
    sent_id: UUID = Field(default_factory=uuid4)  # the page's own id, so the same message sent again is recognised


class Choice(BaseModel):
    rating: Literal[*SENTIMENTS]  # the same three words for the visitor and for the AI


class Login(BaseModel):
    password: str


@app.middleware("http")
async def friendly_errors(request, call_next):
    """Without this, the server would print the whole error, which can hold private text."""
    try:
        return await call_next(request)
    except Exception as error:
        agent.log.error("%s %s failed: %s", request.method, request.url.path, agent.reason(error))
        return refusal(*agent.TRY_AGAIN)


@app.middleware("http")
async def only_our_page(request, call_next):
    """Online, web/proxy.ts sends PAGE_SECRET with every request. Without it, anybody could call this address directly,
    make up a new IP address each time and use up our Gemini budget. Only the health check of Render has no secret.
    """
    if request.url.path != HEALTH and not has_secret(request):
        return refusal(*NOT_FROM_THE_PAGE)
    response = await call_next(request)
    response.headers["cache-control"] = "no-store"  # a stored copy could give one visitor's chats to another one
    return response


@app.exception_handler(ResumeError)
@app.exception_handler(login.LoginError)
def explained(request, error):
    return refusal(error.status, error.for_visitor)


@app.exception_handler(GeminiError)
def no_profile(request, error):
    agent.log.error("No profile: %s", agent.reason(error))
    return refusal(*agent.friendly(error))


@app.get(HEALTH)
def health():
    """"real_ai" says whether this computer may call the real AI. So we can check the live app without paying."""
    return {"status": "ok", "real_ai": gemini.may_call()}


@app.post("/api/messages")
def send_message(new: NewMessage, request: Request, response: Response):
    state = agent.run(new.text, new.sent_id, visitor_of(request), new.chat_id, address_of(request))
    if "ids" in state:  # the visitor and the chat exist now, also when the answer failed
        give_cookie(response, state["visitor"])
    if "error" in state:
        response.status_code, text = state["error"]
        return {"error": text, "chat_id": state["chat"] if "ids" in state else None}
    return {
        "chat_id": state["chat"],
        "message_id": state["answer_id"],
        "answer": state["text"],
        "answered": state.get("answered"),  # null: no question about Alumnx, or we could not check
        "sources": state.get("sources", []),
        "jobs": state.get("matches", []),
        "steps": state["steps"],
        "total": chats.total_of(state["steps"]),
        "chat_total": state["chat_total"],
    }


@app.get("/api/chats")
def list_chats(request: Request, response: Response):
    """The page asks this when it opens, so a new visitor has the cookie before the first message."""
    visitor, found = chats.list_chats(visitor_of(request))
    give_cookie(response, visitor)
    return found


@app.get("/api/chats/{chat_id}")
def read_chat(chat_id: UUID, request: Request):
    chat = chats.read_chat(visitor_of(request), chat_id)
    return chat or refusal(*agent.NO_SUCH_CHAT)


@app.put("/api/messages/{message_id}/rating")
def rate_answer(message_id: int, choice: Choice, request: Request):
    """The visitor can change the choice as often as they like. Only the last one is kept."""
    saved = feedback.rate(visitor_of(request), message_id, choice.rating)
    return choice if saved else refusal(*NO_SUCH_ANSWER)


async def whole_file(request: Request):
    """Read the file into memory and stop when it is too large. A normal form upload would write it to the disk."""
    if problem := guard.over_limit(visitor_of(request), address_of(request)):
        raise ResumeError(*problem)
    file = bytearray()
    async for piece in request.stream():
        file += piece
        if len(file) > MAX_RESUME_BYTES:
            raise ResumeError(*TOO_LARGE)
    return bytes(file)


@app.post("/api/resume", openapi_extra=ONE_FILE)
def read_resume(request: Request, response: Response, file: Annotated[bytes, Depends(whole_file)]):
    """The request holds only the file, without its name. The answer is the profile, the only thing that is saved."""
    visitor, profile = profiles.save_from_file(file, visitor_of(request))
    give_cookie(response, visitor)
    return profile


def team_only(request: Request):
    login.check(request.cookies.get(TEAM_COOKIE, ""))


@app.post(f"{TEAM_PATH}/login")
def log_in(typed: Login, request: Request, response: Response):
    value = login.log_in(typed.password, address_of(request))
    response.set_cookie(
        TEAM_COOKIE, value, max_age=LOGIN_SECONDS, path=TEAM_PATH, httponly=True, secure=in_production(), samesite="strict"
    )
    return {"status": "ok"}


@app.post(f"{TEAM_PATH}/logout")
def log_out(response: Response):
    response.delete_cookie(TEAM_COOKIE, path=TEAM_PATH, httponly=True, secure=in_production(), samesite="strict")
    return {"status": "ok"}


@app.get(TEAM_PATH, dependencies=[Depends(team_only)])
def read_dashboard():
    return dashboard.overview()


@app.get(f"{TEAM_PATH}/chats/{{chat_id}}", dependencies=[Depends(team_only)])
def read_any_chat(chat_id: UUID):
    return dashboard.read_chat(chat_id) or refusal(*agent.NO_SUCH_CHAT)


def refusal(status, text):
    return JSONResponse({"error": text}, status)


def give_cookie(response, visitor):
    response.set_cookie(
        COOKIE, str(visitor), max_age=COOKIE_SECONDS, httponly=True, secure=in_production(), samesite="lax"
    )


def has_secret(request):
    """On your own computer both sides have no secret, so both are empty."""
    sent, ours = request.headers.get("x-page-secret", ""), os.environ.get("PAGE_SECRET", "")
    return hmac.compare_digest(sent.encode(), ours.encode())


def in_production():
    return os.environ.get("APP_ENV") == "production"


def visitor_of(request):
    try:
        return UUID(request.cookies.get(COOKIE, ""))
    except ValueError:
        return None


def address_of(request):
    """Online, the request comes from Vercel, which puts the visitor's real address first in this header."""
    forwarded = request.headers.get("x-forwarded-for", "") if in_production() else ""
    return forwarded.split(",")[0].strip() or request.client.host
