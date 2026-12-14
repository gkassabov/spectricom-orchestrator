"""AGENTIC-PIN-DRIFT-1 (SCA-PIPE-AFTERMERGE-REDEPLOY-MISSED-1, P2 process; RA-3: adds a check, changes no gate).

The SCA agentic daemon (systemd --user `spectricom-agentic-daemon`) runs from a pinned detached tree
`~/sca-agentic/<sha>`, named by the `cd` line of its launcher `~/bin/spectricom-agentic-daemon.sh`. A merge that changes
code the daemon loads is not live until Gemma's after-merge step `~/_eos/s7core45/deploy-agentic.sh <sha>`
(D-S7CORE36-04) repoints that line and restarts the unit. When the step is missed, the merged change is silently not
live (729 / 732: 03:39 → 12:31). This module says whether the pin is behind.

"The daemon's code" = every file reached by following the relative imports of `src/daemon/agentic-daemon.ts`, at the
target branch and at the pin (union), read through `git cat-file` (never the working tree: the live checkout is the
firing route's tree). Behind = `git log <pin>..<target> -- <those files>` names a commit. Read-only git only
(rev-parse, cat-file, log) — allowed under a live route (D-S7CORE40-13). It reports; it never redeploys, restarts,
pauses or refuses anything.

CLI: `python3 agentic_pin.py [--repo DIR] [--launcher FILE] [--target REF] [--json]` → one line;
exit 0 current · 3 behind · 2 not checked.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path

ENV_OFF = "ORCH_AGENTIC_PIN_CHECK"          # =off ⇒ the daemon does not check
ENV_LAUNCHER = "ORCH_AGENTIC_LAUNCHER"
ENV_REPO = "ORCH_AGENTIC_REPO"              # the repos.yaml name whose merges are checked
DEFAULT_LAUNCHER = "~/bin/spectricom-agentic-daemon.sh"
DEFAULT_REPO = "clinical-mp"
DEFAULT_REPO_DIR = "~/spectricom-clinical-mp"
ENTRY = "src/daemon/agentic-daemon.ts"
DEPLOY_CMD = "~/_eos/s7core45/deploy-agentic.sh"
GIT_TIMEOUT_S = 60
LIST_MAX = 5

_PIN_RE = re.compile(r"^\s*cd\s+\S*/sca-agentic/([0-9a-f]{7,40})/?\s*$", re.M)
_IMPORT_RES = (
    re.compile(r"""\b(?:import|export)\b[^'"`;]*?\bfrom\s*['"]([^'"\n]+)['"]"""),
    re.compile(r"""\bimport\s*['"]([^'"\n]+)['"]"""),
    re.compile(r"""\bimport\s*\(\s*['"]([^'"\n]+)['"]\s*\)"""),
    re.compile(r"""\brequire\s*\(\s*['"]([^'"\n]+)['"]\s*\)"""),
)
_CODE_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".mjs", ".cjs", ".json")
_TRY_SUFFIXES = (".ts", ".tsx", ".mts", ".js", ".mjs", "/index.ts", "/index.tsx", "/index.js")


