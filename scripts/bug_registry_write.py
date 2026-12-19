#!/usr/bin/env python3
# filename: scripts/bug_registry_write.py
"""[BUG-AUTO-CLOSE-1] A merged route closes the Bug Registry rows its brief names, as Kanban auto-close does for rows.

Why (backlog 1497; retro 12-04→12-11 §11 rule #15 / §13 GUARDS-CLOSE; LESSONS L-787; George 2026-12-11 "agree with
recom"; RA-3: only adds a check): Kanban rows close at merge in code since 1378 (KANBAN-AUTO-CLOSE-1), Bug Registry rows
did not — 64 stale rows were found by reconcile on 12-11 because lanes enqueued and moved on.

A brief names its rows on one header line: `## Bug rows: SCA-…-1, SCA-…-2` (also `## Bug row:` / `## Bug Registry
rows:`). When its route passed and merged, the queue daemon (queue_daemon.bug_auto_close, right after the Kanban
auto-close) writes ONE additive close-out block — the registry's own form — into a copy-forward bump of the newest
`SCA_Bug_Registry_v1-N.md` in the Kanban dir: under the Kanban locks (kanban_write's, taken in order, each within
--lock-wait seconds, else nothing is written) the newest version is read, `v1-(N+1)` is written through a temp file and
an atomic replace, read back, and the predecessor moves to `Old/`. The block goes under the first two lines (where the
registry's close-out blocks go); no other line changes:

  ## v1-(N+1) — queue daemon (<time>; scripts/bug_registry_write.py under 2 lock(s)) — rule #15 close-out at <route>'s merge (BUG-AUTO-CLOSE-1) …
  - **<ID> → FIXED** at `<sha8>` (auto-close by queue daemon; route <route>; Kanban <rows>; rule #15 handback read owed).

A row not in the registry, or whose newest mention already says → FIXED / → CLOSED, is said and left; none closable ⇒
nothing written. ORCH_BUG_AUTO_CLOSE=off (the daemon's switch) writes nothing.

[BUG-ROWS-OWN-LIST-1] S7-CORE-89 Lane L (L-883; RA-3 for the checks, a reader defect fix for the list): HRTO1's line
`## Bug rows: BUG-S7CORE8-HRT-GU-ORACLE (P2; AI-USER-001 only since 19ba8ed4)` closed `AI-USER-001` (a scenario name in
the parenthesis) and missed the real row (no trailing number) — SCA_Bug_Registry v1-729. Of the daemon's 51 auto-closes
to v1-730, four named a token from a parenthesis or a `none (…)` note (AI-USER-001, TEN-1, E-2, CD-12). bug_ids now reads
the line's own list only: every `(…)` span is commentary and dropped first; a list that starts with `none` names no row;
an ID is an upper-case token with at least one hyphen (`SCA-X-1`, `BUG-S7CORE8-HRT-GU-ORACLE`), a trailing number no
longer required.
[BUG-ROW-HEAD-ONLY-1] (L-883): close_edit closes only an ID the registry carries as a row of its own — on some line
(i) it comes first (`- **<ID> → …`, `| <ID> |`, `| **NEW — `<ID>`** |`; only markup and the words NEW / WIDEN / CLOSED /
FIXED / REOPENED / RECONFIRMED / ref / NOTE before it), or (ii) a state word stands right before it (`· NEW <ID>`,
`- **NEW (P3):** <ID>`), or (iii) its own severity follows it (`Same family: <ID> (P3 — …`). An ID the registry only
mentions inside other rows is said ("named only inside other rows — left") and never closed. row_head(lines, bug) is
the one judge (prefire's BUGROWS check reads it too).

  python3 scripts/bug_registry_write.py close --bug ID [--bug ID …] --sha SHA --route STEM --by "<who>" [--row N …]
  common: [--kanban-dir D] [--config config/repos.yaml] [--lock-wait S]
Exit: 0 written · 1 refused (nothing closable) · 2 usage, unreadable registry, a lock not taken in time, or the next
version already exists (nothing written).
"""
import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import kanban_write  # noqa: E402  (its locks, its Kanban dir, its lock taker)

