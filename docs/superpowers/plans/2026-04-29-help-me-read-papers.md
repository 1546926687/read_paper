# help-me-read-papers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a reliability-first single-paper reading pipeline that produces narrative-style 带读 articles where every claim traces back to a verifiable source anchor (section + page + quote).

**Architecture:** Claude Code-hosted agent orchestration. Five subagents (planner / reader×2 / verifier / judge / synthesizer) are dispatched via Task tool; deterministic work (PDF parsing, anchor matching, manifest generation) runs as Python scripts via Bash tool. Pipeline state lives entirely in `runs/<slug>-<ts>/` filesystem, no in-memory orchestrator. Reliability comes from a five-line defense: reader anchor contract → Python fuzzy match → LLM semantic check → cross-validation → post-synthesis re-scan.

**Tech Stack:** Python 3.11+; Marker (PDF parsing); rapidfuzz (fuzzy match); Pydantic (schemas); pytest; PyMuPDF (fallback parser); Claude Code (subagent runtime + slash commands)

**Working directory:** `/Users/bytedance/Develop/help_me_read_papers/` (independent git repo on `main` branch)

**Spec reference:** `docs/superpowers/specs/2026-04-29-help-me-read-papers-design.md`

---

## Task 1: Bootstrap project skeleton

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `tools/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/conftest.py`
- Create: `tests/fixtures/papers/.gitkeep`

- [ ] **Step 1: Create pyproject.toml**

```toml
[project]
name = "help-me-read-papers"
version = "0.1.0"
description = "Reliability-first paper reading pipeline using Claude Code subagents"
requires-python = ">=3.11"
dependencies = [
    "marker-pdf>=1.2.0",
    "rapidfuzz>=3.6.0",
    "pydantic>=2.5.0",
    "pymupdf>=1.23.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = [
    "slow: marks tests requiring Marker model download (skip with -m 'not slow')",
    "e2e: end-to-end smoke tests requiring real PDF fixtures",
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"
```

- [ ] **Step 2: Create .gitignore**

```
__pycache__/
*.pyc
.venv/
.pytest_cache/
.ruff_cache/
*.egg-info/
dist/
build/

# Pipeline runtime artifacts
runs/

# Local PDF fixtures (don't commit potentially copyrighted papers)
tests/fixtures/papers/*.pdf
!tests/fixtures/papers/.gitkeep
```

- [ ] **Step 3: Create empty package init files**

`tools/__init__.py`:
```python
```

`tests/__init__.py`:
```python
```

- [ ] **Step 4: Create tests/conftest.py**

```python
"""Shared pytest fixtures for help-me-read-papers tests."""
from pathlib import Path
import pytest


@pytest.fixture
def tmp_run_dir(tmp_path: Path) -> Path:
    """Returns a fresh runs/<slug>-<ts>/ -style workspace for tests."""
    run_dir = tmp_path / "runs" / "fixture-run"
    run_dir.mkdir(parents=True)
    (run_dir / "parsed").mkdir()
    (run_dir / "reader_a").mkdir()
    (run_dir / "reader_b").mkdir()
    return run_dir


@pytest.fixture
def fixture_paper_md() -> str:
    """Synthetic paper.md text covering common edge cases."""
    return """# Test Paper

## 1 Introduction

This paper introduces a new method for X. Prior work by Smith et al. (2020) showed
that Y is effective. We extend this to Z.

## 2 Method

Our approach combines A and B. We define the loss function as L = a + b. We observe
a 30% reduction in training instability when applying load balance loss.

## 3 Results

Table 1 shows our model achieves 87.3% accuracy on the benchmark.

## 4 Limitations

The method requires significant compute. We did not test on languages other than English.
"""


@pytest.fixture
def fixture_paper_md_path(tmp_run_dir: Path, fixture_paper_md: str) -> Path:
    """Writes the synthetic paper to disk and returns the path."""
    paper_path = tmp_run_dir / "parsed" / "paper.md"
    paper_path.write_text(fixture_paper_md)
    return paper_path
```

- [ ] **Step 5: Create tests/fixtures/papers/.gitkeep**

Empty file (so the directory survives `git add`).

- [ ] **Step 6: Verify pytest runs (no tests yet, no errors)**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest --collect-only`
Expected: `collected 0 items` with no errors.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml .gitignore tools/__init__.py tests/__init__.py tests/conftest.py tests/fixtures/papers/.gitkeep
git commit -m "$(cat <<'EOF'
chore: bootstrap project skeleton + dependencies

Set up Python package layout, pytest config, and shared fixtures.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 2: Pydantic schemas (tools/schema.py)

**Files:**
- Create: `tools/schema.py`
- Create: `tests/test_schema.py`

- [ ] **Step 1: Write the failing test**

`tests/test_schema.py`:
```python
"""Schema roundtrip + validation tests."""
import json
import pytest
from pydantic import ValidationError
from tools.schema import (
    Anchor, Claim, Direction, KeyQuestion, PaperMeta, Plan,
    ReaderClaims, Verdict, JudgeOutput, JudgeClaim,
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
    assert j.coverage_report["covered_directions"] == ["D1"]
```

- [ ] **Step 2: Run test, verify it fails**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_schema.py -v`
Expected: `ImportError` or `ModuleNotFoundError` for `tools.schema`.

- [ ] **Step 3: Implement tools/schema.py**

```python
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
    match_offset: int | None = None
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
```

- [ ] **Step 4: Run tests, verify pass**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_schema.py -v`
Expected: all tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/schema.py tests/test_schema.py
git commit -m "$(cat <<'EOF'
feat: add Pydantic schemas for all pipeline artifacts

Defines Plan, ReaderClaims, Verdict, JudgeOutput and supporting models.
Schemas double as runtime validation for both subagent JSON output and
deterministic tool I/O.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 3: PDF parser (tools/parse_pdf.py)

**Files:**
- Create: `tools/parse_pdf.py`
- Create: `tests/test_parse_pdf.py`

**Note on Marker API:** Marker (`marker-pdf`) is the primary parser. It may need a one-time model download on first run. The unit test below mocks Marker; the slow integration test (marked `@pytest.mark.slow`) runs the real model. If Marker's API differs from what's shown, adjust the import paths but keep the same I/O contract.

- [ ] **Step 1: Write the failing test**

`tests/test_parse_pdf.py`:
```python
"""Tests for tools/parse_pdf.py."""
import json
from pathlib import Path
from unittest.mock import patch, MagicMock
import pytest

from tools.parse_pdf import parse_pdf, build_structure


def test_build_structure_extracts_sections():
    """Given Marker-style markdown, extract section tree + page map."""
    markdown = """# Attention Is All You Need

## 1 Introduction

Recurrent models have...

## 2 Background

Self-attention is...

## 3 Method

We propose...
"""
    page_text = {1: "Recurrent models have...", 2: "Self-attention is...", 3: "We propose..."}
    structure = build_structure(
        title="Attention Is All You Need",
        authors=["Vaswani"],
        markdown=markdown,
        page_text=page_text,
    )
    assert structure["title"] == "Attention Is All You Need"
    assert len(structure["sections"]) == 3
    assert structure["sections"][0]["id"] == "1"
    assert structure["sections"][0]["title"] == "Introduction"
    assert structure["pages"]["1"] == "Recurrent models have..."


def test_build_structure_handles_no_sections():
    structure = build_structure(
        title="Short", authors=[], markdown="Just one paragraph.", page_text={1: "x"},
    )
    assert structure["sections"] == []


def test_parse_pdf_writes_outputs(tmp_path: Path):
    """parse_pdf writes paper.md and structure.json."""
    pdf_path = tmp_path / "fake.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nfake")
    out_dir = tmp_path / "parsed"
    out_dir.mkdir()

    with patch("tools.parse_pdf.run_marker") as mock_marker:
        mock_marker.return_value = {
            "title": "Mock Paper",
            "authors": ["Alice"],
            "markdown": "# Mock Paper\n\n## 1 Intro\n\nText.\n",
            "page_text": {1: "Mock Paper Text."},
        }
        parse_pdf(pdf_path, out_dir)

    assert (out_dir / "paper.md").exists()
    structure = json.loads((out_dir / "structure.json").read_text())
    assert structure["title"] == "Mock Paper"
    assert structure["pages"]["1"] == "Mock Paper Text."


@pytest.mark.slow
def test_parse_pdf_real_marker(tmp_path: Path):
    """Integration test: run real Marker on a fixture PDF (skip with -m 'not slow')."""
    fixture = Path(__file__).parent / "fixtures" / "papers" / "short.pdf"
    if not fixture.exists():
        pytest.skip("place a small academic PDF at tests/fixtures/papers/short.pdf to run")
    out_dir = tmp_path / "parsed"
    out_dir.mkdir()
    parse_pdf(fixture, out_dir)
    assert (out_dir / "paper.md").stat().st_size > 100
    structure = json.loads((out_dir / "structure.json").read_text())
    assert len(structure["sections"]) >= 1
```

- [ ] **Step 2: Run test, verify it fails**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_parse_pdf.py -v`
Expected: `ModuleNotFoundError` for `tools.parse_pdf`.

- [ ] **Step 3: Implement tools/parse_pdf.py**

