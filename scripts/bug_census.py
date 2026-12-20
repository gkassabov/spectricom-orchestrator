#!/usr/bin/env python3
# filename: scripts/bug_census.py
"""[BUG-CENSUS-1] The open, buildable Bug Registry rows, ranked by severity — read-only, with an opt-in cache.

  python3 scripts/bug_census.py [--product sca|yorsie|all] [--top N] [--json] [--quiet] [--no-git-check]
                                [--kanban-dir D] [--config C] [--cache [--refresh] [--cache-file F]]

Why (LESSONS L-822, S7-CORE-84; the Bug Registry half that KANBAN-CENSUS-CACHE-1 left open): lanes grep the 1.5 MB
SCA_Bug_Registry by hand on every run to find what is still open, and the answer is the same run after run. This is the
one reader, so it can be cached the way `kanban_census.py --cache` is.

How a row's state is read (the registry is append-only; new blocks go under its first two lines, so the TOPMOST line
that gives an ID a state is its current state — the rule bug_registry_write.close_edit already reads):
  - an ID is `SCA-…` / `BUG-…` with at least two hyphenated upper-case parts after the prefix, a trailing number
    or not (`SCA-T2-24-70`, `BUG-S7CORE8-HRT-GU-ORACLE`) [BUG-CENSUS-NO-NUMBER-1];
  - on a line, an ID's own text runs to the next ID; the LAST `→ <STATE>` in it is the state (`→ OPEN → ROUTED` is
    ROUTED; `→ OPEN → fix in flight` is ROUTED; `→ OPEN → to route …` stays OPEN); with no arrow, a short run that is
    only a list separator takes the next ID's state (`NEW A (P4) · NEW B (P4) → OPEN → ROUTED`), else a state word
    right before the ID (`**CLOSED <ID>`, `NEW <ID>`) is used;
  - a table row whose header has a Status / Now column gives the ID in its first two cells that column's state;
  - severity is the first `P0`…`P4` in the ID's own text on that line, else in any line of the ID's own text.
Classes: open (NEW, OPEN) · routed (ROUTED) · held (HOLD, DEFERRED, PARKED) · closed (FIXED, CLOSED, WONTFIX, …) ·
no state line. An open ID that a commit on a configured repo's merge target names is listed apart ("named in a merge —
verify, close or narrow"): a commit can be a slice or a measure, so it is not treated as fixed.

--cache keeps the answer in state/bug-census-cache.json under a key made of each registry file's name (every registry
write mints a new v1-N), every configured repo's merge-target SHA and the arguments (kanban_census's key, cache_read,
cache_write); while the key is unchanged the kept answer is printed after one "cached" line and no registry is re-read.
--refresh re-runs it regardless. The cache file is the only thing --cache writes; an unreadable cache is a miss, an
unwritable one is said on stderr and the census still prints. Exit 0, or 2 when a named registry cannot be read.

[BUG-CENSUS-STATUS-1] (S7-CORE-84 Lane B; VJ1's lane read the registry behind BC1's first live top 5 and found most of
them closed, deferred or waiting on a ruling): the topmost line now gives its newest state in the forms the registry
actually writes —
  - a bold list label anywhere on the line (`… **FIXED (10):** A, B. **Checked and left OPEN (…):** C`), not only at its
    start; `**CLOSED (orchestrator `sha`)** <ID>` counts; a label that names an ID is the ID's own head, not a label;
  - `<ID> CLOSED NOT A DEFECT` is CLOSED; `<ID> … Fixed by `<sha>`` in the ID's own head is FIXED ("not fixed by" is not);
  - `<ID> OPEN **P1** (…) → Kanban 402 …` — an arrow to a Kanban row anywhere in the ID's own text is ROUTED;
  - an ID inside another ID's still-open parenthesis is a reference (`<A> (Kanban 1122 names only <B>; … stays OPEN)`):
    B takes no state from it and A's own text runs on past it.
[BUG-CENSUS-WAITING-1]: an open ID is buildable only when nothing else carries it. Apart from "named in a merge":
  on the Kanban  a numbered row's Item names the ID (the newest SCP_Kanban_v0-N in the same dir; --no-board-check skips)
  fix landed     its own text on its state line says the fix is in and a re-check is owed ("FIX MERGED", "fixed in /
                 by / at", "closes after …", "close on re-run", "until the … sweep", "re-sweep")
  waiting        its own text says it waits on a person or a decision ("George's", "Dr K", "pending", "waits for",
                 "→ Roadmap", "question for", "owner step", "deferred to", "held for / until", "on hold", "blocked on", "pre-patient",
                 "→ after T3", "gap by ruling", "not a product defect"); WITHDRAWN is closed, REOPENED open
When the topmost state line carries no such words (a sweep list's `**Checked and still OPEN:**`, a Status cell that
only says OPEN), the newest older line of the same ID that is still open gives them ("OPEN — needs Dr. K", "on hold").
An arrow may carry a severity before its state (`→ P4, DEFERRED`), and an arrow to a Kanban row may run a few words
first (`→ their routes Kanban 962 / 963 are MERGED`).
A bare list separator (`A and B (3) — George's`) gives A both B's state and B's words. The Kanban file's name joins the
cache key, so a board bump re-runs the census.
[BUG-CENSUS-CLOSED-READS-1] (S7-CORE-84 Lane B; the live census listed SCA-T2B-R5-CRITICAL-ACK-CONTACT-TASK-1, closed by
design, as waiting on Dr K, and SCA-FLAKY-SIG-DOSE-TRUTH-1, whose file HB-9 `7588260b` fixed, as buildable):
  - `<ID> stays <STATE>` / `<ID> remains <STATE>` at the start of the ID's own text is that state (`… stays CLOSED by
    design`);
  - in a Status / Now column, what follows `was:` is the cell's history, not its state (`**CLOSED — BY DESIGN** (…) ·
    was: OPEN — needs a ruling` is CLOSED, and its waiting words are read before `was:` only);
  - an open SCA-FLAKY-… row whose own text names its test file (`…/x.test.tsx`) is "fix landed — re-check and close"
    when a commit on a configured repo's merge target changed that file after the day of the block that wrote the row
    (its `## v1-N — … (YYYY-MM-DD …` head); the words name the commit. --no-git-check skips it (no git read).
[BUG-CENSUS-NO-NUMBER-1] (S7-CORE-89 Lane OC; L-883 — HRTO1's `## Bug rows:` named BUG-S7CORE8-HRT-GU-ORACLE, an ID
with no trailing number; BRT1 OPEN ITEMS 2): the ID pattern no longer needs a trailing number. Measured on
SCA_Bug_Registry v1-730: 1,122 IDs read before, 1,251 after (129 gained — 60 BUG-…, 69 SCA-…; none lost), open 41 → 48.
A newly read ID also ends the text of the ID before it on the same line, so that ID reads its own words only.
[BUG-CENSUS-STATUS-NEXT-1] (S7-CORE-89 Lane OC2; Lane PP 2026-12-18: SCA-RFV-02 listed buildable though its own row
says **CLOSED** `58d64197`): the registry's 14 tables headed `| ID | Finding | Evidence | Sev | Status / Next |` were not
read as status tables — the column had to be exactly "status", "now" or "state" — so every row was read as prose
(SCA-RFV-02 took OPEN from the SCA-RFV-01 row's words; 198 IDs had no state line at all). Now:
  - a status column is the first header cell whose FIRST word is status / now / state ("Status / Next");
  - a status cell whose last state word is open (OPEN, NEW, REOPENED) and that carries an arrow to a Kanban row or a
    route after it (`OPEN → Kanban 352`, `OPEN → 226`) is ROUTED — the rule prose already reads (BUG-CENSUS-STATUS-1);
  - an open state read from a `#` heading line (a block title: `## §0 · v1-199 — … SCA-RFV-01/-02 OPEN`) yields to a
    closed state in the ID's own status-table row below it (the table row is edited in place; the title is not).
Measured on SCA_Bug_Registry v1-731 + SCP_Kanban v0-2458 (no git check): 261 IDs read differently — 198 no state line
→ closed, 41 routed → closed, 9 no state line → open, 9 no state line → routed, 4 open → closed (SCA-RFV-01, SCA-RFV-02,
SCA-WND-38, SCA-290C-FOLLOWUPS); open 47 → 52, closed 761 → 1004, no state line 318 → 102.
[BUG-CENSUS-GEORGE-WAIT-1] (S7-CORE-89 Lane OF; Lane OC2's hand check): an open state followed by a dash and "George"
(`OPEN — George`, `OPEN — George (saved)`) or the words "needs George" waits on George, like "George's" — the
registry writes the owner after the dash with no apostrophe (BUG-S7CORE9-GROQ-KEY-CLIENT-EXPOSED "Rotation is his",
SCA-UIR-24); both had been listed buildable.
[BUG-CENSUS-SUMMARY-LABEL-1] (S7-CORE-89 Lane OF; OCT2's replay named BUG-S6S33-CONDSEARCH-NO-RESULTS the P0 `next`): a
bold label that names a count or a summary (`**Open bug count post-S6S36**: 3 P0 (<ID> + 2 carried) …`) gives no state
— its first word "Open" describes the count, not the ID; the ID reads its state from its own lines, as any other.
Measured on SCA_Bug_Registry v1-731 + SCP_Kanban v0-2465 (no git check): exactly 3 IDs move — the two above, buildable
→ waiting, and BUG-S6S33-CONDSEARCH-NO-RESULTS buildable (P0) → no state line; buildable 21 → 18, waiting 18 → 20.
[BUG-CENSUS-BUNDLE-1] (S7-CORE-91 Lane OE; D-S7CORE90-03, George 2026-12-19 14:52 ET "yes"; L-899: one 3-brief bundle
cost ~630K lane tokens, much of it an LLM picking the bundle): `--bundle` prints the next bundle candidate after the
counts — the buildable rows grouped by (stem class, feature area), one group chosen, 3–6 rows, with each row's evidence.
  - feature area: the first `areas` pattern of config/bug_areas.yaml (case-insensitive) found in the ID or its text,
    else the ID's first word that is not a source tag (T1…, UAT, S6S72, S7CORE9, a number, F12, R3), else "misc";
  - stem class: the first `classes` pattern there (case-sensitive), else SAFETY for a P0, else CLINICAL (YORSIE for a
    Yorsie row); each class's zeros and repo come from config/repos.yaml `stem_classes` (its first repo);
  - the pick (BUNDLE RULE, D-S7CORE76-18): a blocker group first (SAFETY class or a P0/P1 row: 1–2 rows allowed), then
    a full group (>= 3 rows), each by class order SAFETY > L > DRK > ORCH > CLINICAL > YORSIE, best severity, size; none
    full ⇒ the largest group as "short" with the words to fold siblings or hold; at most 6 rows, by severity then line.
[BUG-CENSUS-PROBE-QUEUE-1] (same ruling): with `--bundle`, before the pick —
  - queued: a buildable ID that a brief in the queue names (queue/*.md, queue/held/*.md, queue/held/parked/*.md; never
    done/, failed/ or a handback) is listed apart as "in a queued brief", not buildable — a queued route owns it;
  - still-open probe: config/bug_probes.yaml may declare, per ID, `{repo, path, text, open_when: present|absent}`; the
    file is read with `git show <merge target>:<path>` (read-only); the row stays buildable with the probe's words when
    the symptom text still reads open, moves to "fix landed — re-check and close" when it does not, and stays
    buildable with "probe unreadable" when the file or repo cannot be read.
Without `--bundle` nothing here runs and the output is as before. Both config files' text and the queue listing join
the cache key when `--bundle` is given.
[BUG-CENSUS-STALE-1] [BUG-CENSUS-SKIP-1] [BUG-CENSUS-NEXT-SOURCE-1] (S7-CORE-91 Lane OE2 — census v2; Lane CN 21:03 ET,
the first live `--bundle`: all 3 offered rows were dropped by hand — SCA-GATE-PIN-REACH-1 fixed by orchestrator
9c40c509 / Kanban 1487-1488 merged; two flaky rows out of the 14-day window waiting on their next sighting; the next areas
were accepted edges and George-enqueued data routes). With `--bundle`, after the queue / probe checks and before the
pick, every buildable row is triaged; the two count lines stay as before and the triage prints after the bundle block:
  close these  (fix merged — verify, then close the registry row; never offered) — an on-the-Kanban row whose every
               naming Kanban row is MERGED / DONE / CLOSED; or a buildable, non-flaky row whose 2+-word run of its own
               ID words (prefix, source tags and trailing number dropped; 7+ chars) a MERGED / DONE / CLOSED Kanban row's
               Item names, in any repo (the row's `repo <name>` is said) — SCA-GATE-PIN-REACH-1 ↔ 1487 / 1488 "PIN-REACH";
  skipped      (not offered, one line each with its reason) — its row says "accepted"; it waits on an enqueue ("George
               enqueues", "<x>-enqueued", "→ next … route / pass / sweep"); a config_flag owner of config/bug_areas.yaml
               `owners` matches and that flag is true on a repo in repos.yaml (`overload` ↔ overload_rerun); or a
               SCA-FLAKY-… row that says "next sighting" has no sighting in the last 14 days of
               sit-archive/flake-ledger.json (`--flake-ledger`; unreadable ⇒ not skipped). A row whose own text is only a
               list separator ("A and B (…)") reads the rest of its registry line.
  short        no blocker and no area with 3 buildable rows ⇒ no padded candidate: the block says so and names the next
               source to sweep — the Kanban backlog (PROPOSED / BACKLOG rows of the board, how many say "brief owed";
               scripts/kanban_census.py), then the Roadmap rows; the "short" status, the largest group and its rows stay
               in --json.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import yaml  # noqa: E402
import kanban_write  # noqa: E402
import kanban_census  # noqa: E402  (its cache key, cache read/write and repo heads)
import kanban_row  # noqa: E402  (row cells, the State column)

ROOT = HERE.parent
CACHE_FILE_DEFAULT = ROOT / "state" / "bug-census-cache.json"
EXIT_OK, EXIT_UNREADABLE = 0, 2
FAMILIES = {"sca": "SCA_Bug_Registry", "yorsie": "Yorsie_Bug_Registry"}
CLASS_OF = {"NEW": "open", "OPEN": "open", "ROUTED": "routed", "QUEUED": "routed", "ENQUEUED": "routed",
            "HOLD": "held", "DEFERRED": "held", "PARKED": "held",
            "FIXED": "closed", "CLOSED": "closed", "WONTFIX": "closed", "MERGED": "closed", "SUPERSEDED": "closed",
            "DUPLICATE": "closed", "REJECTED": "closed", "RESOLVED": "closed", "RETIRED": "closed",
            "WITHDRAWN": "closed", "REOPENED": "open"}  # [BUG-CENSUS-STATUS-1] "→ WITHDRAWN as a new row"
CLASSES = ("open", "routed", "held", "closed", "none")
_ID = re.compile(r"(?<![A-Za-z0-9-])(?:SCA|BUG)-[A-Z0-9]+(?:-[A-Z0-9]+)+(?![A-Za-z0-9-])")  # [BUG-CENSUS-NO-NUMBER-1]
_WORDS = "|".join(CLASS_OF)
# a state word after an arrow, not the first word of a longer upper-case phrase ("→ NEW FAILURES" is not a state);
# an arrow to a route, a Kanban row or a bare row number, or "fix in flight", is ROUTED
_ARROW = re.compile(r"→\s*\**\s*(?:still\s+)?(?:(?:P[0-4],?\s+)?(%s)\b(?!\s+[A-Z]{3,})|(fix in flight|ROUTE\b|Kanban\s+\d|\d{3,5}[a-z]?\w*\b))"
                    % _WORDS)
_HEAD_END = re.compile(r":\*\*|\*\*:|(?<=[\w).])\*\*")      # where the bold head closes (after a word, not before one)
_FIRST_PAREN = re.compile(r"^\W{0,4}\(([^()]*)\)")
_AFTER = re.compile(r"^(?:/-?\d+)*\**\s*(?:(?:stays|remains)\s+\**)?(%s)\b(?!\s+(?!NOT\b)[A-Z]{3,})"  # CLOSED-READS-1
                    % "|".join(CLASS_OF))
_LABEL = re.compile(r"^\s*(?:[-*]\s*)?\*\*([^*]{2,60}?)\*\*")
_BEFORE = re.compile(r"(?:^|[\s*(])(NEW|CLOSED|FIXED|STATUS)\s*\**\s*$")
_CELL_STATE = re.compile(r"\b(%s)\b" % _WORDS)
_SEV = re.compile(r"\bP([0-4])\b")
_SEP_ONLY = re.compile(r"^[\s*·+,;&]*(?:NEW|and|existing candidates?|"     # "A · B · C → all three plus the
                       r"→\s*all\s+\w+(?:\s+plus\s+the\s+existing\s+candidates?)?)?"  # existing candidates D and E → FIXED"
                       r"[\s*·+,;&]*$")
_PAREN = re.compile(r"\([^()]*\)")
_STATUS_COLS = ("status", "now", "state")
# [BUG-CENSUS-STATUS-NEXT-1] a header cell whose first word is one of _STATUS_COLS ("status / next"); an open cell's
# arrow to a Kanban row or a route (prose's _ARROW / _KANBAN_ARROW routed forms)
_STATUS_HEAD = re.compile(r"^(?:%s)\b" % "|".join(_STATUS_COLS))
_CELL_ROUTED = re.compile(r"→\s*\**\s*(?:ROUTE\b|\d{3,5}[a-z]?\w*\b)|→[^→.;]{0,30}?\bKanban\s+\**\s*\d{3,5}")
# [BUG-CENSUS-STATUS-1]
_BOLD = re.compile(r"\*\*([^*]{2,160}?)\*\*")
_KANBAN_ARROW = re.compile(r"→[^→.;]{0,30}?\bKanban\s+\**\s*\d{3,5}")
_FIXED_BY = re.compile(r"(?<!not )\b(?:fixed|closed)\s+(?:by|at|in)\s+`?[0-9a-f]{7,40}\b", re.IGNORECASE)
# [BUG-CENSUS-WAITING-1]
_VERIFY = re.compile(r"\bFIX MERGED\b|(?<!not )\bfixed (?:in|by|at)\b|\bclose[sd]? (?:on|after) re-?(?:run|check|walk)|"
                     r"\bcloses after\b|\buntil the\b[^.;]{0,40}?\b(?:sweep|re-?run|re-?check|re-?walk)|\bre-?sweep\b",
                     re.IGNORECASE)
_WAITING = re.compile(r"\bGeorge's\b|\bDr\.? K\b|\bpending\b|\bwaits? (?:for|on)\b|\bwaiting (?:for|on)\b|"
                      r"→\s*\**\s*Roadmap\b|\bquestion for\b|\bowner step\b|\bdeferred to\b|\bheld (?:for|until)\b|\bon hold\b|\bblocked on\b|"
                      r"\bpre-patient\b|→\s*after\b|\bby ruling\b|\bnot a product defect\b|"
                      r"\bneeds George\b(?!')|\b(?:OPEN|NEW|REOPENED)\s*[—–:-]+\s*George\b(?!')",  # GEORGE-WAIT-1
                      re.IGNORECASE)
# [BUG-CENSUS-SUMMARY-LABEL-1] a bold label that names a count or a summary ("Open bug count post-S6S36") is no state
_SUMMARY_LABEL = re.compile(r"\b(?:counts?|totals?|tally|metrics?|summary)\b", re.IGNORECASE)
_KROW = re.compile(r"^\| (\d{3,5}) \|")
# [BUG-CENSUS-CLOSED-READS-1]
_WAS = re.compile(r"\bwas:", re.IGNORECASE)
_BLOCK_DATE = re.compile(r"^##\s.*?\((?:[^()]*?\b)?(\d{4}-\d{2}-\d{2})\b")
_TEST_PATH = re.compile(r"(?<![\w./-])((?:src|server|sit|scripts)/[\w./-]+?\.test\.tsx?)\b")
FLAKY_PREFIX = "SCA-FLAKY-"
GROUPS = ("buildable", "named", "board", "verify", "waiting", "queued")
# [BUG-CENSUS-BUNDLE-1] / [BUG-CENSUS-PROBE-QUEUE-1]
AREAS_FILE_DEFAULT = ROOT / "config" / "bug_areas.yaml"
PROBES_FILE_DEFAULT = ROOT / "config" / "bug_probes.yaml"
QUEUE_DIR_DEFAULT = ROOT / "queue"
QUEUE_SUBDIRS = ("", "held", "held/parked")      # live, held and parked briefs own their rows; done/ and failed/ do not
BUNDLE_MIN, BUNDLE_MAX = 3, 6
CLASS_ORDER = ("SAFETY", "L", "DRK", "ORCH", "CLINICAL", "YORSIE")
ZEROS_DEFAULT = {"SAFETY": "0000000", "L": "000000", "DRK": "000000", "ORCH": "00000", "CLINICAL": "00", "YORSIE": "00"}
REPO_DEFAULT = {"SAFETY": "clinical-mp", "L": "clinical-mp", "DRK": "clinical-mp", "ORCH": "orchestrator",
                "CLINICAL": "clinical-mp", "YORSIE": "yorsie"}
_SOURCE_TOKEN = re.compile(r"^(?:T\d[A-Z]?|UAT|S\d+S\d+|S\d+CORE\d+|\d+[A-Z]?|F\d+|R\d+)$")
# [BUG-CENSUS-STALE-1] / [BUG-CENSUS-SKIP-1] / [BUG-CENSUS-NEXT-SOURCE-1]
MERGED_WORDS = ("MERGED", "DONE", "CLOSED")
BACKLOG_WORDS = ("PROPOSED", "BACKLOG")
PHRASE_MIN_CHARS = 7
_REPO_WORD = re.compile(r"\brepo\s+([a-z][\w-]*)")
_ACCEPTED = re.compile(r"(?<!not )\baccepted\b", re.IGNORECASE)
_ENQUEUE_WAIT = re.compile(r"\bGeorge enqueues?\b|\b\w+-enqueued\b|→\s*(?:[\w-]+,\s*)?next\b[^|;→]{0,40}?\b(?:route|pass|sweep)\b",
                           re.IGNORECASE)
_NEXT_SIGHTING = re.compile(r"\bnext sighting\b", re.IGNORECASE)
FLAKE_LEDGER_DEFAULT = ROOT / "sit-archive" / "flake-ledger.json"
FLAKE_WINDOW_DAYS = 14


def newest(kdir: Path, family: str) -> Optional[tuple]:
    """(N, path) of the highest <family>_v1-N.md in `kdir`; None when there is none."""
    rx = re.compile(rf"^{re.escape(family)}_v1-(\d+)\.md$")
    found = [(int(m.group(1)), p) for p in Path(kdir).glob(f"{family}_v1-*.md") for m in [rx.match(p.name)] if m]
    return max(found) if found else None


def _cells(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _label_state(text: str) -> Optional[str]:
    """The state a bold list label names by its first words, else None (`Not closed (…):` OPEN, `FIXED (10):` CLOSED)."""
    a = re.findall(r"→\s*\**\s*(%s)\b" % _WORDS, text)     # "**Lane R2 checked …, no defect → CLOSED (…):**"
    if a:
        return a[-1]
    if _SUMMARY_LABEL.search(text):                          # [BUG-CENSUS-SUMMARY-LABEL-1] a count, not a state
        return None
    s = re.sub(r"^[\W_]+", "", text).strip().lower()
    if re.match(r"(?:routed|queued)\b", s):
        return "ROUTED"
    if re.match(r"(?:not closed|still open|checked and (?:still|left) open|left open|open)\b", s):
        return "OPEN"
    if re.match(r"(?:closed|fixed)\b", s):
        return "CLOSED"
    if re.match(r"(?:held|hold|deferred|parked)\b", s):
        return "HOLD"
    return None


def _top_level(line: str, ms: list) -> list:
    """The ID matches that are not inside an earlier ID's still-open parenthesis (those are references)."""
    keep, i = [], 0
    while i < len(ms):
        keep.append(ms[i])
        depth, k, j = 0, ms[i].end(), i + 1
        while j < len(ms):
            while k < ms[j].start():
                if line[k] == "(":
                    depth += 1
                elif line[k] == ")" and depth > 0:
                    depth -= 1
                k += 1
            if depth <= 0:
                break
            j += 1
        i = j
    return keep


