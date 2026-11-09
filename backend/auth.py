"""Accounts: password hashing, login sessions, and the current-user check.

Passwords are hashed with PBKDF2-SHA256 (Python's standard library) and a
random salt, so the database never contains anyone's actual password.
Logging in creates a random session token; the browser keeps the token and
the database keeps only a hash of it.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.database import AuthSession, User, get_db

PBKDF2_ITERATIONS = 600_000
SESSION_LENGTH = timedelta(days=7)

PLAN_LIMITS = {"free": 3, "premium": None}  # max saved scenarios; None = unlimited


# ---- Passwords ----

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt, expected = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
    return hmac.compare_digest(digest.hex(), expected)


# ---- Sessions ----

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=_hash_token(token), user_id=user.id,
                       expires_at=datetime.now(timezone.utc) + SESSION_LENGTH))
    db.commit()
    return token


def end_session(db: Session, token: str) -> None:
    db.query(AuthSession).filter(AuthSession.token_hash == _hash_token(token)).delete()
    db.commit()


bearer = HTTPBearer(auto_error=False)


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                     db: Session = Depends(get_db)) -> User:
    """FastAPI dependency: the logged-in user, or a 401 error."""
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                                 detail="Please log in.",
                                 headers={"WWW-Authenticate": "Bearer"})
    if creds is None:
        raise unauthorized
    session = (db.query(AuthSession)
               .filter(AuthSession.token_hash == _hash_token(creds.credentials)).first())
    if session is None:
        raise unauthorized
    expires = session.expires_at
    if expires.tzinfo is None:  # SQLite stores times without a timezone
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        raise HTTPException(status_code=401, detail="Your session expired. Please log in again.")
    return session.user


def scenario_limit(user: User) -> int | None:
    return PLAN_LIMITS[user.plan]