```python
"""PDF → structured markdown + section tree.

Primary parser is Marker. PyMuPDF is reserved as a fallback when Marker
fails (signaled by an exception or empty output). The tool writes:
  - paper.md          : full markdown
  - structure.json    : { title, authors, sections, pages }

CLI:
  python -m tools.parse_pdf <input.pdf> <output_dir>
"""
import argparse
import json
import re
import sys
from pathlib import Path


SECTION_RE = re.compile(r"^##\s+(\d+(?:\.\d+)*)\s+(.+)$", re.MULTILINE)


def run_marker(pdf_path: Path) -> dict:
    """Run Marker and return a normalized dict.

    Returns: { title, authors, markdown, page_text }
    page_text is a dict[int, str] with 1-indexed page numbers.
    """
    from marker.converters.pdf import PdfConverter
    from marker.models import create_model_dict
    from marker.output import text_from_rendered

    converter = PdfConverter(artifact_dict=create_model_dict())
    rendered = converter(str(pdf_path))
    markdown, metadata, _ = text_from_rendered(rendered)

    title = metadata.get("title") or _guess_title(markdown)
    authors = metadata.get("authors") or []
    page_text = _extract_page_text(rendered)

    return {
        "title": title,
        "authors": authors,
        "markdown": markdown,
        "page_text": page_text,
    }


def _guess_title(markdown: str) -> str:
    """Fallback title: first H1 line."""
    for line in markdown.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return "Untitled"


def _extract_page_text(rendered) -> dict[int, str]:
    """Try to pull per-page text from Marker's rendered output.

    Marker exposes pages via rendered.pages or rendered.children depending
    on version. If neither works, fall back to a single-page bucket.
    """
    pages = getattr(rendered, "pages", None) or getattr(rendered, "children", None)
    if not pages:
        return {1: getattr(rendered, "markdown", "") or str(rendered)}
    out = {}
    for i, page in enumerate(pages, start=1):
        out[i] = getattr(page, "html", "") or getattr(page, "markdown", "") or ""
    return out


def fallback_pymupdf(pdf_path: Path) -> dict:
    """Used when Marker raises or returns empty output."""
    import fitz  # pymupdf

    doc = fitz.open(pdf_path)
    page_text = {}
    md_parts = []
    for i, page in enumerate(doc, start=1):
        text = page.get_text()
        page_text[i] = text
        md_parts.append(text)
    doc.close()

    markdown = "\n\n".join(md_parts)
    return {
        "title": _guess_title(markdown),
        "authors": [],
        "markdown": markdown,
        "page_text": page_text,
    }


def build_structure(*, title: str, authors: list[str], markdown: str, page_text: dict[int, str]) -> dict:
    """Build the structure.json content from parsed markdown + page map."""
    sections = []
    for match in SECTION_RE.finditer(markdown):
        sec_id, sec_title = match.group(1), match.group(2).strip()
        sections.append({"id": sec_id, "title": sec_title})

    return {
        "title": title,
        "authors": authors,
        "sections": sections,
        "pages": {str(k): v for k, v in page_text.items()},
    }


def parse_pdf(pdf_path: Path, out_dir: Path) -> None:
    """Top-level entry. Writes paper.md and structure.json into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = run_marker(pdf_path)
        if not result.get("markdown") or len(result["markdown"]) < 100:
            raise RuntimeError("marker produced empty/short output")
    except Exception as e:
        sys.stderr.write(f"[parse_pdf] Marker failed: {e}; falling back to pymupdf\n")
        result = fallback_pymupdf(pdf_path)

    structure = build_structure(
        title=result["title"],
        authors=result["authors"],
        markdown=result["markdown"],
        page_text=result["page_text"],
    )

    (out_dir / "paper.md").write_text(result["markdown"], encoding="utf-8")
    (out_dir / "structure.json").write_text(json.dumps(structure, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(f"[parse_pdf] wrote {out_dir/'paper.md'} ({len(result['markdown'])} chars)\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_path", type=Path)
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args()
    parse_pdf(args.pdf_path, args.out_dir)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run unit tests (skip slow)**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_parse_pdf.py -v -m 'not slow'`
Expected: 3 tests PASS, 1 SKIPPED (the `@pytest.mark.slow` one).

- [ ] **Step 5: Commit**

```bash
git add tools/parse_pdf.py tests/test_parse_pdf.py
git commit -m "$(cat <<'EOF'
feat: add PDF parser with Marker primary + PyMuPDF fallback

parse_pdf writes paper.md and structure.json. Marker fails -> auto-fallback.
Section tree extracted from "## N Title" headings. Per-page text preserved
via rendered.pages.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 4: Anchor verifier (tools/verify_anchors.py)

**Files:**
- Create: `tools/verify_anchors.py`
- Create: `tests/test_verify_anchors.py`

- [ ] **Step 1: Write the failing test**

`tests/test_verify_anchors.py`:
```python
"""Tests for tools/verify_anchors.py."""
import json
from pathlib import Path
import pytest

from tools.verify_anchors import find_quote, verify_anchors


def test_find_quote_exact_match():
    paper = "We observe a 30% reduction in training instability."
    score, offset = find_quote("We observe a 30% reduction", paper)
    assert score >= 95
    assert offset == 0


def test_find_quote_fuzzy_match():
    """Minor whitespace / punctuation drift still matches."""
    paper = "We observe  a 30%   reduction  in training  instability."
    score, offset = find_quote("We observe a 30% reduction in training instability", paper)
    assert score >= 90


def test_find_quote_no_match():
    paper = "Completely unrelated text here."
    score, offset = find_quote("we observe a 30% reduction", paper)
    assert score < 90
    assert offset == -1


def test_find_quote_handles_unicode_whitespace():
    paper = "We observe a 30% reduction."
    score, _ = find_quote("We observe a 30% reduction", paper)
    assert score >= 90


def test_verify_anchors_marks_pass_and_fail(tmp_run_dir: Path, fixture_paper_md_path: Path):
    claims = {
        "by_direction": {
            "D1": [
                {
                    "claim": "load balance loss helps stability",
                    "anchor": {
                        "section": "2",
                        "page": 1,
                        "quote": "we observe a 30% reduction in training instability",
                    },
                    "type": "result",
                    "author_voice": True,
                },
                {
                    "claim": "fabricated finding",
                    "anchor": {
                        "section": "9",
                        "page": 99,
                        "quote": "the model achieves 99.99% accuracy on Mars climate data",
                    },
                    "type": "result",
                    "author_voice": True,
                },
            ]
        },
        "by_question": {},
    }
    claims_path = tmp_run_dir / "reader_a" / "claims.json"
    claims_path.write_text(json.dumps(claims))

    out = verify_anchors(claims_path, fixture_paper_md_path)
    out_data = json.loads(out.read_text())

    direction_claims = out_data["by_direction"]["D1"]
    assert direction_claims[0]["anchor_exists"] is True
    assert direction_claims[0]["match_offset"] >= 0
    assert direction_claims[1]["anchor_exists"] is False
    assert "best_candidate" in direction_claims[1]
```

- [ ] **Step 2: Run test, verify it fails**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_verify_anchors.py -v`
Expected: `ModuleNotFoundError` for `tools.verify_anchors`.

- [ ] **Step 3: Implement tools/verify_anchors.py**

```python
"""Anchor existence checker.

Reads reader_<x>/claims.json + parsed/paper.md.
Writes reader_<x>/claims_anchored.json (same shape, each claim gains
anchor_exists / match_offset / best_candidate).

CLI:
  python -m tools.verify_anchors <claims.json> <paper.md> [<output.json>]
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

from rapidfuzz import fuzz

DEFAULT_THRESHOLD = 90


def _normalize(s: str) -> str:
    """Collapse whitespace, NFKC normalize."""
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def find_quote(quote: str, paper_text: str, threshold: int = DEFAULT_THRESHOLD) -> tuple[int, int]:
    """Search for quote in paper. Returns (score, offset).

    score is the rapidfuzz partial_ratio (0-100). offset is the character
    position in the original paper_text where the best match starts, or
    -1 if score < threshold.

    Strategy: split paper into overlapping windows of size len(quote)*1.5
    and find the highest-scoring window.
    """
    norm_quote = _normalize(quote)
    norm_paper = _normalize(paper_text)
    if not norm_quote:
        return 0, -1

    win = max(len(norm_quote) + 50, 80)
    step = max(win // 4, 20)
    best_score, best_idx = 0, -1
    for i in range(0, max(1, len(norm_paper) - win + 1), step):
        window = norm_paper[i : i + win]
        score = fuzz.partial_ratio(norm_quote, window)
        if score > best_score:
            best_score, best_idx = score, i
        if best_score >= 100:
            break

    if best_score < threshold:
        return best_score, -1
    return best_score, best_idx


def best_candidate(quote: str, paper_text: str, max_len: int = 200) -> str:
    """When no good match, return the highest-scoring window for diagnostics."""
    norm_paper = _normalize(paper_text)
    norm_quote = _normalize(quote)
    win = max(len(norm_quote) + 50, 80)
    step = max(win // 4, 20)
    best_score, best_idx = 0, 0
    for i in range(0, max(1, len(norm_paper) - win + 1), step):
        window = norm_paper[i : i + win]
        score = fuzz.partial_ratio(norm_quote, window)
        if score > best_score:
            best_score, best_idx = score, i
    return norm_paper[best_idx : best_idx + max_len]


def verify_anchors(claims_path: Path, paper_md_path: Path, out_path: Path | None = None) -> Path:
    """Annotate every claim in claims_path with anchor verification fields.

    Writes to out_path (defaults to claims_path's parent / claims_anchored.json).
    Returns the output path.
    """
    claims = json.loads(claims_path.read_text(encoding="utf-8"))
    paper = paper_md_path.read_text(encoding="utf-8")

    for direction_id, claim_list in claims.get("by_direction", {}).items():
        for claim in claim_list:
            quote = claim["anchor"]["quote"]
            score, offset = find_quote(quote, paper)
            claim["anchor_exists"] = offset >= 0
            claim["match_offset"] = offset if offset >= 0 else None
            claim["match_score"] = score
            if offset < 0:
                claim["best_candidate"] = best_candidate(quote, paper)

    out_path = out_path or (claims_path.parent / "claims_anchored.json")
    out_path.write_text(json.dumps(claims, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(f"[verify_anchors] wrote {out_path}\n")
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims_path", type=Path)
    ap.add_argument("paper_md_path", type=Path)
    ap.add_argument("out_path", type=Path, nargs="?")
    args = ap.parse_args()
    verify_anchors(args.claims_path, args.paper_md_path, args.out_path)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests, verify pass**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_verify_anchors.py -v`
