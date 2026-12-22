# fluff-scan

Drafts, and model-written drafts most of all, fill up with words that say nothing: "very", "in order to",
"cutting-edge", "one of the best", "it's worth noting", "delve". Finding them by eye is slow, and asking a model
to find them costs tokens on every pass.

`fluff-scan` marks them in one offline command, for English and Russian text. It prints every hit with line,
column and category, a count per category and a reference score. Then a human or a model edits the text.

**It is a first cheap pass, not a style judge.** It knows words, not meaning. A hit is a question ("does the
sentence lose anything without this word?"), not a verdict, and a text that says nothing can still score 10.

- Python 3.9+, standard library only. No network, no API keys, zero model tokens.
- Reads a file or stdin, writes nothing but the report.
- `--json` for scripts, `--min` for an exit code in CI or a pre-send hook.
- Ships as an agent skill that teaches the editing order: meaning and structure first, then the scanner,
  then facts instead of evaluations, and never an invented fact.

## Quickstart

```sh
git clone https://github.com/tonydzi/fluff-scan
cd fluff-scan
python scripts/fluff_scan.py examples/before.md
```

[`examples/before.md`](examples/before.md) is a four-line product paragraph:

> In today's fast-paced world, it's worth noting that our innovative, cutting-edge platform is one of the best
> solutions on the market. It allows you to seamlessly leverage a wide range of robust features in order to
> unlock the full potential of your data. A decision was made to utilize various tools, and experts agree that
> the results are truly amazing.

The real output of that command:

```
lang en | words 60 | hits 18 (30.0 per 100) | score 0.0 (reference)
  vague_praise        6  amazing, cutting-edge, innovative, robust, seamlessly, wide range of
  ai_slop             4  in today's fast-paced world, it's worth noting, leverage, unlock the full potential
  unsourced_claims    2  experts agree, one of the best
  bureaucratese       1  utilize
  fillers             1  in order to
  hidden_actor        1  a decision was made
  intensifiers        1  truly
  modality            1  allows you to
  vague_quantity      1  various
  sentences 3, average length 20.0 words; longer than 25 words: none
hits:
  1:1       ai_slop           In today's fast-paced world
  1:30      ai_slop           it's worth noting
  1:57      vague_praise      innovative
  1:69      vague_praise      cutting-edge
  1:94      unsourced_claims  one of the best
  2:29      modality          allows you to
  2:43      vague_praise      seamlessly
  2:54      ai_slop           leverage
  2:65      vague_praise      wide range of
  2:79      vague_praise      robust
  2:95      fillers           in order to
  3:1       ai_slop           unlock the full potential
  3:41      hidden_actor      A decision was made
  3:64      bureaucratese     utilize
  3:72      vague_quantity    various
  3:91      unsourced_claims  experts agree
  4:17      intensifiers      truly
  4:23      vague_praise      amazing
```

After the edit ([`examples/after.md`](examples/after.md)): the praise is gone, the one checkable statement stays,
and the gaps are marked for the author because the editor may not invent the missing facts.

> The platform imports CSV and Parquet files and answers SQL queries over them.
> [fact needed: who chose the tools, and which ones]
> [fact needed: a measured result, for example query time before and after]

```
$ python scripts/fluff_scan.py examples/after.md
lang en | words 34 | hits 0 (0.0 per 100) | score 10.0 (reference)
  sentences 2, average length 17.0 words; longer than 25 words: none
```

Before: 18 hits, score 0.0. After: 0 hits, score 10.0. The score only says the listed words are gone. Whether
the new text is true and useful is still the editor's job.

More ways to run it:

```sh
python scripts/fluff_scan.py - < draft.md                 # stdin
python scripts/fluff_scan.py draft.md --json              # machine output
python scripts/fluff_scan.py draft.md --min 7.5 --summary # gate: exit 1 below 7.5, counts only
```

## Options

| Flag | Meaning |
|---|---|
| `path` | Text file to scan (UTF-8), or `-` for stdin |
| `--min SCORE` | Exit 1 when the score is below `SCORE` (a score equal to it passes). Without this flag the exit code is 0 and the score is a reference |
| `--lang en` / `--lang ru` | Scan with one word table only. Default: both tables, so mixed text is covered |
| `--json` | One JSON object: `lang`, `words`, `sentences`, `avg_sentence`, `long_sentences`, `hits`, `density_per_100`, `score`, `per_category`, `details` (`line`, `col`, `cat`, `word`) |
| `--summary` | Text report without the per-hit list |

Exit codes:

| Code | Meaning |
|---|---|
| 0 | Report printed. Always, unless `--min` is given |
| 1 | `--min` was given and the score is below it |
| 2 | Input error: missing file, not UTF-8, or nothing to check (empty input or code only). Also a bad command line |

An empty input is an error on purpose: a file with nothing in it must not pass a gate.

As a pre-send or pre-commit gate:

```sh
python scripts/fluff_scan.py message.md --min 7.5 --summary || echo "tighten the text first"
```

## How it works

1. **Code and links are blanked out.** Fenced blocks (three or more backticks or tildes), inline code and URLs
   are replaced character by character with a placeholder, so they are not judged and line and column numbers
   still point into your original file.
2. **Patterns are matched over the whole text**, case-insensitively, with word boundaries. A phrase broken by a
   line wrap still matches. Both apostrophes (`'` and the typographic one) match.
3. **One piece of text is one hit.** When matches overlap, the longest wins: "one of the best" is one hit, not two.
4. **Score** = 10 minus 0.6 for every hit per 100 words, floored at 0. Hits in `ai_slop` and `unsourced_claims`
   count twice. Sentences longer than 25 words are listed by number.

The 13 categories, the same names for both languages:

| Category | Examples (English list) |
|---|---|
| `fillers` | basically, in order to, needless to say, at the end of the day |
| `intensifiers` | very, extremely, truly, absolutely |
| `vague_praise` | cutting-edge, robust, seamless, world-class, a wide range of |
| `bureaucratese` | utilize, prior to, due to the fact that, in a timely manner |
| `cliches` | low-hanging fruit, plays a key role, to the next level |
| `vague_quantity` | various, numerous, a number of, more than 20, about 50 |
| `unsourced_claims` | one of the best, market leader, experts agree, studies show |
| `hidden_actor` | a decision was made, mistakes were made, was carried out |
| `generalizations` | always, never, everyone, nobody |
| `modality` | it seems that, allows you to, presumably |
| `verbal_tics` | kind of, sort of, "you know," |
| `pleonasms` | free gift, end result, period of time, revert back |
| `ai_slop` | delve, tapestry, leverage, it's worth noting, in today's fast-paced world, not just X but Y |

The lists live at the top of [`scripts/fluff_scan.py`](scripts/fluff_scan.py) as plain Python dictionaries:
155 Russian and 271 English patterns in this version. To add a word, add one line.

## Limits

- **Words, not meaning.** The scanner cannot tell whether a text is true, useful or empty. Zero hits on a long
  text is a reason to read it again.
- **False positives are expected.** "Robust statistics", "Foster City", "a crucial dependency" and "never store
  passwords" are flagged. The lists are tuned to avoid the worst cases ("landscape photography", "Issue #1" and
  "in today's meeting" are not flagged), but a list cannot know your subject.