FAMILY = "SCA_Bug_Registry"
LOCK_WAIT_S = kanban_write.LOCK_WAIT_S
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
HEADER_CHARS = 6000                       # prefire._HEADER_CHARS: a header line is read in the brief's first 6000 chars
_VERSION = re.compile(rf"^{FAMILY}_v1-(\d+)\.md$")
_BUG_LINE = re.compile(r"^##[ \t]*Bug(?:[ \t]+Registry)?[ \t]+rows?[ \t]*:(?P<text>.*)$", re.MULTILINE | re.IGNORECASE)
_BUG_ID = re.compile(r"(?<![A-Za-z0-9-])[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?![A-Za-z0-9-])")   # [BUG-ROWS-OWN-LIST-1]
_PAREN = re.compile(r"\([^()]*\)")                                    # innermost first; dropped until none is left
_NONE = re.compile(r"^[\s`*_:;,.·—–-]*none\b", re.IGNORECASE)
# [BUG-ROW-HEAD-ONLY-1] what may stand before an ID on the line that names it as its own row
_HEAD_PREFIX = re.compile(r"^[\s\-*|>`_—–:]*(?:(?:NEW|WIDEN(?:ED)?|CLOSED|FIXED|REOPENED|RECONFIRMED|ref|NOTE)\b"
                          r"[\s\-*|>`_—–:]*)*$")
_STATE_BEFORE = re.compile(r"\b(?:NEW|WIDEN(?:ED)?|CLOSED|FIXED|REOPENED|RECONFIRMED)\b(?:\s*\(P[0-4][^()]*\))?"
                           r"[\s*`_:—–-]*$")
_SEV_AFTER = re.compile(r"^[`*\s]*\(\s*P[0-4]\b")
_CLOSED = re.compile(r"→\s*\**\s*(?:FIXED|CLOSED)\b")
Refused = kanban_write.Refused


def bug_line(brief: Path) -> Optional[str]:
    """The text after `## Bug rows:` (also `## Bug row:` / `## Bug Registry rows:`) in the brief's header window; None
    when there is no such line or the brief cannot be read."""
    try:
        m = _BUG_LINE.search(Path(brief).read_text(encoding="utf-8", errors="replace")[:HEADER_CHARS])
    except OSError:
        return None
    return m.group("text") if m else None


def own_list(text: str) -> str:
    """[BUG-ROWS-OWN-LIST-1] the line's own list: every `(…)` span dropped (innermost first); '' for `none …`."""
    prev = None
    while prev != text:
        prev, text = text, _PAREN.sub(" ", text)
    return "" if _NONE.match(text) else text


def ids_in(text: str) -> list:
    """Every ID of a `## Bug rows:` line's text, in order, once each — the line's own list only."""
    out = []
    for i in _BUG_ID.findall(own_list(text or "")):
        if i not in out:
            out.append(i)
    return out


def bug_ids(brief: Path) -> list:
    """Every Bug Registry ID the brief's `## Bug rows:` line names, in order, once each; [] when none / unreadable."""
    return ids_in(bug_line(brief) or "")


def newest(kdir: Path) -> Optional[tuple]:
    """(N, path) of the highest SCA_Bug_Registry_v1-N.md in `kdir`; None when there is none."""
    found = [(int(m.group(1)), p) for p in kdir.glob(f"{FAMILY}_v1-*.md") for m in [_VERSION.match(p.name)] if m]
    return max(found) if found else None


def _id_rx(bug: str):
    return re.compile(r"(?<![A-Za-z0-9-])%s(?![A-Za-z0-9-])" % re.escape(bug))


def _mentions(lines: list, bug: str) -> list:
    rx = _id_rx(bug)
    return [l for l in lines if rx.search(l)]


def row_head(lines: list, bug: str) -> bool:
    """[BUG-ROW-HEAD-ONLY-1] True when some line names `bug` as its own row: only markup and a state word stand before
    it on that line, or a state word stands right before it, or its own severity `(P0`…`(P4` follows it."""
    rx = _id_rx(bug)
    for line in lines:
        for m in rx.finditer(line):
            before, after = line[:m.start()], line[m.end():]
            if _HEAD_PREFIX.match(before) or _STATE_BEFORE.search(before) or _SEV_AFTER.match(after):
                return True
    return False