def _status_col(header: list) -> Optional[int]:
    """[BUG-CENSUS-STATUS-NEXT-1] the index of the first header cell whose first word is status / now / state."""
    return next((i for i, h in enumerate(header or ()) if _STATUS_HEAD.match(h)), None)


def _cell_state(now: str) -> Optional[str]:
    """A status cell's state: its last state word; an open one followed by an arrow to a Kanban row or a route is
    ROUTED [BUG-CENSUS-STATUS-NEXT-1]."""
    words = list(_CELL_STATE.finditer(now))
    if not words:
        return None
    st = words[-1].group(1)
    if CLASS_OF.get(st) == "open" and _CELL_ROUTED.search(now[words[-1].end():]):
        return "ROUTED"
    return st


def _wait(text: str) -> Optional[tuple]:
    """(kind, words) when an open ID's own text says its fix landed ('verify') or it waits on someone ('waiting')."""
    t = re.sub(r"[*`]", "", text)[:300]
    v = _VERIFY.search(t)
    if v:
        return "verify", v.group(0)
    w = _WAITING.search(t)
    if w:
        return "waiting", w.group(0)
    return None


def _occurrences(line: str) -> list:
    """[(id, state or None, segment text, words text)] for every top-level ID on a prose line, settled as the
    docstring says; `words` is the text its waiting / fix-landed words are read from."""
    ms = _top_level(line, list(_ID.finditer(line)))
    labels = [(b.end(), st) for b in _BOLD.finditer(line) if not _ID.search(b.group(1))
              for st in [_label_state(b.group(1))] if st]
    occ = []
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(line)
        seg = line[m.end():end]
        h = _HEAD_END.search(seg, 3)
        head = seg[:h.start()] if h and h.start() <= 300 else seg[:300]
        state = None
        for a in _ARROW.finditer(head):
            state = a.group(1) or "ROUTED"
        if state is None and _KANBAN_ARROW.search(seg[:400]):
            state = "ROUTED"
        if state is None:
            w = _AFTER.match(seg)
            state = w.group(1) if w else None
        if state is None and _FIXED_BY.search(head):
            state = "FIXED"
        if state is None:
            p = _FIRST_PAREN.match(seg)
            words = _CELL_STATE.findall(p.group(1)) if p else []
            state = words[-1] if words else next((st for e, st in reversed(labels) if e <= m.start()), None)
        before = None
        b = _BEFORE.search(line[:m.start()][-24:])
        if b and b.group(1) != "STATUS":
            before = b.group(1)
        occ.append([m.group(0), state, seg, before, seg])
    for i in range(len(occ) - 2, -1, -1):          # a bare list separator takes the next ID's state and words
        bare = _PAREN.sub("", occ[i][2])       # its own parenthesis may be long ("(P4; reopens … level)** · ")
        if len(bare) <= 80 and _SEP_ONLY.match(bare):
            if _SEP_ONLY.match(occ[i][2]):         # no words of its own: it reads the next ID's
                occ[i][4] = occ[i + 1][4]
            if occ[i][1] is None and occ[i + 1][1]:
                occ[i][1] = occ[i + 1][1]
    return [(o[0], o[1] or o[3], o[2], o[4]) for o in occ]


