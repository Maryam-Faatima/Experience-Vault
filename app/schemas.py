"""Pydantic schemas: every model output that code consumes is validated against these."""
from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

Kind = Literal["project", "work", "education", "certificate", "award", "other"]
DATE_RE = re.compile(r"^\d{4}(-(0[1-9]|1[0-2]))?$")


class ExtractedEntry(BaseModel):
    title: str = Field(min_length=5)
    kind: Kind = "project"
    section: Optional[str] = None  # heading of the CV section this came from (used for kind other)
    role: Optional[str] = None
    organisation: Optional[str] = None
    start: Optional[str] = None
    end: Optional[str] = None  # None with "present" handled by the normaliser
    url: Optional[str] = None
    description: str = ""
    tech_stack: list[str] = Field(default_factory=list)
    impact: list[str] = Field(default_factory=list)
    span: Optional[str] = None  # short quote from the source this entry came from

    @field_validator("start", "end")
    @classmethod
    def _date(cls, v):
        if v in (None, ""):
            return None
        if not DATE_RE.match(v):
            raise ValueError(f"date must be YYYY or YYYY-MM, got {v!r}")
        return v

    @model_validator(mode="after")
    def _order(self):
        if self.start and self.end and self.end < self.start:
            raise ValueError("end before start")
        return self


class ExtractionResult(BaseModel):
    entries: list[ExtractedEntry]


class Requirement(BaseModel):
    text: str
    skills: list[str] = Field(default_factory=list)
    priority: Literal["must", "nice"] = "must"


class JDParse(BaseModel):
    title: str = ""
    requirements: list[Requirement]


class Claim(BaseModel):
    kind: Literal["tool", "number", "date", "role", "outcome", "other"] = "other"
    value: str
    evidence_ids: list[int] = Field(default_factory=list)


class Bullet(BaseModel):
    text: str = Field(min_length=5)
    entry_id: int
    claims: list[Claim] = Field(default_factory=list)


class WriterOutput(BaseModel):
    summary: str = ""
    bullets: list[Bullet]


class ClaimJudgement(BaseModel):
    label: Literal["supported", "exaggerated", "unsupported"]
    reason: str = ""


class JudgeOutput(BaseModel):
    judgements: list[ClaimJudgement]


class DupJudgement(BaseModel):
    label: Literal["same", "related", "different"]
    conflicting_fields: list[str] = Field(default_factory=list)
    reason: str = ""


class ToolPlan(BaseModel):
    tool: str
    args: dict = Field(default_factory=dict)
    reason: str = ""
