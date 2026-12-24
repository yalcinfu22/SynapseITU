"""Independent FastAPI application for WBS-13.1.

Run alongside the main SynapseITU API as a separate process/container:
    uvicorn app.dummy_university.main:app --host 0.0.0.0 --port 8001
"""

import os
from collections.abc import Mapping
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request

from app.dummy_university.models import Lab, Position, Program
from app.dummy_university.seed import LABS, POSITIONS, PROGRAMS


def _as_response(request: Request, record: Mapping[str, Any], route_name: str) -> dict[str, Any]:
    """Add a source URL that the later data agent can fetch and retain."""
    return {**record, "source_url": str(request.url_for(route_name, record_id=record["id"]))}


def _find_record(records: tuple[dict[str, Any], ...], record_id: str) -> dict[str, Any]:
    record = next((item for item in records if item["id"] == record_id), None)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return record


def create_app(scenario: str | None = None) -> FastAPI:
    """Create the dummy university service independently of SynapseITU's main app."""
    if scenario is None:
        scenario = os.getenv("DUMMY_UNIVERSITY_SCENARIO", "baseline")
    if scenario not in {"baseline", "updated", "failing"}:
        raise ValueError("Unknown dummy university scenario")

    programs = PROGRAMS
    positions = POSITIONS
    if scenario == "updated":
        programs = (
            PROGRAMS[0]
            | {
                "description": "Graduate study in computing, networks, intelligent systems, and distributed AI.",
                "updated_at": "2026-11-05T12:00:00Z",
            },
            *PROGRAMS[1:],
        )
        positions = POSITIONS[:-1]

    async def ensure_catalogue_available() -> None:
        if scenario == "failing":
            raise HTTPException(status_code=503, detail="Dummy catalogue temporarily unavailable")

    app = FastAPI(title="SynapseITU Dummy University API", version="0.1.0")

    @app.get("/health", tags=["ops"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": "dummy-university"}

    @app.get(
        "/programs",
        response_model=list[Program],
        tags=["university"],
        dependencies=[Depends(ensure_catalogue_available)],
    )
    async def list_programs(request: Request) -> list[dict[str, Any]]:
        return [_as_response(request, item, "get_program") for item in programs]

    @app.get(
        "/programs/{record_id}",
        response_model=Program,
        tags=["university"],
        dependencies=[Depends(ensure_catalogue_available)],
    )
    async def get_program(record_id: str, request: Request) -> dict[str, Any]:
        return _as_response(request, _find_record(programs, record_id), "get_program")

    @app.get(
        "/labs",
        response_model=list[Lab],
        tags=["university"],
        dependencies=[Depends(ensure_catalogue_available)],
    )
    async def list_labs(request: Request) -> list[dict[str, Any]]:
        return [_as_response(request, item, "get_lab") for item in LABS]

    @app.get(
        "/labs/{record_id}",
        response_model=Lab,
        tags=["university"],
        dependencies=[Depends(ensure_catalogue_available)],
    )
    async def get_lab(record_id: str, request: Request) -> dict[str, Any]:
        return _as_response(request, _find_record(LABS, record_id), "get_lab")

    @app.get(
        "/positions",
        response_model=list[Position],
        tags=["university"],
        dependencies=[Depends(ensure_catalogue_available)],
    )
    async def list_positions(request: Request) -> list[dict[str, Any]]:
        return [_as_response(request, item, "get_position") for item in positions]

    @app.get(
        "/positions/{record_id}",
        response_model=Position,
        tags=["university"],
        dependencies=[Depends(ensure_catalogue_available)],
    )
    async def get_position(record_id: str, request: Request) -> dict[str, Any]:
        return _as_response(request, _find_record(positions, record_id), "get_position")

    return app


app = create_app()
