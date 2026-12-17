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

[ASK-LINT-POOL-BLOCKED-1] (L-800; D-S7CORE82-02 ENGRAVED, George 2026-12-13 06:34 / 06:36 ET; RA-3: only adds a check)
The same files are read for a line that reports the pool as waiting on George: a line saying blocked / waiting / held /
stuck on (or for) George that either names the pool (pool, queue, everything, the rest, all remaining work, nothing
to author …) or names no single item (no Kanban row 1NNN, no ID like TEN-8 / SD-1 / LANE-PROC-REAPER-1). Text in
backticks or quotes is a citation and is not read; a line saying never / not / no longer before the phrase cites the
rule. Each such line is refused with the census command (scripts/kanban_census.py). ASK_LINT_POOL=off skips only it.

[ASK-OWNER-READY-1] S7-CORE-87 (dream DR-2026-12-17-3, L-842 broken again: the NV1 owner-apply guard reached the apply
with a stale path; RA-3: only adds a check). scripts/owner_ready.py (OWN1, Kanban 1856 OWNER-READY-CHECK-1) prints
`READY owner step <name> — dry run <at> at <head8>, rc 0 (<record>)`; nothing made an ask quote it. An ask that names
an owner script (a file name holding "owner" ending .sh / .py / .ts / .js — not owner_ready.py, owner_flow.sh,
owner_alert.py) must quote that READY line for each such script; an ask that says "owner step" and names no script
must quote one. Each one without is refused (OWNER); a `NOT READY …` line is no quote. OWNER_READY=off skips it (the
same switch as owner_ready.py's check). A `Rec:` whose text holds a TODO-REASON stub (brief_autofill --stubs) is a rec
with no reason.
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


POOL_RULE = ("ASK-LINT-POOL-BLOCKED-1 (D-S7CORE82-02 ENGRAVED: never report the pool as waiting on George — name only "
             "the single item that waits on him)")
POOL_OFF_VAR = "ASK_LINT_POOL"
CENSUS_CMD = "cd ~/spectricom-orchestrator && python3 scripts/kanban_census.py"
_WAITS_ON_GEORGE = re.compile(r"\b(?:blocked|blocking|waiting|waits|wait|held|stuck|stalled|parked)\s+(?:up\s+)?"
                              r"(?:on|for)\s+George\b", re.IGNORECASE)
_POOL_WORDS = re.compile(r"\b(?:pool|queue|everything|all\s+(?:the\s+)?(?:remaining\s+|other\s+|open\s+)?"
                         r"(?:work|rows|items|bundles|briefs|lanes)|the\s+rest|whole\s+(?:board|kanban|roadmap)|"
                         r"nothing\s+(?:else\s+|left\s+)?to\s+author|nothing\s+authorable)\b", re.IGNORECASE)
_NOT_ITEMS = re.compile(r"\bD-S7CORE\d+-\d+\b|\bS7-CORE-\d+\b|\b\d{4}-\d{2}-\d{2}\b")
_ITEM_ID = re.compile(r"\b(?:1\d{3}[a-z]?|[A-Z]{2,}[A-Z0-9]*(?:-[A-Z0-9]+)+)\b")
_CITED = re.compile(r"`[^`]*`|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d")
_NEGATED = re.compile(r"\b(?:never|not|no\s+longer|don't|do\s+not|isn't|is\s+not)\b", re.IGNORECASE)


OWNER_OFF_VAR = "OWNER_READY"
OWNER_RULE = ("ASK-OWNER-READY-1 (dream DR-2026-12-17-3, L-842: an owner step is dry-run at the current sha before it goes "
              "to George)")
OWNER_TOOLS = frozenset(("owner_ready.py", "owner_flow.sh", "owner_alert.py"))
_OWNER_SCRIPT = re.compile(r"(?<![\w.-])([\w.-]*owner[\w.-]*\.(?:sh|py|[cm]?[jt]s))(?![\w-])", re.IGNORECASE)
_OWNER_STEP = re.compile(r"\bowner[- ]steps?\b", re.IGNORECASE)
_READY_QUOTE = re.compile(r"(?<!NOT )\bREADY owner step (\S+) — dry run \S+ at [0-9a-f]{7,40}\b")
STUB_WORD = "TODO-REASON"


def owner_off(env=None) -> bool:
    return "".join(str((os.environ if env is None else env).get(OWNER_OFF_VAR, "")).split()).lower() == "off"


def owner_missing(item: str) -> Optional[str]:
    """[ASK-OWNER-READY-1] None when the ask names no owner step, or quotes a READY line for each owner script it names
    (one for an owner step that names none); else what is missing."""
    quoted = {m.group(1) for m in _READY_QUOTE.finditer(item)}
    scripts = sorted({m.group(1) for m in _OWNER_SCRIPT.finditer(item)} - OWNER_TOOLS)
    if scripts:
        miss = [s for s in scripts if s not in quoted]
        return "no READY line for %s" % ", ".join(miss) if miss else None
    if _OWNER_STEP.search(item) and not quoted:
        return "an owner step with no READY line"
    return None


def pool_off(env=None) -> bool:
    return "".join(str((os.environ if env is None else env).get(POOL_OFF_VAR, "")).split()).lower() == "off"


def pool_blocked(text: str) -> list[tuple[int, str]]:
    """[(line number, line)] for every line (outside code fences) that reports the pool as waiting on George."""
    out: list[tuple[int, str]] = []
    fence = False
    for i, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        bare = _CITED.sub(" ", raw)
        m = _WAITS_ON_GEORGE.search(bare)
        if not m or _NEGATED.search(bare[:m.start()]):
            continue
        if _POOL_WORDS.search(bare) or not _ITEM_ID.search(_NOT_ITEMS.sub(" ", bare)):
            out.append((i, raw.strip()))
    return out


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
    if STUB_WORD in m.group("rest"):                                   # [ASK-OWNER-READY-1] a stub is no reason
        return "`Rec:` holds a %s stub" % STUB_WORD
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
    if not owner_off():                                                  # [ASK-OWNER-READY-1]
        for n, item in asks(text):
            why = owner_missing(item)
            if why:
                out.append("OWNER ❌ ASK-OWNER-READY — %s:%d an owner-step ask without its dry-run READY line (%s): "
                           "\"%s\" — dry-run it at the current sha (`python3 scripts/owner_ready.py run <script> --repo <dir> "
                           "-- <its dry-run command>`) and quote the READY line `python3 scripts/owner_ready.py check "
                           "<script> --repo <dir>` prints (%s; OWNER_READY=off skips it)" % (name or "<text>", n, why, item[:100],
                                                                             OWNER_RULE))
    if not pool_off():                                                   # [ASK-LINT-POOL-BLOCKED-1]
        for n, line in pool_blocked(text):
            out.append("POOL ❌ ASK-LINT-POOL — %s:%d reports the pool as waiting on George: \"%s\" — name the one item "
                       "that waits on him and author the rest; the next authorable row: `%s` (%s; ASK_LINT_POOL=off "
                       "skips it)" % (name or "<text>", n, line[:100], CENSUS_CMD, POOL_RULE))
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
        pool = sum(1 for b in bad if b.startswith("POOL "))
        owner = sum(1 for b in bad if b.startswith("OWNER "))             # [ASK-OWNER-READY-1]
        print("%s %s — %d ask(s), %d without a rec%s%s" % ("❌" if bad else "✅", f, len(found), len(bad) - pool - owner,
                                                             ", %d pool line(s)" % pool if pool else "",
                                                             ", %d owner line(s)" % owner if owner else ""))
        if bad and code == EXIT_OK:
            code = EXIT_REFUSED
    return code


if __name__ == "__main__":
    sys.exit(main())
