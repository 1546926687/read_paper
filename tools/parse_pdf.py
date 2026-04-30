"""PDF -> structured markdown + section tree.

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

from tools.schema import ParsedPaper, ParsedPaperSection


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
        out[i] = getattr(page, "markdown", "") or getattr(page, "text", "") or getattr(page, "html", "") or ""
    return out


def fallback_pymupdf(pdf_path: Path) -> dict:
    """Used when Marker raises or returns empty output.

    Note: title falls through to '_guess_title' (likely 'Untitled' since
    PyMuPDF text has no '# H1' lines), and authors is always [].
    Downstream subagents should handle missing metadata gracefully.
    """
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
        sections.append(ParsedPaperSection(id=sec_id, title=sec_title))

    paper = ParsedPaper(
        title=title,
        authors=authors,
        sections=sections,
        pages={str(k): v for k, v in page_text.items()},
    )
    return paper.model_dump()


def parse_pdf(pdf_path: Path, out_dir: Path) -> None:
    """Top-level entry. Writes paper.md and structure.json into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        result = run_marker(pdf_path)
        if not result.get("markdown"):
            raise RuntimeError("marker produced empty output")
    except (ImportError, RuntimeError, OSError, ValueError) as e:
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
