#!/usr/bin/env python3
# filename: scripts/bug_census.py
"""[BUG-CENSUS-1] The open, buildable Bug Registry rows, ranked by severity — read-only, with an opt-in cache.

  python3 scripts/bug_census.py [--product sca|yorsie|all] [--top N] [--json] [--quiet] [--no-git-check]
                                [--kanban-dir D] [--config C] [--cache [--refresh] [--cache-file F]]

Why (LESSONS L-822, S7-CORE-84; the Bug Registry half that KANBAN-CENSUS-CACHE-1 left open): lanes grep the 1.5 MB
SCA_Bug_Registry by hand on every run to find what is still open, and the answer is the same run after run. This is the
one reader, so it can be cached the way `kanban_census.py --cache` is.

How a row's state is read (the registry is append-only; new blocks go under its first two lines, so the TOPMOST line
that gives an ID a state is its current state — the rule bug_registry_write.close_edit already reads):
  - an ID is `SCA-…-<n>` / `BUG-…-<n|Ynn>` as bug_registry_write's ID pattern spells it;
  - on a line, an ID's own text runs to the next ID; the LAST `→ <STATE>` in it is the state (`→ OPEN → ROUTED` is
    ROUTED; `→ OPEN → fix in flight` is ROUTED; `→ OPEN → to route …` stays OPEN); with no arrow, a short run that is
    only a list separator takes the next ID's state (`NEW A (P4) · NEW B (P4) → OPEN → ROUTED`), else a state word
    right before the ID (`**CLOSED <ID>`, `NEW <ID>`) is used;
  - a table row whose header has a Status / Now column gives the ID in its first two cells that column's state;
  - severity is the first `P0`…`P4` in the ID's own text on that line, else in any line of the ID's own text.
Classes: open (NEW, OPEN) · routed (ROUTED) · held (HOLD, DEFERRED, PARKED) · closed (FIXED, CLOSED, WONTFIX, …) ·
no state line. An open ID that a commit on a configured repo's merge target names is listed apart ("named in a merge —
verify, close or narrow"): a commit can be a slice or a measure, so it is not treated as fixed.

--cache keeps the answer in state/bug-census-cache.json under a key made of each registry file's name (every registry
write mints a new v1-N), every configured repo's merge-target SHA and the arguments (kanban_census's key, cache_read,
cache_write); while the key is unchanged the kept answer is printed after one "cached" line and no registry is re-read.
--refresh re-runs it regardless. The cache file is the only thing --cache writes; an unreadable cache is a miss, an
unwritable one is said on stderr and the census still prints. Exit 0, or 2 when a named registry cannot be read.
"""
import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import yaml  # noqa: E402
import kanban_write  # noqa: E402
import kanban_census  # noqa: E402  (its cache key, cache read/write and repo heads)

ROOT = HERE.parent
CACHE_FILE_DEFAULT = ROOT / "state" / "bug-census-cache.json"
EXIT_OK, EXIT_UNREADABLE = 0, 2
FAMILIES = {"sca": "SCA_Bug_Registry", "yorsie": "Yorsie_Bug_Registry"}
CLASS_OF = {"NEW": "open", "OPEN": "open", "ROUTED": "routed", "QUEUED": "routed", "ENQUEUED": "routed",
            "HOLD": "held", "DEFERRED": "held", "PARKED": "held",
            "FIXED": "closed", "CLOSED": "closed", "WONTFIX": "closed", "MERGED": "closed", "SUPERSEDED": "closed",
            "DUPLICATE": "closed", "REJECTED": "closed", "RESOLVED": "closed", "RETIRED": "closed"}
CLASSES = ("open", "routed", "held", "closed", "none")
_ID = re.compile(r"(?<![A-Za-z0-9-])(?:SCA|BUG)-[A-Z0-9]+(?:-[A-Z0-9]+)*-(?:\d+|Y\d+|R\d+)(?![A-Za-z0-9-])")
_WORDS = "|".join(CLASS_OF)
# a state word after an arrow, not the first word of a longer upper-case phrase ("→ NEW FAILURES" is not a state);
# an arrow to a route, a Kanban row or a bare row number, or "fix in flight", is ROUTED
_ARROW = re.compile(r"→\s*\**\s*(?:still\s+)?(?:(%s)\b(?!\s+[A-Z]{3,})|(fix in flight|ROUTE\b|Kanban\s+\d|\d{3,5}[a-z]?\w*\b))"
                    % _WORDS)