def close_edit(bugs: list, sha: str, route: str, by: str, rows: list, said: list) -> Callable[[list, int], tuple]:
    """The edit `(lines, N) -> (new lines, words)` adding one close-out block for the closable `bugs`; rows not in the
    registry or already closed are said in `said` and left; none closable ⇒ Refused."""
    def edit(lines: list, n: int) -> tuple:
        closing = []
        for bug in bugs:
            seen = _mentions(lines, bug)
            if not seen:
                said.append(f"{bug}: not in the registry — left")
            elif not row_head(lines, bug):                              # [BUG-ROW-HEAD-ONLY-1]
                said.append(f"{bug}: named only inside other rows, never a row of its own — left")
            elif _CLOSED.search(seen[0]):
                said.append(f"{bug}: its newest line already says closed — left")
            else:
                closing.append(bug)
        if not closing:
            raise Refused("no Bug row closed — " + "; ".join(said))
        at = datetime.now().strftime("%Y-%m-%d %H:%M")
        kanban = f"; Kanban {', '.join(rows)}" if rows else ""
        block = [f"## v1-{n + 1} — {by} ({at}; scripts/bug_registry_write.py) — rule #15 close-out at {route}'s merge "
                 f"(BUG-AUTO-CLOSE-1): the route passed its gates and merged `{sha[:8]}`; its brief's `## Bug rows:` "
                 f"line names the rows below. Additive; no entry's own text changed — read this block as their state."]
        block += [f"- **{bug} → FIXED** at `{sha[:8]}` (auto-close by {by}; route {route}{kanban}; rule #15 handback "
                  f"read owed)." for bug in closing]
        return lines[:2] + block + [""] + lines[2:], f"{', '.join(closing)} → FIXED at `{sha[:8]}` (route {route})"
    return edit


def bump(edit: Callable[[list, int], tuple], kdir: Path, locks: list, lock_wait_s: float = LOCK_WAIT_S) -> tuple:
    """Run `edit` on the newest registry under the Kanban locks and write v1-(N+1). (new name, words); raises Refused."""
    held = []
    try:
        for p in locks:
            f = kanban_write._take(p, lock_wait_s)
            if f is None:
                raise Refused(f"lock {p} not taken within {lock_wait_s:g}s — nothing written", EXIT_USAGE)
            held.append(f)
        cur = newest(kdir)
        if cur is None:
            raise Refused(f"no {FAMILY}_v1-*.md in {kdir}", EXIT_USAGE)
        n, path = cur
        try:
            lines = path.read_text(encoding="utf-8").split("\n")
        except OSError as e:
            raise Refused(f"{path.name} unreadable: {e}", EXIT_USAGE)
        body, words = edit(lines, n)
        name = f"{FAMILY}_v1-{n + 1}.md"
        new, tmp = kdir / name, kdir / f".{FAMILY}_v1-{n + 1}.tmp"
        if new.exists():
            raise Refused(f"{name} exists already — another writer bumped; nothing written", EXIT_USAGE)
        out = "\n".join(body)
        tmp.write_text(out, encoding="utf-8")
        os.replace(tmp, new)
        if new.read_text(encoding="utf-8") != out:
            raise Refused(f"{name} read back differs from what was written — check it by hand", EXIT_USAGE)
        (kdir / "Old").mkdir(exist_ok=True)
        os.replace(path, kdir / "Old" / path.name)
        return name, words
    finally:
        for f in held:
            f.close()


def close_bugs(bugs: list, sha: str, route: str, by: str, rows: Optional[list] = None,
               config: Optional[Path] = None, lock_wait_s: float = LOCK_WAIT_S) -> tuple:
    """(exit code, one line) — the daemon's and the CLI's close. Never raises."""
    said: list = []
    try:
        name, words = bump(close_edit(list(bugs), sha, route, by, [str(r) for r in rows or []], said),
                           kanban_write.kanban_dir(config), kanban_write.kanban_locks(config), lock_wait_s)
    except Refused as e:
        return e.code, f"not closed — {e}"
    except Exception as e:
        return EXIT_USAGE, f"not closed — {type(e).__name__}: {e}"
    return EXIT_OK, f"closed in {name}: {words}" + (f" ({'; '.join(said)})" if said else "")


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(prog="bug_registry_write.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("close")
    c.add_argument("--bug", action="append", required=True)
    c.add_argument("--sha", required=True)
    c.add_argument("--route", required=True)
    c.add_argument("--by", required=True)
    c.add_argument("--row", action="append", default=[])
    c.add_argument("--kanban-dir")
    c.add_argument("--config", default=str(kanban_write.REPOS_CONFIG))
    c.add_argument("--lock-wait", type=float, default=LOCK_WAIT_S)
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{7,40}", a.sha):
        print(f"bug_registry_write: --sha {a.sha!r} is not a commit sha", file=sys.stderr)
        return EXIT_USAGE
    cfg = Path(a.config)
    kdir = Path(a.kanban_dir) if a.kanban_dir else kanban_write.kanban_dir(cfg)
    said: list = []
    try:
        name, words = bump(close_edit(a.bug, a.sha, a.route, a.by, a.row, said), kdir, kanban_write.kanban_locks(cfg),
                           a.lock_wait)
    except Refused as e:
        print(f"✗ {e}", file=sys.stderr)
        return e.code
    print(f"ok {name}: {words}" + (f" ({'; '.join(said)})" if said else ""))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
