#!/usr/bin/env python3
# filename: scripts/kanban_census.py
"""[KANBAN-CENSUS-1] What on the Kanban can be authored or enqueued now, and the next row to take — read-only.

Why (L-800; D-S7CORE82-02 ENGRAVED, George 2026-12-13 06:34 / 06:36 ET "I DONT NEED TO REMIND YOU all the time that you
must author brief bundled and feed the queue"): at 06:2x Gemma reported the remaining work as waiting on George while
four bundles were authorable, and the queue sat empty ~1 h 20 m. The census was a hand grep of a 2.4 MB board; this is
the one reader, and ask_lint's pool check (ASK-LINT-POOL-BLOCKED-1) names it.

  python3 scripts/kanban_census.py [--repo R] [--tier T] [--from-row N] [--json] [--quiet]
                                   [--kanban-dir D] [--queue-dir Q] [--config C] [--cache [--refresh] [--cache-file F]]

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
            named, never counted as authorable; also ANY READY or backlog row named on the "**Hold" bullet of the
            newest EOS status block (KANBAN-CENSUS-BOARD-HOLDS-1) — its line says "held by the EOS block (was <cls>)"
  authored  backlog that a row "authors" or "closes" (each such row listed with its State's first word)
  author    backlog that no row authors or closes and is not on hold — author it
The last line names the next row to take — class enqueue, then author — by tier (SAFETY > L > ORCH > PP > S > O >
rest; the tier is read from the Item: "ORCH tier"), then row number; or says the board holds nothing to author or
enqueue. Exit 0 (it writes nothing but, with --cache, its cache file), 2 when the board cannot be read.

[KANBAN-CENSUS-CACHE-1] (L-822, S7-CORE-84): lanes re-ran this census every run and it came back the same (Lane A runs
10–14, Lane B runs 8, 9, 11 at S7-CORE-83). With --cache the answer is kept in state/census-cache.json under a key made
of the board file's name, every configured repo's merge-target SHA, the queue's file listing and the arguments; while
the key is unchanged the kept answer is printed with a "cached" line saying when it was taken, and the board is not
re-read. Any move — a Kanban bump, a merge, an enqueue or fire, other arguments — re-runs it. --refresh re-runs it
regardless. The cache file is the only thing --cache writes; an unreadable cache is a miss, an unwritable one is said
on stderr and the census still prints (exit 0). Without --cache nothing changes.

[KANBAN-CENSUS-BUGS-1] (S7-CORE-89 Lane OC2; L-543 / D-S7CORE62-24 "below 5 READY, scan both [Kanban and Bug Registry]
and author", L-823 "census = board + … + Bug Registry — CANDIDATE (census code)"): the census answers "authorable 0"
from Kanban rows alone, so an empty board read as an empty pool while the Bug Registry held buildable rows (2026-12-19
03:0x: enqueue 0, author 0; bug_census --product sca buildable 7). When the board holds nothing to author or enqueue,
the plain / --quiet output now adds ONE line after `next:` — `bugs: N buildable on <SCA_Bug_Registry_v1-N> — not Kanban
rows, not counted above; next <ID> (…)` — from bug_census.census over the newest SCA registry in the Kanban dir (its
merged-commit check skipped with --no-merge-check; the board's rows exclude bugs a row already carries). It is a
pointer, never a count: `enqueue:` / `author:` and the `next:` line are unchanged, --json is unchanged, so the
daemon's dry line, eos_reserve and opx5 read what they read today. With --cache the registry file's name joins the key.
An unreadable registry says so on the line. KANBAN_CENSUS_BUGS=off: no line, no registry read.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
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
CACHE_FILE_DEFAULT = ROOT / "state" / "census-cache.json"
CACHE_KEEP = 20
EXIT_OK, EXIT_UNREADABLE = 0, 2
TIERS = ("SAFETY", "L", "ORCH", "PP", "S", "O")
CLASSES = ("enqueue", "author", "queued", "parked", "closable", "fired", "authored", "hold")
BUGS_VAR = "KANBAN_CENSUS_BUGS"                  # [KANBAN-CENSUS-BUGS-1] `off` ⇒ no bugs line, no registry read
BUG_FAMILY = "SCA_Bug_Registry"                  # == bug_census.FAMILIES["sca"] (asserted in the test)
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

# [KANBAN-CENSUS-BOARD-HOLDS-1] (S7-CORE-84 Lane A 2026-12-14): row 400 VOICE-LOCAL-EVAL-1 is READY on the board and held
# only in the S7-CORE-83 EOS status block ("Hold (unchanged): 149, 151, 170, 515 (census `hold`); 400 … (local model)"),
# a block the board says to read as those rows' current state; the census read the row alone and named it "enqueue"
# (CC1's live run, next: row 400). The newest EOS status block (the board is newest-first) and its "**Hold" bullet(s)
# win over the row's own State: a row they name is "hold", whatever class it would have had. The block is the "###"
# heading; the "## v0-N" version note above it names the block too and is not it.
_EOS_BLOCK = re.compile(r"^#{3,4} .*\bEOS status block\b")
_NEXT_SECTION = re.compile(r"^#{1,3} ")
_HOLD_BULLET = re.compile(r"^\s*[-*]\s*\*\*Hold\b", re.IGNORECASE)
_ROW_NUM = re.compile(r"(?<![\w.-])(\d{3,5})(?![\w.-])")


def board_holds(lines: list) -> set:
    """Row numbers on the "**Hold" bullet(s) of the newest (first) EOS status block; empty when there is none."""
    out: set = set()
    start = next((i for i, l in enumerate(lines) if _EOS_BLOCK.match(l)), None)
    if start is None:
        return out
    for l in lines[start + 1:]:
        if _NEXT_SECTION.match(l):
            break
        if _HOLD_BULLET.match(l):
            out.update(int(n) for n in _ROW_NUM.findall(l))
    return out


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
    held_by_block = board_holds(lines)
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
        if int(num) in held_by_block and rec["cls"] != "hold":
            rec["was"], rec["cls"] = rec["cls"], "hold"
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
    if r.get("was"):
        extra += f" — held by the EOS block (was {r['was']})"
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


def bugs_off() -> bool:
    return os.environ.get(BUGS_VAR, "").strip().lower() == "off"


def bug_registry(kdir: Path) -> Optional[Path]:
    """[KANBAN-CENSUS-BUGS-1] the newest SCA_Bug_Registry_v1-N.md in `kdir`, or None."""
    rx = re.compile(rf"^{BUG_FAMILY}_v1-(\d+)\.md$")
    try:
        found = [(int(m.group(1)), p) for p in Path(kdir).glob(f"{BUG_FAMILY}_v1-*.md") for m in [rx.match(p.name)] if m]
    except OSError:
        return None
    return max(found)[1] if found else None


def bugs_line(kdir: Path, lines: list, config: Optional[Path]) -> Optional[str]:
    """[KANBAN-CENSUS-BUGS-1] the one `bugs:` line — bug_census.census over the newest SCA registry, the board's rows
    from `lines`, the merged-commit check from `config` (None skips it). None when off or no registry. Read-only."""
    if bugs_off():
        return None
    reg = bug_registry(kdir)
    if reg is None:
        return None
    try:
        import bug_census
        c = bug_census.census([("sca", reg.name, reg.read_text(encoding="utf-8"))], config,
                              bug_census.board_rows(lines))
    except Exception as e:   # a pointer line: never fails the census
        return f"bugs: {reg.name} unreadable ({type(e).__name__}) — `python3 scripts/bug_census.py --product sca`"
    b = c["buildable"]
    nxt = (f"next {b[0]['id']} (P{b[0]['sev'] if b[0]['sev'] is not None else '?'}) — verify it is still open, then "
           f"author" if b else "none")
    return (f"bugs: {len(b)} buildable on {reg.name} — not Kanban rows, not counted above; {nxt} "
            f"(`python3 scripts/bug_census.py --product sca`)")


def repo_heads(config: Path) -> dict:
    """[KANBAN-CENSUS-CACHE-1] {repo: merge-target SHA or None} for every repo in config/repos.yaml. Read-only."""
    try:
        repos = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {}
    except (OSError, yaml.YAMLError):
        return {}
    out = {}
    for name, r in sorted(repos.items()):
        sha = None
        d, tgt = (r or {}).get("project_dir"), (r or {}).get("merge_target", "main")
        if d and Path(d).is_dir():
            try:
                p = subprocess.run(["git", "-C", str(d), "rev-parse", "--verify", "-q", tgt],
                                   capture_output=True, text=True, timeout=20)
                sha = (p.stdout.strip() or None) if p.returncode == 0 else None
            except (OSError, subprocess.SubprocessError):
                sha = None
        out[name] = sha
    return out


def queue_listing(qdir: Path) -> str:
    """[KANBAN-CENSUS-CACHE-1] sha256 of the sorted relative paths of every brief under the queue (live, held, done,
    failed) — the census classes READY rows by where their brief sits."""
    names = sorted(str(p.relative_to(qdir)) for p in Path(qdir).rglob("*.md")) if Path(qdir).is_dir() else []
    return hashlib.sha256("\n".join(names).encode()).hexdigest()


def cache_key(board: str, heads: dict, queue: str, args: list) -> str:
    return hashlib.sha256(json.dumps({"board": board, "heads": heads, "queue": queue, "args": args},
                                     sort_keys=True).encode()).hexdigest()


def cache_read(path: Path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and isinstance(d.get("entries"), dict) else {"entries": {}}
    except (OSError, ValueError):
        return {"entries": {}}


def cache_write(path: Path, d: dict, key: str, entry: dict) -> Optional[str]:
    """Keep the newest CACHE_KEEP entries; atomic replace. Returns an error string, or None."""
    d.setdefault("entries", {})[key] = entry
    keep = sorted(d["entries"].items(), key=lambda kv: kv[1].get("at", ""), reverse=True)[:CACHE_KEEP]
    d["entries"] = dict(keep)
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + f".tmp{os.getpid()}")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return None
    except OSError as e:
        return str(e)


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
    ap.add_argument("--cache", action="store_true",
                    help="reuse the last answer while the board, every merge target and the queue are unchanged")
    ap.add_argument("--refresh", action="store_true", help="with --cache: re-run and store, whatever the key")
    ap.add_argument("--cache-file", default=str(CACHE_FILE_DEFAULT))
    a = ap.parse_args(argv)
    kdir = Path(a.kanban_dir) if a.kanban_dir else kanban_write.kanban_dir(Path(a.config))
    cur = kanban_write.newest(kdir)
    if cur is None:
        print(f"✗ no SCP_Kanban_v0-*.md in {kdir}", file=sys.stderr)
        return EXIT_UNREADABLE
    key = None
    if a.cache:
        args = {k: v for k, v in sorted(vars(a).items()) if k not in ("cache", "refresh", "cache_file")}
        args["queue_dir"] = str(Path(a.queue_dir).resolve())
        if not bugs_off():                       # [KANBAN-CENSUS-BUGS-1] a registry write re-runs it
            reg = bug_registry(kdir)
            args["bug_registry"] = reg.name if reg else None
        key = cache_key(cur[1].name, repo_heads(Path(a.config)), queue_listing(Path(a.queue_dir)), args)
        hit = cache_read(Path(a.cache_file))["entries"].get(key)
        if hit and not a.refresh and isinstance(hit.get("out"), str):
            if not a.json:
                print(f"cached {hit.get('at', '?')} — {cur[1].name}, every merge target and the queue unchanged since "
                      f"(--refresh re-runs it)")
            print(hit["out"])
            return EXIT_OK
    try:
        lines = cur[1].read_text(encoding="utf-8").split("\n")
        merged = None if a.no_merge_check else (lambda name, repo: merged_commit(name, repo, Path(a.config)))
        recs = census(lines, Path(a.queue_dir), a.repo, a.tier, a.from_row, merged)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"✗ {cur[1].name} unreadable: {e}", file=sys.stderr)
        return EXIT_UNREADABLE
    if a.json:
        out = json.dumps({"board": cur[1].name, "rows": recs, "next": next_row(recs)}, indent=1)
    else:
        out = f"census of {cur[1].name} (read-only)\n" + render(recs, a.quiet)
        if next_row(recs) is None:               # [KANBAN-CENSUS-BUGS-1] the board is empty; the pool may not be
            bl = bugs_line(kdir, lines, None if a.no_merge_check else Path(a.config))
            if bl:
                out += "\n" + bl
    print(out)
    if key:
        err = cache_write(Path(a.cache_file), cache_read(Path(a.cache_file)), key,
                          {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "board": cur[1].name, "out": out})
        if err:
            print(f"⚠ census cache not written ({a.cache_file}): {err}", file=sys.stderr)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