_HEAD_END = re.compile(r":\*\*|\*\*:|(?<=[\w).])\*\*")      # where the bold head closes (after a word, not before one)
_FIRST_PAREN = re.compile(r"^\W{0,4}\(([^()]*)\)")
_AFTER = re.compile(r"^(?:/-?\d+)*\**\s*(%s)\b(?!\s+[A-Z]{3,})" % "|".join(CLASS_OF))
_LABEL = re.compile(r"^\s*(?:[-*]\s*)?\*\*([^*]{2,60}?)\*\*")
_BEFORE = re.compile(r"(?:^|[\s*(])(NEW|CLOSED|FIXED|STATUS)\s*\**\s*$")
_CELL_STATE = re.compile(r"\b(%s)\b" % _WORDS)
_SEV = re.compile(r"\bP([0-4])\b")
_SEP_ONLY = re.compile(r"^[\s*·+,;&]*(?:NEW|and|existing candidate)?[\s*·+,;&]*$")
_PAREN = re.compile(r"\([^()]*\)")
_STATUS_COLS = ("status", "now", "state")


def newest(kdir: Path, family: str) -> Optional[tuple]:
    """(N, path) of the highest <family>_v1-N.md in `kdir`; None when there is none."""
    rx = re.compile(rf"^{re.escape(family)}_v1-(\d+)\.md$")
    found = [(int(m.group(1)), p) for p in Path(kdir).glob(f"{family}_v1-*.md") for m in [rx.match(p.name)] if m]
    return max(found) if found else None


def _cells(line: str) -> list:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _occurrences(line: str) -> list:
    """[(id, state or None, segment text)] for every ID on a prose line, states settled as the docstring says."""
    ms = list(_ID.finditer(line))
    occ = []
    lab = _LABEL.match(line)
    label = None
    if lab and re.search(r":\s*$|\bat\b", lab.group(1).strip()):      # a list label: "**CLOSED:**", "**Not closed:**"
        t = lab.group(1).strip().lower()                       # the label's first words name the state
        if re.match(r"(?:routed|queued)\b", t):
            label = "ROUTED"
        elif re.match(r"(?:not closed|still open|open)\b", t):
            label = "OPEN"
        elif re.match(r"(?:closed|fixed)\b", t):
            label = "CLOSED"
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(line)
        seg = line[m.end():end]
        h = _HEAD_END.search(seg, 3)
        head = seg[:h.start()] if h and h.start() <= 300 else seg[:300]
        state = None
        for a in _ARROW.finditer(head):
            state = a.group(1) or "ROUTED"
        if state is None:
            w = _AFTER.match(seg)
            state = w.group(1) if w else None
        if state is None:
            p = _FIRST_PAREN.match(seg)
            words = _CELL_STATE.findall(p.group(1)) if p else []
            state = words[-1] if words else label
        before = None
        b = _BEFORE.search(line[:m.start()][-24:])
        if b and b.group(1) != "STATUS":
            before = b.group(1)
        occ.append([m.group(0), state, seg, before])
    for i in range(len(occ) - 2, -1, -1):          # a bare list separator takes the next ID's state
        if occ[i][1] is None and occ[i + 1][1] and len(occ[i][2]) <= 80 and _SEP_ONLY.match(_PAREN.sub("", occ[i][2])):
            occ[i][1] = occ[i + 1][1]
    return [(o[0], o[1] or o[3], o[2]) for o in occ]


