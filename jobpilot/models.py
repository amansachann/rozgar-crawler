"""Data model shared by every adapter."""
from __future__ import annotations

from pydantic import BaseModel, field_validator


class Job(BaseModel):
    company: str
    job_id: str          # the ATS's own id; falls back to the job URL
    title: str
    location: str = ""
    posted: str = ""     # raw text from the source ("Posted Today", ISO date, ...)
    url: str
    # True when the source only gave part of the location list
    # (Workday "3 Locations"). The filter is more lenient for these.
    multi_location: bool = False

    @field_validator("job_id", "title", "location", "posted", "url", mode="before")
    @classmethod
    def _to_str(cls, v):
        return "" if v is None else str(v).strip()
