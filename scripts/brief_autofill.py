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
  P-2   [BRIEF-P2-SCOPE-1] S7-CORE-85 (DR-2026-12-16-3): a test file on the P-2 line that no patch of the brief changes
        is moved to a '- **GATE RUNS:**' line under it (the route gate runs it, the executor does not); a P-2 left with
        no test file reads "none". AUTOFILL_P2=off skips it.
  CHECK prefire.check(<brief>, enqueue=True) — the enqueue's own checks — is run last and its refusals printed.
        [DRAFT-AUTOFILL-1] when A1 refused (row not minted yet) the DRY / LIVE / CLAIM lines check skipped are added
        (prefire.dry_family_problems), and one prefire.draft_summary line says what is left before the mint
        (A1 / KROWS row state and the brief's own briefs/ copy are "expected before mint"). Exit code unchanged.
  SCAN-ALL [AUTOFILL-SCAN-ALL-1] S7-CORE-87 (DR-2026-12-17-1 (a)): the SCAN pass judges with every SCANLIT / GUARD /
        CALLS line listed (prefire's `--pins` switch), not the 10 a refusal shows — K9's 68 GUARD files in one pass.
  DRYWHEN [AUTOFILL-DRYWHEN-1] S7-CORE-87 (DR-2026-12-17-1 (a); L-668 to a check): prefire's own DRYWHEN predicate names
        the agent-gate runs the patch calls for; a due run whose matching test files the leg ran gets its passing line
        in the DRY RUN block; each one no leg ran is TO REVIEW (the finisher's pin_leg runs it). AUTOFILL_DRYWHEN=off.
  STUBS [AUTOFILL-REASON-STUBS-1] S7-CORE-87 (DR-2026-12-17-1 (b)): `--stubs` writes a TODO-REASON stub where each
        OPX-1 line, ask Rec or SMOKE P-4 line is owed; prefire refuses the brief while one stands (STUB).
Without --write nothing is written (the plan is printed). Exit 0 only when nothing is left TO REVIEW and the check
passes; 1 otherwise; 2 usage / unreadable brief. Read-only outside the brief: git grep at the merge target.
"""
import argparse
import os
import posixpath
import re
import sys
import tempfile
from pathlib import Path
from typing import Optional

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


P2_ENV = "AUTOFILL_P2"
_P2_LINE = re.compile(r"^(\s*-\s*\*\*P-2:\*\*)(.*)$", re.MULTILINE)
_GATE_RUNS = re.compile(r"^\s*-\s*\*\*GATE RUNS:\*\*.*$", re.MULTILINE)


def p2_scope(text: str, changed: set) -> tuple[str, list[str]]:
    """[BRIEF-P2-SCOPE-1] (text, said): P-2's unchanged test files moved to one GATE RUNS line under it."""
    m = _P2_LINE.search(text)
    if not m:
        return text, []
    stale = [f for f in prefire.p2_test_files(text) if f not in changed]
    if not stale:
        return text, []
    body = m.group(2)
    for f in stale:
        body = re.sub(r"(?<![\w./@-])%s(?![\w./@-])" % re.escape(f), "", body)
    body = re.sub(r"[ \t]{2,}", " ", body)
    if not [t for t in prefire._TEST_TOKEN.findall(body) if prefire.is_test_file(t)]:
        body = " none — the patch changes no test file outside P-1 (the pins it does not change: GATE RUNS)"
    old = _GATE_RUNS.search(text, m.end())
    have = re.findall(r"`([^`]+)`", old.group(0)) if old else []
    names = have + [f for f in stale if f not in have]
    gate = ("- **GATE RUNS:** %s — unchanged pins: the route gate runs them, the executor does not (BRIEF-P2-SCOPE-1)"
            % ", ".join("`%s`" % f for f in names))
    if old:
        text = text[:old.start()] + gate + text[old.end():]
    text = text[:m.start()] + m.group(1) + body + text[m.end():]
    if not old:
        e = text.index("\n", m.start()) if "\n" in text[m.start():] else len(text)
        text = text[:e] + "\n" + gate + text[e:]
    return text, ["P-2: %d unchanged pin(s) moved to GATE RUNS (%s)" % (len(stale), ", ".join(stale[:4]))]


# ── [AUTOFILL-SCAN-ALL-1] S7-CORE-87 (dream DR-2026-12-17-1 (a); RA-3) ────────────────────────────────────────────────
# K9 (12-16 16:43) went red at the finisher's step 4 on "68 GUARD scan files unnamed": prefire caps the SCANLIT / GUARD /
# CALLS refusal lines at PIN_SHOWN (10) plus one "(+N more …)" line unless `--pins` sets _PIN_ALL, and the SCAN pass read
# prefire.check with the cap on — so it saw (and the pin_leg ran) at most 10 names a pass, and every pass after the
# pin_leg found 10 more. The SCAN pass now judges with every line listed, in one pass. AUTOFILL_SCAN=off still skips it.
def check_all(path: Path) -> list:
    """prefire.check(path, enqueue=True) with every SCANLIT / GUARD / CALLS / PIN line listed (the `--pins` switch,
    prefire._PIN_ALL), restored after — the cap is for people reading a refusal, not for this pass."""
    was = prefire._PIN_ALL[0]
    prefire._PIN_ALL[0] = True
    try:
        return prefire.check(path, enqueue=True)
    finally:
        prefire._PIN_ALL[0] = was


# ── [AUTOFILL-DRYWHEN-1] S7-CORE-87 (dream DR-2026-12-17-1 (a); L-668 to a check; RA-3) ──────────────────────────────────
# HMW1 / TLR1 / K9 went red at step 4 on "DRYWHEN agent-gate … needs rc 0" after their legs. The pass asks prefire's own
# DRYWHEN predicate (prefire.dry_required_when_due — the one the enqueue judges with) which configured runs the patch
# calls for. For each one the DRY RUN block does not yet show: the candidate files are the test files at the repo's merge
# target plus the test files the patch adds, whose path matches the run's pattern. When the author's leg ran every one
# (`--ran`), one "- DRYWHEN `<name>` (brief_autofill: <files> ran unedited …): <result> — exit 0" line is written at the
# end of the DRY RUN block — honest by construction, as the PIN lines. Each candidate no leg ran is TO REVIEW (so the
# finisher's pin_leg runs it at step 3 and the next pass writes the line); a due run with no candidate file, or a brief
# with no DRY RUN block, is a ✗ line. AUTOFILL_DRYWHEN=off skips it.
DRYWHEN_ENV = "AUTOFILL_DRYWHEN"
_DRY_HEAD = re.compile(r"^##[ \t]+DRY RUN \(pasted\)[ \t]*$")
_DRY_END = re.compile(r"^#{1,2}[ \t]")
_FENCE = re.compile(r"^\s*(?:```|~~~)")


def add_dry_lines(text: str, lines: list) -> Optional[str]:
    """`text` with `lines` at the end of its first unfenced '## DRY RUN (pasted)' block (which runs to the next # / ##
    heading, as prefire reads it), trailing blank lines kept after them; None when there is no such block."""
    rows = text.split("\n")
    fenced, start, end = False, None, None
    for i, raw in enumerate(rows):
        if _FENCE.match(raw):
            fenced = not fenced
            continue
        if fenced:
            continue
        if start is None and _DRY_HEAD.match(raw):
            start = i
            continue
        if start is not None and _DRY_END.match(raw):
            end = i
            break
    if start is None:
        return None
    end = len(rows) if end is None else end
    while end > start + 1 and not rows[end - 1].strip():
        end -= 1
    return "\n".join(rows[:end] + lines + rows[end:])


def drywhen_candidates(brief: Path, pattern: str) -> tuple[Optional[list], str]:
    """(test files at the merge target or added by the patch whose path matches `pattern`, where) — (None, why) when
    the repo or its merge target cannot be read."""
    repo = prefire.queue_header(brief).get("repo")
    q = prefire.queue_repo(repo) if repo else None
    if q is None:
        return None, "repo %s is not in repos.yaml" % repo
    try:
        listing = prefire._floor_git(q.path, "ls-tree", "-r", "--name-only", q.merge_target).split()
    except OSError as e:
        return None, "git ls-tree at %s %s failed (%s)" % (repo, q.merge_target, e)
    listing += sorted(prefire.patch_changed_paths(brief) or ())
    rx = re.compile(pattern, re.IGNORECASE)
    return sorted({f for f in listing if prefire._PIN_TEST_FILE.search(f) and rx.search(f)}), \
        "%s %s" % (repo, q.merge_target)


def drywhen_fill(brief: Path, text: str, ran: set, leg: str, result: str) -> tuple[str, list, list, list]:
    """(text, said, review [(file, why)], errors) — see AUTOFILL-DRYWHEN-1. `brief` holds `text` (judged as written)."""
    if os.environ.get(DRYWHEN_ENV, "").strip().lower() == "off":
        return text, [], [], []
    due, _, errors = prefire.dry_required_when_due(brief)
    errs = ["DRYWHEN config — %s" % e for e in errors]
    said, review, add = [], [], []
    clean = result.replace(";", ",").replace(" · ", ", ")
    for r in due:
        if r.get("shown"):
            continue
        why = ", ".join(r.get("why") or [])[:160]
        files, where = drywhen_candidates(brief, r["pattern"])
        if files is None:
            errs.append("DRYWHEN `%s` is due (the patch changes %s) and its test files cannot be listed: %s"
                        % (r["name"], why, where))
            continue
        if not files:
            errs.append("DRYWHEN `%s` is due (the patch changes %s) and no test file at %s or in the patch matches "
                        "/%s/ — run the agent-gate run by hand and paste its line, or fix repos.yaml"
                        % (r["name"], why, where, r["pattern"]))
            continue
        left = [f for f in files if f not in ran]
        if left:
            review += [(f, "DRYWHEN `%s` is due (the patch changes %s) and no leg ran it" % (r["name"], why))
                       for f in left]
            said.append("DRYWHEN: `%s` is due — %d test file(s) to run (%s)" % (r["name"], len(left),
                                                                                 ", ".join(left[:4])))
            continue
        add.append("- DRYWHEN `%s` (brief_autofill: %s ran unedited on the patched tree in the author's %s leg): %s — "
                   "exit 0" % (r["name"], ", ".join(files), leg, clean))
    if add:
        new = add_dry_lines(text, add)
        if new is None:
            errs.append("DRYWHEN runs ran, but the brief has no '## DRY RUN (pasted)' block to write them into")
        else:
            text = new
            said.append("DRYWHEN: %d result line(s) written into the DRY RUN block for runs the %s leg ran"
                        % (len(add), leg))
    return text, said, review, errs


# ── [AUTOFILL-REASON-STUBS-1] S7-CORE-87 (dream DR-2026-12-17-1 (b); RA-3) ───────────────────────────────────────────────
# HMW1 / PST1 / PPS1 went red at step 4 on lines only the author can write — an OPX-1 reason, an ask's Rec, a SMOKE P-4
# line. `--stubs` writes each one where its reader looks, the reason marked TODO-REASON, so one pass shows every line the
# author owes, in place: a missing '## Operability & safety' section or label line, a bare none/n-a answer, an ask item
# with no Rec, a P-4 line for each operator script SMOKE names. prefire refuses a brief while a TODO-REASON stub stands
# (STUB, PREFIRE-REASON-STUB-1), so a stub can never pass for a reason. Without --write the plan is printed only.
STUB = "TODO-REASON"
_OPX_HEAD = re.compile(r"^##\s*Operability\s*(?:&|and)\s*safety\b", re.IGNORECASE)
_OPX_BEFORE = re.compile(r"^##\s*(?:AFFECTED SURFACE|STOP|ALLOWED FILES|RULE #8|A0\b|G-LINES|PREDICATES|DRY RUN)",
                         re.IGNORECASE)
OPX_STUB_LINES = {"Telemetry": "- **Telemetry:** %s — what records each run (log line, report, stage line)" % STUB,
                  "Failure mode": "- **Failure mode + degraded path:** %s — what a failure looks like and what still "
                                  "works" % STUB,
                  "Rollback": "- **Rollback / kill switch:** %s — the revert and the off switch" % STUB,
                  "Agent permissions": "- **Agent permissions (Rule of Two):** %s — none changed, or what changes"
                                       % STUB,
                  "PHI": "- **PHI & protected paths:** %s — what is read or written" % STUB}
_SMOKE_PATH = re.compile(r"`([^`\s]+)`")
SYNTH_PORT = 8103          # the synthetic store SMOKE's P-4 line names; this script connects to nothing


def _section_span(rows: list, head: re.Pattern) -> Optional[tuple]:
    """(heading index, end index) of the first section whose heading matches; it ends at the next # / ## heading."""
    for i, raw in enumerate(rows):
        if head.match(raw):
            for j in range(i + 1, len(rows)):
                if re.match(r"^#{1,2}\s", rows[j]):
                    return i, j
            return i, len(rows)
    return None


def opx_stubs(brief: Path, text: str) -> tuple[str, list]:
    """OPX-1 stubs: a missing section (before AFFECTED SURFACE / STOP / ALLOWED FILES …), a missing label line, or
    TODO-REASON after a bare none / n-a answer."""
    if prefire.check_operability(brief).ok:
        return text, []
    answers = prefire.operability_answers(brief)
    rows = text.split("\n")
    if answers is None:
        at = next((i for i, r in enumerate(rows) if _OPX_BEFORE.match(r)), len(rows))
        block = ["## Operability & safety"] + list(OPX_STUB_LINES.values()) + [""]
        return "\n".join(rows[:at] + block + rows[at:]), ["OPX-1: '## Operability & safety' with 5 %s line(s)" % STUB]
    span = _section_span(rows, _OPX_HEAD)
    if span is None:
        return text, []
    said = []
    bare = [l for l in prefire.OPEX_LABELS if l in answers and prefire._answer_problem(answers[l])]
    for label in bare:
        rx = re.compile(r"^\s*(?:[-*+]\s+)?\**\s*%s\b[^:\n]*:" % re.escape(label), re.IGNORECASE)
        for i in range(span[0] + 1, span[1]):
            if rx.match(rows[i]):
                rows[i] = rows[i].rstrip() + " — %s (>= 3 words of reason)" % STUB
                said.append("OPX-1: %s answer — %s" % (label, STUB))
                break
    missing = [l for l in prefire.OPEX_LABELS if l not in answers]
    if missing:
        end = span[1]
        while end > span[0] + 1 and not rows[end - 1].strip():
            end -= 1
        rows = rows[:end] + [OPX_STUB_LINES[l] for l in missing] + rows[end:]
        said.append("OPX-1: %d missing label line(s) — %s" % (len(missing), ", ".join(missing)))
    return "\n".join(rows), said


def ask_stubs(text: str) -> tuple[str, list]:
    """ASK-LINT stubs: ' Rec: TODO-REASON' at the end of the first line of each ask with no rec and its reason."""
    import ask_lint
    rows = text.split("\n")
    said = []
    for n, item in ask_lint.asks(text):
        if ask_lint.missing_rec(item) and STUB not in item:
            rows[n - 1] = rows[n - 1].rstrip() + " Rec: %s" % STUB
            said.append("ASK: line %d — Rec: %s" % (n, STUB))
    return "\n".join(rows), said


def smoke_stubs(brief: Path, text: str) -> tuple[str, list]:
    """SMOKE stubs: one P-4 stub line per operator script SMOKE names (the script with --dry-run against the synthetic
    Medplum port SYNTH_PORT, TODO-REASON for its result), after the brief's last P-line (or at the end of
    '## PREDICATES', else of the brief)."""
    paths = []
    for line in prefire.smoke_problems(brief):
        head = line.split(" talks to a live store")[0]
        paths += [p for p in _SMOKE_PATH.findall(head) if p not in paths]
    if not paths:
        return text, []
    add = ["- **P-4:** `%s --dry-run` against synthetic :%d — %s (paste the run's result line)"
           % (posixpath.basename(p), SYNTH_PORT, STUB) for p in paths]
    rows = text.split("\n")
    plines = [i for i, r in enumerate(rows) if prefire._PLINE.match(r)]
    if plines:
        at = plines[-1] + 1
    else:
        span = _section_span(rows, re.compile(r"^##\s*PREDICATES\b", re.IGNORECASE))
        at = span[1] if span else len(rows)
    return "\n".join(rows[:at] + add + rows[at:]), ["SMOKE: %d P-4 stub line(s) — %s" % (len(add), ", ".join(paths))]


def reason_stubs(brief: Path, text: str) -> tuple[str, list]:
    """Every OPX-1 / ASK / SMOKE stub, each judged on the text as the stubs before it left it."""
    said = []
    with tempfile.TemporaryDirectory(prefix="autofill-stubs-") as tmp:
        judged = Path(tmp) / brief.name
        for step in (lambda p, t: opx_stubs(p, t), lambda p, t: ask_stubs(t), lambda p, t: smoke_stubs(p, t)):
            judged.write_text(text, encoding="utf-8")
            text, s = step(judged, text)
            said += s
    return text, said


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="brief_autofill.py")
    ap.add_argument("brief")
    ap.add_argument("--ran", help="a file listing the test files the author's leg ran unedited and passed")
    ap.add_argument("--leg", default="dry-run")
    ap.add_argument("--result", default="passed")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--stubs", action="store_true", help="write a TODO-REASON stub for each OPX-1 / ASK / SMOKE line "
                    "owed (AUTOFILL-REASON-STUBS-1)")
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
    if a.stubs:                                                      # [AUTOFILL-REASON-STUBS-1]
        text, stub_said = reason_stubs(brief, text)
        said += stub_said
    changed = None if os.environ.get(P2_ENV, "").strip().lower() == "off" else prefire.patch_changed_paths(brief)
    if changed is not None:                                          # [BRIEF-P2-SCOPE-1]
        text, p2_said = p2_scope(text, changed)
        said += p2_said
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
            sh = scan_hits(check_all(judged))                          # [AUTOFILL-SCAN-ALL-1] uncapped
        scan_write = sorted(f for f in sh if f in ran and f not in write)
        scan_review = {f: sh[f] for f in sh if f not in ran}
        if scan_write:
            text = add_rule8_lines(text, ["- `%s` — not affected: ran unedited on the patched tree in the author's %s "
                                          "leg (%s)" % (f, a.leg, a.result) for f in scan_write])
            said.append("SCAN: %d RULE #8 line(s) for SCANLIT / GUARD test files the %s leg ran"
                        % (len(scan_write), a.leg))
    with tempfile.TemporaryDirectory(prefix="autofill-drywhen-") as tmp:   # [AUTOFILL-DRYWHEN-1] judged as written
        judged = Path(tmp) / brief.name
        judged.write_text(text, encoding="utf-8")
        text, dw_said, dw_review, dw_errors = drywhen_fill(judged, text, ran, a.leg, a.result)
    said += dw_said
    for line in said:
        print("· " + line)
    if a.stubs and any(STUB in line for line in said):
        print("· STUB: fill each %s in place — prefire refuses the brief while one stands" % STUB)
    for f in review:
        print("TO REVIEW: %s — %s (re-pin, grant or run it; never written for you)" % (f, hits[f]))
    for f in sorted(scan_review):
        print("TO REVIEW: %s — %s names it and no leg ran it (run it unedited on the patched tree; never written for "
              "you)" % (f, scan_review[f]))
    for f, why in dw_review:
        print("TO REVIEW: %s — %s (run it unedited on the patched tree; never written for you)" % (f, why))
    for p in other + dw_errors:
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
    left += len(dw_review) + len(dw_errors)
    print("READY for enqueue" if not left else "NOT ready — %d item(s) left" % left)
    return 0 if not left else 1


if __name__ == "__main__":
    sys.exit(main())
