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