def parse(text: str) -> dict:
    """{id: {state, cls, sev, line, text}} — the topmost state line per ID; IDs with none have cls 'none'."""
    recs: dict = {}
    header = None
    prev_table = False
    for n, line in enumerate(text.split("\n"), 1):
        is_table = line.lstrip().startswith("|")
        if is_table and not prev_table:
            header = [c.lower() for c in _cells(line)]
        prev_table = is_table
        found = []
        if is_table and header and set(header) & set(_STATUS_COLS) and not re.match(r"^\s*\|[\s:|-]+\|\s*$", line):
            c = _cells(line)
            col = next(i for i, h in enumerate(header) if h in _STATUS_COLS)
            ids = _ID.findall(" ".join(c[:2]))
            if ids and col < len(c):
                words = _CELL_STATE.findall(c[col])
                sev_col = next((i for i, h in enumerate(header) if h == "severity"), None)
                sev = _SEV.search(c[sev_col]) if sev_col is not None and sev_col < len(c) else None
                found.append((ids[0], words[-1] if words else None, " | ".join(c[1:3]),
                              sev.group(1) if sev else None))
        else:
            for i, state, seg in _occurrences(line):
                s = _SEV.search(seg)
                found.append((i, state, seg, s.group(1) if s else None))
        for i, state, seg, sev in found:
            r = recs.setdefault(i, {"id": i, "state": None, "cls": "none", "sev": None, "line": n, "text": ""})
            if r["sev"] is None and sev is not None:
                r["sev"] = int(sev)
            if r["state"] is None and state:
                r.update(state=state, cls=CLASS_OF.get(state, "none"), line=n,
                         text=re.sub(r"[*`]", "", seg).strip(" .:;—-")[:160])
                if sev is not None:
                    r["sev"] = int(sev)
    return recs


