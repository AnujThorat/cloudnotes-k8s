import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import User, UserSession

SESSION_COOKIE_NAME = "cloudnotes_session"
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").strip().lower() in (
    "1",
    "true",
    "yes",
)


def _get_int_env(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        value = int(raw)
        return value if value > 0 else default
    except ValueError:
        return default


SESSION_EXPIRE_HOURS = _get_int_env("SESSION_EXPIRE_HOURS", 168)  # 7 days
SHORT_SESSION_HOURS = min(24, SESSION_EXPIRE_HOURS)

SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SCRYPT_SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, n_str, r_str, p_str, salt_hex, expected_hex = stored_hash.split("$")
        if algorithm != "scrypt":
            return False
        n, r, p = int(n_str), int(r_str), int(p_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except (ValueError, TypeError):
        return False

    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


# Used to equalize timing when a login attempt targets a non-existent email.
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(24))


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email(email: str) -> str:
    cleaned = normalize_email(email)
    if not cleaned or len(cleaned) > 255 or not EMAIL_REGEX.fullmatch(cleaned):
        raise ValueError("Please enter a valid email address.")
    return cleaned


def validate_password_strength(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must be 128 characters or fewer.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must include at least one number.")
    return password


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def purge_expired_sessions(db: Session, user_id: int | None = None) -> None:
    now = datetime.now(timezone.utc)
    query = db.query(UserSession).filter(UserSession.expires_at <= now)
    if user_id is not None:
        query = query.filter(UserSession.user_id == user_id)
    query.delete(synchronize_session=False)


def create_session(db: Session, user_id: int, remember_me: bool = False) -> tuple[str, int]:
    purge_expired_sessions(db, user_id=user_id)
    hours = SESSION_EXPIRE_HOURS if remember_me else SHORT_SESSION_HOURS
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=hours)
    session = UserSession(
        token_hash=hash_session_token(raw_token),
        user_id=user_id,
        expires_at=expires_at,
    )
    db.add(session)
    db.commit()
    return raw_token, hours * 3600


def delete_session(db: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    token_hash = hash_session_token(raw_token)
    db.query(UserSession).filter(UserSession.token_hash == token_hash).delete(
        synchronize_session=False
    )
    purge_expired_sessions(db)
    db.commit()


def set_session_cookie(
    response: Response, raw_token: str, max_age: int, persistent: bool
) -> None:
    cookie_kwargs: dict = {
        "key": SESSION_COOKIE_NAME,
        "value": raw_token,
        "httponly": True,
        "secure": COOKIE_SECURE,
        "samesite": "lax",
        "path": "/",
    }
    if persistent:
        cookie_kwargs["max_age"] = max_age
    response.set_cookie(**cookie_kwargs)


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
    )


def get_user_from_token(db: Session, raw_token: str | None) -> User | None:
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    session = (
        db.query(UserSession)
        .filter(UserSession.token_hash == token_hash)
        .first()
    )
    if not session:
        return None
    if _as_utc(session.expires_at) <= datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        return None
    return db.get(User, session.user_id)


def get_optional_user(request: Request) -> User | None:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        return None
    with SessionLocal() as db:
        return get_user_from_token(db, raw_token)


def get_current_user(request: Request) -> User:
    user = get_optional_user(request)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    return user
