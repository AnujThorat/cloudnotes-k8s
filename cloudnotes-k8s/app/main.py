from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.auth import (
    DUMMY_PASSWORD_HASH,
    SESSION_COOKIE_NAME,
    clear_session_cookie,
    create_session,
    delete_session,
    get_current_user,
    get_optional_user,
    hash_password,
    normalize_email,
    set_session_cookie,
    validate_email,
    validate_password_strength,
    verify_password,
)
from app.database import SessionLocal, engine
from app.models import Base, Note, User


def ensure_schema() -> None:
    """Create tables and safely add user_id to legacy notes tables."""
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    if "notes" not in inspector.get_table_names():
        return
    columns = {col["name"] for col in inspector.get_columns("notes")}
    if "user_id" in columns:
        return

    with engine.begin() as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(
                text(
                    "ALTER TABLE notes "
                    "ADD COLUMN IF NOT EXISTS user_id INTEGER "
                    "REFERENCES users(id) ON DELETE CASCADE"
                )
            )
            conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_notes_user_id ON notes (user_id)")
            )
        else:
            conn.execute(
                text("ALTER TABLE notes ADD COLUMN user_id INTEGER REFERENCES users(id)")
            )
            conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_notes_user_id ON notes (user_id)")
            )


@asynccontextmanager
async def lifespan(app: FastAPI):
    # For this learning project, create/upgrade tables automatically at startup.
    # In a larger production system, use Alembic migrations.
    ensure_schema()
    yield
    engine.dispose()


app = FastAPI(title="CloudNotes API", version="2.0.0", lifespan=lifespan)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

NO_STORE_HEADERS = {"Cache-Control": "no-store, no-cache, must-revalidate"}


def serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "created_at": user.created_at.isoformat(),
    }


def serialize_note(note: Note) -> dict:
    return {
        "id": note.id,
        "title": note.title,
        "content": note.content,
        "created_at": note.created_at.isoformat(),
    }


class RegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=1, max_length=128)

    @field_validator("full_name")
    @classmethod
    def check_full_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters long.")
        return cleaned

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return validate_email(value)

    @field_validator("password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return validate_password_strength(value)

    @model_validator(mode="after")
    def check_passwords_match(self) -> "RegisterRequest":
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)
    remember_me: bool = False

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        return validate_email(value)


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(default="", max_length=5000)

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title cannot be empty.")
        return cleaned

    @field_validator("content")
    @classmethod
    def check_content(cls, value: str) -> str:
        return value.strip()


class NoteUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(default="", max_length=5000)

    @field_validator("title")
    @classmethod
    def check_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Title cannot be empty.")
        return cleaned

    @field_validator("content")
    @classmethod
    def check_content(cls, value: str) -> str:
        return value.strip()


@app.get("/", include_in_schema=False)
def home(request: Request):
    if not get_optional_user(request):
        return RedirectResponse(url="/login", status_code=status.HTTP_302_FOUND)
    return FileResponse(STATIC_DIR / "index.html", headers=NO_STORE_HEADERS)


@app.get("/login", include_in_schema=False)
def login_page(request: Request):
    if get_optional_user(request):
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    return FileResponse(STATIC_DIR / "login.html", headers=NO_STORE_HEADERS)


@app.get("/register", include_in_schema=False)
def register_page(request: Request):
    if get_optional_user(request):
        return RedirectResponse(url="/", status_code=status.HTTP_302_FOUND)
    return FileResponse(STATIC_DIR / "register.html", headers=NO_STORE_HEADERS)


@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, response: Response):
    with SessionLocal() as db:
        existing = db.query(User).filter(User.email == payload.email).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        user = User(
            full_name=payload.full_name,
            email=payload.email,
            password_hash=hash_password(payload.password),
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )
        db.refresh(user)

        raw_token, max_age = create_session(db, user.id, remember_me=False)
        set_session_cookie(response, raw_token, max_age=max_age, persistent=False)
        return serialize_user(user)


@app.post("/api/auth/login")
def login(payload: LoginRequest, response: Response):
    email = normalize_email(payload.email)
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == email).first()
        password_hash = user.password_hash if user else DUMMY_PASSWORD_HASH
        is_valid = verify_password(payload.password, password_hash)
        if not user or not is_valid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )

        raw_token, max_age = create_session(
            db, user.id, remember_me=payload.remember_me
        )
        set_session_cookie(
            response, raw_token, max_age=max_age, persistent=payload.remember_me
        )
        return serialize_user(user)


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    with SessionLocal() as db:
        delete_session(db, raw_token)
    clear_session_cookie(response)
    return {"status": "signed_out"}


@app.get("/api/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return serialize_user(current_user)


@app.get("/api/notes")
def list_notes(current_user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        notes = (
            db.query(Note)
            .filter(Note.user_id == current_user.id)
            .order_by(Note.created_at.desc())
            .all()
        )
        return [serialize_note(n) for n in notes]


@app.get("/api/notes/{note_id}")
def get_note(note_id: int, current_user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        note = (
            db.query(Note)
            .filter(Note.id == note_id, Note.user_id == current_user.id)
            .first()
        )
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        return serialize_note(note)


@app.post("/api/notes", status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate, current_user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        note = Note(
            title=payload.title,
            content=payload.content,
            user_id=current_user.id,
        )
        db.add(note)
        db.commit()
        db.refresh(note)
        return serialize_note(note)


@app.put("/api/notes/{note_id}")
def update_note(
    note_id: int,
    payload: NoteUpdate,
    current_user: User = Depends(get_current_user),
):
    with SessionLocal() as db:
        note = (
            db.query(Note)
            .filter(Note.id == note_id, Note.user_id == current_user.id)
            .first()
        )
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        note.title = payload.title
        note.content = payload.content
        db.commit()
        db.refresh(note)
        return serialize_note(note)


@app.delete("/api/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int, current_user: User = Depends(get_current_user)):
    with SessionLocal() as db:
        note = (
            db.query(Note)
            .filter(Note.id == note_id, Note.user_id == current_user.id)
            .first()
        )
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        db.delete(note)
        db.commit()
