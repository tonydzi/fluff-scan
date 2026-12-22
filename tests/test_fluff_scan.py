"""Behaviour tests for scripts/fluff_scan.py: matching, positions, scoring, sentences and the CLI.

Written by a different model vendor than the code. No network; files only under tmp_path.
"""
import sys, pathlib
import io
import json
import subprocess

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import fluff_scan


SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "fluff_scan.py"
RUSSIAN_DRAFT = "Мы чиним ноутбуки очень быстро за один день и даём гарантию."


def run_cli(directory, *args, data=b""):
    """Run the script in an isolated directory and capture its output as bytes."""
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), *(str(arg) for arg in args)],
        cwd=directory,
        input=data,
        capture_output=True,
        check=False,
    )


def test_russian_scan_returns_complete_report():
    """Guard the exact counts, original coordinates, and score for a Russian draft."""
    assert fluff_scan.scan(RUSSIAN_DRAFT) == {
        "lang": "ru",
        "words": 11,
        "sentences": 1,
        "avg_sentence": 11.0,
        "long_sentences": [],
        "hits": 1,
        "density_per_100": 9.1,
        "score": 4.5,
        "per_category": {"intensifiers": 1},
        "details": [
            {"line": 1, "col": 19, "cat": "intensifiers", "word": "очень"},
        ],
    }


def test_score_weights_both_slop_categories_and_density_does_not():
    """Guard doubled weights for both slop categories and unweighted density."""
    text = "Very cold. In conclusion, copper cooled. Research shows zinc corrodes. "
    text += " ".join(["bolt"] * 30)
    report = fluff_scan.scan(text)

    assert report["words"] == 40
    assert report["hits"] == 3
    assert report["per_category"] == {
        "intensifiers": 1,
        "ai_slop": 1,
        "unsourced_claims": 1,
    }
    assert [hit["word"] for hit in report["details"]] == [
        "Very",
        "In conclusion",
        "Research shows",
    ]
    assert report["density_per_100"] == 7.5
    assert report["score"] == 2.5


def test_overlaps_keep_the_longest_match_and_score_has_a_floor():
    """Guard longest-match selection, distinct adjacent hits, and a zero score floor."""
    report = fluff_scan.scan("We are #1 in the region. Absolutely essential. Very very.")
    assert report["details"] == [
        {"line": 1, "col": 1, "cat": "unsourced_claims", "word": "We are #1"},
        {"line": 1, "col": 26, "cat": "pleonasms", "word": "Absolutely essential"},
        {"line": 1, "col": 48, "cat": "intensifiers", "word": "Very"},
        {"line": 1, "col": 53, "cat": "intensifiers", "word": "very"},
    ]
    assert report["hits"] == 4
    assert report["score"] == 0.0


@pytest.mark.parametrize(
    "text",
    [
        "Copper wire connects the switch to the motor.",
        "Landscape photography",
        "We walked the landscape near the lake",
        "Issue #1 is fixed",
        "In today's meeting we talked",
        "Около дома парк",
        "Экосистема озера",
        "В эпоху Возрождения",
    ],
)
def test_factual_text_and_subject_words_are_clean(text):
    """Guard against false positives on factual statements and subject words."""
    report = fluff_scan.scan(text)
    assert report["hits"] == 0
    assert report["details"] == []
    assert report["per_category"] == {}
    assert report["density_per_100"] == 0.0
    assert report["score"] == 10.0


def test_matching_ignores_case_and_respects_word_boundaries():
    """Guard case-insensitive matches and reject matches embedded in larger tokens."""
    report = fluff_scan.scan("Avery very2 _very very_ discovery\n(VERY), ОЧЕНЬ!")
    assert report["details"] == [
        {"line": 2, "col": 2, "cat": "intensifiers", "word": "VERY"},
        {"line": 2, "col": 9, "cat": "intensifiers", "word": "ОЧЕНЬ"},
    ]


@pytest.mark.parametrize(
    ("lang", "label", "words"),
    [
        (None, "ru", ["Very", "очень"]),
        ("en", "en", ["Very"]),
        ("ru", "ru", ["очень"]),
    ],
)
def test_language_label_and_pattern_filter(lang, label, words):
    """Guard bilingual matching by default and table restriction when requested."""
    report = fluff_scan.scan("Very cold. Здесь очень холодно сегодня.", lang=lang)
    assert report["lang"] == label
    assert report["words"] == 6
    assert [hit["word"] for hit in report["details"]] == words


@pytest.mark.parametrize(
    ("text", "expected"),
    [("абв ab 123", "ru"), ("аб ab 123", "en"), ("а ab", "en"), ("123 !", "en")],
)
def test_detect_lang_counts_letters_with_english_as_the_tie_breaker(text, expected):
    """Guard the Cyrillic majority rule and the English tie break."""
    assert fluff_scan.detect_lang(text) == expected


