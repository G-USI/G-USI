"""Minimal FastAPI service demonstrating `openapi_from_pex` with placeholder data."""

import json
import os
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, HTTPException


@dataclass
class Note:
    """Response model for a note entry."""

    id: str
    title: str
    body: str


_NOTES: dict[str, Note] = {
    "welcome": Note(
        id="welcome",
        title="Welcome",
        body="Example service whose OpenAPI document is built by Pants.",
    ),
}

app = FastAPI(title="Notes Example", version="0.1.0")


@app.get("/status", operation_id="get_status")
def get_status() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/notes", operation_id="list_notes")
def list_notes() -> list[Note]:
    return list(_NOTES.values())


@app.get("/notes/{note_id}", operation_id="get_note")
def get_note(note_id: str) -> Note:
    note = _NOTES.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found")
    return note


def export_openapi() -> None:
    """Write the application's OpenAPI document to `$OPENAPI_OUTPUT` (default `openapi.json`)."""
    output = Path(os.environ.get("OPENAPI_OUTPUT", "openapi.json"))
    document = json.dumps(app.openapi(), indent=2, allow_nan=False) + "\n"
    output.write_text(document, encoding="utf-8")
