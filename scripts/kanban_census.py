#!/usr/bin/env python3
# filename: scripts/kanban_census.py
"""[KANBAN-CENSUS-1] What on the Kanban can be authored or enqueued now, and the next row to take — read-only.

Why (L-800; D-S7CORE82-02 ENGRAVED, George 2026-12-13 06:34 / 06:36 ET "I DONT NEED TO REMIND YOU all the time that you
must author brief bundled and feed the queue"): at 06:2x Gemma reported the remaining work as waiting on George while
four bundles were authorable, and the queue sat empty ~1 h 20 m. The census was a hand grep of a 2.4 MB board; this is
the one reader, and ask_lint's pool check (ASK-LINT-POOL-BLOCKED-1) names it.

  python3 scripts/kanban_census.py [--repo R] [--tier T] [--from-row N] [--json] [--quiet]
                                   [--kanban-dir D] [--queue-dir Q] [--config C]

Rows read: every numbered row whose State starts READY or backlog (any case). Each gets one class:
  queued    READY, its brief file is in the live queue
  parked    READY, its brief file is under queue/held/ (any folder)
  closable  READY, its brief file is in queue/done/ and canon_assert.route_merged finds its route on the repo's merge
            target — the auto-close missed it: the line names the commit and the exact `kanban_write.py close`
            (KANBAN-CENSUS-CLOSABLE-1; read-only, it closes nothing; --no-merge-check skips the git read)
  fired     READY, its brief file is in queue/done/ or queue/failed/ — the board is not closed: read the route's log
  enqueue   READY, its brief file is nowhere in the queue — enqueue it (prefire --enqueue) or say why not
  hold      backlog whose State says hold / waits on George / George's step, or whose Item names an owner step, or
            whose State, Item or Brief says George ruling / Dr K confirms / pre-patient-#1 / design first —
            named, never counted as authorable
  authored  backlog that a row "authors" or "closes" (each such row listed with its State's first word)
  author    backlog that no row authors or closes and is not on hold — author it
The last line names the next row to take — class enqueue, then author — by tier (SAFETY > L > ORCH > PP > S > O >
rest; the tier is read from the Item: "ORCH tier"), then row number; or says the board holds nothing to author or
enqueue. Exit 0 (it never writes anything), 2 when the board cannot be read.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import kanban_row  # noqa: E402
import yaml  # noqa: E402
import kanban_write  # noqa: E402

ROOT = HERE.parent
QUEUE_DIR_DEFAULT = ROOT / "queue"
EXIT_OK, EXIT_UNREADABLE = 0, 2
TIERS = ("SAFETY", "L", "ORCH", "PP", "S", "O")
CLASSES = ("enqueue", "author", "queued", "parked", "closable", "fired", "authored", "hold")
_ROW = re.compile(r"^\| (\d{3,5}) \|")
_READY = re.compile(r"^\W*READY\b")
_BACKLOG = re.compile(r"^\W*backlog\b", re.IGNORECASE)
_HOLD = re.compile(r"\bhold\b|\bwaits? on George\b|\bGeorge's (?:step|go|call)\b", re.IGNORECASE)
_OWNER = re.compile(r"\bowner step\b|\bGeorge's (?:step|named go)\b", re.IGNORECASE)
# [KANBAN-CENSUS-HOLD-WORDS-1] (S7-CORE-83 Lane B 2026-12-13; L-800): v0-2150 rows 149 "`BACKLOG` — **George ruling**",
# 151 "pre-patient-#1 … design first" and 170 "**Dr K confirms the wording at her review first**" read as "author" and
# row 149 was named next — each waits on George, Dr K or the pre-patient-#1 gate. These words in the State, the Item or
# the Brief cell make a backlog row "hold".
_HOLD_MORE = re.compile(r"\bGeorge(?:'s)? ruling\b|\bDr\.? K (?:confirms|rules|rulings?|review|wording|first)\b|"
                        r"\bpre-patient(?:-#?1)?\b|\bdesign first\b", re.IGNORECASE)
_ID = re.compile(r"`([A-Z0-9][A-Z0-9-]+)`")
_TIER = re.compile(r"\b(SAFETY|L|ORCH|PP|S|O) tier\b")
_REPO = re.compile(r"\brepo `?([a-z][a-z-]+)`?")
_BRIEF = re.compile(r"([\w.-]+\.md)\b")
_BRIEF_IN_ITEM = re.compile(r"\bbrief file ([\w.-]+?)(?:\.md)?(?=[;,)\s]|$)")
_AUTHORS = re.compile(r"\b(?:authors (?:the rest of |part of )?|closes )backlog rows? "
                      r"(\d{3,5}(?:(?:\s*,\s*|\s+and\s+)\d{3,5})*)")


def _rank(tier: Optional[str]) -> int:
    return TIERS.index(tier) if tier in TIERS else len(TIERS)


def _brief_name(brief_cell: str, item: str) -> Optional[str]:
    found = _BRIEF.findall(brief_cell)
    if found:
        return found[-1]
    m = _BRIEF_IN_ITEM.search(item)
    return f"{m.group(1)}.md" if m else None


def _where(name: Optional[str], qdir: Path) -> str:
    if not name:
        return "enqueue"
    if (qdir / name).is_file():
        return "queued"
    held = qdir / "held"
    if held.is_dir() and any(p.name == name for p in held.rglob(name)):
        return "parked"
    if (qdir / "done" / name).is_file() or (qdir / "failed" / name).is_file():
        return "fired"
    return "enqueue"


def merged_commit(name: str, repo: Optional[str], config: Path) -> Optional[str]:
    """[KANBAN-CENSUS-CLOSABLE-1] The commit canon_assert.route_merged names for `name`'s route on `repo`, or None
    (no repo, not in config/repos.yaml, not merged, git unreadable). Read-only."""
    if not repo:
        return None
    try:
        r = ((yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {}).get(repo) or {}
        if not r.get("project_dir"):
            return None
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import canon_assert
        landed = canon_assert.route_merged(canon_assert.QueueRepo(
            name=repo, path=Path(r["project_dir"]), merge_target=r.get("merge_target", "main"),
            branch_prefix=r.get("branch_prefix", "orch")), name)
        return landed[0] if landed else None
    except Exception:
        return None


def census(lines: list, qdir: Path, repo: Optional[str] = None, tier: Optional[str] = None,
           from_row: int = 0, merged=None) -> list[dict]:
    """One dict per READY / backlog row: row, id, tier, repo, cls, brief, state, by (the rows authoring a backlog row),
    sha (a closable row's merge commit). `merged(name, repo)` → sha or None; None skips the closable check."""
    cells = kanban_row.header_cells("\n".join(lines))
    if cells is None:
        raise ValueError("the board has no '| # | …' header line")
    rows: list[tuple[str, list]] = []
    for l in lines:
        m = _ROW.match(l)
        c = kanban_row.split_cells(l) if m and l.endswith(" |") else []
        if m and len(c) == cells:
            rows.append((m.group(1), c))
    authored: dict = {}
    for num, c in rows:
        for m in _AUTHORS.finditer(c[1]):
            for n in re.findall(r"\d{3,5}", m.group(1)):
                st = c[kanban_row.STATE_COL - 1]
                word = (re.findall(r"[A-Za-z]+", st) or ["?"])[0]
                authored.setdefault(n, []).append(f"{num} {word}")
    out = []
    for num, c in rows:
        if int(num) < from_row:
            continue
        st = c[kanban_row.STATE_COL - 1]
        item = c[1]
        idm, tm, rm = _ID.search(item), _TIER.search(item), _REPO.search(item)
        rec = {"row": int(num), "id": idm.group(1) if idm else "?", "tier": tm.group(1) if tm else None,
               "repo": rm.group(1) if rm else None, "state": st[:120], "brief": None, "by": [], "sha": None}
        if _READY.match(st):
            rec["brief"] = _brief_name(c[3] if len(c) > 3 else "", item)
            rec["cls"] = _where(rec["brief"], qdir)
            if rec["cls"] == "fired" and merged and (qdir / "done" / rec["brief"]).is_file():
                rec["sha"] = merged(rec["brief"], rec["repo"])
                if rec["sha"]:
                    rec["cls"] = "closable"
        elif _BACKLOG.match(st):
            rec["by"] = authored.get(num, [])
            held = _HOLD.search(st) or _OWNER.search(item) or _HOLD_MORE.search(
                " ".join((st, item, c[3] if len(c) > 3 else "")))
            rec["cls"] = "hold" if held else ("authored" if rec["by"] else "author")
        else:
            continue
        if repo and rec["repo"] != repo:
            continue
        if tier and rec["tier"] != tier:
            continue
        out.append(rec)
    return out


def next_row(recs: list[dict]) -> Optional[dict]:
    for cls in ("enqueue", "author"):
        cand = sorted((r for r in recs if r["cls"] == cls), key=lambda r: (_rank(r["tier"]), r["row"]))
        if cand:
            return cand[0]
    return None


def _line(r: dict) -> str:
    extra = f" — brief {r['brief']}" if r["brief"] else ""
    if r["by"]:
        extra += f" — by row(s) {', '.join(r['by'])}"
    if r.get("sha"):
        extra += (f" — merged `{r['sha'][:8]}`: python3 scripts/kanban_write.py close --by \"<who>\" --row {r['row']} "
                  f"--sha {r['sha']} --route {Path(r['brief']).stem}")
    return f"  {r['row']} `{r['id']}` ({r['tier'] or 'no'} tier, repo {r['repo'] or '?'}){extra}"


def render(recs: list[dict], quiet: bool = False) -> str:
    out = []
    for cls in CLASSES:
        group = [r for r in recs if r["cls"] == cls]
        out.append(f"{cls}: {len(group)}")
        if not quiet:
            out += [_line(r) for r in sorted(group, key=lambda r: (_rank(r["tier"]), r["row"]))]
    nxt = next_row(recs)
    if nxt:
        verb = "enqueue" if nxt["cls"] == "enqueue" else "author"
        out.append(f"next: row {nxt['row']} `{nxt['id']}` ({nxt['tier'] or 'no'} tier, repo {nxt['repo'] or '?'}) — {verb}")
    else:
        out.append("next: none — the board holds nothing to author or enqueue (hold / queued / fired rows are listed "
                   "above; check the Roadmap before saying so)")
    return "\n".join(out)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="kanban_census.py", description=__doc__.split("\n")[0])
    ap.add_argument("--repo")
    ap.add_argument("--tier", choices=TIERS)
    ap.add_argument("--from-row", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="counts and the next row only")
    ap.add_argument("--no-merge-check", action="store_true", help="skip the closable check (no git read)")
    ap.add_argument("--kanban-dir")
    ap.add_argument("--queue-dir", default=str(QUEUE_DIR_DEFAULT))
    ap.add_argument("--config", default=str(kanban_write.REPOS_CONFIG))
    a = ap.parse_args(argv)
    kdir = Path(a.kanban_dir) if a.kanban_dir else kanban_write.kanban_dir(Path(a.config))
    cur = kanban_write.newest(kdir)
    if cur is None:
        print(f"✗ no SCP_Kanban_v0-*.md in {kdir}", file=sys.stderr)
        return EXIT_UNREADABLE
    try:
        lines = cur[1].read_text(encoding="utf-8").split("\n")
        merged = None if a.no_merge_check else (lambda name, repo: merged_commit(name, repo, Path(a.config)))
        recs = census(lines, Path(a.queue_dir), a.repo, a.tier, a.from_row, merged)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"✗ {cur[1].name} unreadable: {e}", file=sys.stderr)
        return EXIT_UNREADABLE
    if a.json:
        print(json.dumps({"board": cur[1].name, "rows": recs, "next": next_row(recs)}, indent=1))
    else:
        print(f"census of {cur[1].name} (read-only)")
        print(render(recs, a.quiet))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