@pytest.mark.parametrize(("opener", "wrong", "shorter", "closer"), [
    ("````", "~~~~~", "```", "`````"),
    ("~~~~", "`````", "~~~", "~~~~~"),
])
def test_fences_require_the_same_marker_and_sufficient_length(opener, wrong, shorter, closer):
    """Guard fence closure rules and line numbering after the closing fence."""
    text = f"строка1\n{opener}\nvery\n{wrong}\nочень\n{shorter}\nreally\n{closer}\nочень плохо\n"
    report = fluff_scan.scan(text)
    assert report["words"] == 3
    assert report["details"] == [
        {"line": 9, "col": 1, "cat": "intensifiers", "word": "очень"},
    ]


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_unclosed_fence_consumes_the_rest_of_the_input(fence):
    """Guard suppression of every line after an unclosed fence."""
    report = fluff_scan.scan(f"Very cold.\n{fence}\nreally\nочень\n")
    assert report["words"] == 2
    assert report["details"] == [
        {"line": 1, "col": 1, "cat": "intensifiers", "word": "Very"},
    ]


def test_inline_code_and_urls_preserve_original_positions():
    """Guard masking of inline code and all three URL prefixes without shifting hits."""
    text = (
        "`really` very\n"
        "http://host/very really\n"
        "https://host/very quite\n"
        "www.host/very очень"
    )
    report = fluff_scan.scan(text)
    assert report["words"] == 4
    assert report["details"] == [
        {"line": 1, "col": 10, "cat": "intensifiers", "word": "very"},
        {"line": 2, "col": 18, "cat": "fillers", "word": "really"},
        {"line": 3, "col": 19, "cat": "fillers", "word": "quite"},
        {"line": 4, "col": 15, "cat": "intensifiers", "word": "очень"},
    ]


def test_masked_text_does_not_join_phrase_fragments():
    """Guard against forming filler phrases across masked code or links."""
    report = fluff_scan.scan("of `sample` course\nin https://host/very conclusion")
    assert report["words"] == 4
    assert report["details"] == []


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("Of", "COURSE", "Of COURSE"),
        ("На самом", "деле", "На самом деле"),
    ],
)
def test_wrapped_phrases_collapse_whitespace_and_keep_start(first, second, expected):
    """Guard matching across one line wrap and normalized display whitespace."""
    report = fluff_scan.scan(f"  {first}\n \t{second},")
    assert report["details"] == [
        {"line": 1, "col": 3, "cat": "fillers", "word": expected},
    ]


@pytest.mark.parametrize("phrase", ["more than", "около"])
@pytest.mark.parametrize("separator", [" ", "\u00a0", "\n", "\n\n"])
def test_quantity_patterns_do_not_attach_numbers_across_lines(phrase, separator):
    """Guard same-line numeric matches and prevent matches across paragraph breaks."""
    report = fluff_scan.scan(f"{phrase}{separator}20")
    expected = []
    if separator in {" ", "\u00a0"}:
        expected = [
            {"line": 1, "col": 1, "cat": "vague_quantity", "word": f"{phrase} 20"},
        ]
    assert report["details"] == expected
    assert report["hits"] == len(expected)


@pytest.mark.parametrize("apostrophe", ["'", "\u2019"])
def test_english_patterns_accept_both_apostrophes(apostrophe):
    """Guard matching both apostrophe styles and preserving the source spelling."""
    first = f"it{apostrophe}s worth noting"
    second = f"let{apostrophe}s dive"
    assert fluff_scan.scan(f"{first}.\n{second}.")["details"] == [
        {"line": 1, "col": 1, "cat": "ai_slop", "word": first},
        {"line": 2, "col": 1, "cat": "ai_slop", "word": second},
    ]


def test_word_counts_use_letter_runs():
    """Guard word counting: digits and underscores split words, hyphens and apostrophes do not."""
    report = fluff_scan.scan("A12B naïve café 123 кот-пёс d'art d\u2019art bolt_head")
    assert report["words"] == 9
    assert report["hits"] == 0
    assert report["avg_sentence"] == 9.0


def test_long_sentences_use_strict_cutoff_and_one_based_numbers():
    """Guard the 25-word boundary and the numbering of long sentences."""
    short = " ".join(["copper"] * 25)
    long = " ".join(["zinc"] * 26)
    report = fluff_scan.scan(f"{short}. {long}! Bolt.")
    assert report["words"] == 52
    assert report["sentences"] == 3
    assert report["avg_sentence"] == 17.3
    assert report["long_sentences"] == [2]


@pytest.mark.parametrize(
    ("text", "count", "average"),
    [
        ("Copper. Zinc! Steel? Nickel\u2026 Iron\n\nTin", 6, 1.0),
        ("Copper.Zinc!Steel?Nickel\u2026Iron\nTin", 1, 6.0),
        ("Dr. J. Reed measured e.g. copper. Zinc cooled.", 2, 4.5),
        ("Dr.\n\nReed left.", 2, 1.5),
        ("The answer is no. We stopped.", 2, 3.0),
        ("Copper. 123.\n\nZinc", 2, 1.0),
    ],
)
def test_sentence_boundaries(text, count, average):
    """Guard punctuation, empty lines, abbreviations, initials, and wordless pieces."""
    report = fluff_scan.scan(text)
    assert report["sentences"] == count
    assert report["avg_sentence"] == average
    assert report["long_sentences"] == []


