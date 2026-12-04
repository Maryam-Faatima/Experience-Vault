"""Email and password accounts with signed JWT access tokens.

Passwords are stored as PBKDF2-SHA256 (210,000 iterations, random 16-byte salt).
Tokens are HS256 JWTs signed with SECRET_KEY; the API reads the user from `Authorization: Bearer <token>`.
`X-User-Id` is accepted ONLY when ALLOW_HEADER_AUTH=1 (tests and local scripts).
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import re
import secrets
import uuid
from typing import Optional

import jwt
from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy import func, select

from . import errors
from .config import settings
from .db import User, audit, session
from .llm.guard import current_user

router = APIRouter(prefix="/auth", tags=["auth"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ITERATIONS = 210_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iters, salt_b64, hash_b64 = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(hash_b64))
    except (ValueError, TypeError):
        return False


def _jwt_key() -> str:
    return hashlib.sha256(("jwt:" + settings.secret_key).encode()).hexdigest()


def create_token(user: User) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    payload = {"sub": user.id, "email": user.email, "iat": now,
               "exp": now + dt.timedelta(minutes=settings.jwt_ttl_minutes)}
    return jwt.encode(payload, _jwt_key(), algorithm="HS256")


def decode_token(token: str) -> str:
    try:
        return jwt.decode(token, _jwt_key(), algorithms=["HS256"])["sub"]
    except jwt.ExpiredSignatureError:
        raise errors.AuthError("Your session has expired", code="session_expired", source="auth",
                               hint="Log in again.")
    except jwt.InvalidTokenError:
        raise errors.AuthError("The login token is invalid", code="invalid_token", source="auth",
                               hint="Log in again. If the server's SECRET_KEY changed, old sessions stop working.")


def get_db():
    db = session()
    try:
        yield db
    finally:
        db.close()


async def current_user_id(authorization: Optional[str] = Header(default=None),
                    x_user_id: Optional[str] = Header(default=None)) -> str:
    """FastAPI dependency: who is calling. Also sets the context used for usage logs and budgets.

    Async on purpose: an async dependency runs in the request's own context, so the context variable
    it sets is visible to the (sync) endpoint that runs afterwards in the thread pool.
    """
    uid = None
    if authorization and authorization.lower().startswith("bearer "):
        uid = decode_token(authorization.split(" ", 1)[1].strip())
    elif x_user_id and settings.allow_header_auth:
        uid = x_user_id
    if not uid:
        raise errors.AuthError("You are not logged in", source="auth", hint="Log in or create an account.")
    current_user.set(uid)
    return uid


class SignupBody(BaseModel):
    email: str
    password: str
    name: str = ""


class LoginBody(BaseModel):
    email: str
    password: str


def _public(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "created_at": u.created_at.isoformat()}


@router.post("/signup")
def signup(body: SignupBody, db=Depends(get_db)):
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise errors.AppError("That email address is not valid", code="invalid_email", status=422, source="auth",
                              hint="Use the format name@example.com.")
    if len(body.password) < 8:
        raise errors.AppError("Password is too short", code="weak_password", status=422, source="auth",
                              hint="Use at least 8 characters.")
    if db.scalar(select(func.count()).select_from(User).where(User.email == email)):
        raise errors.AppError("An account with this email already exists", code="email_taken", status=409,
                              source="auth", hint="Log in instead, or use a different email.")
    u = User(id=uuid.uuid4().hex[:24], email=email, name=body.name.strip()[:255],
             password_hash=hash_password(body.password))
    db.add(u)
    audit(db, u.id, "user", "account_created")
    db.commit()
    return {"token": create_token(u), "user": _public(u)}


@router.post("/login")
def login(body: LoginBody, db=Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not u or not verify_password(body.password, u.password_hash):
        # one message for both cases, so the endpoint does not reveal which emails have accounts
        raise errors.AuthError("Email or password is incorrect", code="bad_credentials", source="auth",
                               hint="Check both fields. Passwords are case sensitive.")
    audit(db, u.id, "user", "logged_in")
    db.commit()
    return {"token": create_token(u), "user": _public(u)}


@router.get("/me")
def me(user: str = Depends(current_user_id), db=Depends(get_db)):
    u = db.get(User, user)
    if not u:
        return {"id": user, "email": None, "name": "", "created_at": None}
    return _public(u)


@router.delete("/account")
def delete_account(user: str = Depends(current_user_id), db=Depends(get_db)):
    from .security import delete_tokens
    from .vault import service
    service.delete_all_data(db, user)  # CVs, drafts, usage and audit rows too, not just the account row
    delete_tokens(db, user)
    u = db.get(User, user)
    if u:
        db.delete(u)
        db.commit()
    return {"deleted": True}
