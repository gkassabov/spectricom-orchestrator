#!/usr/bin/env python3
# filename: scripts/kanban_write.py
"""[KANBAN-MINT-LINT-1] + [KANBAN-AUTO-CLOSE-1] The repo's one Kanban writer: mint READY rows, close merged rows.

Why (George 2026-12-09 19:18 ET "Yes to P1–P5", retro S7-CORE-77 P5): every session wrote its own minter
(~/_eos/<session>/kanban-mint.py, mint3.py …) and none called the row lint 1354 landed (scripts/kanban_row.py, L-749:
two failed mints); merged routes' rows stayed READY until a close-out by hand (L-758: 10+ owed at the 12-09 EOS).

Every write is one copy-forward bump of the newest `SCP_Kanban_v0-N.md` in the Kanban dir: under the Kanban locks (taken
in order, each within --lock-wait seconds, else nothing is written), the newest version is read, edited in memory, every
row written is linted by kanban_row.lint_row against the board's own header, `v0-(N+1)` is written through a temp file
and an atomic replace, read back, and the predecessor moves to `Old/`. A change block line goes under the title (the
two first lines stay as they are). Every other row is untouched.

  python3 scripts/kanban_write.py mint --row-file F [--row-file F …] --by "<who>" [--expect N]
      each file holds one row whose first cell is NEW (`| NEW | `NAME` (…) | … | READY (…) | … |`); the rows get the
      numbers after the board's highest, in order (--expect: the first must be N). State must start READY (rule #10).
  python3 scripts/kanban_write.py mint --state backlog --row-file F [--row-file F …] --by "<who>" [--expect N]
      [KANBAN-BACKLOG-MINT-1] the same, for backlog rows: each State must start with lower-case `backlog` (never
      READY); prefire A1 and the auto-close never read such a row as fire-able or closable.
  python3 scripts/kanban_write.py close --row N [--row N …] --sha SHA --route STEM --by "<who>"
      State of each READY row → "merged `<sha8>` (auto-close <time> by <who>; route <stem>; …) · was READY" — lower
      case (kanban_row refuses upper-case MERGED in State; prefire A1 reads any State not starting READY as not READY).
      [KANBAN-BACKLOG-LINK-CLOSE-1] a closed row whose Item says "closes backlog row N" (or "closes backlog rows N, M")
      also closes backlog row N once every row on the board saying it closes N reads merged; else N is left and said.
      KANBAN_BACKLOG_LINK_CLOSE=off skips it.
  python3 scripts/kanban_write.py close-backlog --row N [--row N …] --via-row M [--via-row M …] --by "<who>"
      [KANBAN-CLOSE-BACKLOG-1] State of each backlog row → "done via row(s) M (merged `<sha8>`; close <time> by <who>)
      · was backlog". Every via row must already read merged `<sha>` on the board, else nothing is written (rule #1).
  common: [--kanban-dir D] [--config config/repos.yaml] [--lock-wait S]

[KANBAN-WRITE-ESCAPE-1] S7-CORE-85 Lane ORCH4 (dream DR-2026-12-15-4; George 2026-12-16 09:42 ET "agree with the rest of
the recs"; L-677 broken again: the 12-14 EOS mint was refused 3x for a `|` in leg summaries). `mint` escapes instead of
refusing: inside a row's cells a `|` that is not a cell separator becomes `\\|` and a line break becomes `<br>` (the
file may span lines), and one `escaped N` line says how many. Only text it cannot escape is refused: a ` | ` (spaced
pipe) inside a cell cannot be told from a separator, so a row with more cells than the board's header is refused with
the count, as is a file holding more than one `| NEW |` row. kanban_row's lint and prefire's Kanban reader treat `\\|`
as a character of the cell, never a separator. KANBAN_ESCAPE=off: today's refusals.
[KANBAN-QUIET-WAIT-1] S7-CORE-92 Lane OE6 (rule #10, D-S7CORE56-27 (4); route 000000mb1 refused at its fire 2026-12-21
20:24, 6 s after a lane's backlog mint). `mint` and `close-backlog` on the board the daemon reads (kanban_dir of this
repo's config) first wait, before any lock is taken, while a route was enqueued or fired in the last 60 s or a queued
route is about to fire: at most QUIET_MAX_S, said in one line; still busy then ⇒ it writes, said (prefire A1 reads a
moving board again, BOARD-READ-RETRY-1). `close` and close_rows (the daemon's auto-close) never wait. State that cannot
be read ⇒ no wait, said. KANBAN_QUIET_WAIT=off: no wait.
Config (config/repos.yaml): `kanban_dir` (as prefire), `kanban_locks` (a list of lock files; default the two session
locks every session minter takes: ~/_eos/s7core63/kanban.lock, ~/_eos/s7core59/canon.lock).
Exit: 0 written · 1 refused (a lint problem, a State not READY, a row missing, --expect wrong — nothing written) ·
2 usage, unreadable board, a lock not taken in time, or the next version already exists (nothing written).
"""

