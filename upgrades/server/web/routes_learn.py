"""API routes for the interactive 'Learn' curriculum and persistent lesson progress."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from server.core import learn_curriculum

router = APIRouter()


@router.get("/learn/curriculum")
def learn_get_curriculum() -> dict:
    """Return all tracks, interactive lessons, and the user's saved completion state."""
    return learn_curriculum.get_curriculum_payload()


class LessonBody(BaseModel):
    lesson_id: str


@router.post("/learn/complete")
def learn_complete(body: LessonBody) -> JSONResponse:
    """Mark a lesson completed and persist progress."""
    prog = learn_curriculum.mark_completed(body.lesson_id)
    return JSONResponse({"ok": True, "progress": prog})


@router.post("/learn/visit")
def learn_visit(body: LessonBody) -> JSONResponse:
    """Remember the most recently opened lesson."""
    prog = learn_curriculum.set_last_lesson(body.lesson_id)
    return JSONResponse({"ok": True, "progress": prog})


@router.post("/learn/reset")
def learn_reset() -> JSONResponse:
    """Clear lesson completion progress."""
    prog = learn_curriculum.reset_progress()
    return JSONResponse({"ok": True, "progress": prog})
