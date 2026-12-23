#!/usr/bin/env python3
"""[ORCH-OVERLAP-CHECK-1] S7-CORE-94 Lane ORC (L-926): which other lane is testing a file this route's patch changes, and which
of the two goes to the queue first.

Why: on 2026-12-22 a small bundle merged at 23:15 changed one file of a bundle whose tests had run for two hours; those two
hours ran on code that no longer existed and are run again.

The rule: two routes that change one file go in the order of the tests behind them. The one with more test minutes goes
first; the other waits, nothing minted. A route that keeps the full set (safety or privacy, pre_queue.verdict) never waits
for one that does not. A lane counts only while it is testing: a leg of it started or ended in the last ACTIVE_MIN minutes,
and its brief is not in the queue, done, failed or held.

Read only: route.json, patches, briefs and the legs' .state files of the sessions beside the spec's own. It decides nothing by
itself: finish_route.py asks `verdict` before it mints. OVERLAP_FIRST=off: not asked. A spec that says
`"overlap_ok": "<reason>"` goes on, said. Every doubt (a file that cannot be read, an unknown shape) is said and holds nothing.

    python3 scripts/patch_overlap.py <route.json>      the lines, and exit 3 when it would wait
"""
import json
import os
import re
import sys
import time
from pathlib import Path

VAR = "OVERLAP_FIRST"
ACTIVE_MIN = 90
LEG_MAX_MIN = 240          # no leg runs longer (the runner's own limit is 2 h); a pid seen after that is another program's
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")
_DIFF = re.compile(r"^diff --git a/(\S+) b/(\S+)", re.MULTILINE)
_REPO = re.compile(r"^#!queue\b.*?\brepo=(\S+)", re.MULTILINE)


def off() -> bool:
    return os.environ.get(VAR, "").strip().lower() == "off"


def files_of(patch) -> set:
    text = Path(os.path.expanduser(str(patch))).read_text(encoding="utf-8", errors="replace")
    return {p for m in _DIFF.finditer(text) for p in m.groups()}


def _epoch(stamp):
    m = STAMP.match(str(stamp or ""))
    return time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")) if m else None


def _ended(f: Path, d: dict, start: float, now: float):
    """[OVERLAP-DEAD-LEG-1] the end of a leg that wrote none: None while its runner lives, else the last write of its file.
    A runner killed with its leg (a restart, a stop) writes no end; without this it would hold other lanes for ever."""
    pid = d.get("pid")
    if d.get("state") == "running" and isinstance(pid, int) and pid > 1 and now - start < LEG_MAX_MIN * 60:
        try:
            os.kill(pid, 0)
            return None
        except PermissionError:
            return None
        except OSError:
            pass
    return min(now, max(start, f.stat().st_mtime))


def tested(lane: Path, now: float) -> tuple:
    """(minutes its legs have run, minutes since the last one started or ended or None) from the legs' .state files."""
    total, last = 0.0, None
    for f in [*lane.glob("legs/*.state"), *lane.glob("legs.pre/*.state")]:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        a, b = _epoch(d.get("started")), _epoch(d.get("finished"))
        if a is None:
            continue
        if b is None:
            try:
                b = _ended(f, d, a, now)
            except OSError:
                continue
        total += max(0.0, (b if b is not None else now) - a)
        last = max(last or 0.0, b if b is not None else now)
    return total / 60, None if last is None else max(0.0, (now - last) / 60)


def _spec(path: Path):
    d = json.loads(path.read_text(encoding="utf-8"))
    draft = Path(os.path.expanduser(d["draft"])).read_text(encoding="utf-8", errors="replace")
    m = _REPO.search(draft)
    return d, m.group(1) if m else None, draft


def queued(orch: Path, brief: str) -> bool:
    return any(next(orch.glob(g), None) for g in ("queue/%s" % brief, "queue/done/%s" % brief, "queue/failed/%s" % brief, "queue/held/**/%s" % brief))


def _full(d: dict, repo, draft: str) -> bool:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import pre_queue
    return not pre_queue.verdict(repo, [d["patch"], *(d.get("base_patches") or [])], [draft], d.get("full_set"))[0]


def verdict(spec_path, orch=None, now=None) -> tuple:
    """(the lines to say, the words it waits with or ""). Never raises."""
    if off():
        return ["%s=off: the lanes' shared files not looked at" % VAR], ""
    now = time.time() if now is None else now
    try:
        own = Path(spec_path).resolve()
        d, repo, draft = _spec(own)
        mine = files_of(d["patch"])
        minutes = tested(own.parent, now)[0]
        orch = Path(orch or d.get("orch_dir") or Path(__file__).resolve().parents[1])
        root = own.parent.parent.parent
    except Exception as e:  # noqa: BLE001 — said, holds nothing
        return ["shared files with other lanes not read (%s: %s)" % (type(e).__name__, e)], ""
    say, waits, full = [], [], None
    for p in sorted(root.glob("*/lane-*/route.json")):
        if p.resolve() == own:
            continue
        try:
            t, ago = tested(p.parent, now)
            if ago is None or ago > ACTIVE_MIN:
                continue
            o, orepo, odraft = _spec(p)
            if orepo != repo or o["brief"] == d["brief"] or queued(orch, o["brief"]):
                continue
            shared = sorted(mine & files_of(o["patch"]))
            if not shared:
                continue
            what = "%s (%d min of tests) changes %s too" % (o["brief"], round(t), ", ".join(shared[:4]))
            if t <= minutes:
                say.append("%s; this route has %d min and goes first, that lane tests again" % (what, round(minutes)))
                continue
            full = _full(d, repo, draft) if full is None else full
            if full and not _full(o, orepo, odraft):
                say.append("%s; this one keeps the full set (safety or privacy) and that one does not: it goes first" % what)
                continue
            waits.append("%s; this route has %d min" % (what, round(minutes)))
        except Exception as e:  # noqa: BLE001
            say.append("lane %s not read (%s: %s)" % (p.parent.name, type(e).__name__, e))
    reason = str(d.get("overlap_ok") or "").strip()
    if waits and reason:
        return say + ["%s — goes on: %s" % (w, reason[:200]) for w in waits], ""
    return say, "; ".join(waits)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    say, wait = verdict(argv[0])
    print("\n".join(["· " + s for s in say] + (["⊘ waits: " + wait] if wait else [] if say else ["no other lane is testing a "
                                                                                             "file this patch changes"])))
    return 3 if wait else 0


if __name__ == "__main__":
    sys.exit(main())