import argparse
import fcntl
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import yaml

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import kanban_row  # noqa: E402

ROOT = HERE.parent
REPOS_CONFIG = ROOT / "config" / "repos.yaml"
KANBAN_DIR_DEFAULT = Path("/mnt/c/Users/gkass/OneDrive/Documents/Spectricom")
LOCKS_DEFAULT = (str(Path.home() / "_eos" / "s7core63" / "kanban.lock"),
                 str(Path.home() / "_eos" / "s7core59" / "canon.lock"))
FAMILY = "SCP_Kanban"
LOCK_WAIT_S = 120
EXIT_OK, EXIT_REFUSED, EXIT_USAGE = 0, 1, 2
_VERSION = re.compile(rf"^{FAMILY}_v0-(\d+)\.md$")
_ROW = re.compile(r"^\| (\d{3,5}) \|")
_NEW_ROW = re.compile(r"^\| NEW \| ")
ESCAPE_VAR = "KANBAN_ESCAPE"                 # [KANBAN-WRITE-ESCAPE-1] `off` ⇒ no escaping (today's refusals)
_RAW_PIPE = re.compile(r"(?<!\\)\|")
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_TALLY = r"\d+ (?:passed|failed|skipped|todo|errors?|expected fail|xfailed|xpassed|warnings?)"
_TALLY_END = re.compile(_TALLY + r"\W*$")          # vitest's "Tests  5 passed | 1 skipped (6)" (12-14 EOS, F9)
_TALLY_START = re.compile(r"^\W*" + _TALLY)


def escape_on() -> bool:
    return os.environ.get(ESCAPE_VAR, "").strip().lower() != "off"


def escape_row(raw: str, cells: int) -> tuple:
    """[KANBAN-WRITE-ESCAPE-1] (row, escaped count, None) — line breaks → `<br>`, a `|` inside a cell → `\\|`; or
    (raw, 0, why) when it cannot be escaped: a ` | ` inside a cell makes more cells than the board's `cells`."""
    raw = raw.strip("\r\n")
    row, n = _LINE_BREAK.subn("<br>", raw)
    if not (row.startswith("| ") and row.endswith(" |")):
        return row, n, None                  # the lint says what is wrong with the frame
    parts = row[2:-2].split(" | ")
    i = 0
    while len(parts) > cells and i < len(parts) - 1:          # a runner's tally ("5 passed | 1 skipped") is one cell
        if _TALLY_END.search(parts[i]) and _TALLY_START.match(parts[i + 1]):
            parts[i:i + 2] = [parts[i] + " \\| " + parts[i + 1]]
            n += 1
            continue
        i += 1
    if len(parts) > cells:
        return raw, 0, (f"{len(parts)} cells, the board has {cells}: {len(parts) - cells} ' | ' inside a cell cannot "
                        f"be told from a separator — write it `\\|` or without the spaces (unescapable)")
    out = []
    for p in parts:
        p, k = _RAW_PIPE.subn(r"\\|", p)
        out.append(p)
        n += k
    return "| " + " | ".join(out) + " |", n, None


class Refused(Exception):
    """Nothing written; `code` is the exit code."""

    def __init__(self, words: str, code: int = EXIT_REFUSED):
        super().__init__(words)
        self.code = code