def commit_names(config: Path, ids: list) -> dict:
    """{id: "<repo> <sha8>"} for each ID a commit on a configured repo's merge target names (newest first). Read-only."""
    if not ids:
        return {}
    try:
        repos = (yaml.safe_load(Path(config).read_text(encoding="utf-8")) or {}).get("repos") or {}
    except (OSError, yaml.YAMLError):
        return {}
    want = set(ids)
    out: dict = {}
    for name, r in sorted(repos.items()):
        d, tgt = (r or {}).get("project_dir"), (r or {}).get("merge_target", "main")
        if not d or not Path(d).is_dir():
            continue
        try:
            p = subprocess.run(["git", "-C", str(d), "log", "--format=%h%x1f%B%x1e", tgt],
                               capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            continue
        if p.returncode != 0:
            continue
        for rec in p.stdout.split("\x1e"):
            if "\x1f" not in rec:
                continue
            sha, body = rec.strip().split("\x1f", 1)
            for i in set(_ID.findall(body)) & want:
                out.setdefault(i, f"{name} {sha[:8]}")
    return out


def census(registries: list, config: Optional[Path] = None) -> dict:
    """registries: [(product, file name, text)] → {"files", "counts", "buildable", "named", "routed", "held"}."""
    allr = []
    for product, fname, text in registries:
        for r in parse(text).values():
            r["product"], r["file"] = product, fname
            allr.append(r)
    opened = [r for r in allr if r["cls"] == "open"]
    named = commit_names(config, [r["id"] for r in opened]) if config else {}
    key = lambda r: (r["sev"] if r["sev"] is not None else 9, r["line"])  # noqa: E731
    for r in opened:
        r["named"] = named.get(r["id"])
    buildable = sorted((r for r in opened if not r["named"]), key=key)
    counts = {c: sum(1 for r in allr if r["cls"] == c) for c in CLASSES}
    counts.update(buildable=len(buildable), named=len(opened) - len(buildable))
    return {"files": [f for _, f, _ in registries], "counts": counts, "buildable": buildable,
            "named": sorted((r for r in opened if r["named"]), key=key),
            "routed": sorted((r for r in allr if r["cls"] == "routed"), key=key),
            "held": sorted((r for r in allr if r["cls"] == "held"), key=key)}


def _row(r: dict) -> str:
    sev = f"P{r['sev']}" if r["sev"] is not None else "P?"
    extra = f" — named in {r['named']}" if r.get("named") else ""
    return f"  {sev} {r['id']} ({r['product']} line {r['line']}, {r['state']}){extra} — {r['text'][:110]}"


def render(c: dict, top: Optional[int] = None, quiet: bool = False) -> str:
    k = c["counts"]
    out = [f"bug census of {' + '.join(c['files'])} (read-only)",
           f"open {k['open']} (buildable {k['buildable']} · named in a merge {k['named']}) · routed {k['routed']} · "
           f"held {k['held']} · closed {k['closed']} · no state line {k['none']}"]
    lim = 5 if quiet and top is None else top
    out.append("buildable, by severity then newest:")
    out += [_row(r) for r in c["buildable"][:lim]] or ["  none"]
    if not quiet:
        out.append("named in a merged commit, registry still open — verify, close or narrow:")
        out += [_row(r) for r in c["named"][:lim]] or ["  none"]
    nxt = c["buildable"][0] if c["buildable"] else None
    out.append(f"next: {nxt['id']} (P{nxt['sev'] if nxt['sev'] is not None else '?'}, {nxt['product']})" if nxt
               else "next: none open and unnamed — check the routed / held lists and the Kanban before saying so")
    return "\n".join(out)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(prog="bug_census.py", description=__doc__.split("\n")[0])
    ap.add_argument("--product", choices=("sca", "yorsie", "all"), default="all")
    ap.add_argument("--top", type=int)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="counts and the top 5 only")
    ap.add_argument("--no-git-check", action="store_true", help="skip the merged-commit check (no git read)")
    ap.add_argument("--kanban-dir")
    ap.add_argument("--config", default=str(kanban_write.REPOS_CONFIG))
    ap.add_argument("--cache", action="store_true",
                    help="reuse the last answer while every registry file and merge target is unchanged")
    ap.add_argument("--refresh", action="store_true", help="with --cache: re-run and store, whatever the key")
    ap.add_argument("--cache-file", default=str(CACHE_FILE_DEFAULT))
    a = ap.parse_args(argv)
    kdir = Path(a.kanban_dir) if a.kanban_dir else kanban_write.kanban_dir(Path(a.config))
    products = list(FAMILIES) if a.product == "all" else [a.product]
    found = []
    for p in products:
        cur = newest(kdir, FAMILIES[p])
        if cur is None:
            print(f"✗ no {FAMILIES[p]}_v1-*.md in {kdir}", file=sys.stderr)
            return EXIT_UNREADABLE
        found.append((p, cur[1]))
    key = None
    files = "+".join(f.name for _, f in found)
    if a.cache:
        args = {k: v for k, v in sorted(vars(a).items()) if k not in ("cache", "refresh", "cache_file")}
        heads = {} if a.no_git_check else kanban_census.repo_heads(Path(a.config))
        key = kanban_census.cache_key(files, heads, "", args)
        hit = kanban_census.cache_read(Path(a.cache_file))["entries"].get(key)
        if hit and not a.refresh and isinstance(hit.get("out"), str):
            if not a.json:
                print(f"cached {hit.get('at', '?')} — {files} and every merge target unchanged since "
                      f"(--refresh re-runs it)")
            print(hit["out"])
            return EXIT_OK
    try:
        regs = [(p, f.name, f.read_text(encoding="utf-8")) for p, f in found]
    except (OSError, UnicodeDecodeError) as e:
        print(f"✗ registry unreadable: {e}", file=sys.stderr)
        return EXIT_UNREADABLE
    c = census(regs, None if a.no_git_check else Path(a.config))
    if a.json:
        out = json.dumps({"files": c["files"], "counts": c["counts"], "buildable": c["buildable"][:a.top],
                          "named": c["named"]}, indent=1)
    else:
        out = render(c, a.top, a.quiet)
    print(out)
    if key:
        err = kanban_census.cache_write(Path(a.cache_file), kanban_census.cache_read(Path(a.cache_file)), key,
                                        {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "board": files, "out": out})
        if err:
            print(f"⚠ bug census cache not written ({a.cache_file}): {err}", file=sys.stderr)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
