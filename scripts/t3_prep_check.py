#!/usr/bin/env python3
# filename: scripts/t3_prep_check.py
"""[T3-PREP-CHECK-1] Read the record before a tester (T3) prompt is written: the tester's open encounters, a fresh patient
by default, and the last rehearsal's outcome for a patient being resumed. Only exit 0 means "ready".

Why (dream DR-2026-12-20-3, George 2026-12-21 12:58 ET "all recs" E-3, D-S7CORE91-07; L-900, L-901): on 12-19 a patient was
resumed whose rehearsal had run on another patient, and the first prompt named one patient while two of the tester's
visits were open. George caught both by hand.

  python3 scripts/t3_prep_check.py [--tester <Practitioner id>] [--patient <Patient id>]
  python3 scripts/t3_prep_check.py [--tester …] --resume <Patient id> [--rehearsal <report file> …]

  default      lists the tester's open encounters, then offers fresh patients: hers (general practitioner), no encounter yet
  --patient    checks that one patient: ready only when it has no encounter at all
  --resume     ready only when the tester has an open encounter with that patient AND the newest rehearsal on that same
               patient passed; prints its outcome and first failing step. Rehearsals read: the T1 reports (pilot_refresh's
               work folder, t1-*.json `twin`) and each --rehearsal file that names the full patient id and holds an
               `Outcome: …` line. A rehearsal on another patient never counts.
Tester default: the pilot config's journey_practice_owner (the pilot's own tester account).

The pilot is read with GET only, through scripts/pilot_t1.py's Fhir reader (its one other call is the sign-in token). It
writes nothing. Refused before any call: a base URL on :3002 / :8112, a tester id that is a real clinician's
(real_clinician_guard). A record that names one is left out and counted, never printed.
Exit 0 READY · 1 NOT READY · 2 not read (pilot down, no sign-in, usage) — never "ready" on a doubt.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import pilot_refresh as pr  # noqa: E402
import pilot_t1  # noqa: E402
import real_clinician_guard as rcg  # noqa: E402

EXIT_READY, EXIT_NOT_READY, EXIT_NOT_READ = 0, 1, 2
OPEN = "planned,arrived,triaged,in-progress,onleave"
PAGE = 100
FRESH_SHOWN, FRESH_READ = 3, 20
_FORBIDDEN_BASE = re.compile(r":(?:3002|8112)\b")
_ID = re.compile(r"^[A-Za-z0-9.-]{1,64}$")
_OUTCOME = re.compile(r"^\W*(?:rehearsal )?outcome\W*:\W*(.+)$", re.IGNORECASE | re.MULTILINE)


class Refused(Exception):
    """Nothing may be read."""


def bare(ref: str, rtype: str) -> str:
    rid = ref[len(rtype) + 1:] if ref.startswith(rtype + "/") else ref
    if not _ID.match(rid):
        raise Refused("%r is not a %s id" % (ref, rtype))
    if rcg.named_real([rid]):
        raise Refused("%s/%s is a real clinician's record (rule #22) — never read" % (rtype, rid[:8]))
    return rid


def real(res: dict) -> bool:
    return bool(rcg.named_real(rcg._strings(res)))


def who(p: dict) -> str:
    n = (p.get("name") or [{}])[0]
    return "%s · %s · born %s" % (" ".join([*(n.get("given") or []), n.get("family") or ""]).strip() or "(no name)",
                                  p.get("gender") or "?", p.get("birthDate") or "?")


def open_encounters(fhir, tester: str) -> tuple:
    """([{encounter, status, patient, who, updated}], left out, full page?)."""
    got = fhir.search("Encounter", participant="Practitioner/" + tester, status=OPEN, _sort="-_lastUpdated",
                      _count=str(PAGE))
    out, left = [], 0
    for e in got:
        ref = (e.get("subject") or {}).get("reference") or ""
        if real(e):
            left += 1
            continue
        p = fhir.get(ref) if ref.startswith("Patient/") else {}
        if real(p):
            left += 1
            continue
        out.append({"encounter": e.get("id"), "status": e.get("status"), "patient": ref[len("Patient/"):],
                    "who": who(p), "updated": ((e.get("meta") or {}).get("lastUpdated") or "")[:16]})
    return out, left, len(got) >= PAGE


def has_encounter(fhir, patient: str) -> bool:
    return bool(fhir.search("Encounter", patient="Patient/" + patient, _count="1"))


def fresh_patients(fhir, tester: str) -> list:
    out = []
    for p in fhir.search("Patient", general_practitioner="Practitioner/" + tester, _sort="-_lastUpdated",
                         _count=str(FRESH_READ)):
        if not real(p) and not has_encounter(fhir, p["id"]):
            out.append((p["id"], who(p)))
            if len(out) == FRESH_SHOWN:
                break
    return out


def last_rehearsal(patient: str, work: Path, files: list) -> Optional[dict]:
    """The newest rehearsal on this patient: {at, outcome, passed, words, source}; None when there is none."""
    found = []
    for f in sorted(work.glob("t1-*.json")) if work.is_dir() else []:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(d, dict) or d.get("twin") != patient:
                continue
            bad = next((s for s in d.get("steps") or [] if s.get("outcome") == "FAIL"), None)
            found.append({"at": datetime.fromisoformat(d["started_at"]), "outcome": str(d.get("outcome")),
                          "passed": d.get("outcome") == "PASS", "source": str(f),
                          "words": str(d.get("summary") or "") + (" · first FAIL %s: %s" % (
                              bad.get("name"), str(bad.get("error"))[:200]) if bad else "")})
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    for name in files:
        f = Path(name).expanduser()
        try:
            text = f.read_text(encoding="utf-8")
            at = datetime.fromtimestamp(f.stat().st_mtime)
        except (OSError, UnicodeDecodeError) as e:
            raise Refused("rehearsal %s not read (%s)" % (f, type(e).__name__))
        if patient not in text:
            raise Refused("rehearsal %s does not name Patient/%s — a rehearsal on another patient does not count (L-900)"
                          % (f, patient))
        said = _OUTCOME.findall(text)
        words = said[-1].strip() if said else "no `Outcome:` line"
        found.append({"at": at, "outcome": words[:80], "passed": bool(re.match(r"PASS\b", words)), "source": str(f),
                      "words": words[:300]})
    return max(found, key=lambda r: r["at"]) if found else None


def check(fhir, tester: str, work: Path, patient: Optional[str] = None, resume: Optional[str] = None,
          files: Optional[list] = None, say=print) -> int:
    enc, left, full = open_encounters(fhir, tester)
    say("tester Practitioner/%s — open encounters: %d%s" % (tester, len(enc), " (first page only)" if full else ""))
    for e in enc:
        say("  Encounter/%s · %s · %s · Patient/%s · updated %s"
            % (e["encounter"], e["status"], e["who"], e["patient"], e["updated"]))
    if left:
        say("  %d record(s) naming a real clinician left out" % left)
    no = []
    if full:
        no.append("more than %d open encounters: not all were read" % (PAGE - 1))
    if resume:
        if resume not in [e["patient"] for e in enc]:
            no.append("the tester has no open encounter with Patient/%s to resume" % resume)
        r = last_rehearsal(resume, work, files or [])
        if r is None:
            no.append("no rehearsal on Patient/%s itself is on record (a twin's does not count, L-900)" % resume)
        else:
            say("last rehearsal on Patient/%s: %s · %s · %s (%s)"
                % (resume, r["at"].strftime("%Y-%m-%d %H:%M"), r["outcome"], r["words"], r["source"]))
            if not r["passed"]:
                no.append("the last rehearsal on Patient/%s did not pass" % resume)
        pick = "resume Patient/%s" % resume
    elif patient:
        p = fhir.get("Patient/" + patient)
        if real(p):
            raise Refused("Patient/%s names a real clinician — never used" % patient)
        say("patient Patient/%s — %s" % (patient, who(p)))
        if has_encounter(fhir, patient):
            no.append("Patient/%s already has an encounter: not a fresh patient" % patient)
        pick = "fresh Patient/%s" % patient
    else:
        fresh = fresh_patients(fhir, tester)
        for pid, words in fresh:
            say("  fresh: Patient/%s · %s" % (pid, words))
        if not fresh:
            no.append("no fresh patient of this tester found: seed one, then re-run with --patient <id>")
        pick = "fresh Patient/%s (the default)" % (fresh[0][0] if fresh else "-")
    if no:
        say("t3-prep: NOT READY — %s" % "; ".join(no))
        return EXIT_NOT_READY
    say("t3-prep: READY — %s%s" % (pick, "; name the %d open encounter(s) above in the prompt" % len(enc) if enc else ""))
    return EXIT_READY


def main(argv: Optional[list] = None, fhir=None, cfg: Optional[dict] = None, work: Optional[Path] = None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="t3_prep_check.py", description=__doc__.split("\n")[0])
    ap.add_argument("--tester")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--patient")
    g.add_argument("--resume")
    ap.add_argument("--rehearsal", action="append", default=[])
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return EXIT_NOT_READ if e.code else 0
    try:
        cfg = cfg or pilot_t1.t1_config()
        if _FORBIDDEN_BASE.search(cfg["medplum"]):
            raise Refused("the configured server %s is the tester's own live stack, not the pilot's" % cfg["medplum"])
        tester = bare(a.tester or cfg["journey_practice_owner"], "Practitioner")
        patient = bare(a.patient, "Patient") if a.patient else None
        resume = bare(a.resume, "Patient") if a.resume else None
        if a.rehearsal and not resume:
            raise Refused("--rehearsal goes with --resume")
        return check(fhir or pilot_t1.Fhir(cfg), tester, work or pr.work_dir(), patient, resume, a.rehearsal, say)
    except Refused as e:
        say("t3-prep: NOT READ — %s" % e)
    except Exception as e:                       # the pilot down, a refused sign-in, an odd record: never "ready"
        say("t3-prep: NOT READ — %s: %s" % (type(e).__name__, str(e)[:200]))
    return EXIT_NOT_READ


if __name__ == "__main__":
    sys.exit(main())
