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
    paper = "We observe a 30% reduction."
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
    assert direction_claims[0]["match_window_offset"] >= 0
    assert direction_claims[1]["anchor_exists"] is False
    assert "best_candidate" in direction_claims[1]