def test_cli_file_reads_bom_and_prints_reference_report(tmp_path):
    """Guard BOM removal, reference mode, hit formatting, and read-only file use."""
    path = tmp_path / "draft.txt"
    original = "Очень холодно.".encode("utf-8-sig")
    path.write_bytes(original)

    result = run_cli(tmp_path, path)

    assert result.returncode == 0
    assert result.stderr == b""
    lines = result.stdout.decode("utf-8").splitlines()
    assert lines[0].startswith("lang ru ")
    assert "(reference)" in lines[0]
    hit_index = lines.index("hits:")
    assert [line.split(maxsplit=2) for line in lines[hit_index + 1:]] == [
        ["1:1", "intensifiers", "Очень"],
    ]
    assert path.read_bytes() == original
    assert set(tmp_path.iterdir()) == {path}


def test_cli_stdin_json_contains_the_complete_scan_result(tmp_path):
    """Guard byte input on stdin and a single JSON object with every scan field."""
    text = "Very cold. Здесь очень холодно сегодня."
    result = run_cli(tmp_path, "-", "--json", "--lang", "en", data=text.encode("utf-8"))

    assert result.returncode == 0
    assert result.stderr == b""
    report = json.loads(result.stdout.decode("utf-8"))
    assert report == fluff_scan.scan(text, lang="en")
    assert report["details"] == [
        {"line": 1, "col": 1, "cat": "intensifiers", "word": "Very"},
    ]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("minimum", "exit_code"), [("4.4", 0), ("4.5", 0), ("4.6", 1)])
def test_cli_minimum_compares_score_inclusively(tmp_path, minimum, exit_code):
    """Guard passing scores below the limit only when the limit itself is lower."""
    result = run_cli(
        tmp_path, "-", "--min", minimum, data=RUSSIAN_DRAFT.encode("utf-8"),
    )

    assert result.returncode == exit_code
    assert result.stderr == b""
    lines = result.stdout.decode("utf-8").splitlines()
    assert lines[0].startswith("lang ru ")
    assert f"score 4.5 (threshold {minimum})" in lines[0]
    hit_index = lines.index("hits:")
    assert lines[hit_index + 1].split(maxsplit=2) == ["1:19", "intensifiers", "очень"]


def test_cli_summary_omits_only_the_per_hit_section(tmp_path):
    """Guard omission of the hit list while retaining the rest of the text report."""
    data = b"Very cold."
    full = run_cli(tmp_path, "-", data=data)
    summary = run_cli(tmp_path, "-", "--summary", data=data)

    assert full.returncode == summary.returncode == 0
    assert full.stderr == summary.stderr == b""
    full_lines = full.stdout.decode("utf-8").splitlines()
    assert summary.stdout.decode("utf-8").splitlines() == full_lines[:full_lines.index("hits:")]


@pytest.mark.parametrize(
    ("contents", "message"),
    [
        pytest.param(None, "expected UTF-8 text", id="missing-file"),
        pytest.param(b"\xff", "expected UTF-8 text", id="invalid-utf8"),
        pytest.param(b"", "no words to check", id="empty-file"),
        pytest.param(b"```python\nvery = 1\n```\n", "no words to check", id="code-only"),
    ],
)
def test_cli_input_errors_exit_two_and_use_stderr(tmp_path, contents, message):
    """Guard exit code 2 and English stderr diagnostics for every input error."""
    path = tmp_path / "draft.txt"
    if contents is not None:
        path.write_bytes(contents)

    result = run_cli(tmp_path, path, "--json", "--min", "0")

    assert result.returncode == 2
    assert result.stdout.decode("utf-8") == ""
    error = result.stderr.decode("utf-8")
    assert error.startswith("input error")
    assert message in error
    if contents is None:
        assert list(tmp_path.iterdir()) == []
    else:
        assert path.read_bytes() == contents
        assert set(tmp_path.iterdir()) == {path}


@pytest.mark.parametrize(("args", "data", "exit_code"), [
    ([], RUSSIAN_DRAFT, 0),
    (["--min", "4.6"], RUSSIAN_DRAFT, 1),
    ([], "", 2),
])
def test_main_returns_exit_codes_with_text_stdin(monkeypatch, capsys, args, data, exit_code):
    """Guard return values and output streams when main is called with text stdin."""
    monkeypatch.setattr(sys, "stdin", io.StringIO(data))

    assert fluff_scan.main(["-", *args]) == exit_code

    captured = capsys.readouterr()
    if exit_code == 2:
        assert captured.out == ""
        assert captured.err.startswith("input error: no words to check")
    else:
        assert captured.err == ""
        assert captured.out.startswith("lang ru | words 11 | hits 1")
