"""Routes for browsing the curriculum. A vertical slice: this feature's
routes live here, not in `app/main.py` — see `app/curriculum/service.py`
for the lookups they call, and `app/curriculum/loader.py` for how
`request.app.state.curriculum` got there in the first place.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.curriculum.service import get_phase, get_topic
from app.templates import templates

router = APIRouter()


@router.get("/curriculum")
def curriculum_index(request: Request):
    curriculum = request.app.state.curriculum
    return templates.TemplateResponse(
        request,
        "curriculum_index.html",
        {"phases": curriculum.phases, "planned_phases": curriculum.planned_phases},
    )


@router.get("/curriculum/{phase_slug}")
def phase_page(request: Request, phase_slug: str):
    curriculum = request.app.state.curriculum
    phase = get_phase(curriculum, phase_slug)
    if phase is None:
        raise HTTPException(status_code=404, detail=f"No phase '{phase_slug}'")
    return templates.TemplateResponse(request, "phase.html", {"phase": phase})


@router.get("/curriculum/{phase_slug}/{topic_slug}")
def topic_page(request: Request, phase_slug: str, topic_slug: str):
    curriculum = request.app.state.curriculum
    topic = get_topic(curriculum, phase_slug, topic_slug)
    if topic is None:
        raise HTTPException(
            status_code=404, detail=f"No topic '{topic_slug}' in phase '{phase_slug}'"
        )
    # The phase too, for the breadcrumb back to it. It exists: get_topic just
    # found a topic inside it.
    phase = get_phase(curriculum, phase_slug)
    return templates.TemplateResponse(
        request, "topic.html", {"phase": phase, "topic": topic}
    )
