import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text
from app.database import engine, SessionLocal
from app.models import Base, Note

@asynccontextmanager
async def lifespan(app: FastAPI):
    # For this learning project, create tables automatically at startup.
    # In a larger production system, use Alembic migrations.
    Base.metadata.create_all(bind=engine)
    yield
    engine.dispose()

app = FastAPI(title="CloudNotes API", version="1.0.0", lifespan=lifespan)

STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(default="", max_length=5000)

class NoteUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(default="", max_length=5000)

@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC_DIR / "index.html")

@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")

@app.get("/api/notes")
def list_notes():
    with SessionLocal() as db:
        notes = db.query(Note).order_by(Note.created_at.desc()).all()
        return [
            {"id": n.id, "title": n.title, "content": n.content,
             "created_at": n.created_at.isoformat()}
            for n in notes
        ]

@app.post("/api/notes", status_code=201)
def create_note(payload: NoteCreate):
    with SessionLocal() as db:
        note = Note(title=payload.title, content=payload.content)
        db.add(note)
        db.commit()
        db.refresh(note)
        return {"id": note.id, "title": note.title, "content": note.content,
                "created_at": note.created_at.isoformat()}

@app.put("/api/notes/{note_id}")
def update_note(note_id: int, payload: NoteUpdate):
    with SessionLocal() as db:
        note = db.get(Note, note_id)
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        note.title, note.content = payload.title, payload.content
        db.commit()
        db.refresh(note)
        return {"id": note.id, "title": note.title, "content": note.content,
                "created_at": note.created_at.isoformat()}

@app.delete("/api/notes/{note_id}", status_code=204)
def delete_note(note_id: int):
    with SessionLocal() as db:
        note = db.get(Note, note_id)
        if not note:
            raise HTTPException(status_code=404, detail="Note not found")
        db.delete(note)
        db.commit()
