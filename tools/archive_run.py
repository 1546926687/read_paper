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
