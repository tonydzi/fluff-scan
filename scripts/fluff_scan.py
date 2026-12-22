#!/usr/bin/env python3
"""fluff-scan: mark filler in English and Russian text before a human or a model edits it.

What it does: reads a UTF-8 text (file or stdin), blanks out code and URLs, and matches the rest against
small hand-made lists of regular expressions: empty fillers and intensifiers, bureaucratese, praise and
claims without a fact, hidden-actor passives, pleonasms and typical AI-slop markers. It prints every hit
with line, column and category, a per-category count, sentence statistics and a reference score.

Why: it is a first cheap pass (zero model tokens, no network) that tells an editor where to look.
Plain-style editing means facts over evaluations; a flagged word is a question ("does the sentence lose
meaning without it?"), not a verdict.

Usage:
  python scripts/fluff_scan.py draft.md                 # report, exit 0 (the score is a reference)
  python scripts/fluff_scan.py - < draft.md             # read stdin
  python scripts/fluff_scan.py draft.md --min 8 --json  # exit 1 below the threshold; machine output
  python scripts/fluff_scan.py draft.md --lang en       # scan with one table only (default: both)
  python scripts/fluff_scan.py draft.md --summary       # counts only, no per-hit list

Score: 10 minus 0.6 for every weighted hit per 100 words, floored at 0. Hits in the categories listed in
SLOP_CATS count twice.

Exit codes: 0 = report printed (always, unless --min is given); 1 = score below an explicit --min;
2 = input error (missing file, not UTF-8, no words to check) or bad command line.

Does NOT: judge meaning (an empty text can score 10), rewrite anything, write files, or use the network.
Python 3.9+, standard library only.
"""
import argparse
import bisect
import json
import re
import sys