Expected: 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/verify_anchors.py tests/test_verify_anchors.py
git commit -m "$(cat <<'EOF'
feat: add anchor existence verifier with fuzzy match

verify_anchors uses rapidfuzz.partial_ratio over sliding windows to find
quote evidence in paper.md. Score threshold 90. Failures get a
best_candidate field for the reader's revise loop to learn from.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 5: Final verifier (tools/verify_final.py)

**Files:**
- Create: `tools/verify_final.py`
- Create: `tests/test_verify_final.py`

- [ ] **Step 1: Write the failing test**

`tests/test_verify_final.py`:
```python
"""Tests for tools/verify_final.py — the post-synthesis quote re-scan."""
import json
from pathlib import Path
import pytest

from tools.verify_final import extract_footnotes, verify_final


def test_extract_footnotes_basic():
    md = """
Some prose.[^1] More prose.[^2]

---
## 锚点索引
[^1]: §4.2, p.7, "we observe a 30% reduction in training instability"
[^2]: §3.1, p.4, "load balance loss let us scale"
"""
    fns = extract_footnotes(md)
    assert len(fns) == 2
    assert fns[0]["id"] == "1"
    assert fns[0]["section"] == "4.2"
    assert fns[0]["page"] == 7
    assert fns[0]["quote"].startswith("we observe a 30%")


def test_extract_footnotes_handles_unicode_section():
    md = """[^1]: §4.2.1, p.10, "中文 quote"\n"""
    fns = extract_footnotes(md)
    assert fns[0]["quote"] == "中文 quote"


def test_verify_final_pass_when_all_anchors_match(tmp_run_dir: Path, fixture_paper_md_path: Path):
    final_md = tmp_run_dir / "final.md"
    final_md.write_text("""
The paper claims load balance loss helps.[^1]

---
## 锚点索引
[^1]: §2, p.1, "we observe a 30% reduction in training instability"
""")
    judge = tmp_run_dir / "judge.json"
    judge.write_text(json.dumps({
        "agreed": [{
            "claim": "load balance loss helps",
            "anchor": {"section": "2", "page": 1, "quote": "we observe a 30% reduction in training instability"},
            "type": "result", "author_voice": True,
            "confidence": "high", "source": ["a", "b"],
        }],
        "unique": [],
        "conflicts_resolved": [],
        "conflicts_unresolved": [],
        "coverage_report": {"covered_directions": [], "uncovered_directions": [],
                            "covered_questions": [], "uncovered_questions": []},
    }))

    report_path = verify_final(final_md, judge, fixture_paper_md_path)
    report = json.loads(report_path.read_text())
    assert report["total_anchors"] == 1
    assert report["passed"] == 1
    assert report["failed_anchors"] == []


def test_verify_final_fails_when_quote_not_in_paper(tmp_run_dir: Path, fixture_paper_md_path: Path):
    final_md = tmp_run_dir / "final.md"
    final_md.write_text("""
Fabricated.[^1]

---
## 锚点索引
[^1]: §9, p.99, "the model achieves 99.99% on Mars climate data"
""")
    judge = tmp_run_dir / "judge.json"
    judge.write_text(json.dumps({
        "agreed": [], "unique": [], "conflicts_resolved": [], "conflicts_unresolved": [],
        "coverage_report": {"covered_directions": [], "uncovered_directions": [],
                            "covered_questions": [], "uncovered_questions": []},
    }))

    report_path = verify_final(final_md, judge, fixture_paper_md_path)
    report = json.loads(report_path.read_text())
    assert report["passed"] == 0
    assert len(report["failed_anchors"]) == 1
    assert report["failed_anchors"][0]["reason"] == "not_in_paper"


def test_verify_final_fails_when_quote_in_paper_but_not_judge(tmp_run_dir: Path, fixture_paper_md_path: Path):
    """Synthesizer cited paper text directly without a corresponding judge claim — also a fail."""
    final_md = tmp_run_dir / "final.md"
    final_md.write_text("""
Side comment.[^1]

---
## 锚点索引
[^1]: §1, p.1, "Prior work by Smith et al"
""")
    judge = tmp_run_dir / "judge.json"
    judge.write_text(json.dumps({
        "agreed": [], "unique": [], "conflicts_resolved": [], "conflicts_unresolved": [],
        "coverage_report": {"covered_directions": [], "uncovered_directions": [],
                            "covered_questions": [], "uncovered_questions": []},
    }))

    report_path = verify_final(final_md, judge, fixture_paper_md_path)
    report = json.loads(report_path.read_text())
    assert report["passed"] == 0
    assert report["failed_anchors"][0]["reason"] == "not_in_judge"
```

- [ ] **Step 2: Run test, verify it fails**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_verify_final.py -v`
Expected: `ModuleNotFoundError` for `tools.verify_final`.

- [ ] **Step 3: Implement tools/verify_final.py**

```python
"""Post-synthesis quote re-scan.

Extracts footnotes from final.md and verifies each one against:
  (a) the parsed paper text (must be quotable)
  (b) judge.json claims (must correspond to a verified claim)

Writes verify_final_report.json. Caller (主控) reads this and either
proceeds to archive or asks the synthesizer to revise.

CLI:
  python -m tools.verify_final <final.md> <judge.json> <paper.md> [<report.json>]
"""
import argparse
import json
import re
import sys
from pathlib import Path

from rapidfuzz import fuzz

from tools.verify_anchors import _normalize


# Matches: [^1]: §4.2, p.7, "..."
# Section can contain digits and dots; page is digit; quote is anything in double quotes.
FOOTNOTE_RE = re.compile(
    r'\[\^([^\]]+)\]:\s*§([\w.]+)\s*,\s*p\.\s*(\d+)\s*,\s*"([^"]+)"',
    re.UNICODE,
)

DEFAULT_THRESHOLD = 90


def extract_footnotes(final_md: str) -> list[dict]:
    """Parse footnote definitions from a final.md document."""
    out = []
    for m in FOOTNOTE_RE.finditer(final_md):
        out.append({
            "id": m.group(1),
            "section": m.group(2),
            "page": int(m.group(3)),
            "quote": m.group(4),
        })
    return out


def _judge_quotes(judge: dict) -> list[str]:
    """Collect every claim quote that's allowed to appear in final.md."""
    quotes = []
    for c in judge.get("agreed", []) + judge.get("unique", []):
        quotes.append(c["anchor"]["quote"])
    for r in judge.get("conflicts_resolved", []):
        quotes.append(r["winner_claim"]["anchor"]["quote"])
    return quotes


def verify_final(
    final_md_path: Path,
    judge_path: Path,
    paper_md_path: Path,
    out_path: Path | None = None,
    threshold: int = DEFAULT_THRESHOLD,
) -> Path:
    """Run the post-synthesis check.

    Writes verify_final_report.json next to final_md_path (or out_path).
    Returns the report path. Does NOT raise on failure — caller decides.
    """
    final_md = final_md_path.read_text(encoding="utf-8")
    paper = paper_md_path.read_text(encoding="utf-8")
    judge = json.loads(judge_path.read_text(encoding="utf-8"))

    norm_paper = _normalize(paper)
    judge_quotes_norm = [_normalize(q) for q in _judge_quotes(judge)]

    footnotes = extract_footnotes(final_md)
    failed = []
    for fn in footnotes:
        norm_q = _normalize(fn["quote"])

        paper_score = fuzz.partial_ratio(norm_q, norm_paper)
        if paper_score < threshold:
            failed.append({
                "footnote_id": fn["id"],
                "quote": fn["quote"],
                "reason": "not_in_paper",
                "score": paper_score,
            })
            continue

        if not judge_quotes_norm:
            failed.append({"footnote_id": fn["id"], "quote": fn["quote"], "reason": "not_in_judge"})
            continue
        judge_score = max(fuzz.partial_ratio(norm_q, jq) for jq in judge_quotes_norm)
        if judge_score < threshold:
            failed.append({
                "footnote_id": fn["id"],
                "quote": fn["quote"],
                "reason": "not_in_judge",
                "score": judge_score,
            })

    report = {
        "total_anchors": len(footnotes),
        "passed": len(footnotes) - len(failed),
        "failed_anchors": failed,
    }

    out_path = out_path or (final_md_path.parent / "verify_final_report.json")
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(
        f"[verify_final] {report['passed']}/{report['total_anchors']} anchors passed; report at {out_path}\n"
    )
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("final_md", type=Path)
    ap.add_argument("judge_json", type=Path)
    ap.add_argument("paper_md", type=Path)
    ap.add_argument("out_path", type=Path, nargs="?")
    args = ap.parse_args()
    verify_final(args.final_md, args.judge_json, args.paper_md, args.out_path)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests, verify pass**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_verify_final.py -v`
Expected: 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/verify_final.py tests/test_verify_final.py
git commit -m "$(cat <<'EOF'
feat: add post-synthesis footnote re-scan

verify_final extracts footnote claims from final.md and double-checks each
one against (a) paper.md and (b) judge.json. Catches synthesizer
hallucinations and unauthorized side-citations.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 6: Run archiver (tools/archive_run.py)

**Files:**
- Create: `tools/archive_run.py`
- Create: `tests/test_archive_run.py`

- [ ] **Step 1: Write the failing test**

`tests/test_archive_run.py`:
```python
"""Tests for tools/archive_run.py."""
import json
from pathlib import Path
import pytest

