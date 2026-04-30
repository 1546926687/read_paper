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