# Category -> patterns. Patterns are regular expressions matched case-insensitively with word boundaries
# added by compile_table(). Conventions inside a pattern (see _to_regex): a space means "any whitespace",
# a space before \d means "one plain or no-break space", " ?" means "optional plain space", and ' also
# matches the typographic apostrophe. The lists are our own small generic sets, not a full catalogue.
#
# The Russian table is data: the tool scans Russian text, so its patterns are Russian words.
RU = {
    "fillers": [
        r"конечно", r"безусловно", r"разумеется", r"как известно", r"по сути",
        r"на самом деле", r"фактически", r"собственно", r"в целом", r"в принципе",
        r"(?:следует|стоит|важно|необходимо) (?:отметить|подчеркнуть|понимать|учитывать)",
        r"как правило", r"в частности", r"по большому сч[её]ту", r"так сказать",
        r"в общем-то", r"вообще-то", r"кстати говоря", r"надо сказать",
        r"таким образом", r"итак", r"во-первых", r"во-вторых", r"скажем так",
    ],
    "intensifiers": [
        r"очень", r"крайне", r"максимально", r"абсолютно", r"действительно",
        r"весьма", r"совершенно", r"чрезвычайно", r"по-настоящему", r"невероятно",
        r"огромн\w*", r"колоссальн\w*",
    ],
    "vague_praise": [
        r"лучш(?:ий|ая|ее|ие|его|ей|ему|ем|им|ую|их|ими)", r"уникальн\w*", r"качественн\w*",
        r"эффективн\w*", r"профессиональн\w*", r"инновационн\w*", r"над[её]жн\w*",
        r"высок\w* уровн\w*", r"широк\w* спектр\w*", r"широк\w* ассортимент\w*",
        r"передов\w*", r"выгодн\w*",
    ],
    "bureaucratese": [
        r"осуществл\w*", r"производить (?:оплату|расч[её]т\w*|оценку|проверку|замену)",
        r"являет\w*", r"являющ\w*",
        r"данн(?:ый|ая|ое|ого|ому|ом|ую)",
        r"в рамках", r"в целях", r"в связи с", r"на сегодняшний день", r"в настоящее время",
        r"по причине", r"имеет место", r"обеспечива\w*",
        r"реализ(?:ация|ации|ацию|ацией|овать|ован\w*|ует\w*|уем\w*)",
        r"в части", r"в отношении", r"посредством", r"вышеуказанн\w*", r"нижеследующ\w*",
        r"на данный момент", r"в данный момент", r"в соответствии с", r"с целью",
    ],
    "cliches": [
        r"динамично развивающ\w*", r"индивидуальн\w* подход\w*", r"команда профессионалов",
        r"ни для кого не секрет", r"(?:сыгра|игра)\w* (?:важную|ключевую|огромную|решающую) роль",
        r"в современном мире", r"неотъемлем\w* част\w*", r"гибк\w* систем\w* скидок",
        r"клиентоориентированн\w*", r"не оставит равнодушн\w*", r"на высшем уровне",
        r"в кратчайшие сроки",
    ],
    "vague_quantity": [
        r"многие", r"некотор\w*", r"различн\w*", r"определ[её]нн\w*",
        r"практически", r"порядка \d+", r"около \d+", r"значительн\w*",
        r"некий", r"какой-то", r"в той или иной степени", r"так или иначе",
        r"более \d+(?:[\x20\u00a0]\d{3})*", r"свыше \d+(?:[\x20\u00a0]\d{3})*",
        r"(?:целый )?ряд (?:причин|факторов|вопросов|проблем|компаний|задач|преимуществ|мер|случаев|исследований)",
        r"кое-что",
    ],
    "unsourced_claims": [
        r"один из (?:лучших|лидеров|крупнейших|ведущих)", r"одн\w* из (?:лучших|лидеров|ведущих)",
        r"лидер\w* рынка", r"(?:мы|компания|бренд|сервис|продукт) (?:№ ?1|номер один)",
        r"(?:№ ?1|номер один) (?:на рынке|в рейтинге|в стране|в мире|в отрасли|в городе|в регионе)",
        r"эксперты (?:считают|отмечают|говорят|утверждают)",
        r"исследования показывают", r"едва ли найд[её]тся", r"как показывает практика",
    ],
    "hidden_actor": [
        r"было принято решение", r"был[аои]? (?:провед[её]н|осуществл[её]н|реализован|выполнен)\w*",
        r"(?:провед|осуществл)[её]н[аоы]?",
        r"производится", r"осуществляется", r"проводится",
    ],
    "generalizations": [r"всегда", r"никогда", r"никто"],
    "modality": [r"необходимо", r"позволя\w*", r"представляется", r"по всей видимости"],
    "verbal_tics": [r"как бы", r"типа,", r"короче,"],
    "pleonasms": [
        r"свободная вакансия", r"совместн\w* сотрудничеств\w*", r"период времени",
        r"главная суть", r"памятный сувенир", r"своя автобиография",
        r"прейскурант цен", r"полный аншлаг", r"впервые дебютир\w*", r"коллега по работе",
    ],
    "ai_slop": [
        r"давайте (?:разбер[её]мся|погрузимся|рассмотрим)", r"погрузимся",
        r"не просто (?:[\w-]+ ){0,3}[\w-]+,? (?:а|но)",
        r"в эпоху (?:цифров\w*|ии|искусственного интеллекта|глобализаци\w*|перемен|больших данных|соцсетей)",
        r"ключев\w* (?:роль|значени\w*|фактор\w*|момент\w*|аспект\w*)", r"важно понимать",
        r"в заключени\w*", r"подвед[её]м итог\w*", r"надеюсь, это помо\w*", r"подводя итог\w*",
        r"это меняет вс[её]", r"и это не случайно", r"раскрыть потенциал",
        r"выведет на новый уровень", r"синерги\w*",
        r"комплексн\w* подход\w*", r"оптимизаци\w* бизнес-процесс\w*", r"цифров\w* трансформаци\w*",
        r"представьте себе", r"в этой статье (?:мы )?(?:рассмотрим|разбер[её]м)",
        r"в конечном (?:сч[её]те|итоге)",
    ],
}

