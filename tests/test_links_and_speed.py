"""Test URL handling and sentence splitting performance without network access."""

import importlib.util
import time
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def fluff_scan():
    """Load the scanner directly from its script path."""
    path = Path(__file__).resolve().parents[1] / "scripts" / "fluff_scan.py"
    spec = importlib.util.spec_from_file_location("fluff_scan", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_links_preserve_sentence_count_and_text_length(fluff_scan):
    """Count sentences consistently and preserve positions when masking links."""
    text = "See https://example.com/docs. It works. Run it now. Check https://a.io! Done."
    words = "See documentation. It works. Run it now. Check website! Done."

    assert fluff_scan.scan(text)["sentences"] == 5
    assert fluff_scan.scan(words)["sentences"] == 5
    assert len(fluff_scan.strip_code(text)) == len(text)


def test_filler_inside_link_is_ignored(fluff_scan):
    """Ignore filler words inside URLs while preserving the original length."""
    text = "See https://a.io/very-good."

    assert fluff_scan.scan(text)["hits"] == 0
    assert len(fluff_scan.strip_code(text)) == len(text)


def test_split_sentences_handles_many_abbreviations_quickly(fluff_scan):
    """Split a long abbreviation sequence within five seconds."""
    text = "Mr. " * 16000
    start = time.perf_counter()
    pieces = fluff_scan.split_sentences(text)
    elapsed = time.perf_counter() - start

    assert elapsed < 5
    assert len([piece for piece in pieces if piece.strip()]) == 1


def test_split_sentences_after_abbreviation(fluff_scan):
    """Keep an abbreviation with its sentence and split the next sentence."""
    pieces = fluff_scan.split_sentences("Mr. Smith left. He waved.")

    assert [piece.strip() for piece in pieces if piece.strip()] == [
        "Mr. Smith left.",
        "He waved.",
    ]
