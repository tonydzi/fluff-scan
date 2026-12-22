"""Author smoke tests: the shipped examples, the README claims and the plugin manifests stay true.

These complement tests/test_fluff_scan.py (the behaviour tests written by another model vendor).
No network; nothing is written outside tmp_path.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fluff_scan  # noqa: E402


def words(text, lang=None):
    """Lower-cased matched texts for a string."""
    return [h["word"].lower() for h in fluff_scan.scan(text, lang)["details"]]


def test_readme_before_after_numbers_match_the_examples():
    """Guards the README Quickstart: before.md has 18 hits and score 0.0, after.md is clean."""
    before = fluff_scan.scan((ROOT / "examples" / "before.md").read_text(encoding="utf-8"))
    after = fluff_scan.scan((ROOT / "examples" / "after.md").read_text(encoding="utf-8"))
    assert (before["words"], before["hits"], before["score"]) == (60, 18, 0.0)
    assert (after["words"], after["hits"], after["score"]) == (34, 0, 10.0)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "lang en | words 60 | hits 18 (30.0 per 100) | score 0.0 (reference)" in readme
    assert "lang en | words 34 | hits 0 (0.0 per 100) | score 10.0 (reference)" in readme


def test_readme_report_block_is_the_real_report():
    """Guards that the report printed in the README is exactly what format_report() prints today."""
    report = fluff_scan.format_report(
        fluff_scan.scan((ROOT / "examples" / "before.md").read_text(encoding="utf-8")))
    assert report in (ROOT / "README.md").read_text(encoding="utf-8")


def test_readme_pattern_counts_and_categories():
    """Guards the numbers quoted in the README: 13 shared categories, 155 Russian and 271 English patterns."""
    assert set(fluff_scan.RU) == set(fluff_scan.EN)
    assert len(fluff_scan.EN) == 13
    assert sum(len(v) for v in fluff_scan.RU.values()) == 155
    assert sum(len(v) for v in fluff_scan.EN.values()) == 271
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for cat in fluff_scan.EN:
        assert f"`{cat}`" in readme


def test_readme_false_positive_examples_are_honest():
    """Guards the Limits section: the listed false positives are flagged, the listed safe phrases are not."""
    assert words("Robust statistics. Foster City. A crucial dependency. Never store passwords.") == [
        "robust", "foster", "crucial", "never"]
    assert words("Landscape photography. Issue #1 is fixed. In today's meeting we talked.") == []


def test_russian_slop_paragraph_is_flagged_and_clean_one_passes():
    """Guards the Russian table end to end: a slop paragraph scores low with AI-slop hits, a factual one 10."""
    slop = ("В современном мире, безусловно, важно отметить, что наша динамично развивающаяся "
            "компания является лидером и осуществляет предоставление качественных услуг. "
            "Давайте разберёмся: это не просто сервис, а уникальная экосистема.")
    clean = "Мы чиним ноутбуки за один день. Замена экрана стоит 9 000 рублей, гарантия полгода."
    r = fluff_scan.scan(slop)
    assert r["score"] == 0.0 and r["per_category"]["ai_slop"] >= 2
    assert fluff_scan.scan(clean)["score"] == 10.0


def test_english_slop_markers_named_in_the_docs_are_caught():
    """Guards the markers the README promises: each one is a hit in the expected category."""
    expected = {"delve": "ai_slop", "leverage": "ai_slop", "seamless": "vague_praise",
                "robust": "vague_praise", "utilize": "bureaucratese", "very": "intensifiers",
                "in today's fast-paced world": "ai_slop", "experts agree": "unsourced_claims"}
    for phrase, cat in expected.items():
        details = fluff_scan.scan(f"The tool is {phrase} here.")["details"]
        assert [(d["word"], d["cat"]) for d in details] == [(phrase, cat)], phrase


def test_every_pattern_compiles_and_no_category_is_empty():
    """Guards the tables: each category has patterns and compile_table keeps their number and order."""
    for table in (fluff_scan.RU, fluff_scan.EN):
        compiled = fluff_scan.compile_table(table)
        assert list(compiled) == list(table)
        for cat, pats in table.items():
            assert pats and len(compiled[cat]) == len(pats)


def test_manifests_agree_on_name_and_version():
    """Guards packaging: all four manifests parse, name the plugin fluff-scan and carry version 0.1.0."""
    for rel in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", "gemini-extension.json"):
        data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        assert (data["name"], data["version"]) == ("fluff-scan", "0.1.0"), rel
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert market["plugins"][0]["name"] == "fluff-scan"
    assert (ROOT / "assets" / "icon.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_skill_frontmatter_and_sections():
    """Guards the skill file: name equals the repo name, description is 30..400 chars, sections exist."""
    text = (ROOT / "skills" / "fluff-scan" / "SKILL.md").read_text(encoding="utf-8")
    front = re.match(r"---\nname: (.+)\ndescription: \"(.+)\"\n---\n", text)
    assert front and front.group(1) == "fluff-scan"
    assert 30 <= len(front.group(2)) <= 400
    for section in ("## When to use", "## Steps", "## Checks before you say done", "## Failure modes"):
        assert section in text


def test_no_long_dashes_in_shipped_text():
    """Guards the house style: no em or en dash in any tracked text file of the repo."""
    for path in ROOT.rglob("*"):
        if path.is_file() and ".git" not in path.parts and path.suffix in {".py", ".md", ".json"}:
            body = path.read_text(encoding="utf-8")
            assert chr(0x2014) not in body and chr(0x2013) not in body, str(path)