EN = {
    "fillers": [
        r"basically", r"actually", r"really", r"quite", r"literally", r"essentially", r"obviously",
        r"of course", r"needless to say", r"it goes without saying", r"as you know",
        r"as a matter of fact", r"in order to", r"at the end of the day", r"all in all",
        r"moreover", r"furthermore", r"additionally", r"that being said", r"having said that",
        r"to be honest", r"honestly", r"frankly", r"generally speaking", r"so to speak",
        r"first and foremost", r"last but not least", r"it should be noted(?: that)?",
        r"for all intents and purposes", r"in essence",
    ],
    "intensifiers": [
        r"very", r"extremely", r"incredibly", r"absolutely", r"totally", r"completely", r"highly",
        r"truly", r"deeply", r"hugely", r"tremendous(?:ly)?", r"remarkably", r"exceptionally",
        r"enormous(?:ly)?", r"massive(?:ly)?", r"huge", r"super",
    ],
    "vague_praise": [
        r"cutting-edge", r"state-of-the-art", r"world-class", r"best-in-class", r"best-of-breed",
        r"industry-leading", r"market-leading", r"top-notch", r"high-quality", r"next-gen(?:eration)?",
        r"innovative", r"robust", r"seamless(?:ly)?", r"effortless(?:ly)?", r"powerful", r"unique",
        r"reliable", r"revolutionary", r"groundbreaking", r"amazing", r"awesome", r"excellent",
        r"outstanding", r"superior", r"stunning", r"user-friendly", r"premium",
        r"(?:wide|broad|full) (?:range|variety|array) of", r"high level of",
    ],
    "bureaucratese": [
        r"utiliz\w*", r"facilitat\w*", r"in terms of", r"with regards? to", r"with respect to",
        r"in regard to", r"due to the fact that", r"at this point in time", r"at the present time",
        r"prior to", r"subsequent to", r"commenc\w*", r"endeavou?r\w*", r"in the event that",
        r"for the purpose of", r"with the aim of", r"in accordance with", r"pursuant to",
        r"in the process of", r"on a (?:daily|weekly|monthly|regular) basis", r"in a timely manner",
        r"in the near future", r"has the ability to", r"aforementioned", r"as per", r"going forward",
        r"in connection with", r"in the context of",
    ],
    "cliches": [
        r"think(?:ing)? outside the box", r"low-hanging fruit", r"mov(?:e|es|ed|ing) the needle",
        r"at the forefront of", r"to the next level", r"best of both worlds", r"tip of the iceberg",
        r"play(?:s|ed|ing)? an? (?:key|vital|crucial|pivotal|important|significant|major) role",
        r"integral part", r"team of (?:professionals|experts)", r"customer-(?:centric|focused)",
        r"tailored solutions?", r"one-stop shop", r"second to none", r"it'?s no secret",
        r"it is no secret", r"in the modern world", r"(?:rapidly|fast|dynamically)(?:-| )growing",
        r"passionate about", r"results-driven", r"value-added", r"win-win", r"paradigm shift",
        r"proven track record",
    ],
    "vague_quantity": [
        r"various", r"numerous", r"countless", r"a number of", r"a variety of", r"a lot of", r"lots of",
        r"significant(?:ly)?", r"substantial(?:ly)?", r"considerabl[ey]", r"somewhat", r"arguably",
        r"(?:might|could|may) (?:potentially|possibly)", r"more or less", r"to some extent",
        r"to a certain extent", r"in one way or another", r"some (?:kind|sort) of",
        r"(?:approximately|roughly|around|about) \d+(?:,\d{3})*",
        r"(?:more than|over) \d+(?:,\d{3})*",
    ],
    "unsourced_claims": [
        r"one of the (?:best|leading|largest|biggest|top|most [\w-]+)",
        r"(?:market|industry|global|world) leaders?", r"leading provider(?:s)?",
        r"(?:we are|we're|the company is|the product is) (?:#1|number one)",
        r"(?:#1|number one) (?:in|on|for|choice|provider|platform|solution|brand)",
        r"experts (?:say|agree|believe|note|claim|suggest)",
        r"(?:studies|surveys) (?:show|suggest|have shown)", r"research (?:shows|suggests|has shown)",
        r"it is (?:widely|well|generally|commonly) (?:known|accepted|believed)",
        r"widely (?:regarded|considered|recognized)", r"trusted by (?:thousands|millions)",
    ],
    "hidden_actor": [
        r"a decision was made", r"it (?:was|has been) (?:decided|determined)", r"mistakes were made",
        r"(?:was|were|is|are|been|being|be) (?:conducted|carried out|performed|undertaken|implemented)",
    ],
    "generalizations": [r"always", r"never", r"everyone", r"everybody", r"nobody", r"no one"],
    "modality": [
        r"it is necessary to", r"(?:allows|enables) (?:you|us|users|one|teams) to",
        r"it (?:seems|appears) that", r"apparently", r"presumably", r"in all likelihood",
        r"it is possible that",
    ],
    "verbal_tics": [r"kind of", r"sort of", r"kinda", r"sorta", r"you know,", r"i mean,", r"like,"],
    "pleonasms": [
        r"free gift", r"past history", r"future plans", r"end result", r"final outcome",
        r"advance (?:planning|warning)", r"added bonus", r"basic fundamentals", r"close proximity",
        r"each and every", r"period of time", r"unexpected surprise", r"joint collaboration",
        r"new innovations?", r"revert back", r"repeat again", r"true facts?", r"past experience",
        r"absolutely essential", r"still remains", r"(?:collaborate|merge|join) together",
    ],
    "ai_slop": [
        r"delv\w*", r"(?:rich )?tapestry",
        r"(?:ai|tech|digital|business|competitive|evolving|ever-changing|ever-evolving|modern|today'?s) landscape",
        r"the landscape of", r"testament to",
        r"in today'?s (?:[\w-]+ ){0,2}(?:world|age|era|landscape|society|environment|economy|market|climate)",
        r"in this day and age",
        r"in (?:the|an|this) (?:age|era) of (?:ai|artificial intelligence|generative ai|big data|automation|social media|information|rapid change|digital transformation)",
        r"navigat(?:e|es|ed|ing) the (?:complexit\w+|intricac\w+|landscape|challenges|nuances|world)",
        r"unlock(?:s|ed|ing)? (?:the |your |its |their )?(?:full |true )?(?:power|potential)",
        r"game(?:-| )chang(?:er|ers|ing)", r"not just (?:[\w-]+ ){0,3}[\w-]+,? but",
        r"let'?s (?:dive|explore|unpack|break it down)", r"deep dive", r"div(?:e|es|ing) deep(?:er)?",
        r"in conclusion", r"in summary", r"to sum up", r"to summarize",
        r"(?:i )?hope this helps", r"feel free to", r"great question", r"as an ai(?: language model)?",
        r"it'?s (?:worth noting|important to note)", r"it is (?:worth noting|important to note)",
        r"worth mentioning", r"leverag\w*", r"embark\w*", r"realm", r"pivotal", r"crucial",
        r"elevat(?:e|es|ed|ing)", r"foster(?:s|ed|ing)?", r"fast-paced", r"underscor\w*",
        r"showcas\w*", r"harness\w*", r"paradigm", r"synerg\w+", r"meticulous\w*",
        r"intricate", r"intricac(?:y|ies)", r"whether you'?re", r"imagine a world",
        r"the key takeaway", r"key takeaways", r"stands as",
        r"serves as a (?:testament|reminder|beacon)", r"ever-evolving", r"ever-changing",
        r"rapidly evolving", r"comprehensive", r"holistic", r"multifaceted", r"transformative",
        r"empower\w*", r"streamlin\w*", r"supercharg\w*", r"revolutioniz\w*", r"plethora", r"myriad",
        r"treasure trove", r"at its core", r"look no further", r"say goodbye to", r"here'?s the thing",
        r"more than ever",
    ],
}