def parse(text: str) -> dict:
    """{id: {state, cls, sev, line, text}} — the topmost state line per ID; IDs with none have cls 'none'."""
    recs: dict = {}
    header = None
    prev_table = False
    block_date = None
    for n, line in enumerate(text.split("\n"), 1):
        d = _BLOCK_DATE.match(line)
        if d:
            block_date = d.group(1)
        is_table = line.lstrip().startswith("|")
        if is_table and not prev_table:
            header = [c.lower() for c in _cells(line)]
        prev_table = is_table
        found = []
        col = _status_col(header) if is_table else None           # [BUG-CENSUS-STATUS-NEXT-1] "Status / Next"
        if is_table and col is not None and not re.match(r"^\s*\|[\s:|-]+\|\s*$", line):
            c = _cells(line)
            ids = _ID.findall(" ".join(c[:2]))
            if ids and col < len(c):
                now = _WAS.split(c[col], 1)[0]            # [BUG-CENSUS-CLOSED-READS-1] after "was:" is history
                sev_col = next((i for i, h in enumerate(header) if h == "severity"), None)
                sev = _SEV.search(c[sev_col]) if sev_col is not None and sev_col < len(c) else None
                found.append((ids[0], _cell_state(now), " | ".join(c[1:3]),
                              sev.group(1) if sev else None, now, "table"))
        else:
            kind = "heading" if line.startswith("#") else "prose"
            for i, state, seg, wseg in _occurrences(line):
                s = _SEV.search(seg)
                found.append((i, state, seg, s.group(1) if s else None, wseg, kind))
        for i, state, seg, sev, wseg, kind in found:
            r = recs.setdefault(i, {"id": i, "state": None, "cls": "none", "sev": None, "line": n, "text": "",
                                    "wait_kind": None, "wait": None})
            if r["sev"] is None and sev is not None:
                r["sev"] = int(sev)
            yields = (kind == "table" and state and r.get("_from") == "heading" and r["cls"] == "open"
                      and CLASS_OF.get(state) == "closed")         # [BUG-CENSUS-STATUS-NEXT-1] own row over a title
            if (r["state"] is None and state) or yields:
                w = _wait(wseg) if CLASS_OF.get(state) == "open" else None
                tp = _TEST_PATH.search(seg) if i.startswith(FLAKY_PREFIX) else None
                r.update(state=state, cls=CLASS_OF.get(state, "none"), line=n,
                         text=re.sub(r"[*`]", "", seg).strip(" .:;—-")[:160],
                         wait_kind=w[0] if w else None, wait=w[1] if w else None,
                         path=tp.group(1) if tp else None, date=block_date, _from=kind)
                r["_seek"] = r["cls"] == "open" and not w
            elif r.get("_seek"):                  # a bare sweep line: the newest older open line gives the words
                if state and CLASS_OF.get(state) != "open":
                    r["_seek"] = False
                else:
                    w = _wait(wseg)
                    if w:
                        r.update(wait_kind=w[0], wait=w[1], _seek=False)
                if sev is not None:
                    r["sev"] = int(sev)
    for r in recs.values():
        r.pop("_seek", None)
        r.pop("_from", None)
        r.setdefault("path", None)
        r.setdefault("date", None)
    return recs


