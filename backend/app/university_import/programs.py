"""Read and validate one program from the Dummy University API."""

import re

import httpx

from app.university_import.records import Program


async def fetch_program(client: httpx.AsyncClient, program_id: str, university_id: str) -> Program:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", program_id):
        raise ValueError("Invalid Dummy University program ID")

    response = await client.get(f"/programs/{program_id}")
    response.raise_for_status()
    program = Program.model_validate(response.json())
    if program.id != program_id or program.university_id != university_id:
        raise ValueError("Program identity does not match the configured Dummy University source")
    return program