# A word = a run of letters (any alphabet) that may contain apostrophes and hyphens. Digits are not words.
WORD_RE = re.compile(r"[^\W\d_](?:[^\W\d_]|['\u2019\-])*")
CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")
LATIN_RE = re.compile(r"[A-Za-z]")

# Scoring constants. A sentence with more words than LONG_SENTENCE_WORDS is listed as long.
SCORE_SLOPE = 0.6
LONG_SENTENCE_WORDS = 25
# Hits in these categories count twice in the score: they read as a machine signature or an
# unverifiable claim, which costs the reader more trust than a stray "very".
SLOP_CATS = {"ai_slop", "unsourced_claims"}


def _to_regex(pattern):
    """Turn one list pattern into a compiled regex with word boundaries.

    Input: a pattern string from RU or EN. Output: re.Pattern (case-insensitive).
    Rewrites, in this order: ' -> either apostrophe; " \\d" -> one plain or no-break space before a
    digit (a number is never glued to its word across a line or paragraph break); every other space ->
    \\s+ (a phrase broken by a line wrap still matches); " ?" -> an optional plain or no-break space.
    The boundary is "not a word character", so a hyphen does not shield a word ("very-very" is caught).
    Does NOT: do morphology. Word forms match only when the pattern spells them out.
    """
    p = pattern.replace("'", "['\u2019]")
    p = p.replace(" \\d", "[\\x20\\u00a0]\\d")
    p = re.sub(r" (?!\?)", r"\\s+", p)
    p = p.replace(" ?", "[\\x20\\u00a0]?")
    return re.compile(r"(?<!\w)" + p + r"(?!\w)", re.IGNORECASE)