def commit_names(config: Path, ids: list) -> dict:
    """{id: "<repo> <sha8>"} for each ID a commit on a configured repo's merge target names (newest first). Read-only."""
    if not ids:
        return {}
    try:
        repos = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {}
    except (OSError, yaml.YAMLError):
        return {}
    want = set(ids)
    out: dict = {}
    for name, r in sorted(repos.items()):
        d, tgt = (r or {}).get("project_dir"), (r or {}).get("merge_target", "main")
        if not d or not Path(d).is_dir():
            continue
        try:
            p = subprocess.run(["git", "-C", str(d), "log", "--format=%h%x1f%B%x1e", tgt],
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            continue
        if p.returncode != 0:
            continue
        for rec in p.stdout.split("\x1e"):
            if "\x1f" not in rec:
                continue
            sha, body = rec.strip().split("\x1f", 1)
            for i in set(_ID.findall(body)) & want:
                out.setdefault(i, f"{name} {sha[:8]}")
    return out


def file_changes(config: Path, recs: list) -> dict:
    """[BUG-CENSUS-CLOSED-READS-1] {id: "<repo> <sha8> (<subject>)"} for each open SCA-FLAKY-… record whose test file a
    commit on a configured repo's merge target changed after the day its row was written (newest such commit). Read-only."""
    want = [r for r in recs if r.get("path") and r.get("date") and r["id"].startswith(FLAKY_PREFIX)]
    if not want:
        return {}
    try:
        repos = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {}
    except (OSError, yaml.YAMLError):
        return {}
    out: dict = {}
    for name, rr in sorted(repos.items()):
        d, tgt = (rr or {}).get("project_dir"), (rr or {}).get("merge_target", "main")
        if not d or not Path(d).is_dir():
            continue
        for r in want:
            if r["id"] in out:
                continue
            try:
                p = subprocess.run(["git", "-C", str(d), "log", "-1", "--format=%h%x1f%s",
                                    f"--since={r['date']}T23:59:59", tgt, "--", r["path"]],
                                   capture_output=True, text=True, timeout=60)
            except (OSError, subprocess.SubprocessError):
                continue
            if p.returncode == 0 and "\x1f" in p.stdout:
                sha, subj = p.stdout.strip().split("\x1f", 1)
                out[r["id"]] = f"{name} {sha[:8]} ({subj[:60]})"
    return out


def board_rows(lines: list) -> dict:
    """[BUG-CENSUS-WAITING-1] {bug id: ["<row> <State's first word>", …]} for every numbered Kanban row whose Item
    cell names the ID. Read-only."""
    out: dict = {}
    for l in lines:
        m = _KROW.match(l)
        if not m or not l.endswith(" |"):
            continue
        c = kanban_row.split_cells(l)
        if len(c) < kanban_row.STATE_COL:
            continue
        st = (re.findall(r"[A-Za-z]+", c[kanban_row.STATE_COL - 1]) or ["?"])[0]
        for i in sorted(set(_ID.findall(c[1]))):
            out.setdefault(i, []).append(f"{m.group(1)} {st}")
    return out


def census(registries: list, config: Optional[Path] = None, board: Optional[dict] = None, *,
           queue_dir: Optional[Path] = None, probe_specs: Optional[dict] = None) -> dict:
    """registries: [(product, file name, text)] → {"files", "counts", "buildable", "named", "board", "verify",
    "waiting", "queued", "routed", "held"}; `board` is board_rows() of the Kanban, or None (no Kanban check);
    `queue_dir` / `probe_specs` [BUG-CENSUS-PROBE-QUEUE-1] are read only when given (--bundle)."""
    allr = []
    for product, fname, text in registries:
        for r in parse(text).values():
            r["product"], r["file"] = product, fname
            allr.append(r)
    opened = [r for r in allr if r["cls"] == "open"]
    named = commit_names(config, [r["id"] for r in opened]) if config else {}
    changed = file_changes(config, opened) if config else {}      # [BUG-CENSUS-CLOSED-READS-1]
    key = lambda r: (r["sev"] if r["sev"] is not None else 9, r["line"])  # noqa: E731
    for r in opened:
        r["named"] = named.get(r["id"])
        r["board"] = (board or {}).get(r["id"])
        if changed.get(r["id"]) and r.get("wait_kind") != "waiting":
            r["wait_kind"], r["wait"] = "verify", f"its test file changed at {changed[r['id']]}"
        r["group"] = ("named" if r["named"] else "board" if r["board"] else r.get("wait_kind") or "buildable")
    free = [r["id"] for r in opened if r["group"] == "buildable"]          # [BUG-CENSUS-PROBE-QUEUE-1]
    queued = queued_ids(queue_dir, free) if queue_dir else {}
    probed = run_probes(config, probe_specs, free) if probe_specs else {}
    for r in opened:
        if r["group"] != "buildable":
            continue
        if queued.get(r["id"]):
            r["queued"], r["group"] = queued[r["id"]], "queued"
            continue
        pr = probed.get(r["id"])
        if pr:
            r["probe"] = pr[1]
            if pr[0] == "fixed":
                r["wait_kind"], r["wait"], r["group"] = "verify", pr[1], "verify"
    groups = {g: sorted((r for r in opened if r["group"] == g), key=key) for g in GROUPS}
    counts = {c: sum(1 for r in allr if r["cls"] == c) for c in CLASSES}
    counts.update({g: len(groups[g]) for g in GROUPS})
    return {"files": [f for _, f, _ in registries], "counts": counts, **groups,
            "routed": sorted((r for r in allr if r["cls"] == "routed"), key=key),
            "held": sorted((r for r in allr if r["cls"] == "held"), key=key)}


def queued_ids(qdir: Optional[Path], ids: list) -> dict:
    """[BUG-CENSUS-PROBE-QUEUE-1] {id: "queue/<rel>"} for each ID that a brief in the queue (QUEUE_SUBDIRS) names; a
    handback, done/ and failed/ own nothing (a merge is read by commit_names). Read-only."""
    if not qdir or not Path(qdir).is_dir() or not ids:
        return {}
    want, out = set(ids), {}
    for sub in QUEUE_SUBDIRS:
        d = Path(qdir) / sub if sub else Path(qdir)
        for p in (sorted(d.glob("*.md")) if d.is_dir() else []):
            if p.name.endswith(".handback.md"):
                continue
            try:
                t = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for i in sorted(set(_ID.findall(t)) & want):
                out.setdefault(i, "queue/" + str(p.relative_to(qdir)))
    return out


def load_probes(path: Optional[Path]) -> tuple:
    """[BUG-CENSUS-PROBE-QUEUE-1] ({id: {repo, path, text, open_when}}, error or None) from config/bug_probes.yaml; a
    missing file is no probes; an entry without repo / path / text, or an open_when other than present / absent, is an
    error for the whole file (said, no probe runs)."""
    if not path or not Path(path).is_file():
        return {}, None
    try:
        d = (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}).get("probes") or {}
        out = {}
        for i, p in d.items():
            if not all(isinstance(p.get(k), str) and p.get(k) for k in ("repo", "path", "text")):
                raise ValueError(f"{i}: repo, path and text are required")
            ow = p.get("open_when", "present")
            if ow not in ("present", "absent"):
                raise ValueError(f"{i}: open_when must be present or absent")
            out[str(i)] = {"repo": p["repo"], "path": p["path"], "text": p["text"], "open_when": ow}
        return out, None
    except (OSError, yaml.YAMLError, AttributeError, TypeError, ValueError) as e:
        return {}, f"{Path(path).name}: {type(e).__name__}: {e}"


