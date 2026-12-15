#!/usr/bin/env python3
# filename: scripts/brief_autofill.py
"""[BRIEF-SCAFFOLD-AUTOFILL-1] dream DR-2026-12-13-3 (George 2026-12-13 06:34 ET "Aligned on all DRs"): fill the
paperwork fields prefire refuses most, then run prefire's own enqueue check before the author says "ready".

Why: on 12-12 six prefire reds in four briefs (vi5, te6, te8 — a lane stopped —, gw) were fields the author could
derive: the PIN list from the patch, the A2 sizing floor. Each costs minutes; together they stop overnight lanes.

  python3 scripts/brief_autofill.py <brief.md> [--ran FILE] [--leg NAME] [--result TEXT] [--write]

  A2    '## Estimated runtime: <a>[-<b>] min' under the 30-min floor is raised to '30-<max(b, 40)> min' (said).
  PIN   PREFIRE-PIN-GREP's own judge (prefire.py, the merge target, every hit — no 10-line cap): each test file it would
        refuse that the author's leg ran unedited (`--ran`: a file of paths, whitespace-separated, as a leg ran them)
        gets one RULE #8 line "- `<file>` — not affected: ran unedited on the patched tree in the author's <leg> leg
        (<result>)". A hit the leg did not run is never written — it is listed TO REVIEW: the author re-pins it,
        grants it, or runs it. Honest by construction: a line is written only for a test that ran.
  SCAN  [AUTOFILL-SCAN-NAMES-1] S7-CORE-85 (HXS1's step-4 draft was red twice on SCANLIT names the pinset leg had
        run): each test file prefire's SCANLIT / GUARD refusal names (PREFIRE-SCAN-LITERAL-GREP, PREFIRE-PIN-GREP-SCAN-
        CALLS) that the author's leg ran gets the same RULE #8 "not affected: ran unedited …" line; one it did not run
        is listed TO REVIEW, never written. AUTOFILL_SCAN=off skips it.
  CHECK prefire.check(<brief>, enqueue=True) — the enqueue's own checks — is run last and its refusals printed.
        [DRAFT-AUTOFILL-1] when A1 refused (row not minted yet) the DRY / LIVE / CLAIM lines check skipped are added
        (prefire.dry_family_problems), and one prefire.draft_summary line says what is left before the mint
        (A1 / KROWS row state and the brief's own briefs/ copy are "expected before mint"). Exit code unchanged.
Without --write nothing is written (the plan is printed). Exit 0 only when nothing is left TO REVIEW and the check
passes; 1 otherwise; 2 usage / unreadable brief. Read-only outside the brief: git grep at the merge target.
"""
import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import prefire  # noqa: E402

FLOOR_MIN = 30
_RUNTIME = re.compile(r"^(##\s*Estimated runtime:\s*)(\d+)(?:\s*-\s*(\d+))?(\s*min\b.*)$", re.MULTILINE)
_RULE8 = re.compile(r"^##\s*RULE #8\b.*$", re.MULTILINE)
_NEXT_H2 = re.compile(r"^##\s", re.MULTILINE)
_HIT = re.compile(r"— (\S+) holds what this route's patch changes \((.*?)\) and no line under")
_SCAN_HIT = re.compile(r"^(SCANLIT|GUARD) ❌ \S+ — (\S+) reads source text")
SCAN_ENV = "AUTOFILL_SCAN"


def scan_hits(failures: list) -> dict:
    """[AUTOFILL-SCAN-NAMES-1] {test file: 'SCANLIT' / 'GUARD'} from prefire.check's refusal lines."""
    out = {}
    for f in failures:
        m = _SCAN_HIT.search(f.strip())
        if m:
            out.setdefault(m.group(2), m.group(1))
    return out


def raise_runtime(text: str) -> tuple[str, list[str]]:
    m = _RUNTIME.search(text)
    if not m:
        return text, []
    lo, hi = int(m.group(2)), int(m.group(3) or m.group(2))
    if lo >= FLOOR_MIN:
        return text, []
    new = "%s%d-%d%s" % (m.group(1), FLOOR_MIN, max(hi, 40), m.group(4))
    return text[:m.start()] + new + text[m.end():], ["A2: '%s' → '%s' (the 30-min floor)" % (m.group(0).strip(),
                                                                                           new.strip())]


