"""Anchor existence checker.

Reads reader_<x>/claims.json + parsed/paper.md.
Writes reader_<x>/claims_anchored.json (same shape, each claim gains
anchor_exists / match_window_offset / match_score / best_candidate).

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


def normalize_text(s: str) -> str:
    """Collapse whitespace, NFKC normalize."""
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def find_quote(quote: str, paper_text: str, threshold: int = DEFAULT_THRESHOLD) -> tuple[float, int]:
    """Search for quote in paper. Returns (score, window_offset).

    score is the rapidfuzz partial_ratio (0.0-100.0). window_offset is
    a COARSE HINT pointing to the start of the highest-scoring window
    in the NORMALIZED paper text — NOT the exact match offset, NOT in
    original-paper coordinates. Use it only for diagnostics (revise-loop
    "best_candidate" rendering); do NOT use it to slice the original
    paper or render exact spans. Returns (score, -1) if no window
    scored above threshold.
    """
    norm_quote = normalize_text(quote)
    norm_paper = normalize_text(paper_text)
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
    norm_paper = normalize_text(paper_text)
    norm_quote = normalize_text(quote)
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
            claim["match_window_offset"] = offset if offset >= 0 else None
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