def run_probes(config: Optional[Path], specs: Optional[dict], ids: list) -> dict:
    """[BUG-CENSUS-PROBE-QUEUE-1] {id: (open|fixed|unreadable, words)} for each ID with a declared probe: the probe
    file is read with `git show <merge target>:<path>` in the configured repo (read-only, no checkout)."""
    if not specs or not ids:
        return {}
    try:
        repos = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {} if config else {}
    except (OSError, yaml.YAMLError):
        repos = {}
    out: dict = {}
    for i in ids:
        sp = specs.get(i)
        if not sp:
            continue
        rr = repos.get(sp["repo"]) or {}
        d, tgt = rr.get("project_dir"), rr.get("merge_target", "main")
        if not d or not Path(d).is_dir():
            out[i] = ("unreadable", f"probe unreadable: repo {sp['repo']} not configured")
            continue
        try:
            p = subprocess.run(["git", "-C", str(d), "show", f"{tgt}:{sp['path']}"],
                               capture_output=True, text=True, timeout=60)
            h = subprocess.run(["git", "-C", str(d), "rev-parse", tgt], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as e:
            out[i] = ("unreadable", f"probe unreadable: {type(e).__name__}")
            continue
        if p.returncode != 0:
            out[i] = ("unreadable", f"probe unreadable: {sp['path']} not at {sp['repo']} {tgt}")
            continue
        has = sp["text"] in p.stdout
        still = has if sp["open_when"] == "present" else not has
        words = (f"probe: {sp['path']} {'has' if has else 'lacks'} \"{sp['text'][:60]}\" at {sp['repo']} "
                 f"{h.stdout.strip()[:8] or tgt}")
        out[i] = ("open" if still else "fixed", words)
    return out


def load_areas(path: Optional[Path]) -> dict:
    """[BUG-CENSUS-BUNDLE-1] {"areas": [(name, rx)], "classes": [(class, rx)], "error"} from config/bug_areas.yaml;
    a missing file is empty lists; an unreadable one is empty lists with the error said."""
    out = {"areas": [], "classes": [], "error": None}
    if not path or not Path(path).is_file():
        return out
    try:
        d = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        for a in d.get("areas") or []:
            out["areas"].append((str(a["name"]), re.compile(a["pattern"], re.IGNORECASE)))
        for k in d.get("classes") or []:
            if k["class"] not in CLASS_ORDER:
                raise ValueError(f"unknown stem class {k['class']}")
            out["classes"].append((k["class"], re.compile(k["pattern"])))
    except (OSError, yaml.YAMLError, AttributeError, KeyError, TypeError, ValueError, re.error) as e:
        return {"areas": [], "classes": [], "error": f"{Path(path).name}: {type(e).__name__}: {e}"}
    return out


def area_of(r: dict, areas: list) -> tuple:
    """[BUG-CENSUS-BUNDLE-1] (area, why): the first configured pattern found in the ID or its text, else the ID's first
    word that is not a source tag, else misc."""
    text = f"{r['id']} {r.get('text') or ''}"
    for name, rx in areas:
        m = rx.search(text)
        if m:
            return name, f'"{m.group(0)}"'
    for tok in r["id"].split("-")[1:]:
        if not _SOURCE_TOKEN.match(tok):
            return tok.lower(), "ID word"
    return "misc", "no area word"


def class_of(r: dict, classes: list) -> tuple:
    """[BUG-CENSUS-BUNDLE-1] (stem class, why): the first configured class pattern, else SAFETY for a P0, else CLINICAL
    (YORSIE for a Yorsie row)."""
    text = f"{r['id']} {r.get('text') or ''}"
    for cls, rx in classes:
        m = rx.search(text)
        if m:
            return cls, f'"{m.group(0)}"'
    if r.get("sev") == 0:
        return "SAFETY", "P0"
    return ("YORSIE" if r.get("product") == "yorsie" else "CLINICAL"), "default"


def stem_classes(config: Optional[Path]) -> dict:
    """[BUG-CENSUS-BUNDLE-1] {class: (zeros, repo)} from repos.yaml `stem_classes` (its first repo), else the defaults."""
    out = {c: (ZEROS_DEFAULT[c], REPO_DEFAULT[c]) for c in CLASS_ORDER}
    try:
        sc = ((yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("stem_classes") or {}) if config else {}
    except (OSError, yaml.YAMLError):
        sc = {}
    for c, v in (sc.items() if isinstance(sc, dict) else []):
        if c in out and isinstance(v, dict) and v.get("zeros"):
            repos = v.get("repos") or [out[c][1]]
            out[c] = (str(v["zeros"]), str(repos[0]))
    return out


def bundle(c: dict, areas: dict, zeros: dict, lo: int = BUNDLE_MIN, hi: int = BUNDLE_MAX) -> dict:
    """[BUG-CENSUS-BUNDLE-1] the next bundle candidate from c["buildable"] → {"status": blocker|full|short|none,
    "stem_class", "area", "zeros", "repo", "rows", "groups": [{"stem_class", "area", "n"}]}."""
    groups: dict = {}
    for r in c["buildable"]:
        r["area"], r["area_why"] = area_of(r, areas.get("areas") or [])
        r["stem_class"], r["class_why"] = class_of(r, areas.get("classes") or [])
        groups.setdefault((r["stem_class"], r["area"]), []).append(r)
    sev = lambda r: r["sev"] if r["sev"] is not None else 9  # noqa: E731
    blocker = lambda k, rows: k[0] == "SAFETY" or any(sev(r) <= 1 for r in rows)  # noqa: E731
    order = sorted(groups.items(), key=lambda g: (CLASS_ORDER.index(g[0][0]), min(sev(r) for r in g[1]),
                                                   -len(g[1]), g[0][1]))
    summary = [{"stem_class": k[0], "area": k[1], "n": len(rows)} for k, rows in order]
    pick = next((g for g in order if blocker(*g)), None)
    status = ("full" if pick and len(pick[1]) >= lo else "blocker") if pick else None
    if pick is None:
        pick = next((g for g in order if len(g[1]) >= lo), None)
        status = "full" if pick else None
    if pick is None and order:
        pick = max(order, key=lambda g: (len(g[1]), -CLASS_ORDER.index(g[0][0]), -min(sev(r) for r in g[1])))
        status = "short"
    if pick is None:
        return {"status": "none", "stem_class": None, "area": None, "zeros": None, "repo": None, "rows": [],
                "groups": summary}
    (k, a), rows = pick
    rows = sorted(rows, key=lambda r: (sev(r), r["line"]))[:hi]
    z, repo = zeros.get(k, (ZEROS_DEFAULT[k], REPO_DEFAULT[k]))
    return {"status": status, "stem_class": k, "area": a, "zeros": z, "repo": repo, "rows": rows, "groups": summary}


def render_bundle(b: dict, lo: int = BUNDLE_MIN, hi: int = BUNDLE_MAX) -> str:
    """[BUG-CENSUS-BUNDLE-1] the bundle block: the pick, each row with its evidence, the other groups."""
    if b["status"] == "none":
        return "next bundle: none — no buildable row (see the named / Kanban / waiting / queued lists)"
    words = {"full": f"full: {lo}–{hi} rows of one area",
             "blocker": "blocker: a SAFETY / P0–P1 slice may ride with 1–2 rows (BUNDLE RULE)",
             "short": (f"short: no area has {lo} buildable rows — fold siblings from the Kanban / Roadmap of this area "
                       f"or hold ~30 min (BUNDLE RULE)")}[b["status"]]
    if b["status"] == "short":                                 # [BUG-CENSUS-NEXT-SOURCE-1] no padded candidate
        src = b.get("next_source") or "the Kanban backlog (python3 scripts/kanban_census.py) — then the Roadmap rows"
        return "\n".join([f"next bundle: none full — short: no area has {lo} buildable rows (largest {b['stem_class']}/"
                          f"{b['area']} {len(b['rows'])}) — no padded candidate; sweep next: {src}; or hold ~30 min "
                          f"(BUNDLE RULE)",
                          "areas: " + " · ".join(f"{g['stem_class']}/{g['area']} {g['n']}" for g in b["groups"][:12])])
    out = [f"next bundle: {b['stem_class']} `{b['zeros']}` → {b['repo']} · area {b['area']} · {len(b['rows'])} row(s) "
           f"({words})"]
    for r in b["rows"]:
        sv = f"P{r['sev']}" if r["sev"] is not None else "P?"
        ev = f"area {r['area_why']} · class {r['class_why']}" + (f" · {r['probe']}" if r.get("probe") else "")
        out.append(f"  {sv} {r['id']} ({r['product']} line {r['line']}, {r['state']}) — {ev} — {r['text'][:90]}")
    rest = [g for g in b["groups"] if (g["stem_class"], g["area"]) != (b["stem_class"], b["area"])]
    if rest:
        out.append("other areas: " + " · ".join(f"{g['stem_class']}/{g['area']} {g['n']}" for g in rest[:12]))
    return "\n".join(out)


def kanban_merged(lines: list) -> list:
    """[BUG-CENSUS-STALE-1] [(row, state word, Item cell)] of every numbered Kanban row whose State's first word is
    MERGED / DONE / CLOSED (any case). Read-only."""
    out = []
    for l in lines:
        m = _KROW.match(l)
        if not m or not l.endswith(" |"):
            continue
        c = kanban_row.split_cells(l)
        if len(c) < kanban_row.STATE_COL:
            continue
        st = (re.findall(r"[A-Za-z]+", c[kanban_row.STATE_COL - 1]) or ["?"])[0]
        if st.upper() in MERGED_WORDS:
            out.append((m.group(1), st, c[1]))
    return out


def id_phrases(rid: str) -> list:
    """[BUG-CENSUS-STALE-1] the ID's own runs of 2+ words (prefix, source tags and a trailing number dropped), 7+ chars,
    longest first: SCA-GATE-PIN-REACH-1 → GATE-PIN-REACH, GATE-PIN, PIN-REACH."""
    ws = rid.split("-")[1:]
    if ws and ws[-1].isdigit():
        ws = ws[:-1]
    ws = [w for w in ws if not _SOURCE_TOKEN.match(w)]
    runs = {"-".join(ws[i:j]) for i in range(len(ws)) for j in range(i + 2, len(ws) + 1)}
    return sorted((p for p in runs if len(p) >= PHRASE_MIN_CHARS), key=lambda p: (-len(p), p))


def stale(c: dict, merged: list) -> list:
    """[BUG-CENSUS-STALE-1] the rows whose fix is merged, moved out of c["board"] / c["buildable"] (never offered), each
    with its words in r["stale"]: an on-the-Kanban row every naming row of which is MERGED / DONE / CLOSED; a buildable,
    non-flaky row whose ID words (id_phrases) a merged Kanban row's Item names — any repo."""
    out = []
    for r in c.get("board") or []:
        b = r.get("board") or []
        if b and all(x.split(" ", 1)[-1].upper() in MERGED_WORDS for x in b):
            r["stale"] = f"Kanban {', '.join(b[:3])} — every row naming it is merged"
            out.append(r)
    for r in c.get("buildable") or []:
        if r["id"].startswith(FLAKY_PREFIX):
            continue
        for p in id_phrases(r["id"]):
            rx = re.compile(r"(?<![A-Za-z0-9])%s(?![A-Za-z])" % re.escape(p))
            hits = [(n, st, item) for n, st, item in merged if rx.search(item)]
            if hits:
                repos = sorted({m.group(1) for _, _, it in hits for m in [_REPO_WORD.search(it)] if m})
                r["stale"] = (f"Kanban {', '.join(f'{n} {st}' for n, st, _ in hits[:3])} name {p}"
                              + (f" (repo {', '.join(repos)})" if repos else ""))
                out.append(r)
                break
    ids = {r["id"] for r in out}
    for g in ("board", "buildable"):
        c[g] = [r for r in c.get(g) or [] if r["id"] not in ids]
    return out


def load_owners(path: Optional[Path]) -> list:
    """[BUG-CENSUS-SKIP-1] [(rx, flag)] from config/bug_areas.yaml `owners` ({pattern, flag}); missing or unreadable is
    none (load_areas says the error)."""
    try:
        d = (yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}) if path and Path(path).is_file() else {}
        return [(re.compile(o["pattern"], re.IGNORECASE), str(o["flag"])) for o in d.get("owners") or []]
    except (OSError, yaml.YAMLError, AttributeError, KeyError, TypeError, re.error):
        return []


def repo_flags(config: Optional[Path]) -> dict:
    """[BUG-CENSUS-SKIP-1] {flag: "<repo>"} for every key that is `true` on a repo of repos.yaml (first repo by name)."""
    try:
        repos = ((yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {}) if config else {}
    except (OSError, yaml.YAMLError):
        return {}
    out: dict = {}
    for name, r in sorted(repos.items() if isinstance(repos, dict) else []):
        for k, v in (r.items() if isinstance(r, dict) else []):
            if v is True:
                out.setdefault(str(k), name)
    return out


def flake_files(path: Optional[Path], today: Optional[date] = None) -> Optional[list]:
    """[BUG-CENSUS-SKIP-1] the test files sit-archive/flake-ledger.json saw in the last FLAKE_WINDOW_DAYS days; None
    when the ledger cannot be read (then no flaky row is skipped)."""
    try:
        repos = json.loads(Path(path).read_text(encoding="utf-8"))["repos"]
        cut = ((today or date.today()) - timedelta(days=FLAKE_WINDOW_DAYS)).isoformat()
        return sorted({f for files in repos.values() for f, seen in (files or {}).items()
                       for x in seen or () if isinstance(x, dict) and str(x.get("at") or "")[:10] >= cut})
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        return None


def _stem(file: str) -> str:
    """flake_census.stem_key: `…/prescribe-checks-reach-1.test.tsx` → PRESCRIBE-CHECKS-REACH-1."""
    name = re.sub(r"\.(?:test|spec)\.[cm]?[jt]sx?$", "", str(file).rsplit("/", 1)[-1])
    return re.sub(r"[^A-Z0-9]+", "-", name.upper()).strip("-")


def row_text(r: dict, lines: Optional[list]) -> str:
    """[BUG-CENSUS-SKIP-1] the row's own text, plus: a table row whose first two cells name the ID → the whole row (its
    Status cell says "accepted" / "→ next data route"); a text that is only a list separator ("and") → the rest of
    its registry line."""
    t = r.get("text") or ""
    if not lines or not 0 < (r.get("line") or 0) <= len(lines):
        return t
    raw = lines[r["line"] - 1]
    if raw.lstrip().startswith("|") and r["id"] in " ".join(_cells(raw)[:2]):
        return f"{t} {raw}"
    i = raw.find(r["id"])
    if len(re.sub(r"[\W_]+", "", t)) < 6 and i >= 0:
        return raw[i + len(r["id"]):]
    return t


def skip_reason(r: dict, text: str, owners: list, flags: dict, files: Optional[list]) -> Optional[str]:
    """[BUG-CENSUS-SKIP-1] why a buildable row is not offered, or None."""
    if _ACCEPTED.search(text):
        return "accepted — its row says so"
    m = _ENQUEUE_WAIT.search(text)
    if m:
        return f'waits on an enqueue — "{m.group(0).strip()}"'
    for rx, flag in owners:
        if rx.search(text) and flag in flags:
            return f"owned by config — repos.yaml {flags[flag]} {flag}: true"
    if r["id"].startswith(FLAKY_PREFIX) and _NEXT_SIGHTING.search(text) and files is not None:
        k = re.sub(r"-\d+$", "", r["id"][len(FLAKY_PREFIX):])
        if not any(f in text or k == _stem(f) or k.startswith(_stem(f) + "-") for f in files):
            return (f"flaky, no sighting in the last {FLAKE_WINDOW_DAYS} days (flake ledger) — its row says the next "
                    f"sighting routes it")
    return None


def triage(c: dict, *, merged: list, lines: dict, owners: list, flags: dict, files: Optional[list]) -> None:
    """[BUG-CENSUS-STALE-1] / [BUG-CENSUS-SKIP-1] c["stale"] (close these) and c["skipped"] (with r["skip"]) moved out
    of c["buildable"] before the pick; `lines` = {registry file name: its lines}."""
    c["stale"] = stale(c, merged)
    keep, skipped = [], []
    for r in c["buildable"]:
        why = skip_reason(r, row_text(r, lines.get(r.get("file"))), owners, flags, files)
        if why:
            r["skip"] = why
            skipped.append(r)
        else:
            keep.append(r)
    c["buildable"], c["skipped"] = keep, skipped


def backlog_source(lines: list, fname: str) -> str:
    """[BUG-CENSUS-NEXT-SOURCE-1] the next source to sweep when no area is full: the board's PROPOSED / BACKLOG rows."""
    n = owed = 0
    for l in lines or []:
        m = _KROW.match(l)
        if not m or not l.endswith(" |"):
            continue
        c = kanban_row.split_cells(l)
        if len(c) < kanban_row.STATE_COL:
            continue
        st = (re.findall(r"[A-Za-z]+", c[kanban_row.STATE_COL - 1]) or ["?"])[0]
        if st.upper() in BACKLOG_WORDS:
            n += 1
            owed += "brief owed" in l.lower()
    return (f"the Kanban backlog — {n} PROPOSED / BACKLOG row(s) in {fname}, {owed} saying \"brief owed\" "
            f"(python3 scripts/kanban_census.py) — then the Roadmap rows")


def render_triage(c: dict) -> str:
    """[BUG-CENSUS-STALE-1] / [BUG-CENSUS-SKIP-1] the two triage lists, one line per row."""
    out = []
    if c.get("stale"):
        out.append("close these — fix merged, registry still open (verify, then close; not offered):")
        out += [f"  {r['id']} ({r['product']} line {r['line']}) — {r['stale']}" for r in c["stale"]]
    if c.get("skipped"):
        out.append("skipped — not offered:")
        out += [f"  {r['id']} ({r['product']} line {r['line']}) — {r['skip']}" for r in c["skipped"]]
    return "\n".join(out)


def _row(r: dict) -> str:
    sev = f"P{r['sev']}" if r["sev"] is not None else "P?"
    extra = (f" — named in {r['named']}" if r.get("named") else
             f" — Kanban {', '.join(r['board'][:3])}" if r.get("board") else
             f" — in {r['queued']}" if r.get("queued") else
             f" — \"{r['wait']}\"" if r.get("wait") else "")
    return f"  {sev} {r['id']} ({r['product']} line {r['line']}, {r['state']}){extra} — {r['text'][:110]}"


def render(c: dict, top: Optional[int] = None, quiet: bool = False) -> str:
    k = c["counts"]
    bf = c.get("board_file")
    out = [f"bug census of {' + '.join(c['files'])} (read-only)" + (f" · Kanban rows from {bf}" if bf else ""),
           f"open {k['open']} (buildable {k['buildable']} · named in a merge {k['named']} · on the Kanban {k['board']} · "
           f"fix landed {k['verify']} · waiting {k['waiting']}) · routed {k['routed']} · "
           f"held {k['held']} · closed {k['closed']} · no state line {k['none']}"
           + (f" · in a queued brief {k['queued']}" if k.get("queued") else "")]
    lim = 5 if quiet and top is None else top
    out.append("buildable, by severity then newest:")
    out += [_row(r) for r in c["buildable"][:lim]] or ["  none"]
    if not quiet:
        out.append("named in a merged commit, registry still open — verify, close or narrow:")
        out += [_row(r) for r in c["named"][:lim]] or ["  none"]
        for g, head in (("board", "on the Kanban, registry still open — the row carries it:"),
                        ("verify", "fix landed, registry still open — re-check and close:"),
                        ("waiting", "waiting on a person or a decision — not buildable until it lands:"),
                ("queued", "in a queued brief — the queued route owns it:")):
            if g == "queued" and not c.get(g):
                continue
            out.append(head)
            out += [_row(r) for r in c.get(g, [])[:lim]] or ["  none"]
    nxt = c["buildable"][0] if c["buildable"] else None
    out.append(f"next: {nxt['id']} (P{nxt['sev'] if nxt['sev'] is not None else '?'}, {nxt['product']})" if nxt
               else "next: none open and unnamed — check the routed / held lists and the Kanban before saying so")
    return "\n".join(out)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="bug_census.py", description=__doc__.split("\n")[0])
    ap.add_argument("--product", choices=("sca", "yorsie", "all"), default="all")
    ap.add_argument("--top", type=int)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="counts and the top 5 only")
    ap.add_argument("--no-git-check", action="store_true", help="skip the merged-commit check (no git read)")
    ap.add_argument("--no-board-check", action="store_true", help="skip the Kanban check (no board read)")
    ap.add_argument("--kanban-dir")
    ap.add_argument("--config", default=str(kanban_write.REPOS_CONFIG))
    ap.add_argument("--cache", action="store_true",
                    help="reuse the last answer while every registry file and merge target is unchanged")
    ap.add_argument("--refresh", action="store_true", help="with --cache: re-run and store, whatever the key")
    ap.add_argument("--cache-file", default=str(CACHE_FILE_DEFAULT))
    ap.add_argument("--bundle", action="store_true",
                    help="print the next bundle candidate (BUG-CENSUS-BUNDLE-1): queue + probe checks, area / class")
    ap.add_argument("--areas-file", default=str(AREAS_FILE_DEFAULT))
    ap.add_argument("--probes-file", default=str(PROBES_FILE_DEFAULT))
    ap.add_argument("--queue-dir", default=str(QUEUE_DIR_DEFAULT))
    ap.add_argument("--flake-ledger", default=str(FLAKE_LEDGER_DEFAULT),
                    help="with --bundle: the 14-day flake ledger read for flaky rows that wait on a next sighting")
    a = ap.parse_args(argv)
    kdir = Path(a.kanban_dir) if a.kanban_dir else kanban_write.kanban_dir(Path(a.config))
    products = list(FAMILIES) if a.product == "all" else [a.product]
    found = []
    for p in products:
        cur = newest(kdir, FAMILIES[p])
        if cur is None:
            print(f"✗ no {FAMILIES[p]}_v1-*.md in {kdir}", file=sys.stderr)
            return EXIT_UNREADABLE
        found.append((p, cur[1]))
    key = None
    files = "+".join(f.name for _, f in found)
    bcur = None if a.no_board_check else kanban_write.newest(kdir)
    if bcur:
        files += "+" + bcur[1].name
    areas, specs = None, None
    if a.bundle:                                               # [BUG-CENSUS-BUNDLE-1]
        areas = load_areas(Path(a.areas_file))
        specs, perr = load_probes(Path(a.probes_file))
        for err in (areas["error"], perr):
            if err:
                print(f"⚠ {err} — read as empty", file=sys.stderr)
        for f in (a.areas_file, a.probes_file, a.flake_ledger):    # [BUG-CENSUS-SKIP-1] the ledger too
            try:
                files += "+" + hashlib.sha256(Path(f).read_bytes()).hexdigest()[:12]
            except OSError:
                files += "+-"
    if a.cache:
        args = {k: v for k, v in sorted(vars(a).items()) if k not in ("cache", "refresh", "cache_file")}
        heads = {} if a.no_git_check else kanban_census.repo_heads(Path(a.config))
        key = kanban_census.cache_key(files, heads, kanban_census.queue_listing(Path(a.queue_dir)) if a.bundle else "",
                                      args)
        hit = kanban_census.cache_read(Path(a.cache_file))["entries"].get(key)
        if hit and not a.refresh and isinstance(hit.get("out"), str):
            if not a.json:
                print(f"cached {hit.get('at', '?')} — {files} and every merge target unchanged since "
                      f"(--refresh re-runs it)")
            print(hit["out"])
            return EXIT_OK
    try:
        regs = [(p, f.name, f.read_text(encoding="utf-8")) for p, f in found]
    except (OSError, UnicodeDecodeError) as e:
        print(f"✗ registry unreadable: {e}", file=sys.stderr)
        return EXIT_UNREADABLE
    board, blines = None, []
    if bcur:
        try:
            blines = bcur[1].read_text(encoding="utf-8").split("\n")
            board = board_rows(blines)
        except (OSError, UnicodeDecodeError) as e:
            print(f"⚠ {bcur[1].name} unreadable — Kanban check skipped: {e}", file=sys.stderr)
    c = census(regs, None if a.no_git_check else Path(a.config), board,
               queue_dir=Path(a.queue_dir) if a.bundle else None, probe_specs=specs or None)
    c["board_file"] = bcur[1].name if board is not None else None
    head = "\n".join(render(c, a.top, True).split("\n")[:2])
    if a.bundle:                                               # [BUG-CENSUS-STALE-1] / [BUG-CENSUS-SKIP-1]
        triage(c, merged=kanban_merged(blines), lines={n: t.split("\n") for _, n, t in regs},
               owners=load_owners(Path(a.areas_file)), flags=repo_flags(Path(a.config)),
               files=flake_files(Path(a.flake_ledger)))
    b = bundle(c, areas, stem_classes(Path(a.config))) if a.bundle else None
    if b is not None:                                          # [BUG-CENSUS-NEXT-SOURCE-1]
        b["next_source"] = (backlog_source(blines, c["board_file"]) if c["board_file"] else
                            "the Kanban backlog (python3 scripts/kanban_census.py) — then the Roadmap rows")
    if a.json:
        d = {"files": c["files"], "board_file": c["board_file"], "counts": c["counts"],
             "buildable": c["buildable"][:a.top], "named": c["named"], "board": c["board"],
             "verify": c["verify"], "waiting": c["waiting"]}
        if b is not None:
            d["queued"] = c["queued"]
            d["bundle"] = b
            d["stale"], d["skipped"] = c.get("stale", []), c.get("skipped", [])
        out = json.dumps(d, indent=1)
    elif b is not None:
        tri = render_triage(c)
        out = head + "\n" + render_bundle(b) + ("\n" + tri if tri else "")
    else:
        out = render(c, a.top, a.quiet)
    print(out)
    if key:
        err = kanban_census.cache_write(Path(a.cache_file), kanban_census.cache_read(Path(a.cache_file)), key,
                                        {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "board": files, "out": out})
        if err:
            print(f"⚠ bug census cache not written ({a.cache_file}): {err}", file=sys.stderr)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
