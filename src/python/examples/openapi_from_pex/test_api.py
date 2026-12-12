"""Tests for the example FastAPI service and its OpenAPI export entry point."""

import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from examples.openapi_from_pex.api import (
    Note,
    app,
    export_openapi,
    get_note,
    get_status,
    list_notes,
)


def test_get_status_returns_ok() -> None:
    assert get_status() == {"status": "ok"}


def test_list_notes_returns_placeholder_note() -> None:
    notes = list_notes()
    assert len(notes) == 1
    assert isinstance(notes[0], Note)
    assert notes[0].id == "welcome"


def test_get_note_returns_existing_note() -> None:
    note = get_note("welcome")
    assert note.title == "Welcome"


def test_get_note_raises_404_when_missing() -> None:
    with pytest.raises(HTTPException) as stopped:
        get_note("missing")
    assert stopped.value.status_code == 404


def test_export_openapi_writes_openapi_json_to_default_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAPI_OUTPUT", raising=False)
    export_openapi()
    written = tmp_path / "openapi.json"
    assert written.is_file()
    raw = written.read_text(encoding="utf-8")
    assert raw.endswith("\n")
    assert json.loads(raw) == app.openapi()


def test_export_openapi_honours_openapi_output_env_var(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "custom.json"
    monkeypatch.setenv("OPENAPI_OUTPUT", str(target))
    export_openapi()
    assert json.loads(target.read_text(encoding="utf-8")) == app.openapi()