- **The lists are our own modest generic sets**, written by hand from common filler in business and
  model-written text. They are not a transcription of any published catalogue and are not complete.
- **No morphology.** Word forms match only when a pattern spells them out. This matters most for Russian.
- **English and Russian only.** Other languages get zero hits, which means "not checked". The language label
  in the report is a letter count (Cyrillic vs Latin), nothing more.
- **Markdown only in part.** Fenced code, inline code and URLs are skipped. Code indented by four spaces, HTML
  and front matter are scanned as prose.
- **Sentence splitting is simple.** It handles initials and a short list of abbreviations; quoted speech and an
  ellipsis inside a phrase can split in the wrong place.
- **The score formula is a convention**, not a measurement of quality. Short texts swing hard: one hit in 11
  words gives 4.5.
- **Speed:** a 520 KB text with 20,000 hits took about 3 seconds in one run on a desktop machine. Not measured
  on other hardware. Not tested on Windows.
- It does not rewrite text. Editing is done by you or by an agent following the skill.

## Install as an agent plugin or skill

The skill lives in [`skills/fluff-scan/SKILL.md`](skills/fluff-scan/SKILL.md) in the open Agent Skills
format (YAML frontmatter `name` + `description`). It covers when to use the skill, the editing steps (task,
anchors, structure, scanner, words, sentences, final check), the checks to run before saying done, and the known
failure modes. The skill calls `scripts/fluff_scan.py`, so the agent needs the repository (a plugin install
brings it along).

- **Any agent, one command** ([skills CLI](https://github.com/vercel-labs/skills)):
  `npx skills add tonydzi/fluff-scan`
- **Claude Code plugin** (manifest `.claude-plugin/plugin.json`, marketplace `.claude-plugin/marketplace.json`):
  `/plugin install fluff-scan --marketplace tonydzi/fluff-scan`
  (older Claude Code: `/plugin marketplace add tonydzi/fluff-scan`, then `/plugin install fluff-scan@fluff-scan`).
- **Codex plugin** (manifest `.codex-plugin/plugin.json`, icon `assets/icon.png`): add this repository as a plugin
  source in Codex and install `fluff-scan`, or copy `skills/fluff-scan` into `~/.agents/skills/`.
- **Gemini CLI extension** (manifest `gemini-extension.json`):
  `gemini extensions install https://github.com/tonydzi/fluff-scan`
- **Manual:** copy `skills/fluff-scan` to `~/.claude/skills/` (Claude Code) or to the skills folder your agent reads,
  or point the agent at `SKILL.md` ("follow skills/fluff-scan/SKILL.md").

## Other files

- `examples/before.md`, `examples/after.md`: the sample from the Quickstart.
- `tools/make_icon.py` redraws `assets/icon.png` with the standard library only.

## Security

See [SECURITY.md](SECURITY.md): report through a private GitHub security advisory. The tool reads one text file
or stdin, writes nothing, uses no network and no credentials.

## Tests

```sh
python -m pytest -q
```

The tests need only pytest and run without network.

## Who made this

Anton Dziatkovskii, engineer at Palo Alto AI Research Lab - https://github.com/tonydzi

## License

MIT, see [LICENSE.md](LICENSE.md). Copyright 2026 Anton Dziatkovskii.
