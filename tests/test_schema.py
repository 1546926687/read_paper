"""Schema roundtrip + validation tests."""
import json
import pytest
from pydantic import ValidationError
from tools.schema import (
    Anchor, Claim, Direction, KeyQuestion, PaperMeta, Plan,
    ReaderClaims, Verdict, JudgeOutput, JudgeClaim,
    ParsedPaper, ParsedPaperSection,
)


def test_anchor_roundtrip():
    a = Anchor(section="4.2", page=7, quote="we observe a 30% reduction")
    dumped = a.model_dump()
    loaded = Anchor.model_validate(dumped)
    assert loaded == a


def test_claim_requires_anchor():
    with pytest.raises(ValidationError):
        Claim(claim="something", type="fact", author_voice=True)


def test_claim_quote_cannot_be_empty():
    with pytest.raises(ValidationError):
        Claim(
            claim="something",
            anchor=Anchor(section="1", page=1, quote=""),
            type="fact",
            author_voice=True,
        )


def test_plan_full_roundtrip():
    plan = Plan(
        paper_meta=PaperMeta(title="T", authors=["A", "B"], venue="ICLR", year=2025),
        tldr="A short paper.",
        directions=[Direction(id="D1", title="x", rationale="y", anchors_hint=["1", "2"])],
        key_questions=[KeyQuestion(id="Q1", question="why?", direction_id="D1")],
        must_ground=["the 30% number"],
    )
    j = plan.model_dump_json()
    loaded = Plan.model_validate_json(j)
    assert loaded == plan


def test_verdict_enum():
    v = Verdict(verdict="overgeneralization", explanation="too strong")
    assert v.verdict == "overgeneralization"
    with pytest.raises(ValidationError):
        Verdict(verdict="invalid", explanation="x")


def test_reader_claims_by_direction_keyed_by_id():
    rc = ReaderClaims(
        by_direction={
            "D1": [
                Claim(
                    claim="x",
                    anchor=Anchor(section="1", page=1, quote="some quote"),
                    type="fact",
                    author_voice=True,
                )
            ]
        },
        by_question={"Q1": {"answer": "y", "supporting_claim_ids": ["c1"]}},
    )
    assert rc.by_direction["D1"][0].claim == "x"


def test_judge_output_structure():
    j = JudgeOutput(
        agreed=[],
        unique=[],
        conflicts_resolved=[],
        conflicts_unresolved=[],
        coverage_report={
            "covered_directions": ["D1"],
            "uncovered_directions": [],
            "covered_questions": ["Q1"],
            "uncovered_questions": [],
        },
    )
    assert j.coverage_report.covered_directions == ["D1"]


def test_parsed_paper_roundtrip():
    pp = ParsedPaper(
        title="T",
        authors=["A"],
        sections=[ParsedPaperSection(id="1", title="Intro")],
        pages={"1": "page one"},
    )
    j = pp.model_dump_json()
    loaded = ParsedPaper.model_validate_json(j)
    assert loaded.page_text(1) == "page one"
    assert loaded.page_text(99) == ""
