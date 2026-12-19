#!/usr/bin/env python3
# filename: scripts/cause_lint.py
"""[CAUSE-LABEL-LINT-1] A cause stated in a report line carries `Measured:` or `Hypothesis:`; a fix or ask resting
only on a Hypothesis is said — report-only.

Why (rule #3 "a cause → … label it Measured: or Hypothesis:" (SB#3, D-S7CORE58, DR-4); weekly retro 12-11 → 12-18
STATUS-TRUTH remainder, S7-CORE-88 Retrospective "CAUSE-LABEL-LINT … need a checkable definition before a route";
RA-3: a new read-only check). Rule #3 is text; nothing read a lane log, a session log or a handback for it.

The definition (what this reads, line by line, in each FILE):
  · a report line is any line outside ``` fences that is not a heading (`#`), a table row (`|`) or a quote (`>`);
    text in backticks or double quotes is a citation and is not read;
  · a CAUSE line is a report line holding a cause phrase (any case): because · caused by · root cause · the cause ·
    cause: · cause is / was · due to · traced to · stems / stem from · the reason is / was · why:;
  · it is labelled when the line (bold / italic marks dropped) holds `Measured:` or `Hypothesis:` (that case, the colon);
  · a HYPO line holds `Hypothesis:`, no `Measured:`, and a fix or ask marker: `Rec:` / `Fix:` / `Ask:`, "the fix",
    "fix it / this / by / is / was / in", "ask George", or authoring / enqueuing / routing a fix, brief or route.
Said, one line each: `CAUSE ⚠ <file>:<n> …` for an unlabelled CAUSE line, `HYPO ⚠ <file>:<n> …` for a HYPO line.

  python3 scripts/cause_lint.py FILE [FILE …] [--strict] [--json]
Report-only: exit 0 whatever it finds (2 usage / an unreadable file); --strict exits 1 on any finding (the switch the
rule's promotion to a refusal will use — SD-6: this text rule's replacing check). CAUSE_LINT=off skips it (said).
Last line: `cause_lint: C unlabelled cause line(s), H hypothesis-only fix/ask line(s) in F file(s) (report-only)`.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

OFF_VAR = "CAUSE_LINT"
RULE = "CAUSE-LABEL-LINT-1 (rule #3: a cause is labelled Measured: or Hypothesis:)"
EXIT_OK, EXIT_FOUND, EXIT_UNREADABLE = 0, 1, 2

_CITED = re.compile(r"`[^`]*`|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d")
_CAUSE = re.compile(r"\b(?:caused\s+by|root[- ]cause|(?:the|likely|real|probable)\s+cause|cause\s*:|"
                    r"cause\s+(?:is|was)|traced\s+to|stems?\s+from|the\s+reason\s+(?:is|was)|why\s*:)", re.IGNORECASE)
_BECAUSE = re.compile(r"\b(?:because|due\s+to)\b", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.;!?](?:\s|$)")
_PROBLEM = re.compile(r"\b(?:red|reds|fail\w*|broke|broken|break\w*|bug\w*|defect\w*|block\w*|stall\w*|stuck|"
                      r"refus\w*|error\w*|regress\w*|miss(?:ed|es|ing)?|crash\w*|time[sd]?[- ]?out|hang\w*|hung|"
                      r"wrong|slip\w*|flak\w*|stop\w*|STOP|paus\w*|leak\w*|escape\w*|outage|down|lost|drift\w*)\b",
                      re.IGNORECASE)
_MEASURED = re.compile(r"\bMeasured(?:\s+(?:root\s+)?(?:cause|diagnosis))?\s*[:—–]")
_HYPOTHESIS = re.compile(r"\bHypothesis(?:\s+(?:root\s+)?(?:cause|diagnosis))?\s*[:—–]")
_FIX_ASK = re.compile(r"\b(?:Rec|Fix|Ask)\s*:|\bthe\s+fix\b|\bfix\s+(?:it|this|by|is|was|in)\b|\bask(?:ing)?\s+George\b|"
                      r"\b(?:author|enqueu|rout|re-cut)\w*\s+(?:a\s+|the\s+)?(?:fix|brief|route)\b", re.IGNORECASE)
_SKIP = re.compile(r"^\s*(?:#|\||>)")


def lint_off(env=None) -> bool:
    return "".join(str((os.environ if env is None else env).get(OFF_VAR, "")).split()).lower() == "off"


def states_cause(bare: str) -> bool:
    """True when the line states why something went wrong: a cause phrase on a line that names a problem, or a
    because / due to whose own sentence names the problem before it ("fails, because …")."""
    if _CAUSE.search(bare) and _PROBLEM.search(bare):
        return True
    for m in _BECAUSE.finditer(bare):
        start = 0
        for e in _SENTENCE_END.finditer(bare, 0, m.start()):
            start = e.end()
        if _PROBLEM.search(bare[start:m.start()]):
            return True
    return False


def findings(text: str) -> list:
    """[(line number, kind, line)] — kind CAUSE (an unlabelled cause line) or HYPO (a fix / ask on a Hypothesis only)."""
    out = []
    fence = False
    for i, raw in enumerate(text.splitlines(), 1):
        if raw.lstrip().startswith("```"):
            fence = not fence
            continue
        if fence or not raw.strip() or _SKIP.match(raw):
            continue
        plain = re.sub(r"[*_]", "", raw)
        bare = _CITED.sub(" ", plain)
        measured, hypo = bool(_MEASURED.search(plain)), bool(_HYPOTHESIS.search(plain))
        if not (measured or hypo) and states_cause(bare):
            out.append((i, "CAUSE", raw.strip()))
        elif hypo and not measured and _FIX_ASK.search(bare):
            out.append((i, "HYPO", raw.strip()))
    return out


def render(name: str, n: int, kind: str, line: str) -> str:
    if kind == "CAUSE":
        return ("CAUSE ⚠ %s:%d a cause with no `Measured:` / `Hypothesis:` label: \"%s\" — label it (%s; report-only)"
                % (name, n, line[:110], RULE))
    return ("HYPO ⚠ %s:%d a fix or ask resting only on a `Hypothesis:` (no `Measured:`): \"%s\" — measure it first "
            "or say the fix is a probe (%s; report-only)" % (name, n, line[:110], RULE))


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="cause_lint.py", description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="*")
    ap.add_argument("--strict", action="store_true", help="exit 1 on any finding")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not a.files:
        print("usage: cause_lint.py FILE [FILE …] [--strict] [--json]")
        return EXIT_UNREADABLE
    if lint_off():
        print("cause lint off (%s=off) — not judged" % OFF_VAR)
        return EXIT_OK
    code, found, files = EXIT_OK, [], 0
    for f in a.files:
        try:
            text = Path(f).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            print("✗ cannot read %s (%s)" % (f, e))
            code = EXIT_UNREADABLE
            continue
        files += 1
        found += [(f, n, k, l) for n, k, l in findings(text)]
    if a.json:
        print(json.dumps([{"file": f, "line": n, "kind": k, "text": l} for f, n, k, l in found], indent=1))
    else:
        for f, n, k, l in found:
            print(render(f, n, k, l))
    c = sum(1 for x in found if x[2] == "CAUSE")
    print("cause_lint: %d unlabelled cause line(s), %d hypothesis-only fix/ask line(s) in %d file(s) (%s)"
          % (c, len(found) - c, files, "strict" if a.strict else "report-only"))
    if code == EXIT_OK and a.strict and found:
        code = EXIT_FOUND
    return code


if __name__ == "__main__":
    sys.exit(main())
