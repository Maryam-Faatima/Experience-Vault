"""Token encryption at rest. The key comes from SECRET_KEY (environment/secret store), never from the database."""
from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet
from sqlalchemy import select

from .config import settings
from .db import UserToken, audit


def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(settings.secret_key.encode()).digest())
    return Fernet(key)


def store_token(db, user_id: str, provider: str, token: str, scope_note: str = "") -> None:
    old = db.scalar(select(UserToken).where(UserToken.user_id == user_id, UserToken.provider == provider))
    enc = _fernet().encrypt(token.encode()).decode()
    if old:
        old.token_enc, old.scope_note = enc, scope_note
    else:
        db.add(UserToken(user_id=user_id, provider=provider, token_enc=enc, scope_note=scope_note))
    audit(db, user_id, "user", "token_stored", provider=provider)  # the token itself is never logged
    db.commit()


def get_token(db, user_id: str, provider: str) -> str | None:
    row = db.scalar(select(UserToken).where(UserToken.user_id == user_id, UserToken.provider == provider))
    return _fernet().decrypt(row.token_enc.encode()).decode() if row else None


def delete_tokens(db, user_id: str) -> None:
    for row in db.scalars(select(UserToken).where(UserToken.user_id == user_id)):
        db.delete(row)
    db.commit()
