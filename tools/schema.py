"""Pydantic models for all pipeline artifacts.

These models double as documentation and as runtime schema validation.
The subagents output JSON conforming to these shapes; deterministic tools
read / write JSON using these models.
"""
from typing import Literal
from pydantic import BaseModel, Field


class Anchor(BaseModel):
    section: str
    page: int
    quote: str = Field(min_length=1)


class Claim(BaseModel):
    claim: str = Field(min_length=1)
    anchor: Anchor
    type: Literal["fact", "method", "result", "limitation"]
    author_voice: bool
    # filled by verify_anchors.py
    anchor_exists: bool | None = None
    match_window_offset: int | None = None
    match_score: float | None = None
    best_candidate: str | None = None


class Direction(BaseModel):
    id: str
    title: str
    rationale: str
    anchors_hint: list[str] = Field(default_factory=list)


class KeyQuestion(BaseModel):
    id: str
    question: str
    direction_id: str


class PaperMeta(BaseModel):
    title: str
    authors: list[str]
    venue: str | None = None
    year: int | None = None


class Plan(BaseModel):
    paper_meta: PaperMeta
    tldr: str
    directions: list[Direction]
    key_questions: list[KeyQuestion]
    must_ground: list[str] = Field(default_factory=list)


class QuestionAnswer(BaseModel):
    answer: str
    supporting_claim_ids: list[str]


class ReaderClaims(BaseModel):
    by_direction: dict[str, list[Claim]]
    by_question: dict[str, QuestionAnswer]


class Verdict(BaseModel):
    verdict: Literal["pass", "overgeneralization", "wrong_voice", "anchor_missing"]
    explanation: str


class VerdictMap(BaseModel):
    """Top-level shape of reader_<x>/verdict.json."""
    verdicts: dict[str, Verdict]


class JudgeClaim(Claim):
    """Claim as used in judge.json — adds confidence + source fields."""
    confidence: Literal["high", "medium"]
    source: list[Literal["a", "b"]]


class ConflictResolved(BaseModel):
    winner_claim: JudgeClaim
    loser_claim: Claim
    judge_reasoning: str


class ConflictUnresolved(BaseModel):
    a_claim: Claim
    b_claim: Claim
    note: str


class CoverageReport(BaseModel):
    covered_directions: list[str]
    uncovered_directions: list[str]
    covered_questions: list[str]
    uncovered_questions: list[str]


class JudgeOutput(BaseModel):
    agreed: list[JudgeClaim]
    unique: list[JudgeClaim]
    conflicts_resolved: list[ConflictResolved]
    conflicts_unresolved: list[ConflictUnresolved]
    coverage_report: CoverageReport


class ParsedPaperSection(BaseModel):
    id: str
    title: str


class ParsedPaper(BaseModel):
    """Shape of structure.json produced by parse_pdf.py.

    `pages` keys are stringified ints to survive JSON roundtrip ("1", "2", ...).
    Use int(k) when iterating, or call `.page_text(n)` for safe lookup.
    """
    title: str
    authors: list[str]
    sections: list[ParsedPaperSection]
    pages: dict[str, str]

    def page_text(self, page_num: int) -> str:
        """Convenience accessor that handles the str-key convention."""
        return self.pages.get(str(page_num), "")
