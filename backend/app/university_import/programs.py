"""Read and validate one program from the Dummy University API."""

import re
from typing import Literal

import httpx
from pydantic import AwareDatetime, BaseModel, HttpUrl


class Program(BaseModel):
    id: str
    university_id: str
    name: str
    description: str
    updated_at: AwareDatetime
    source_url: HttpUrl
    department: str
    degree_level: Literal["BSc", "MSc", "PhD"]


async def fetch_program(client: httpx.AsyncClient, program_id: str, university_id: str) -> Program:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", program_id):
        raise ValueError("Invalid Dummy University program ID")

    response = await client.get(f"/programs/{program_id}")
    response.raise_for_status()
    program = Program.model_validate(response.json())
    if program.id != program_id or program.university_id != university_id:
        raise ValueError("Program identity does not match the configured Dummy University source")
    if not program.name.strip() or not program.department.strip():
        raise ValueError("Program name and department must be nonblank")
    return program
