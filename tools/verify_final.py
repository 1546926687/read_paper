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

from tools.verify_anchors import normalize_text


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

    norm_paper = normalize_text(paper)
    judge_quotes_norm = [normalize_text(q) for q in _judge_quotes(judge)]

    footnotes = extract_footnotes(final_md)
    failed = []
    for fn in footnotes:
        norm_q = normalize_text(fn["quote"])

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
