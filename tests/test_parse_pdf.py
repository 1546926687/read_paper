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


def test_parse_pdf_falls_back_when_marker_raises(tmp_path: Path):
    """When run_marker raises an operational error, parse_pdf falls back to PyMuPDF."""
    pdf_path = tmp_path / "fake.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nfake")
    out_dir = tmp_path / "parsed"
    out_dir.mkdir()

    with patch("tools.parse_pdf.run_marker", side_effect=RuntimeError("model OOM")), \
         patch("tools.parse_pdf.fallback_pymupdf") as mock_fb:
        mock_fb.return_value = {
            "title": "FB Paper", "authors": [],
            "markdown": "## 1 X\n\nfallback text", "page_text": {1: "fallback text"},
        }
        parse_pdf(pdf_path, out_dir)
        mock_fb.assert_called_once()

    structure = json.loads((out_dir / "structure.json").read_text())
    assert structure["title"] == "FB Paper"


def test_parse_pdf_falls_back_when_marker_returns_empty(tmp_path: Path):
    """Empty markdown from Marker triggers PyMuPDF fallback."""
    pdf_path = tmp_path / "fake.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nfake")
    out_dir = tmp_path / "parsed"
    out_dir.mkdir()

    with patch("tools.parse_pdf.run_marker") as mock_marker, \
         patch("tools.parse_pdf.fallback_pymupdf") as mock_fb:
        mock_marker.return_value = {"title": "", "authors": [], "markdown": "", "page_text": {}}
        mock_fb.return_value = {
            "title": "Recovered", "authors": [],
            "markdown": "## 1 X\n", "page_text": {1: "x"},
        }
        parse_pdf(pdf_path, out_dir)
        mock_fb.assert_called_once()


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