def _config(config: Optional[Path]) -> dict:
    try:
        return yaml.safe_load(Path(config or REPOS_CONFIG).read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def kanban_dir(config: Optional[Path] = None) -> Path:
    named = _config(config).get("kanban_dir")
    return Path(named) if named else KANBAN_DIR_DEFAULT


def kanban_locks(config: Optional[Path] = None) -> list:
    named = _config(config).get("kanban_locks")
    if isinstance(named, list) and named and all(isinstance(p, str) and p.strip() for p in named):
        return [os.path.expanduser(p) for p in named]
    return list(LOCKS_DEFAULT)


def newest(kdir: Path) -> Optional[tuple[int, Path]]:
    """(N, path) of the highest SCP_Kanban_v0-N.md in `kdir`; None when there is none."""
    found = [(int(m.group(1)), p) for p in kdir.glob(f"{FAMILY}_v0-*.md") for m in [_VERSION.match(p.name)] if m]
    return max(found) if found else None


def _take(path: str, wait_s: float):
    """An open file holding an exclusive flock on `path` (flock(1)-compatible), or None when not taken in time."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a")
    end = time.monotonic() + max(0.0, wait_s)
    while True:
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except OSError:
            if time.monotonic() >= end:
                f.close()
                return None
            time.sleep(0.2)


def bump(edit: Callable[[list], tuple], by: str, kdir: Path, locks: list,
         lock_wait_s: float = LOCK_WAIT_S) -> tuple[str, str]:
    """Run `edit(lines) -> (new body lines, change words)` on the newest version under the locks and write v0-(N+1).
    Returns (the new file's name, the change words). Raises Refused (nothing written)."""
    held = []
    try:
        for p in locks:
            f = _take(p, lock_wait_s)
            if f is None:
                raise Refused(f"lock {p} not taken within {lock_wait_s:g}s — nothing written", EXIT_USAGE)
            held.append(f)
        cur = newest(kdir)
        if cur is None:
            raise Refused(f"no {FAMILY}_v0-*.md in {kdir}", EXIT_USAGE)
        n, path = cur
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            raise Refused(f"{path.name} unreadable: {e}", EXIT_USAGE)
        lines = text.split("\n")
        body, words = edit(lines)
        name = f"{FAMILY}_v0-{n + 1}.md"
        new, tmp = kdir / name, kdir / f".{FAMILY}_v0-{n + 1}.tmp"
        if new.exists():
            raise Refused(f"{name} exists already — another writer bumped; nothing written", EXIT_USAGE)
        block = (f"## v0-{n + 1} — {by} ({datetime.now().strftime('%Y-%m-%d %H:%M')}; scripts/kanban_write.py under "
                 f"{len(locks)} Kanban lock(s)) — {words} Every other row untouched.")
        out = "\n".join(body[:2] + [block, ""] + body[2:])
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


QUIET_VAR = "KANBAN_QUIET_WAIT"              # [KANBAN-QUIET-WAIT-1]
QUIET_GAP_S, QUIET_MAX_S, QUIET_STEP_S = 60, 150, 5


def quiet_need(env, orch: Path) -> tuple:
    """(seconds until the board may be written, why) — the finisher's own reading of rule #10, plus a queued route the
    daemon is about to fire (nothing running, nothing it waits for). (0, '') when quiet."""
    import finish_route
    st = env.status(orch)
    if not st:
        raise ValueError("queue_daemon.py status gave nothing")
    enq, fire = finish_route.last_activity(env, orch)
    now = env.now()
    left = max((enq + QUIET_GAP_S - now, "a route was enqueued %d s ago" % (now - enq)),
               (fire + QUIET_GAP_S - now, "a route was fired %d s ago" % (now - fire)))
    if left[0] > 0:
        return left
    ready = int(st.get("queue_count") or 0) - len(st.get("depends_waiting") or {})
    if st.get("daemon_status") == "running" and not st.get("current_batch") and not st.get("waiting") and ready > 0:
        return QUIET_STEP_S, "a queued route is about to fire"
    return 0, ""


def wait_quiet(kdir: Path, env=None, orch: Path = ROOT, say: Callable = lambda s: print(s, file=sys.stderr, flush=True)
               ) -> float:
    """Wait (bounded) until the board may be written; the seconds waited. Never raises, never refuses."""
    waited = 0.0
    try:
        if os.path.realpath(kdir) != os.path.realpath(kanban_dir(orch / "config" / "repos.yaml")):
            return waited                                # not the board the daemon reads (a test's, a copy)
        if os.environ.get(QUIET_VAR, "").strip().lower() == "off":
            say(f"quiet window: off ({QUIET_VAR}=off), said")
            return waited
        if env is None:
            import finish_route
            env = finish_route.Env()
        while True:
            need, why = quiet_need(env, orch)
            if need <= 0:
                return waited
            if waited >= QUIET_MAX_S:
                say(f"quiet window: still busy after {waited:.0f} s ({why}) — writing; prefire A1 reads a moving board again")
                return waited
            if not waited:
                say(f"quiet window: {why} — waiting at most {QUIET_MAX_S} s before the board is written (rule #10)")
            s = max(1.0, min(need, QUIET_STEP_S, QUIET_MAX_S - waited))
            env.sleep(s)
            waited += s
    except Exception as e:
        say(f"quiet window: not measured ({type(e).__name__}: {str(e)[:100]}) — writing as before")
        return waited


def _cells_of(lines: list) -> int:
    n = kanban_row.header_cells("\n".join(lines))
    if n is None:
        raise Refused("the board has no '| # | …' header line", EXIT_USAGE)
    return n


# [KANBAN-BACKLOG-MINT-1] the state a mint writes. READY (the default, rule #10) or backlog: a candidate row George
# approved to the backlog (e.g. G-1's QUEUE-DEPTH-2 / RESTART-RESUME / LANE-CLAIM-VERIFY / STEM-TIER-ORDER, which
# `mint` refused as "State does not start READY" and so stayed in a lane's notes). A backlog row's State starts with
# the lower-case word `backlog` (rule #10: other states lower case; kanban_row refuses upper-case MERGED etc.), never
# READY — prefire A1 and the daemon's auto-close (close_edit) read only a State that starts READY, so a backlog row is
# never fired or closed. Same bump, same locks, same lint; one state per call.
MINT_STATES = {"READY": re.compile(r"^\W*READY\b"), "backlog": re.compile(r"^\W*backlog\b")}
MINT_WHY = {"READY": "rule #10: a row is minted READY",
            "backlog": "--state backlog: a backlog row is minted lower-case 'backlog', never READY"}


def mint_edit(rows: list, expect: Optional[int] = None, state: str = "READY",
              escaped: Optional[list] = None) -> Callable[[list], tuple]:
    """The edit that appends `rows` (each `| NEW | … |`) after the board's highest row, numbered in order. `state`:
    READY (default) or backlog — every row's State must start with that word (KANBAN-BACKLOG-MINT-1)."""
    if state not in MINT_STATES:
        raise Refused(f"--state {state!r}: one of {', '.join(MINT_STATES)}", EXIT_USAGE)
    starts = MINT_STATES[state]

    def edit(lines: list) -> tuple:
        cells = _cells_of(lines)
        ids = [int(m.group(1)) for l in lines for m in [_ROW.match(l)] if m]
        if not ids:
            raise Refused("the board has no numbered row")
        top = max(ids)
        if expect is not None and top + 1 != expect:
            raise Refused(f"--expect {expect}, but the next row is {top + 1} (the board's highest is {top})")
        made, problems, esc = [], [], 0
        for k, raw in enumerate(rows, 1):
            raw = raw.strip("\n")
            if not _NEW_ROW.match(raw):
                problems.append(f"row {k}: does not start with '| NEW | '")
                continue
            row = f"| {top + k} | " + raw[len("| NEW | "):]
            if escape_on():                                  # [KANBAN-WRITE-ESCAPE-1]
                row, n, why = escape_row(row, cells)
                if why:
                    problems.append(f"row {top + k}: {why}")
                    continue
                esc += n
            problems += [f"row {top + k}: {p}" for p in kanban_row.lint_row(row, cells)]
            cell = kanban_row.split_cells(row)[kanban_row.STATE_COL - 1] if row.endswith(" |") else ""
            if not starts.match(cell):
                problems.append(f"row {top + k}: State does not start {state} ({MINT_WHY[state]})")
            made.append(row)
        if problems:
            raise Refused("; ".join(problems))
        last = max(i for i, l in enumerate(lines) if l.startswith(f"| {top} |"))
        nums = ", ".join(str(top + k) for k in range(1, len(made) + 1))
        if escaped is not None:
            escaped.append(esc)
        return lines[:last + 1] + made + lines[last + 1:], f"row(s) {nums} minted {state} after the highest row ({top}, read under the lock), each linted by scripts/kanban_row.py ({cells} cells)." + (f" Escaped {esc} character(s) in cells (`|` → `\\|`, line break → `<br>`; KANBAN-WRITE-ESCAPE-1)." if esc else "")
    return edit


def close_state(sha: str, route: str, by: str, at: datetime) -> str:
    # no other capitalised word: prefire A1 names a non-READY State by its first one (_state_word)
    return (f"merged `{sha[:8]}` (auto-close {at.strftime('%Y-%m-%d %H:%M')} by {by}; route {route}; its log says "
            f"merged; rule #15 handback read owed) · was READY")


def close_edit(rows: list, sha: str, route: str, by: str, said: list) -> Callable[[list], tuple]:
    """The edit that sets each READY row's State to close_state; rows not READY or missing are said in `said` and
    left; none closable ⇒ Refused."""
    def edit(lines: list) -> tuple:
        cells = _cells_of(lines)
        state = close_state(sha, route, by, datetime.now())
        out, closed = list(lines), []
        for row in rows:
            at = [i for i, l in enumerate(out) if l.startswith(f"| {row} |")]
            if not at:
                said.append(f"row {row}: not on the board — left")
                continue
            done = False
            for i in at:
                c = kanban_row.split_cells(out[i]) if out[i].endswith(" |") else []
                if len(c) != cells or not re.match(r"^\W*READY\b", c[kanban_row.STATE_COL - 1]):
                    said.append(f"row {row}: State is not READY ({(c[kanban_row.STATE_COL - 1] if len(c) >= kanban_row.STATE_COL else '?')[:40]}…) — left")
                    continue
                c[kanban_row.STATE_COL - 1] = state
                new = "| " + " | ".join(c) + " |"
                problems = kanban_row.lint_row(new, cells)
                if problems:
                    said.append(f"row {row}: the closed row would not lint ({problems[0]}) — left")
                    continue
                out[i], done = new, True
            if done:
                closed.append(str(row))
        if not closed:
            raise Refused("no row closed — " + "; ".join(said))
        words = f"row(s) {', '.join(closed)} READY → merged `{sha[:8]}` (route {route}), each linted by scripts/kanban_row.py."
        if not link_close_off():                                         # [KANBAN-BACKLOG-LINK-CLOSE-1]
            out, linked = link_close(out, cells, closed, by, said, datetime.now())
            if linked:
                words += f" Backlog row(s) {', '.join(linked)} → done via the rows that close them (KANBAN-BACKLOG-LINK-CLOSE-1)."
        return out, words
    return edit


def close_rows(rows: list, sha: str, route: str, by: str, config: Optional[Path] = None,
               lock_wait_s: float = LOCK_WAIT_S) -> tuple[int, str]:
    """(exit code, one line) — the daemon's and the CLI's close. Never raises."""
    said: list = []
    try:
        name, _ = bump(close_edit([str(r) for r in rows], sha, route, by, said), by, kanban_dir(config),
                       kanban_locks(config), lock_wait_s)
    except Refused as e:
        return e.code, f"not closed — {e}"
    except Exception as e:
        return EXIT_USAGE, f"not closed — {type(e).__name__}: {e}"
    return EXIT_OK, f"closed in {name}: row(s) {', '.join(map(str, rows))} → merged `{sha[:8]}`" + (
        f" ({'; '.join(said)})" if said else "")


# [KANBAN-CLOSE-BACKLOG-1] (L-795, S7-CORE-81): `close` closes READY rows only, so a backlog row whose work merged under
# minted READY rows (1458 ← 1479, 1459 ← 1480, 1490–1498 ← 1502–1511) stayed open until an EOS status block by hand.
# `close-backlog` closes a backlog row through the row(s) it was done by; each must already read merged `<sha>` on the
# board (the auto-close writes that from the route's merge), so the close cites the board, never a fresh claim.
# [KANBAN-BACKLOG-LINK-CLOSE-1]: the same close, automatic — a row closed by `close` (the daemon's auto-close or the
# CLI) whose Item says "closes backlog row N" also closes backlog row N, once every row naming it so reads merged.
# Only "closes backlog row" links: "authors backlog row N" (1501 authored half of 1489) never closes anything.
_BACKLOG = re.compile(r"^\W*backlog\b")
_MERGED = re.compile(r"^\W*merged\s+`([0-9a-f]{7,40})`")
_CLOSES_LINK = re.compile(r"\bcloses backlog rows? (\d{3,5}(?:(?:\s*,\s*|\s+and\s+)\d{3,5})*)")
LINK_CLOSE_ENV = "KANBAN_BACKLOG_LINK_CLOSE"


def link_close_off(env=None) -> bool:
    return "".join(str((os.environ if env is None else env).get(LINK_CLOSE_ENV, "")).split()).lower() == "off"


def link_targets(item: str) -> list:
    """The backlog row numbers an Item cell says it closes ("closes backlog row 1489", "closes backlog rows 1490, 1491
    and 1492"), in order, once each."""
    out: list = []
    for m in _CLOSES_LINK.finditer(item):
        for n in re.findall(r"\d{3,5}", m.group(1)):
            if n not in out:
                out.append(n)
    return out


def backlog_done_state(via: list, by: str, at: datetime, auto: bool = False) -> str:
    """`via`: [(row, sha)] — the rows the backlog row was done by, each merged on the board."""
    rows = ", ".join(str(r) for r, _ in via)
    shas = ", ".join(f"`{s[:8]}`" for _, s in via)
    return (f"done via row(s) {rows} (merged {shas}; {'auto-close' if auto else 'close'} "
            f"{at.strftime('%Y-%m-%d %H:%M')} by {by}) · was backlog")


def _row_cells(line: str, cells: int) -> Optional[list]:
    c = kanban_row.split_cells(line) if line.endswith(" |") else []
    return c if len(c) == cells else None


def _set_backlog_done(out: list, cells: int, row: str, state: str, said: list) -> bool:
    """Set backlog row `row`'s State to `state` in `out`; False (said) when it is missing, not backlog or would not lint."""
    at = [i for i, l in enumerate(out) if l.startswith(f"| {row} |")]
    if not at:
        said.append(f"row {row}: not on the board — left")
        return False
    done = False
    for i in at:
        c = _row_cells(out[i], cells)
        st = c[kanban_row.STATE_COL - 1] if c else "?"
        if c is None or not _BACKLOG.match(st):
            said.append(f"row {row}: State is not backlog ({st[:40]}…) — left")
            continue
        c[kanban_row.STATE_COL - 1] = state
        new = "| " + " | ".join(c) + " |"
        problems = kanban_row.lint_row(new, cells)
        if problems:
            said.append(f"row {row}: the closed row would not lint ({problems[0]}) — left")
            continue
        out[i], done = new, True
    return done


def link_close(lines: list, cells: int, closed: list, by: str, said: list, at: datetime) -> tuple:
    """(lines, [backlog rows set done]) — every backlog row a just-closed row says it closes, once all its closers read
    merged on the board; the others are said and left."""
    out = list(lines)
    wanted: list = []
    for r in closed:
        for i, l in enumerate(out):
            if l.startswith(f"| {r} |"):
                c = _row_cells(l, cells)
                for n in (link_targets(c[1]) if c else []):
                    if n not in wanted:
                        wanted.append(n)
    done: list = []
    for n in wanted:
        closers = []
        for l in out:
            m = _ROW.match(l)
            c = _row_cells(l, cells) if m and m.group(1) != n else None
            if c and n in link_targets(c[1]):
                closers.append((m.group(1), c[kanban_row.STATE_COL - 1]))
        open_ = [r for r, st in closers if not _MERGED.match(st)]
        if open_:
            said.append(f"backlog row {n}: row(s) {', '.join(open_)} that close it are not merged yet — left")
            continue
        via = [(r, _MERGED.match(st).group(1)) for r, st in closers]
        if _set_backlog_done(out, cells, n, backlog_done_state(via, by, at, auto=True), said):
            done.append(n)
    return out, done


def close_backlog_edit(rows: list, via: list, by: str, said: list) -> Callable[[list], tuple]:
    """The edit that sets each backlog row in `rows` done via the rows in `via` (each must read merged `<sha>`)."""
    def edit(lines: list) -> tuple:
        cells = _cells_of(lines)
        merged = []
        for v in via:
            at = [l for l in lines if l.startswith(f"| {v} |")]
            c = _row_cells(at[0], cells) if at else None
            m = _MERGED.match(c[kanban_row.STATE_COL - 1]) if c else None
            if not m:
                st = (c[kanban_row.STATE_COL - 1] if c else "not on the board")[:40]
                raise Refused(f"via row {v}: not merged on the board ({st}…) — a backlog row closes only through rows "
                              f"whose State reads merged `<sha>` (rule #1; KANBAN-CLOSE-BACKLOG-1)")
            merged.append((str(v), m.group(1)))
            for r in rows:
                if not re.search(rf"\b{re.escape(str(r))}\b", c[1]):
                    said.append(f"note: via row {v}'s Item does not name row {r}")
        state = backlog_done_state(merged, by, datetime.now())
        out, closed = list(lines), []
        for row in rows:
            if _set_backlog_done(out, cells, str(row), state, said):
                closed.append(str(row))
        if not closed:
            raise Refused("no backlog row closed — " + "; ".join(said))
        return out, (f"backlog row(s) {', '.join(closed)} → done via row(s) {', '.join(v for v, _ in merged)} "
                     f"(KANBAN-CLOSE-BACKLOG-1), each linted by scripts/kanban_row.py.")
    return edit


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(prog="kanban_write.py", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("mint", "close", "close-backlog"):
        p = sub.add_parser(name)
        p.add_argument("--by", required=True, help="who writes (the change block names it)")
        p.add_argument("--kanban-dir")
        p.add_argument("--config", default=str(REPOS_CONFIG))
        p.add_argument("--lock-wait", type=float, default=LOCK_WAIT_S)
    sub.choices["mint"].add_argument("--row-file", action="append", required=True)
    sub.choices["mint"].add_argument("--expect", type=int)
    sub.choices["mint"].add_argument("--state", choices=sorted(MINT_STATES), default="READY",
                                     help="READY (default) or backlog (KANBAN-BACKLOG-MINT-1)")
    c = sub.choices["close"]
    c.add_argument("--row", action="append", required=True)
    c.add_argument("--sha", required=True)
    c.add_argument("--route", required=True)
    cb = sub.choices["close-backlog"]
    cb.add_argument("--row", action="append", required=True)
    cb.add_argument("--via-row", action="append", required=True)
    a = ap.parse_args(argv)
    cfg = Path(a.config)
    kdir = Path(a.kanban_dir) if a.kanban_dir else kanban_dir(cfg)
    if a.cmd == "close-backlog":                                         # [KANBAN-CLOSE-BACKLOG-1]
        said: list = []
        wait_quiet(kdir)                                                 # [KANBAN-QUIET-WAIT-1]
        try:
            name, words = bump(close_backlog_edit(a.row, a.via_row, a.by, said), a.by, kdir, kanban_locks(cfg),
                               a.lock_wait)
        except Refused as e:
            print(f"✗ {e}", file=sys.stderr)
            return e.code
        print(f"ok {name}: {words}" + (f" ({'; '.join(said)})" if said else ""))
        return EXIT_OK
    if a.cmd == "close":
        if not re.fullmatch(r"[0-9a-f]{7,40}", a.sha):
            print(f"kanban_write: --sha {a.sha!r} is not a commit sha", file=sys.stderr)
            return EXIT_USAGE
        said: list = []
        try:
            name, _ = bump(close_edit(a.row, a.sha, a.route, a.by, said), a.by, kdir, kanban_locks(cfg), a.lock_wait)
        except Refused as e:
            print(f"✗ {e}", file=sys.stderr)
            return e.code
        print(f"ok {name}: row(s) {', '.join(a.row)} → merged `{a.sha[:8]}`" + (f" ({'; '.join(said)})" if said else ""))
        return EXIT_OK
    try:
        rows = [Path(f).read_text(encoding="utf-8").strip("\r\n") for f in a.row_file]
    except OSError as e:
        print(f"kanban_write: cannot read a row file: {e}", file=sys.stderr)
        return EXIT_USAGE
    if not escape_on() and any("\n" in r for r in rows):
        print("✗ a row file holds more than one line — one row per file", file=sys.stderr)
        return EXIT_REFUSED
    two = [f for f, r in zip(a.row_file, rows) if len(re.findall(r"(?m)^\| NEW \| ", r)) > 1]
    if two:                                                  # [KANBAN-WRITE-ESCAPE-1] unescapable: two rows
        print(f"✗ {two[0]} holds more than one '| NEW |' row — one row per file", file=sys.stderr)
        return EXIT_REFUSED
    escaped: list = []
    wait_quiet(kdir)                                         # [KANBAN-QUIET-WAIT-1]
    try:
        name, words = bump(mint_edit(rows, a.expect, a.state, escaped), a.by, kdir, kanban_locks(cfg), a.lock_wait)
    except Refused as e:
        print(f"✗ {e}", file=sys.stderr)
        return e.code
    if escaped and escaped[-1]:
        print(f"escaped {escaped[-1]}")
    print(f"ok {name}: {words}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
