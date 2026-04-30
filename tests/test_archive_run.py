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