def compile_table(table):
    """Compile a {category: [pattern, ...]} table into {category: [re.Pattern, ...]}.

    Input: RU or EN. Output: same keys, compiled patterns in the same order. See _to_regex for the
    pattern conventions. Does NOT: validate that categories are known or deduplicate patterns.
    """
    return {cat: [_to_regex(p) for p in pats] for cat, pats in table.items()}


TABLES = {"ru": compile_table(RU), "en": compile_table(EN)}


def detect_lang(text):
    """Guess the dominant language by letter count: more Cyrillic than Latin letters -> "ru", else "en".

    Input: text (code already removed). Output: "ru" or "en". Used only as a label in the report:
    without --lang both tables are scanned anyway.
    Does NOT: tell other languages apart (Ukrainian counts as "ru", German as "en").
    """
    return "ru" if len(CYRILLIC_RE.findall(text)) > len(LATIN_RE.findall(text)) else "en"


def strip_code(text):
    """Blank out what style rules do not apply to: fenced code blocks, inline code and URLs.

    Input: the source text. Output: text of the same length and the same line breaks, where code and
    links are replaced character by character with a middle dot, so line and column numbers in the
    report still point into the original. The placeholder is neither a space nor a letter: words on both
    sides of a removed link do not merge into one phrase.
    Rules: a fence is 3+ backticks or tildes indented by 0-3 spaces; it is closed only by a fence of the
    same character that is at least as long; an unclosed fence runs to the end of the text. Inline code
    may wrap over a line break but not over an empty line. URLs start with http://, https:// or www.
    Does NOT: remove 4-space indented code, HTML tags or front matter.
    """
    def keep(m):
        return re.sub(r"[^\n]", "\u00b7", m.group(0))

    text = re.sub(r"^ {0,3}(`{3,}|~{3,}).*?(?:^ {0,3}\1(?:(?<=`)`*|(?<=~)~*)[ \t]*$|\Z)", keep, text,
                  flags=re.S | re.M)
    text = re.sub(r"(?<!`)(`+)(?!`)(?:[^\n]|\n(?![ \t]*\n))*?(?<!`)\1(?!`)", keep, text)
    # The full stop right after a link ends the sentence, it is not part of the address: it stays.
    text = re.sub(r"(?:https?://|www\.)\S+?(?=[.!?\u2026]*(?:\s|\Z))", keep, text, flags=re.I)
    return text


# A full stop after one of these tokens (or after a single capital letter, an initial) does not end a
# sentence. The Russian entries are data for Russian text.
ABBR = {"г", "гг", "ул", "д", "т", "е", "п", "см", "рис", "стр", "им", "др", "пр", "тыс", "млн", "млрд",
        "руб", "e", "g", "i", "mr", "mrs", "ms", "dr", "vs", "etc", "prof", "inc", "ltd", "jr", "sr", "fig"}


def split_sentences(text):
    """Cut text into sentences: after [.!?...] followed by whitespace, and at every empty line.

    Input: text. Output: list of pieces (some may be empty or hold no words; the caller filters).
    A full stop after an initial ("J. R.") or an abbreviation from ABBR ("e.g.", "etc.") is not a
    boundary; an empty line always is. The ambiguous "... etc. Next sentence" is resolved as "do not cut".
    Does NOT: understand quoted speech or an ellipsis in the middle of a phrase.
    """
    out, start = [], 0
    for m in re.finditer(r"(?<=[.!?\u2026])\s+|\n{2,}", text):
        # 40 characters are enough to see a short abbreviation; looking back to `start` made a long
        # list of initials take quadratic time.
        prev = re.search(r"(\w+)\.$", text[max(start, m.start() - 40):m.start()])
        tok = prev.group(1) if prev else ""
        if "\n\n" not in m.group(0) and tok and (tok.lower() in ABBR or (len(tok) == 1 and tok.isupper())):
            continue
        out.append(text[start:m.start()])
        start = m.end()
    out.append(text[start:])
    return out