def pin_hits(brief: Path) -> tuple[dict, list[str]]:
    """({test file: reasons} prefire's PIN would refuse as unnamed, other PIN problems)."""
    shown = prefire.PIN_SHOWN
    prefire.PIN_SHOWN = 10 ** 6
    try:
        problems, _ = prefire._pin_judge(brief)
    finally:
        prefire.PIN_SHOWN = shown
    hits, other = {}, []
    for p in problems:
        m = _HIT.search(p)
        if m:
            hits[m.group(1)] = m.group(2)
        else:
            other.append(p)
    return hits, other


def add_rule8_lines(text: str, lines: list[str]) -> str:
    m = _RULE8.search(text)
    if not m:
        return text.rstrip("\n") + "\n\n## RULE #8\n" + "\n".join(lines) + "\n"
    n = _NEXT_H2.search(text, m.end())
    end = n.start() if n else len(text)
    body = text[m.end():end].rstrip("\n")
    return text[:m.end()] + body + "\n" + "\n".join(lines) + "\n\n" + text[end:]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="brief_autofill.py")
    ap.add_argument("brief")
    ap.add_argument("--ran", help="a file listing the test files the author's leg ran unedited and passed")
    ap.add_argument("--leg", default="dry-run")
    ap.add_argument("--result", default="passed")
    ap.add_argument("--write", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit:
        return 2
    brief = Path(a.brief).expanduser()
    try:
        text = brief.read_text(encoding="utf-8")
        ran = set(Path(a.ran).expanduser().read_text(encoding="utf-8").split()) if a.ran else set()
    except (OSError, UnicodeDecodeError) as e:
        print("✗ cannot read: %s" % e)
        return 2
    text, said = raise_runtime(text)
    hits, other = pin_hits(brief)
    write = sorted(f for f in hits if f in ran)
    review = sorted(f for f in hits if f not in ran)
    if write:
        text = add_rule8_lines(text, ["- `%s` — not affected: ran unedited on the patched tree in the author's %s leg "
                                      "(%s)" % (f, a.leg, a.result) for f in write])
        said.append("PIN: %d RULE #8 line(s) for test files the %s leg ran" % (len(write), a.leg))
    scan_write, scan_review = [], {}
    if os.environ.get(SCAN_ENV, "").strip().lower() != "off":       # [AUTOFILL-SCAN-NAMES-1]
        with tempfile.TemporaryDirectory(prefix="autofill-scan-") as tmp:   # judged with the PIN lines in place,
            judged = Path(tmp) / brief.name                                  # on a copy: the brief is never touched
            judged.write_text(text, encoding="utf-8")
            sh = scan_hits(prefire.check(judged, enqueue=True))
        scan_write = sorted(f for f in sh if f in ran and f not in write)
        scan_review = {f: sh[f] for f in sh if f not in ran}
        if scan_write:
            text = add_rule8_lines(text, ["- `%s` — not affected: ran unedited on the patched tree in the author's %s "
                                          "leg (%s)" % (f, a.leg, a.result) for f in scan_write])
            said.append("SCAN: %d RULE #8 line(s) for SCANLIT / GUARD test files the %s leg ran"
                        % (len(scan_write), a.leg))
    for line in said:
        print("· " + line)
    for f in review:
        print("TO REVIEW: %s — %s (re-pin, grant or run it; never written for you)" % (f, hits[f]))
    for f in sorted(scan_review):
        print("TO REVIEW: %s — %s names it and no leg ran it (run it unedited on the patched tree; never written for "
              "you)" % (f, scan_review[f]))
    for p in other:
        print("✗ " + p)
    if a.write and said:
        brief.write_text(text, encoding="utf-8")
        print("· written: %s" % brief)
    elif said:
        print("· not written (no --write)")
    failures = prefire.check(brief, enqueue=True)
    if any(f.startswith("A1 ") for f in failures) and prefire.dryrun_on():     # [DRAFT-AUTOFILL-1]
        failures += [f for f in prefire.dry_family_problems(brief) if f not in failures]
    for f in failures:
        print("✗ prefire: " + f)
    problems, expected = prefire.draft_split(failures, brief)                  # [DRAFT-AUTOFILL-1]
    print("· " + prefire.draft_summary(problems, expected))
    left = len(review) + len(scan_review) + len(other) + len(failures) + (0 if a.write or not said else 1)
    print("READY for enqueue" if not left else "NOT ready — %d item(s) left" % left)
    return 0 if not left else 1


if __name__ == "__main__":
    sys.exit(main())
