"""Exercise score threshold validation through the scanner entry point."""

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fluff_scan


@pytest.fixture
def clean_text(tmp_path):
    """Write a small input with no filler and return its path."""
    path = tmp_path / "notes.txt"
    path.write_text("Landscape photography.\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("threshold", ["-0.1", "10.1", "nan", "inf", "-inf"])
def test_invalid_min_exits_in_argparse(clean_text, capsys, threshold):
    """Guard exit 2 and the score-range diagnostic for invalid thresholds."""
    with pytest.raises(SystemExit) as exc:
        fluff_scan.main([str(clean_text), f"--min={threshold}", "--lang", "en", "--json"])

    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--min must be a number from 0 to 10" in captured.err


@pytest.mark.parametrize("threshold", ["0", "10"])
def test_min_accepts_both_score_boundaries(clean_text, capsys, threshold):
    """Guard both inclusive endpoints and a passing score equal to the threshold."""
    result = fluff_scan.main(
        [str(clean_text), "--min", threshold, "--lang", "en", "--json"]
    )

    assert result == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    assert json.loads(captured.out)["score"] == 10.0
