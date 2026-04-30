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
