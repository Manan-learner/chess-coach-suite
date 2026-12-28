"""API routes for the interactive 'Learn' curriculum, 3,733 ECO book openings, and progress."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from server.core import learn_curriculum
from server.core import openings

router = APIRouter()


@router.get("/learn/curriculum")
def learn_get_curriculum() -> dict:
    """Return all tracks, interactive lessons, ECO catalog summary, and saved progress."""
    payload = learn_curriculum.get_curriculum_payload()
    payload["openings_summary"] = openings.catalog_summary()
    return payload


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


# --- All 3,733 Lichess CC0 ECO Book Openings (A00-E99) ----------------------------------------

@router.get("/learn/openings")
def learn_search_openings(q: str = "", vol: str = "", limit: int = 60, offset: int = 0) -> dict:
    """Search and filter the full 3,733-line ECO book openings catalog."""
    return openings.search_openings(q=q, vol=vol, limit=limit, offset=offset)


@router.get("/learn/opening/{opening_id}")
def learn_opening_detail(opening_id: str) -> JSONResponse:
    """Step-by-step FENs, bracketed plain-English moves, and sub-variations for one book opening."""
    detail = openings.opening_detail(opening_id)
    if not detail:
        return JSONResponse({"error": "Opening not found."}, status_code=404)
    return JSONResponse(detail)


class OpeningBody(BaseModel):
    opening_id: str


@router.post("/learn/opening/complete")
def learn_opening_complete(body: OpeningBody) -> JSONResponse:
    """Record a practiced book opening in persistent progress."""
    prog = learn_curriculum.mark_opening_practiced(body.opening_id)
    return JSONResponse({"ok": True, "progress": prog})
