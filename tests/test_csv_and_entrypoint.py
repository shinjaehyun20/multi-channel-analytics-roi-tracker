import subprocess
import sys
from pathlib import Path

from roi.cli import main


def test_roi_report_with_csv_flag(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    sample_in = root / "samples" if (root / "samples").is_dir() else root / "fixtures"
    # Find directory containing snapshot exports
    candidates = [p.parent for p in root.rglob("*.csv")]
    assert candidates
    out_dir = tmp_path / "roi_out"
    rc = main(["report", "--input", str(candidates[0]), "--out", str(out_dir), "--csv"])
    assert rc == 0
    assert (out_dir / "priorities.csv").is_file()
    assert (out_dir / "priorities.csv").read_text(encoding="utf-8").startswith("\ufeff")


def test_python_m_roi_help() -> None:
    root = Path(__file__).resolve().parents[1]
    res = subprocess.run([sys.executable, "-m", "roi", "--help"], cwd=root, capture_output=True, text=True, check=True)
    assert "report" in res.stdout