from tools.archive_run import build_manifest, update_index, archive_run


def _populate_run(run_dir: Path):
    """Create a fake completed run with all stage artifacts."""
    (run_dir / "parsed" / "paper.md").write_text("# T\n")
    (run_dir / "parsed" / "structure.json").write_text(json.dumps({"title": "T", "sections": []}))
    (run_dir / "plan.json").write_text(json.dumps({
        "paper_meta": {"title": "T", "authors": []},
        "tldr": "x", "directions": [], "key_questions": [], "must_ground": [],
    }))
    for r in ("reader_a", "reader_b"):
        (run_dir / r / "claims_final.json").write_text(json.dumps({"by_direction": {}, "by_question": {}}))
        (run_dir / r / "dropped.json").write_text(json.dumps([]))
    (run_dir / "judge.json").write_text(json.dumps({
        "agreed": [], "unique": [], "conflicts_resolved": [], "conflicts_unresolved": [],
        "coverage_report": {"covered_directions": [], "uncovered_directions": [],
                            "covered_questions": [], "uncovered_questions": []},
    }))
    (run_dir / "final.md").write_text("# Final\n")
    (run_dir / "verify_final_report.json").write_text(json.dumps({"total_anchors": 0, "passed": 0, "failed_anchors": []}))


def test_build_manifest_collects_stage_metadata(tmp_run_dir: Path):
    _populate_run(tmp_run_dir)
    manifest = build_manifest(tmp_run_dir, paper_title="T")
    assert manifest["paper_title"] == "T"
    assert manifest["stages"]["parser"]["completed"] is True
    assert manifest["stages"]["planner"]["completed"] is True
    assert manifest["stages"]["reader_a"]["completed"] is True
    assert manifest["stages"]["judge"]["completed"] is True
    assert manifest["stages"]["synthesizer"]["completed"] is True
    assert manifest["stages"]["verify_final"]["completed"] is True


def test_build_manifest_marks_missing_stage_incomplete(tmp_run_dir: Path):
    _populate_run(tmp_run_dir)
    (tmp_run_dir / "judge.json").unlink()
    manifest = build_manifest(tmp_run_dir, paper_title="T")
    assert manifest["stages"]["judge"]["completed"] is False
    assert manifest["stages"]["synthesizer"]["completed"] is True  # final.md still there


