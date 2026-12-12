#!/usr/bin/env python3
# filename: scripts/real_clinician_guard.py
"""[REAL-CLINICIAN-GUARD-1] No synthetic / SIT / lane write acts as a real clinician account.

Why (backlog 1496; retro 12-04→12-11 §11 rule #22 / §13 GUARDS-CLOSE; LESSONS L-755; George 2026-12-11 "agree with
recom"; RA-3: only adds a check): 12-09 a dev approver search matched Dr K's real Practitioner; it was caught by eye
before the write. Rule #22 (Dr K's account is never a runner) was text only. Two readers make it code:

  * scripts/owner_flow.sh refuses a step whose command line or environment names a real clinician id (exit 5, the
    flow stops before the step runs) — its id list is REAL_CLINICIAN_IDS below (a test holds the two equal);
  * a write helper that picks a Practitioner by search hands the picked resource to `practitioner_problems` /
    `require_synthetic` (or the CLI `practitioner`) before it writes: a real id anywhere in it is refused, and so is
    a Practitioner with no synthetic mark (its id is a known synthetic one, a meta.tag says synthetic, or its name /
    display says "(synthetic)").

Read-only: it reads text and JSON it is handed; it calls no server and writes nothing. There is no off switch: a
refusal is lifted only by a route that changes this file (George's go — rule #22 is his).

  python3 scripts/real_clinician_guard.py args -- <command> [args…]   exit 1 when an argument names a real id
  python3 scripts/real_clinician_guard.py practitioner <file.json | ->   exit 1 unless a marked synthetic Practitioner
Exit: 0 clear · 1 refused · 2 usage / unreadable (fails closed).
"""
import json
import sys
from pathlib import Path
from typing import Iterable, Optional

RULE = "REAL-CLINICIAN-GUARD"
RULING = "rule #22, L-755; weekly retro 12-04→12-11 §13, George 2026-12-11 \"agree with recom\" (RA-3)"
# Real clinician Practitioner ids (their first 8 hex) — the ids scripts/pilot_t1.py refused_owner_ids and
# scripts/pilot_refresh.py forbidden already name. Only ever grows.
REAL_CLINICIAN_IDS = ("824403cc", "ab0def82")
# Synthetic Practitioners known by id: the dev approver Dr Maya Chen-Park (L-755's fix) and the synthetic E1 Medical
# Director that approves dev regimens (Roadmap §4CZ).
SYNTHETIC_PRACTITIONER_IDS = ("ba378a20-43fd-4139-a765-501163a0f8b3", "4fb3ea24")
SYNTHETIC_WORD = "synthetic"
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2


class RealClinicianRefused(Exception):
    """A write would act as (or name) a real clinician account."""


def named_real(texts: Iterable[str]) -> list:
    """[(id, text)] — each real clinician id a text names (any case), in order."""
    out = []
    for text in texts:
        low = str(text).lower()
        for rid in REAL_CLINICIAN_IDS:
            if rid in low:
                out.append((rid, str(text)))
    return out


def _strings(node) -> list:
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in [str(k)] + _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return [] if node is None else [str(node)]


def _marked_synthetic(res: dict) -> bool:
    rid = str(res.get("id") or "").lower()
    if rid and any(rid.startswith(s) for s in SYNTHETIC_PRACTITIONER_IDS):
        return True
    for tag in (res.get("meta") or {}).get("tag") or []:
        if isinstance(tag, dict) and any(SYNTHETIC_WORD in str(tag.get(k) or "").lower() for k in ("code", "display")):
            return True
    names = [res.get("display")] + [n.get("text") for n in res.get("name") or [] if isinstance(n, dict)]
    return any(f"({SYNTHETIC_WORD})" in str(n or "").lower() for n in names)


def practitioner_problems(res) -> list:
    """[] when `res` is a Practitioner a synthetic write may act as; else one refusal line per fault."""
    if not isinstance(res, dict):
        return [f"{RULE} — not a resource ({type(res).__name__}); nothing written ({RULING})"]
    out = [f"{RULE} — the resource names real clinician account {rid} ({text[:80]!r}); a synthetic / SIT / lane "
           f"write never acts as it ({RULING})" for rid, text in named_real(_strings(res))[:1]]
    if res.get("resourceType") not in (None, "Practitioner"):
        out.append(f"{RULE} — resourceType {res.get('resourceType')!r} is not a Practitioner ({RULING})")
    elif not out and not _marked_synthetic(res):
        out.append(f"{RULE} — Practitioner/{res.get('id') or '?'} carries no synthetic mark (a known synthetic id, a "
                   f"meta.tag saying synthetic, or a name saying \"(synthetic)\"); a write acts only as a marked "
                   f"synthetic Practitioner ({RULING})")
    return out


def require_synthetic(res) -> dict:
    """`res` when a synthetic write may act as it; else raises RealClinicianRefused (the write never happens)."""
    problems = practitioner_problems(res)
    if problems:
        raise RealClinicianRefused("; ".join(problems))
    return res


def args_problems(argv: list) -> list:
    return [f"{RULE} — the command names real clinician account {rid} ({text[:80]!r}) ({RULING})"
            for rid, text in named_real(argv)[:1]]


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["args"]:
        rest = argv[1:]
        if rest[:1] == ["--"]:
            rest = rest[1:]
        problems = args_problems(rest)
    elif argv[:1] == ["practitioner"] and len(argv) == 2:
        try:
            raw = sys.stdin.read() if argv[1] == "-" else Path(argv[1]).read_text(encoding="utf-8")
            res = json.loads(raw)
        except (OSError, ValueError) as e:
            print(f"✗ {RULE} — cannot read {argv[1]}: {e} (fails closed)", file=sys.stderr)
            return EXIT_USAGE
        problems = practitioner_problems(res)
    else:
        print(__doc__.split("\n\n")[-1], file=sys.stderr)
        return EXIT_USAGE
    for p in problems:
        print(f"✗ {p}")
    if not problems:
        print(f"✅ {RULE} — no real clinician account named")
    return EXIT_REFUSED if problems else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