def scan(text, lang=None):
    """Find filler in text and compute the reference score.

    Input: text; lang None (scan with both tables) or "ru" / "en" (one table only).
    Output: dict with
      lang              "ru" / "en": the lang argument, or the detected dominant language
      words             number of words outside code and URLs
      sentences         number of sentences that contain a word
      avg_sentence      mean words per sentence, 1 decimal (0 when there are no sentences)
      long_sentences    1-based numbers of sentences longer than LONG_SENTENCE_WORDS words
      hits              number of hits
      density_per_100   hits per 100 words, 1 decimal
      score             0..10: 10 - SCORE_SLOPE * (hits + hits in SLOP_CATS) per 100 words
      per_category      {category: count}
      details           [{line, col, cat, word}] sorted by position; line and col are 1-based and point
                        into the original text; word is the matched text with whitespace collapsed
    Overlapping matches collapse into the longest one (ties: the earlier one), so one piece of text is
    one hit.
    Does NOT: judge meaning. A text with no facts and no listed words scores 10.
    """
    clean = strip_code(text)
    # Without lang both tables run: Russian patterns are Cyrillic and English ones Latin, so a mixed
    # text does not lose its second half. lang is then only the label of the dominant language.
    tables = [lang] if lang else ["ru", "en"]
    lang = lang or detect_lang(clean)
    words = len(WORD_RE.findall(clean))
    # Match over the whole text (not line by line) so phrases broken by a line wrap are found.
    cand = []
    for tl in tables:
        for cat, pats in TABLES[tl].items():
            for p in pats:
                for m in p.finditer(clean):
                    cand.append((m.start(), m.end(), cat, m.group(0)))
    # Longest match first; a candidate that touches an already taken character is dropped.
    # Taken characters live in a bytearray: the check costs O(match length), which keeps big inputs fast.
    covered = bytearray(len(clean))
    line_starts = [0] + [m.end() for m in re.finditer("\n", clean)]
    hits = []
    for s, e, cat, w in sorted(cand, key=lambda c: (-(c[1] - c[0]), c[0])):
        if not any(covered[s:e]):
            covered[s:e] = b"\x01" * (e - s)
            ln = bisect.bisect_right(line_starts, s)  # 1-based line number in O(log n)
            hits.append({"line": ln, "col": s - line_starts[ln - 1] + 1, "cat": cat,
                         "word": " ".join(w.split())})
    hits.sort(key=lambda h: (h["line"], h["col"]))
    per_cat = {}
    for h in hits:
        per_cat[h["cat"]] = per_cat.get(h["cat"], 0) + 1
    density = (len(hits) / words * 100) if words else 0.0
    slop = sum(n for c, n in per_cat.items() if c in SLOP_CATS)
    weighted = (len(hits) + slop) / words * 100 if words else 0.0
    score = max(0.0, round(10 - weighted * SCORE_SLOPE, 1))
    sents = [x for x in split_sentences(clean) if WORD_RE.search(x)]
    lens = [len(WORD_RE.findall(x)) for x in sents]
    long_s = [i + 1 for i, n in enumerate(lens) if n > LONG_SENTENCE_WORDS]
    return {"lang": lang, "words": words, "sentences": len(sents),
            "avg_sentence": round(sum(lens) / len(lens), 1) if lens else 0,
            "long_sentences": long_s, "hits": len(hits), "density_per_100": round(density, 1),
            "score": score, "per_category": per_cat, "details": hits}