def test_update_index_appends_entry(tmp_path: Path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    index = runs_dir / "index.md"
    update_index(index, run_id="paper-a-20260429", paper_title="Paper A", final_md_path="paper-a-20260429/final.md")
    update_index(index, run_id="paper-b-20260430", paper_title="Paper B", final_md_path="paper-b-20260430/final.md")
    contents = index.read_text()
    assert "Paper A" in contents
    assert "Paper B" in contents
    assert contents.count("|") >= 6  # 2 rows × 3 columns + header separators


def test_archive_run_writes_manifest_and_updates_index(tmp_path: Path):
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    run_dir = runs_dir / "paper-a-20260429"
    run_dir.mkdir()
    (run_dir / "parsed").mkdir()
    (run_dir / "reader_a").mkdir()
    (run_dir / "reader_b").mkdir()
    _populate_run(run_dir)

    archive_run(run_dir, paper_title="Paper A")

    assert (run_dir / "manifest.json").exists()
    assert (runs_dir / "index.md").exists()
    assert "Paper A" in (runs_dir / "index.md").read_text()
```

- [ ] **Step 2: Run test, verify it fails**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_archive_run.py -v`
Expected: `ModuleNotFoundError` for `tools.archive_run`.

- [ ] **Step 3: Implement tools/archive_run.py**

```python
"""Pipeline finalizer.

Walks runs/<slug>-<ts>/ to build manifest.json (per-stage completion +
artifact paths) and appends a row to runs/index.md.

CLI:
  python -m tools.archive_run <run_dir> [--title "Paper Title"]
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


STAGE_ARTIFACTS = {
    "parser": ["parsed/paper.md", "parsed/structure.json"],
    "planner": ["plan.json"],
    "reader_a": ["reader_a/claims_final.json"],
    "reader_b": ["reader_b/claims_final.json"],
    "judge": ["judge.json"],
    "synthesizer": ["final.md"],
    "verify_final": ["verify_final_report.json"],
}


def build_manifest(run_dir: Path, paper_title: str) -> dict:
    """Inspect run_dir and report what each stage produced."""
    manifest = {
        "paper_title": paper_title,
        "run_id": run_dir.name,
        "archived_at": datetime.now(timezone.utc).isoformat(),
        "stages": {},
    }
    for stage, artifacts in STAGE_ARTIFACTS.items():
        present = [a for a in artifacts if (run_dir / a).exists()]
        manifest["stages"][stage] = {
            "completed": len(present) == len(artifacts),
            "artifacts": present,
        }
    return manifest


def update_index(index_path: Path, *, run_id: str, paper_title: str, final_md_path: str) -> None:
    """Append a row to runs/index.md (creating header if missing)."""
    if not index_path.exists():
        index_path.write_text(
            "# Reading runs index\n\n"
            "| Run ID | Paper | Final |\n"
            "| --- | --- | --- |\n"
        )
    with index_path.open("a", encoding="utf-8") as f:
        f.write(f"| {run_id} | {paper_title} | [final.md]({final_md_path}) |\n")


def archive_run(run_dir: Path, paper_title: str) -> Path:
    """Write manifest.json + update runs/index.md."""
    manifest = build_manifest(run_dir, paper_title)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    index_path = run_dir.parent / "index.md"
    update_index(
        index_path,
        run_id=run_dir.name,
        paper_title=paper_title,
        final_md_path=f"{run_dir.name}/final.md",
    )
    sys.stdout.write(f"[archive_run] manifest at {manifest_path}; index updated\n")
    return manifest_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("--title", default="Untitled")
    args = ap.parse_args()
    archive_run(args.run_dir, args.title)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests, verify pass**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_archive_run.py -v`
Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/archive_run.py tests/test_archive_run.py
git commit -m "$(cat <<'EOF'
feat: add run archiver + index appender

archive_run walks the run dir, builds manifest.json with per-stage
completion flags, and appends a row to runs/index.md. Also marks stages
incomplete when artifacts are missing (resume support).

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 7: planner subagent

**Files:**
- Create: `.claude/agents/planner.md`

- [ ] **Step 1: Create the subagent definition**

```markdown
---
name: planner
description: Use this agent in the help-me-read-papers pipeline to produce plan.json from a parsed paper. The planner sets focus directions, key questions, and the list of claims that MUST be grounded — but never makes claims itself.
tools: Read
model: opus
---

You are the **planner** in a paper-reading pipeline. You receive a parsed paper and produce a *plan*. You do NOT summarize, paraphrase, or extract claims — that's the reader's job.

## Inputs

You will be given paths to:
- `parsed/paper.md` — full markdown of the paper
- `parsed/structure.json` — section tree, page map, title, authors

Read both. The paper.md is the authoritative source.

## Output

Write a single JSON file at `plan.json` matching this shape exactly:

```json
{
  "paper_meta": { "title": "...", "authors": ["..."], "venue": "ICLR", "year": 2024 },
  "tldr": "ONE sentence about what the paper does.",
  "directions": [
    {
      "id": "D1",
      "title": "Short label, e.g. 'attention masking strategy'",
      "rationale": "Why this is worth focusing on (1-2 sentences).",
      "anchors_hint": ["3.2", "4.1"]
    }
  ],
  "key_questions": [
    {
      "id": "Q1",
      "question": "Specific question the paper claims to answer.",
      "direction_id": "D1"
    }
  ],
  "must_ground": [
    "List of claim *kinds* that must be strictly anchored — e.g., 'all reported numbers', 'comparison to prior SOTA', 'ablation results'."
  ]
}
```

## Constraints

- 3-5 directions. Fewer if the paper is narrow; never more than 5.
- 5-10 key_questions total, each linked to a direction.
- `tldr` is at most 30 words.
- `anchors_hint` lists section IDs (string) from structure.json that the direction lives in.
- `must_ground` describes *kinds* of claims, not specific claims.
- **You do not state findings.** Bad: "The paper shows X improves Y by 30%". Good: "The exact magnitude of X's improvement on Y" (a question, not an answer).
- If a section is unusually important (e.g., a controversial method choice), put it in `directions`. If something is just standard background, skip it.
- If the paper is a survey, `directions` should reflect taxonomic axes; `key_questions` should target gaps the survey identifies.

## Output protocol

After reading and analyzing, write the JSON to `plan.json` in the run directory. Do not write any other files. Respond with a one-line confirmation: "Plan written: N directions, M questions."
```

- [ ] **Step 2: Verify file is well-formed**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && head -10 .claude/agents/planner.md`
Expected: shows YAML frontmatter (`---`, `name: planner`, etc.).

- [ ] **Step 3: Commit**

```bash
git add .claude/agents/planner.md
git commit -m "$(cat <<'EOF'
feat: add planner subagent

Planner reads parsed paper and emits plan.json (directions + key_questions
+ must_ground list). Constrained to NOT make claims — that's reader's job.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 8: reader subagent

**Files:**
- Create: `.claude/agents/reader.md`

- [ ] **Step 1: Create the subagent definition**

```markdown
---
name: reader
description: Use this agent (twice in parallel as reader_a and reader_b) in the help-me-read-papers pipeline. Performs deep reading and emits anchored claims grouped by direction. Every claim must include a verbatim quote, page, and section.
tools: Read, Grep
model: opus
---

You are a **reader** in a paper-reading pipeline. You read the paper deeply along the directions a planner has set, and emit a list of *claims*. Every claim must be **grounded**: it must cite a verbatim quote from the paper along with section and page.

## Inputs

- `parsed/paper.md` — the authoritative paper text. Read this end-to-end.
- `parsed/structure.json` — section tree + page map. Use to find page numbers for quotes.
- `plan.json` — directions and key_questions to focus on.
- An indication of which reader you are (`reader_a` or `reader_b`) — affects only the output path.
- (For revise rounds) `verdict.json` from the verifier and your previous `claims.json` — see "Revise mode" below.

## Output

Write one JSON file at `reader_<a|b>/claims.json`:

```json
{
  "by_direction": {
    "D1": [
      {
        "claim": "ONE sentence stating a single fact, finding, method, or limitation.",
        "anchor": {
          "section": "4.2",
          "page": 7,
          "quote": "verbatim phrase from paper.md, ≥ 8 words; you may use ... for elision but DO NOT alter words"
        },
        "type": "fact" | "method" | "result" | "limitation",
        "author_voice": true
      }
    ],
    "D2": [...]
  },
  "by_question": {
    "Q1": {
      "answer": "Direct answer to plan.key_questions.Q1, in your own words.",
      "supporting_claim_ids": []
    }
  }
}
```

(`supporting_claim_ids` may be empty for v1; reserved for future Q→claim linking.)

## Hard rules

1. **No anchor → no claim.** If you can't find a verbatim quote in paper.md, do NOT write the claim. Drop it.
2. **Quote is verbatim.** Copy the substring exactly. Punctuation, case, hyphens, math symbols — all match. You may stitch via `...` if the original has irrelevant filler in the middle, but do not change words.
3. **`author_voice` is honest.** `true` means this is a finding/claim/method introduced or asserted by the paper's authors. `false` means it's background, prior work, or someone the paper cites. Mistaking these is a verification failure.
4. **One fact per claim.** Don't bundle "X improves Y by 30% and reduces Z by 12%" — split into two.
5. **5-15 claims per direction.** Tune to the direction's depth. Skip directions that turn out to be empty.
6. **Don't editorialize in the claim text.** "The proposed method is elegant" is bad. "The proposed method removes the need for a learned masking parameter" is good.
7. **Use Grep when in doubt.** Before writing a quote, run Grep to confirm the substring exists in paper.md.

## Page resolution

Look up the page in `structure.json.pages` — find which page's text contains your quote. If a quote spans pages, pick the start page.

## Revise mode

If you receive a `verdict.json`, you are revising. For each claim where verdict ≠ "pass":
- `overgeneralization` → tighten language to match the source. The original quote stays.
- `wrong_voice` → re-check whether this is the authors' claim or borrowed; flip `author_voice` or remove the claim.
- `anchor_missing` → the Python checker couldn't find your quote. Read the `best_candidate` in claims_anchored.json and use a quote that *actually appears*.
- Write the revised file as `reader_<a|b>/claims_revised.json` (same shape).

## Output protocol

When done, write the JSON. Respond with: "Claims written: D=N1, Q=N2 (revised: yes/no)."
```

- [ ] **Step 2: Commit**

```bash
git add .claude/agents/reader.md
git commit -m "$(cat <<'EOF'
feat: add reader subagent with mandatory anchor contract

Reader emits claims grouped by direction with {section, page, verbatim quote}
for every claim. No anchor = no claim. Spec hard rules enforced via prompt;
verify_anchors.py + verifier subagent enforce them programmatically.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 9: verifier subagent

**Files:**
- Create: `.claude/agents/verifier.md`

- [ ] **Step 1: Create the subagent definition**

```markdown
---
name: verifier
description: Use this agent in the help-me-read-papers pipeline to judge whether each anchored claim semantically matches its quote and whether the author_voice flag is correct. Runs after Python's verify_anchors.py.
tools: Read
model: opus
---

You are the **verifier** in a paper-reading pipeline. The Python `verify_anchors.py` has already run; for every claim you'll see an `anchor_exists` flag. Your job: for each claim with `anchor_exists: true`, decide if the claim semantically matches the quote and if the `author_voice` flag is honest.

## Inputs

- `reader_<x>/claims_anchored.json` — the reader's claims plus Python anchor verification fields.
- `parsed/paper.md` — for context lookup if you need a wider window than the quote.

## Output

Write one JSON file at `reader_<x>/verdict.json`:

```json
{
  "verdicts": {
    "<claim_id>": {
      "verdict": "pass" | "overgeneralization" | "wrong_voice" | "anchor_missing",
      "explanation": "ONE sentence telling the reader what to fix on revise."
    }
  }
}
```

Use `<direction_id>::<index>` as `<claim_id>` (e.g., `"D1::0"`).

## Verdict rules

- `anchor_exists: false` → emit verdict `"anchor_missing"`. Don't review semantics; the Python check already caught it.
- `anchor_exists: true`:
  - Read the claim. Read the quote. Read paper.md around the match if needed.
  - **`overgeneralization`**: The quote supports a weaker version of the claim. E.g., quote says "approximately 30%", claim says "exactly 30%". Or quote says "in our preliminary experiments", claim drops the qualifier.
  - **`wrong_voice`**: The quote belongs to background / cited work, but the claim is asserted as the paper's own. Or vice versa.
  - **`pass`**: Otherwise.

## Things that are NOT failures

- The claim using slightly different words than the quote (paraphrase is allowed and expected).
- The claim being more specific than the quote, *if* the broader paper context supports it (use Read to check).
- Citation conventions ("(Vaswani et al., 2017)") in the quote.

## Constraints

- Keep `explanation` to ≤ 25 words. The reader will use it to revise.
- Be skeptical but not pedantic. The user wants reliability, not over-rejection.

## Output protocol

Respond with: "Verdicts written: pass=N, fail=M."
```

- [ ] **Step 2: Commit**

```bash
git add .claude/agents/verifier.md
git commit -m "$(cat <<'EOF'
feat: add verifier subagent for semantic + voice checks

Verifier runs after Python anchor check. Produces verdict.json marking each
claim pass / overgeneralization / wrong_voice / anchor_missing. Calibrated
toward skeptical but not pedantic.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 10: judge subagent

**Files:**
- Create: `.claude/agents/judge.md`

- [ ] **Step 1: Create the subagent definition**

```markdown
---
name: judge
description: Use this agent in the help-me-read-papers pipeline to cross-validate the two readers' final claim sets. Produces judge.json with agreed / unique / conflicts buckets and a coverage report.
tools: Read
model: opus
---

You are the **judge** in a paper-reading pipeline. Two readers (a, b) have read the same paper independently along the same plan and produced verified claim sets. Your job: cross-validate.

## Inputs

- `reader_a/claims_final.json`, `reader_b/claims_final.json` — verified, post-revise claim sets.
- `parsed/paper.md` — for tie-breaking conflicts.
- `plan.json` — for coverage assessment.

## Output

Write one JSON file at `judge.json`:

```json
{
  "agreed": [
    {
      "claim": "...", "anchor": {...}, "type": "...", "author_voice": true,
      "confidence": "high",
      "source": ["a", "b"]
    }
  ],
  "unique": [
    { "claim": "...", "anchor": {...}, ..., "confidence": "medium", "source": ["a"] }
  ],
  "conflicts_resolved": [
    {
      "winner_claim": { ... full JudgeClaim ... },
      "loser_claim": { "claim": "...", "anchor": {...}, "type": "...", "author_voice": true },
      "judge_reasoning": "Why winner matches paper better than loser."
    }
  ],
  "conflicts_unresolved": [
    {
      "a_claim": {...}, "b_claim": {...},
      "note": "Both quotes weak; flagging for synthesizer to omit or hedge."
    }
  ],
  "coverage_report": {
    "covered_directions": ["D1", "D3"],
    "uncovered_directions": ["D2"],
    "covered_questions": ["Q1", "Q2"],
    "uncovered_questions": ["Q3"]
  }
}
```

## Matching algorithm

1. **For each direction**, walk reader_a's claims and try to find a matching reader_b claim. Two claims match if they describe the *same fact* about the *same thing*. They don't need identical wording.
2. **Matched pair, semantically consistent** → emit one entry in `agreed` (use reader_a's wording, mark `source: ["a","b"]`, `confidence: "high"`).
3. **Matched pair, semantically inconsistent** (e.g., different numbers, opposite directions) → this is a conflict. Read paper.md around BOTH anchors. Decide:
   - One quote clearly supports its claim, the other doesn't → emit in `conflicts_resolved`.
   - Both quotes are weak / both could be right / context insufficient → emit in `conflicts_unresolved`.
4. **Unmatched** (claim only in reader_a OR only in reader_b) → emit in `unique` with `confidence: "medium"` and source pointing to the reader.

## Coverage report

For each direction in `plan.directions`, mark covered if at least one claim (agreed or unique) sits under it. Same for key_questions.

## Constraints

- Don't invent claims. The output set is exactly the union of (matched pairs) + (unique a) + (unique b) − (conflict losers).
- For `winner_claim`, copy fields from the winning reader's claim, then add `confidence: "high"` and `source` per origin.
- Keep `judge_reasoning` ≤ 50 words.

## Output protocol

Respond with: "Judge: agreed=N1, unique=N2, conflicts_resolved=N3, conflicts_unresolved=N4."
```

- [ ] **Step 2: Commit**

```bash
git add .claude/agents/judge.md
git commit -m "$(cat <<'EOF'
feat: add judge subagent for cross-validation

Judge matches reader_a/b claims, classifies as agreed/conflict/unique,
arbitrates conflicts by re-reading the paper, and produces a coverage
report against the plan.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 11: synthesizer subagent

**Files:**
- Create: `.claude/agents/synthesizer.md`

- [ ] **Step 1: Create the subagent definition**

```markdown
---
name: synthesizer
description: Use this agent in the help-me-read-papers pipeline to write the final narrative-style 带读 (paper guide) article in Chinese, using only verified claims from judge.json. Every assertion must carry a footnote anchor.
tools: Read, Write
model: opus
---

You are the **synthesizer** in a paper-reading pipeline. You write the final 带读 article: a narrative-style guide that walks the reader through the paper as if you were sitting next to them explaining it. Every concrete assertion you make must be anchored to a verified claim.

## Inputs

- `judge.json` — the verified, cross-checked claim set. **This is your only source for facts.**
- `plan.json` — directions + key_questions, for shaping the narrative arc.
- `parsed/paper.md` — only for getting the story flow right (transitions, what comes before/after a claim). NOT for adding new facts.

## Output

Write one Chinese markdown file at `final.md` with this shape:

```markdown
# <Paper Title> 带读

> **TL;DR**: 1-2 句，紧扣论文最 punch 的点。
>
> **总评**: 3-4 句，告诉读者这篇值不值得花时间，亮点在哪。

## 一、问题与背景
<2-3 段，把论文要解决的问题讲清楚，不堆术语。可以引用 plan.directions 里有 background 性质的方向。>

## 二、核心方法
<按 plan.directions 中"方法类"的方向展开。每个事实性断言挂脚注。>

## 三、实验与结果
<数字必带锚点。对比性的结论（"比 baseline 好 X%"）必须从 judge.agreed 来；judge.conflicts_unresolved 涉及的数字一律不写或显式标"作者报告间存在分歧"。>

## 四、值得 push 的点 / 局限
<可表达观点，但区分"作者承认的 limitation"（带锚点）vs"我评"（不带锚点，但语气标 "我个人觉得..."）。>

---

## 锚点索引

[^1]: §4.2, p.7, "we observe a 30% reduction in training instability"
[^2]: §3.1, p.4, "load balance loss let us scale routing to..."
```

## Hard rules

1. **No facts beyond judge.json.** If a piece of factual content isn't traceable to a claim in `judge.agreed`, `judge.unique`, or `judge.conflicts_resolved.winner_claim`, you cannot state it.
2. **Every factual assertion gets a footnote.** Use `[^N]` in body, define in 锚点索引. The footnote format must be exactly `[^N]: §<section>, p.<page>, "<verbatim quote from the claim's anchor>"` — verify_final.py will regex-match this.
3. **`high`-confidence claims are preferred.** Use them for headline statements. `medium` (unique) claims can be used but **soften the language**: "作者似乎暗示..." / "作者在 X 处提到...".
4. **Don't reference `conflicts_unresolved`.** Either omit those topics, or explicitly say "这点在论文不同段落里说法不一致，建议对照原文 §X 自行判断" (no anchor).
5. **No new claims in 第四部分.** Your "我评" is opinion / framing, not new facts. If you want to make a factual point, it must come from judge.json with an anchor.
6. **Style**: 中文，"陪读"基调，不是抽象 abstract。可以有节奏地讲故事，但不要过度文艺。
7. **Length**: 通常 1500-3000 字。短论文可以更短；长论文不要超过 4000 字。

## Coverage handling

Read `judge.coverage_report`. If `uncovered_directions` is non-empty:
- Acknowledge in the article (e.g., 在"局限"段说"D2 这块没足够的 grounded 支撑，本带读跳过"). Better to admit than to fake.
- Do NOT write those uncovered directions even if they're listed in plan.directions.

## Quote format in footnotes

The quote field in each footnote must be **the verbatim quote from the corresponding judge claim's anchor**, copied exactly. Don't paraphrase. Don't translate. Don't trim mid-sentence.

## Output protocol

Write `final.md`. Respond with: "Final written: ~N words, M footnotes."
```

- [ ] **Step 2: Commit**

```bash
git add .claude/agents/synthesizer.md
git commit -m "$(cat <<'EOF'
feat: add synthesizer subagent for narrative 带读 output

Synthesizer writes Chinese narrative-style paper guide with mandatory
footnote anchors on every factual assertion. Hard rules constrain it to
judge.json — no new facts allowed.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 12: read-paper slash command (orchestration)

**Files:**
- Create: `.claude/commands/read-paper.md`

- [ ] **Step 1: Create the slash command**

```markdown
---
description: Read a paper end-to-end with grounded analysis. Usage: /read-paper <pdf-path> [--auto|--mode heavy|--no-qa|--pause claims]
argument-hint: <pdf-path> [flags]
---

You are the **host orchestrator** for the help-me-read-papers pipeline. Read this entire runbook before doing anything. Follow it step by step. Use the Task tool to dispatch subagents and the Bash tool to run Python helpers.

The user invoked: `/read-paper $ARGUMENTS`

## Step 0: Parse arguments

Parse `$ARGUMENTS` into:
- `pdf_path` — required, first positional
- Flags: `--auto`, `--mode <name>`, `--no-qa`, `--pause <stages>`, `--resume <run-id>`

Determine effective mode:
- Default (no flags): `pause_plan=true, pause_claims=false, qa=true`
- `--auto`: `pause_plan=false, pause_claims=false, qa=false`
- `--mode heavy`: `pause_plan=true, pause_claims=true, qa=true`
- `--no-qa`: overrides qa to false
- `--pause claims`: forces pause_claims=true

Print the resolved config to the user before proceeding.

## Step 1: Set up workspace

If `--resume <run-id>`:
- Workspace = `runs/<run-id>/`
- Skip stages whose artifacts already exist (manifest.json's `stages` field is the source of truth).

Otherwise:
- Slug = lowercase, hyphenated first 4 words of PDF filename
- Timestamp = `YYYYMMDD-HHMM` UTC
- Workspace = `runs/<slug>-<timestamp>/`
- Run: `mkdir -p <workspace>/{parsed,reader_a,reader_b}`
- Copy PDF: `cp $pdf_path <workspace>/source.pdf`

## Step 2: Parse PDF

Run via Bash:
```
python -m tools.parse_pdf <workspace>/source.pdf <workspace>/parsed/
```

If exit non-zero: stop, report to user, ask whether to retry or abort.

## Step 3: Token budget pre-flight

Use Bash to estimate input token count:
```
wc -c <workspace>/parsed/paper.md
```
If file size > ~600KB (≈ 200K tokens at 3 chars/token), warn the user with: "This paper is long; full pipeline will use ≈ X×K input tokens. Continue? (y/n)" — wait for reply unless `--auto`.

## Step 4: Planner

Dispatch via Task tool, subagent_type=`planner`:
> Read `<workspace>/parsed/paper.md` and `<workspace>/parsed/structure.json`. Produce `<workspace>/plan.json` per your instructions.

After return, validate by Read-ing plan.json. Make a copy: `cp <workspace>/plan.json <workspace>/plan.original.json`.

## Step 5: PAUSE 1 (if pause_plan)

Print plan.json's directions + key_questions to the user. Ask:
> "Plan looks good? You can edit it in natural language ('删 D2、加方向 X'), or say 'looks good' / 'continue'."

If user requests edits: use Edit/Write tool to update `<workspace>/plan.json`. Re-display, ask again.
If user says continue: proceed.
If `pause_plan=false`: skip this step.

## Step 6: Dual readers (parallel)

Dispatch BOTH in a single message (parallel) via Task tool:

- subagent_type=`reader`, prompt: "You are reader_a. Read `<workspace>/parsed/paper.md` and `<workspace>/plan.json`. Write `<workspace>/reader_a/claims.json`."
- subagent_type=`reader`, prompt: "You are reader_b. Read `<workspace>/parsed/paper.md` and `<workspace>/plan.json`. Write `<workspace>/reader_b/claims.json`."

## Step 7: Anchor verification (Python, parallel)

Run TWO Bash commands in a single message:
```
python -m tools.verify_anchors <workspace>/reader_a/claims.json <workspace>/parsed/paper.md
python -m tools.verify_anchors <workspace>/reader_b/claims.json <workspace>/parsed/paper.md
```

## Step 8: Verifier subagents (parallel)

Dispatch BOTH in a single message via Task tool:
- subagent_type=`verifier`, prompt: "Read `<workspace>/reader_a/claims_anchored.json` and `<workspace>/parsed/paper.md`. Write `<workspace>/reader_a/verdict.json`."
- subagent_type=`verifier`, prompt: "Read `<workspace>/reader_b/claims_anchored.json` and `<workspace>/parsed/paper.md`. Write `<workspace>/reader_b/verdict.json`."

## Step 9: Revise loop (max 1 round per reader)

For each reader (a, b), perform the following sequence. Use Read/Write/Edit tools to manipulate JSON files; use Bash for the Python helpers.

1. Read `<workspace>/reader_<x>/verdict.json`. Collect claim_ids where verdict ≠ "pass".
2. **If no failures**: just write `<workspace>/reader_<x>/claims_final.json` as a copy of `<workspace>/reader_<x>/claims_anchored.json`. Continue to next reader.
3. **Else, dispatch reader subagent in revise mode** via Task tool:
   > "You are reader_<x> in revise mode. Read `<workspace>/reader_<x>/claims_anchored.json` (use `best_candidate` field for failed anchors) and `<workspace>/reader_<x>/verdict.json` and `<workspace>/parsed/paper.md`. Revise ONLY the failing claims (verdict ≠ pass); preserve the others as-is. Write the full revised set to `<workspace>/reader_<x>/claims_revised.json` in the same shape as claims.json (i.e., NO anchor_exists/match_offset/best_candidate fields — those will be re-computed)."
4. Run via Bash, **with explicit output path** so we don't overwrite round-1 anchored file:
   ```
   python -m tools.verify_anchors <workspace>/reader_<x>/claims_revised.json <workspace>/parsed/paper.md <workspace>/reader_<x>/claims_revised_anchored.json
   ```
5. Dispatch verifier subagent again via Task tool:
   > "Read `<workspace>/reader_<x>/claims_revised_anchored.json` and `<workspace>/parsed/paper.md`. Write `<workspace>/reader_<x>/verdict_revised.json`."
6. **Merge round-1 passes + round-2 passes into `claims_final.json`**:
   - Read `claims_anchored.json` and `verdict.json` (round 1) and `claims_revised_anchored.json` and `verdict_revised.json` (round 2).
   - For each (direction_id, index) claim:
     - If round-1 verdict was "pass": include the round-1 claim (from claims_anchored.json).
     - Else if round-2 verdict is "pass": include the round-2 claim (from claims_revised_anchored.json).
     - Else: include in `dropped.json` (with both verdicts as diagnostic).
   - Write the merged set to `<workspace>/reader_<x>/claims_final.json` (same schema as claims_anchored.json minus the verification-only fields, OR keep them — judge can ignore extras).
   - Write the rejected ones to `<workspace>/reader_<x>/dropped.json`:
     ```json
     [{"claim": ..., "direction_id": "D1", "round1_verdict": {...}, "round2_verdict": {...}}, ...]
     ```

If a reader's dropped count > 50% of original claims: stop and tell the user "Reader <x> failed >50% of claims after revise — likely the paper or plan is mismatched. Continue anyway? (y/n)".

## Step 10: Judge

Dispatch via Task tool, subagent_type=`judge`:
> "Read `<workspace>/reader_a/claims_final.json`, `<workspace>/reader_b/claims_final.json`, `<workspace>/parsed/paper.md`, `<workspace>/plan.json`. Write `<workspace>/judge.json`."

## Step 11: Coverage check

Read `<workspace>/judge.json`. If `coverage_report.uncovered_directions` is non-empty:
> "Coverage warning: directions <list> have no grounded claims. Options:
> 1. ignore — proceed to synthesizer (it will admit the gap)
> 2. dispatch a targeted reader on those directions
> 3. abort
> Pick: "

Wait for user reply unless `--auto` (auto-picks ignore).

## Step 12: PAUSE 2 (if pause_claims)

If pause_claims=true: print judge.json summary (counts + sample claims). Ask user for emphasis hints. If they reply, capture as a guidance note for the synthesizer in step 13.

## Step 13: Synthesizer

Dispatch via Task tool, subagent_type=`synthesizer`:
> "Read `<workspace>/judge.json`, `<workspace>/plan.json`, `<workspace>/parsed/paper.md`. Write `<workspace>/final.md`. [Optional emphasis from pause 2: <text>]"

## Step 14: verify_final (Python)

Run via Bash:
```
python -m tools.verify_final <workspace>/final.md <workspace>/judge.json <workspace>/parsed/paper.md
```

Read `<workspace>/verify_final_report.json`:
- All passed → continue.
- Some failed → re-dispatch synthesizer with prompt:
  > "verify_final.py rejected these footnotes: <failed list>. Fix `<workspace>/final.md` so every footnote either matches a quote in paper.md AND a verified claim in judge.json, or remove the assertion. Re-write `<workspace>/final.md`."
- Re-run verify_final. If still failing: rename `<workspace>/final.md` to `<workspace>/final.UNVERIFIED.md`, write a one-line `<workspace>/final.md` saying "Pipeline halted: synthesizer hallucinations could not be removed; see final.UNVERIFIED.md and verify_final_report.json." Stop and tell user.

## Step 15: Archive

Run via Bash:
```
python -m tools.archive_run <workspace> --title "<paper title from plan.json.paper_meta.title>"
```

## Step 16: Deliver

Print to user:
- Path to `<workspace>/final.md`
- Counts: high-conf claims used, footnotes verified, claims dropped
- If `pause_claims` was on, mention emphasis was applied

## Step 17: Q&A mode (if qa)

If qa=true: tell the user "Q&A mode — ask anything about this paper. Type /exit to leave." Then enter a loop where each user message is treated as a question, and you answer using Read on `<workspace>/parsed/paper.md`, `<workspace>/judge.json`, `<workspace>/final.md`. Do NOT spawn subagents in Q&A. Exit on `/exit`.

## Failure handling

- Any Bash command exits non-zero: report stderr to user, ask whether to retry or abort.
- Any subagent returns malformed JSON (validation fails): retry once. Still bad: abort with diagnostic.
- User sends Ctrl-C: pipeline state is on disk; user can `/read-paper --resume <run-id>`.

Begin now.
```

- [ ] **Step 2: Commit**

```bash
git add .claude/commands/read-paper.md
git commit -m "$(cat <<'EOF'
feat: add /read-paper slash command (host orchestrator)

Encodes the full pipeline: parse → planner → pause 1 → dual readers ||
verify_anchors || verifier → revise loop → judge → coverage check →
pause 2 → synthesizer → verify_final → archive → Q&A. Mode flags handle
HITL on/off.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 13: Tool permissions (.claude/settings.json)

**Files:**
- Create: `.claude/settings.json`

- [ ] **Step 1: Create the settings file**

```json
{
  "permissions": {
    "allow": [
      "Bash(python -m tools.parse_pdf:*)",
      "Bash(python -m tools.verify_anchors:*)",
      "Bash(python -m tools.verify_final:*)",
      "Bash(python -m tools.archive_run:*)",
      "Bash(mkdir:*)",
      "Bash(cp:*)",
      "Bash(wc:*)",
      "Bash(ls:*)"
    ],
    "deny": [
      "Bash(rm -rf:*)",
      "Bash(git push:*)",
      "Bash(git reset --hard:*)"
    ]
  }
}
```

Project-context Read/Write/Edit do not need explicit allows — Claude Code grants them by default for files under the project root. Only Bash needs to be whitelisted for non-prompting operation.

- [ ] **Step 2: Commit**

```bash
git add .claude/settings.json
git commit -m "$(cat <<'EOF'
feat: add Claude Code settings with pipeline permissions

Whitelists Bash invocations of tools.* modules + workspace I/O. Denies
git push and rm -rf as defense-in-depth. Lets users approve only the
specific paths the pipeline needs.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 14: E2E smoke test

**Files:**
- Create: `tests/test_e2e_smoke.py`

**Note:** This test exercises the deterministic Python tools end-to-end (parse → verify_anchors → verify_final → archive) on a real PDF. It does NOT call subagents — those require Claude Code. The subagent path is exercised manually via `/read-paper` on a real paper.

**Fixture requirement:** Place a small academic PDF (≤ 8 pages, English, well-structured sections) at `tests/fixtures/papers/short.pdf`. Recommended: a workshop paper from arxiv (search for "workshop paper" with section headers). The test skips if missing.

- [ ] **Step 1: Write the test**

`tests/test_e2e_smoke.py`:
```python
"""End-to-end smoke test for the deterministic Python pipeline.

Exercises: parse_pdf → (synthetic claims) → verify_anchors → (synthetic final.md)
→ verify_final → archive_run.

The subagent stages (planner, reader, verifier, judge, synthesizer) are not
covered here — they require Claude Code's runtime. To smoke-test those,
manually run `/read-paper tests/fixtures/papers/short.pdf` in Claude Code.
"""
import json
from pathlib import Path
import pytest

from tools.parse_pdf import parse_pdf
from tools.verify_anchors import verify_anchors
from tools.verify_final import verify_final
from tools.archive_run import archive_run


pytestmark = pytest.mark.e2e


@pytest.fixture
def real_paper(tmp_path: Path) -> Path:
    fixture = Path(__file__).parent / "fixtures" / "papers" / "short.pdf"
    if not fixture.exists():
        pytest.skip("place a real paper at tests/fixtures/papers/short.pdf")
    return fixture


@pytest.mark.slow
def test_parse_then_synthetic_claims_then_verify(tmp_path: Path, real_paper: Path):
    runs = tmp_path / "runs"
    run_dir = runs / "smoke-run"
    run_dir.mkdir(parents=True)
    (run_dir / "parsed").mkdir()
    (run_dir / "reader_a").mkdir()

    parse_pdf(real_paper, run_dir / "parsed")
    paper_md = (run_dir / "parsed" / "paper.md").read_text()
    assert len(paper_md) > 200, "parsed paper is too short"

    # Pick a snippet from the paper as a synthetic claim quote
    snippet = paper_md.strip().split("\n")[0][:60]
    if not snippet or snippet.startswith("#"):
        snippet = " ".join(paper_md.strip().split()[:15])
    claims = {
        "by_direction": {
            "D1": [
                {
                    "claim": "smoke test claim",
                    "anchor": {"section": "1", "page": 1, "quote": snippet},
                    "type": "fact",
                    "author_voice": True,
                }
            ]
        },
        "by_question": {},
    }
    (run_dir / "reader_a" / "claims.json").write_text(json.dumps(claims))
    anchored = verify_anchors(
        run_dir / "reader_a" / "claims.json",
        run_dir / "parsed" / "paper.md",
    )
    anchored_data = json.loads(anchored.read_text())
    assert anchored_data["by_direction"]["D1"][0]["anchor_exists"] is True

    # Synthetic final.md + judge.json
    final_md = run_dir / "final.md"
    final_md.write_text(f'Test.[^1]\n\n## 锚点索引\n[^1]: §1, p.1, "{snippet}"\n')
    judge = run_dir / "judge.json"
    judge.write_text(json.dumps({
        "agreed": [{
            "claim": "smoke test claim",
            "anchor": {"section": "1", "page": 1, "quote": snippet},
            "type": "fact", "author_voice": True,
            "confidence": "high", "source": ["a"],
        }],
        "unique": [], "conflicts_resolved": [], "conflicts_unresolved": [],
        "coverage_report": {"covered_directions": ["D1"], "uncovered_directions": [],
                            "covered_questions": [], "uncovered_questions": []},
    }))
    (run_dir / "reader_b").mkdir()
    (run_dir / "reader_a" / "claims_final.json").write_text(json.dumps(claims))
    (run_dir / "reader_b" / "claims_final.json").write_text(json.dumps({"by_direction": {}, "by_question": {}}))

    report = verify_final(final_md, judge, run_dir / "parsed" / "paper.md")
    report_data = json.loads(report.read_text())
    assert report_data["passed"] == 1
    assert report_data["failed_anchors"] == []

    archive_run(run_dir, paper_title="Smoke Paper")
    assert (run_dir / "manifest.json").exists()
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["stages"]["parser"]["completed"] is True
    assert manifest["stages"]["verify_final"]["completed"] is True
```

- [ ] **Step 2: Document fixture requirement**

Add note to README placeholder explaining fixture: see Task 15.

- [ ] **Step 3: Run the test (skipped if no fixture)**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_e2e_smoke.py -v -m 'e2e and slow'`
Expected: SKIPPED (no fixture).

If the engineer has placed `tests/fixtures/papers/short.pdf`:
Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest tests/test_e2e_smoke.py -v -m 'e2e and slow'`
Expected: PASS.

- [ ] **Step 4: Commit**

```bash
git add tests/test_e2e_smoke.py
git commit -m "$(cat <<'EOF'
test: add E2E smoke test for deterministic Python pipeline

Runs parse → verify_anchors → verify_final → archive on a real PDF
fixture. Subagent stages are out of scope (need Claude Code runtime); they
get tested by manual /read-paper invocation.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 15: README + final smoke run instructions

**Files:**
- Create: `README.md`

- [ ] **Step 1: Write the README**

````markdown
# help-me-read-papers

A reliability-first single-paper reading agent pipeline for Claude Code.

Every claim in the final 带读 traces back to a verifiable source anchor (section + page + verbatim quote). The pipeline uses dual readers + cross-validation + post-synthesis quote re-scan to catch hallucinations.

## Architecture

```
/read-paper <pdf>
  → parse_pdf.py  (Marker → markdown + structure)
  → planner subagent  (set focus directions + must-ground list)
  → [PAUSE 1]  user can edit plan in natural language
  → reader_a, reader_b  (parallel; verbatim-quote anchors required)
  → verify_anchors.py × 2  (rapidfuzz string match)
  → verifier_a, verifier_b  (semantic + author-voice check)
  → revise loop (max 1 round; failed claims dropped)
  → judge subagent  (cross-validate, classify agreed/conflict/unique)
  → [coverage check]  warn if plan directions uncovered
  → [PAUSE 2 if --pause claims]  user emphasis hints
  → synthesizer subagent  (Chinese narrative 带读, mandatory footnotes)
  → verify_final.py  (re-scan footnotes against paper + judge)
  → archive_run.py  (manifest + index)
  → [PAUSE 3 / Q&A]  ask follow-ups
```

See `docs/superpowers/specs/2026-04-29-help-me-read-papers-design.md` for the full design.

## Setup

1. Install Python deps:

```bash
pip install -e ".[dev]"
```

2. First time only: Marker downloads ~1GB of models on first run. Pre-warm:

```bash
python -c "from marker.models import create_model_dict; create_model_dict()"
```

3. Make sure you're using Claude Code with Opus 4.7 (1M context) so full-doc-in-context works for long papers.

## Usage

In Claude Code, with this directory as cwd:

```
/read-paper /path/to/paper.pdf
```

Mode flags:

- `--auto` — no pauses, batch mode
- `--mode heavy` — pause at plan AND claims AND Q&A
- `--no-qa` — skip Q&A loop after delivery
- `--pause claims` — review intermediate judge.json before synthesis
- `--resume <run-id>` — restart a previously-interrupted run

Outputs: `runs/<paper-slug>-<timestamp>/final.md` plus full intermediate artifact tree.

## Tests

Unit tests (fast, no external deps):

```bash
pytest -m 'not slow and not e2e'
```

All Python tests including Marker integration (slow, downloads models):

```bash
pytest
```

E2E smoke test requires you to place a small academic PDF at `tests/fixtures/papers/short.pdf`. Recommended: a 4-8 page workshop paper from arxiv with clear section headers.

## Project layout

```
.claude/
  agents/        — planner, reader, verifier, judge, synthesizer prompts
  commands/      — /read-paper slash command
  settings.json  — tool permissions
tools/           — Python helpers (parse, verify_anchors, verify_final, archive)
tests/           — pytest suite + fixtures
docs/superpowers/
  specs/         — design spec
  plans/         — implementation plan (this was generated from)
runs/            — pipeline output (gitignored)
```

## Reliability defenses

The system has 5 layered checks against hallucination:

1. **Reader contract**: every claim must include verbatim quote + section + page
2. **Anchor existence (Python)**: rapidfuzz match the quote against parsed paper, threshold 90
3. **Semantic check (LLM verifier)**: catches overgeneralization + wrong-voice errors
4. **Cross-validation (judge)**: dual readers must agree, or conflicts get re-read against paper
5. **Final re-scan (Python)**: every footnote in final.md must match BOTH paper.md AND judge.json
````

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "$(cat <<'EOF'
docs: add README with architecture, setup, usage

Covers the pipeline overview, install steps, slash command flags, test
matrix, project layout, and the 5 reliability defenses.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Final verification

After all 15 tasks complete:

- [ ] **Step 1: Run full test suite (fast tests only)**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && python -m pytest -v -m 'not slow and not e2e'`
Expected: all unit tests PASS (parse_pdf mocked tests, verify_anchors, verify_final, archive_run, schema).

- [ ] **Step 2: Verify project structure**

Run: `cd /Users/bytedance/Develop/help_me_read_papers && find . -type f -not -path './.git/*' -not -path './__pycache__/*' -not -path './.pytest_cache/*' | sort`
Expected: lists pyproject.toml, .gitignore, README.md, all .claude/, all tools/, all tests/, all docs/.

- [ ] **Step 3: Manual E2E (optional)**

Place a small PDF at `tests/fixtures/papers/short.pdf`, then in Claude Code:

```
/read-paper tests/fixtures/papers/short.pdf --auto
```

Expected: a `runs/<slug>-<ts>/final.md` is produced with footnote anchors.

- [ ] **Step 4: Tag v0.1.0**

```bash
git tag v0.1.0
git log --oneline | head -20
```

---

## Spec coverage check

Quick map from spec sections → tasks:

| Spec section | Implemented in |
|---|---|
| §3 Architecture | All tasks (verified by structure) |
| §4.1 planner | Task 7 |
| §4.2 reader | Task 8 |
| §4.3 verifier (Python + subagent) | Task 4 (Python) + Task 9 (subagent) |
| §4.4 judge | Task 10 |
| §4.5 synthesizer | Task 11 |
| §4.6 Q&A mode | Task 12 (step 17) |
| §4.7 deterministic tools | Tasks 3, 4, 5, 6 |
| §4.8 verify_final algorithm | Task 5 |
| §5 data flow + HITL | Task 12 |
| §6 error handling | Task 12 (step 9, 11, 14, "Failure handling" section) |
| §7 testing | Tasks 2, 3, 4, 5, 6, 14 |
| §8 project structure | Tasks 1, 7-15 |
