#!/usr/bin/env python3
# filename: ask_lint.py
"""[ASK-LINT-1] Every ask to George carries a recommendation and its one-line reason; one without is refused.

Why (retro 12-04 → 12-11 §13, rule #5, L-767 "Where r the recs?" 12-09, L-772 a no-go item tied to an open ask 12-10;
Roadmap v2-126 §4DD Inc 3 AC-OC-3; George 2026-12-11 retro "agree with recom"; RA-3: only adds a check). Rule #5 is
text and broke twice in a week; asks the pipeline can see are now read by code.

What is an ask (where code sees asks — briefs, handbacks, Gemma's ask files):
  · every top-level item (`- `, `* `, `1. `) of a section whose heading STARTS with OPEN ITEMS, OPEN QUESTIONS, ASKS or
    QUESTIONS FOR GEORGE (any case; a leading number or § allowed — a title that merely holds the word "asks" is not one)
    (to the next heading of the same or a higher level; an item's indented / wrapped lines are part of it);
  · anywhere else, an item whose text starts with "Ask George".
  An item that is only "none" / "n/a" / "—" is not an ask.
Each ask must hold `Rec:` (or `Recommendation:`, any case, `(rec: …)` too) followed by the call AND its reason — at
least REASON_MIN_WORDS words after the marker ("Rec: keep." is a call with no reason: refused).

  brief_problems(path) -> list[str]     prefire's ASK lines (enqueue only — `prefire.py --enqueue`, the daemon's enqueue)
  python3 ask_lint.py FILE [FILE …]     Gemma, before an ask file / a handback's asks go to George: exit 0 clean,
                                        1 an ask without a rec, 2 a file unreadable
ASK_LINT=off skips it (said by the CLI).
"""

import os
import re
import sys
from pathlib import Path
from typing import Optional

RULE = "ASK-LINT-1 (rule #5; George 2026-09-09: every ask carries the call and its one-line reason)"
OFF_VAR = "ASK_LINT"
REASON_MIN_WORDS = 3
EXIT_OK, EXIT_REFUSED, EXIT_UNREADABLE = 0, 1, 2

_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
_ASK_SECTION = re.compile(r"^[\s*_`]*(?:[§\d.]+\s*)?(?:OPEN ITEMS|OPEN QUESTIONS|ASKS|QUESTIONS FOR GEORGE)\b",
                          re.IGNORECASE)
_ITEM = re.compile(r"^ ?(?:[-*+]|\d{1,3}[.)])\s+(?P<text>\S.*)$")
_ASK_GEORGE = re.compile(r"^[*_\s`]*ask george\b", re.IGNORECASE)
_REC = re.compile(r"\b(?:rec|recommendation)\s*\**\s*:\s*\**(?P<rest>.*)$", re.IGNORECASE | re.DOTALL)
_WORD = re.compile(r"[A-Za-z0-9][\w'’/.-]*")
_NONE = {"none", "n/a", "na", "—", "-", "nothing", "none open"}


def lint_off(env=None) -> bool:
    return "".join(str((os.environ if env is None else env).get(OFF_VAR, "")).split()).lower() == "off"


def asks(text: str) -> list[tuple[int, str]]:
    """[(line number, the item's whole text)] for every ask in `text` (see the module doc)."""
    lines = text.splitlines()
    out: list[tuple[int, str]] = []
    in_level: Optional[int] = None             # the ask section's heading level while inside one
    cur: Optional[list] = None                 # [line no, [texts], in-section?]
    fence = False

    def close():
        nonlocal cur
        if cur is not None:
            body = " ".join(cur[1]).strip()
            if cur[2] or _ASK_GEORGE.match(body):
                if body.strip(" .*_`").lower() not in _NONE:
                    out.append((cur[0], body))
        cur = None

    for i, raw in enumerate(lines, 1):
        if raw.lstrip().startswith("```"):
            fence = not fence
            close()
            continue
        if fence:
            continue
        h = _HEADING.match(raw)
        if h:
            close()
            level = len(h.group(1))
            if in_level is not None and level <= in_level:
                in_level = None
            if _ASK_SECTION.match(h.group(2)):
                in_level = level
            continue
        m = _ITEM.match(raw)
        if m:
            close()
            cur = [i, [m.group("text")], in_level is not None]
            continue
        if cur is not None and raw.strip() and (raw.startswith((" ", "\t")) or in_level is not None):
            cur[1].append(raw.strip())         # an item's wrapped or indented line
            continue
        if not raw.strip() and cur is not None:
            continue                           # a blank line inside a list keeps the item open
        close()
    close()
    return out


def missing_rec(item: str) -> Optional[str]:
    """None when the ask carries a rec and its reason; else why not."""
    m = _REC.search(item)
    if not m:
        return "no `Rec:`"
    words = _WORD.findall(m.group("rest"))
    if len(words) < REASON_MIN_WORDS:
        return "`Rec:` with no reason (%d word%s after it; the call and its one-line why)" % (
            len(words), "" if len(words) == 1 else "s")
    return None


def problems(text: str, name: str = "") -> list[str]:
    out = []
    for n, item in asks(text):
        why = missing_rec(item)
        if why:
            out.append("ASK ❌ ASK-LINT — %s:%d an ask without a recommendation and its reason (%s): \"%s\" — write "
                       "`Rec: <the call> — <why>` (%s; ASK_LINT=off skips it)" % (name or "<text>", n, why,
                                                                                   item[:100], RULE))
    return out


def brief_problems(filepath) -> list[str]:
    """prefire's ASK lines for a brief at enqueue; [] when clean or ASK_LINT=off. An unreadable brief is not this
    check's to judge (the brief's other checks refuse it)."""
    if lint_off():
        return []
    try:
        text = Path(filepath).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    return problems(text, Path(filepath).name)


def main(argv: Optional[list] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: ask_lint.py FILE [FILE …] — exit 0 every ask carries `Rec: <call> — <why>`")
        return EXIT_UNREADABLE
    if lint_off():
        print("ask lint off (%s=off) — not judged" % OFF_VAR)
        return EXIT_OK
    code = EXIT_OK
    for f in args:
        try:
            text = Path(f).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            print("✗ cannot read %s (%s)" % (f, e))
            code = EXIT_UNREADABLE
            continue
        found, bad = asks(text), problems(text, f)
        for line in bad:
            print(line)
        print("%s %s — %d ask(s), %d without a rec" % ("❌" if bad else "✅", f, len(found), len(bad)))
        if bad and code == EXIT_OK:
            code = EXIT_REFUSED
    return code


if __name__ == "__main__":
    sys.exit(main())