def pinned_sha(launcher: Path) -> str | None:
    """The sha of the launcher's `cd …/sca-agentic/<sha>` line; None when unreadable or absent."""
    try:
        m = _PIN_RE.search(Path(launcher).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return m.group(1) if m else None


def import_specs(text: str) -> list[str]:
    """Every relative module specifier in a source text, in order, de-duplicated."""
    out: list[str] = []
    for rx in _IMPORT_RES:
        for m in rx.finditer(text):
            s = m.group(1).strip()
            if s.startswith(".") and s not in out:
                out.append(s)
    return out


def candidates(importer: str, spec: str) -> list[str]:
    """Repo paths a relative specifier may name, most likely first (TS/ESM resolution, no aliases)."""
    base = posixpath.normpath(posixpath.join(posixpath.dirname(importer), spec))
    out: list[str] = []
    if base.endswith(_CODE_SUFFIXES):
        out.append(base)
        if base.endswith(".js"):                 # ESM `./x.js` naming `./x.ts`
            out += [base[:-3] + ".ts", base[:-3] + ".tsx"]
    out += [base + s for s in _TRY_SUFFIXES]
    return list(dict.fromkeys(out))


def _git(repo: Path, args: list, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.run(["git", "-C", str(repo), *args], input=stdin, capture_output=True,
                          timeout=GIT_TIMEOUT_S, env=env)


def _blobs(repo: Path, ref: str, paths: list[str]) -> set[str]:
    """The paths that are blobs at ref (one `git cat-file --batch-check`)."""
    if not paths:
        return set()
    p = _git(repo, ["cat-file", "--batch-check"], "".join(f"{ref}:{x}\n" for x in paths).encode())
    rows = p.stdout.decode(errors="replace").splitlines()
    return {x for x, row in zip(paths, rows) if row.split(" ")[1:2] == ["blob"]}


def _read(repo: Path, ref: str, paths: list[str]) -> dict[str, str]:
    """path → text at ref (one `git cat-file --batch`); a missing path is absent from the result."""
    if not paths:
        return {}
    data = _git(repo, ["cat-file", "--batch"], "".join(f"{ref}:{x}\n" for x in paths).encode()).stdout
    out, i = {}, 0
    for x in paths:
        nl = data.find(b"\n", i)
        if nl < 0:
            break
        head = data[i:nl].decode(errors="replace").split(" ")
        i = nl + 1
        if len(head) == 3 and head[1] in ("blob", "tree", "commit", "tag"):
            size = int(head[2])
            if head[1] == "blob":
                out[x] = data[i:i + size].decode(errors="replace")
            i += size + 1
    return out


def closure(repo: Path, ref: str, entry: str = ENTRY) -> set[str]:
    """Every repo file reached from entry by relative imports at ref (entry included when it exists)."""
    if not _blobs(repo, ref, [entry]):
        return set()
    seen, frontier = {entry}, [entry]
    while frontier:
        texts = _read(repo, ref, frontier)
        wanted: list[list[str]] = []
        for f in frontier:
            for spec in import_specs(texts.get(f, "")):
                wanted.append(candidates(f, spec))
        exist = _blobs(repo, ref, sorted({c for cs in wanted for c in cs}))
        nxt = []
        for cs in wanted:
            hit = next((c for c in cs if c in exist), None)
            if hit and hit not in seen:
                seen.add(hit)
                nxt.append(hit)
        frontier = nxt
    return seen


def _rev(repo: Path, ref: str) -> str | None:
    p = _git(repo, ["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"])
    out = p.stdout.decode().strip()
    return out if p.returncode == 0 and out else None


def check(repo: Path, launcher: Path, target: str = "main", entry: str = ENTRY) -> dict:
    """{state: current | behind | not-checked, pin, target_sha, behind: [{sha, subject}], behind_n, files_n, reason}.
    Never raises."""
    rec: dict = {"state": "not-checked", "launcher": str(launcher), "target": target, "entry": entry}
    try:
        pin = pinned_sha(launcher)
        if not pin:
            rec["reason"] = f"no `cd …/sca-agentic/<sha>` line in {launcher}"
            return rec
        rec["pin"] = pin
        pin_full, head = _rev(repo, pin), _rev(repo, target)
        if not pin_full or not head:
            rec["reason"] = f"{'pin ' + pin if not pin_full else target} is not a commit in {repo}"
            return rec
        rec.update(pin=pin_full, target_sha=head)
        files = sorted(closure(repo, head, entry) | closure(repo, pin_full, entry))
        rec["files_n"] = len(files)
        if not files:
            rec["reason"] = f"{entry} is in neither {target} nor the pin"
            return rec
        p = _git(repo, ["log", "--format=%H%x09%s", f"{pin_full}..{head}", "--", *files])
        if p.returncode != 0:
            rec["reason"] = f"git log exit {p.returncode}: {p.stderr.decode(errors='replace').strip()[-200:]}"
            return rec
        rows = [r.split("\t", 1) for r in p.stdout.decode(errors="replace").splitlines() if r.strip()]
        rec["behind_n"] = len(rows)
        rec["behind"] = [{"sha": r[0], "subject": (r[1] if len(r) > 1 else "")[:120]} for r in rows[:LIST_MAX]]
        rec["state"] = "behind" if rows else "current"
    except Exception as e:   # never the caller's end
        rec.update(state="not-checked", reason=f"{type(e).__name__}: {e}")
    return rec


def summary(rec: dict) -> str:
    """One line for the daemon log / status / CLI."""
    pin8 = str(rec.get("pin") or "?")[:8]
    if rec.get("state") == "current":
        return (f"pinned {pin8} — current: no commit on {rec.get('target')} since the pin touches the daemon's code "
                f"({rec.get('files_n')} files followed from {rec.get('entry')})")
    if rec.get("state") == "behind":
        shown = "; ".join(f"{b['sha'][:8]} {b['subject'][:60]}" for b in rec.get("behind", []))
        more = f"; +{rec['behind_n'] - LIST_MAX} more" if rec.get("behind_n", 0) > LIST_MAX else ""
        return (f"⚠ BEHIND: pinned {pin8}; {rec.get('behind_n')} commit(s) on {rec.get('target')} since touch the "
                f"daemon's code ({shown}{more}) — after-merge step (Gemma, D-S7CORE36-04): "
                f"{DEPLOY_CMD} {str(rec.get('target_sha') or '')[:8]}")
    return f"not checked — {rec.get('reason') or 'unknown'}"


EXIT = {"current": 0, "behind": 3}


def main(argv: list[str]) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="agentic_pin.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--repo", default=os.path.expanduser(DEFAULT_REPO_DIR))
    ap.add_argument("--launcher", default=os.path.expanduser(os.environ.get(ENV_LAUNCHER) or DEFAULT_LAUNCHER))
    ap.add_argument("--target", default="main")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rec = check(Path(a.repo), Path(a.launcher), a.target)
    print(json.dumps(rec, indent=2) if a.json else summary(rec))
    return EXIT.get(rec["state"], 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