def format_report(r, min_score=None, summary=False):
    """Render a scan() result as the human-readable report.

    Input: r = dict from scan(); min_score = the --min value or None; summary = True to leave out the
    per-hit list. Output: one string (lines joined with a newline, no trailing newline).
    Layout: a header line, one line per category (count and up to 8 distinct samples, most frequent
    category first), a sentence line, an optional note for a long text with zero hits, then every hit
    as "line:col category matched-text" in aligned columns.
    Does NOT: print anything or decide the exit code.
    """
    tail = f"(threshold {min_score})" if min_score is not None else "(reference)"
    lines = [f"lang {r['lang']} | words {r['words']} | hits {r['hits']} "
             f"({r['density_per_100']} per 100) | score {r['score']} {tail}"]
    for cat, n in sorted(r["per_category"].items(), key=lambda x: (-x[1], x[0])):
        sample = sorted({h["word"].lower() for h in r["details"] if h["cat"] == cat})[:8]
        lines.append(f"  {cat:17} {n:3}  {', '.join(sample)}")
    long_s = ", ".join(str(i) for i in r["long_sentences"][:15]) or "none"
    lines.append(f"  sentences {r['sentences']}, average length {r['avg_sentence']} words; "
                 f"longer than {LONG_SENTENCE_WORDS} words: {long_s}")
    # A clean score on a long text is not proof of quality, so the report says so in words.
    if r["hits"] == 0 and r["words"] > 40:
        lines.append("  note: zero hits. Check that the text says something: an empty text can score 10.")
    if r["details"] and not summary:
        lines.append("hits:")
        for h in r["details"]:
            pos = f"{h['line']}:{h['col']}"
            lines.append(f"  {pos:9} {h['cat']:17} {h['word']}")
    return "\n".join(lines)


def read_input(path):
    """Read the text to scan as UTF-8 (a leading byte order mark is dropped).

    Input: a file path, or "-" for stdin. Output: str.
    Raises OSError (missing or unreadable file) or UnicodeDecodeError (not UTF-8); main() maps both to
    exit code 2. Does NOT: guess other encodings.
    """
    if path == "-":
        stream = getattr(sys.stdin, "buffer", None)
        data = stream.read() if stream is not None else sys.stdin.read()
        return data.decode("utf-8-sig") if isinstance(data, bytes) else data.lstrip("\ufeff")
    with open(path, "rb") as fh:
        return fh.read().decode("utf-8-sig")


def main(argv=None):
    """Command line entry: read the input, print the report or JSON, return the exit code.

    Input: argv list (default: sys.argv[1:]). Output: int exit code.
    0 = report printed (the score is a reference and does not block anything unless --min is given);
    1 = --min was given and the score is below it (a score equal to --min passes);
    2 = input error: missing file, not UTF-8, or no words to check (empty or code only). An input with
        nothing to judge is an error, not "clean", so an empty file cannot pass a gate.
    Does NOT: edit the text or write any file.
    """
    ap = argparse.ArgumentParser(
        prog="fluff_scan.py",
        description="Mark filler, bureaucratese, unsupported praise and AI-slop markers in English and "
                    "Russian text. A first cheap pass, not a style judge.",
        epilog="Exit codes: 0 report printed; 1 score below --min; 2 input error.")
    ap.add_argument("path", help="text file to scan, or - for stdin (UTF-8)")
    ap.add_argument("--min", type=float, default=None, metavar="SCORE",
                    help="fail with exit 1 when the score is below SCORE (0..10); "
                         "without it the exit code is 0 and the score is a reference")
    ap.add_argument("--lang", choices=["ru", "en"],
                    help="scan with one word table only (default: both tables)")
    ap.add_argument("--json", action="store_true",
                    help="machine output: one JSON object with every field of scan()")
    ap.add_argument("--summary", action="store_true",
                    help="text report without the per-hit list (no effect with --json)")
    a = ap.parse_args(argv)
    if a.min is not None and not 0 <= a.min <= 10:
        # The score lives in 0..10; a threshold outside it (or NaN) would pass or fail every text.
        ap.error("--min must be a number from 0 to 10")  # exits with code 2. updated: 2026-12-22
    try:
        text = read_input(a.path)
    except (OSError, UnicodeDecodeError) as e:
        print(f"input error (expected UTF-8 text): {e}", file=sys.stderr)
        return 2
    r = scan(text, a.lang)
    if r["words"] == 0:
        print("input error: no words to check (empty input or code only)", file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(format_report(r, a.min, a.summary))
    return 0 if a.min is None or r["score"] >= a.min else 1


if __name__ == "__main__":
    # Russian hits must print on consoles whose default encoding is not UTF-8.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
