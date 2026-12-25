#!/usr/bin/env python3
# filename: canon_assert.py
"""BOOT ASSERT as a program — B1–B9 over the Spectricom canon folder (BOOT-ASSERT-2 / 2b, S7-CORE-11).

Every verdict is decided from DISK and GIT only, never from memory or context — the same
principle as doc-sweep.sh, which is the sibling tool this one sits beside (doc-sweep answers
"is this slim STALE against its repo?"; canon_assert answers "do the pointers that a session
briefs from agree with each other and with disk?").

    python3 canon_assert.py                 # real canon folder, real repos under ~
    python3 canon_assert.py --canon DIR --repo-root DIR

Exit 0 only when every assertion is PASS. UNKNOWN (a file missing or unparseable) is never a
pass and is never counted as one.

What a "pointer" is here, because nine hand-written files disagree on the spelling:
  * a pointer is a `vN-M` token (optionally followed by DRAFT), classified into a FAMILY by an
    alias regex matched against the markdown-stripped text immediately before the token —
    so "Bugs **v1-41**", "Bug Registry v1-41" and "[SCA_Bug_Registry_v1-41](...)" are one
    family and "Yorsie_Bug_Registry_v1-32" is not;
  * a SOURCE's pointer for a family is the HIGHEST version it names for that family. Sources
    are layered by hand ("Kanban v0-33 · everything else as the S7-CORE-10 line below"), and
    the newest layer is by construction the highest version, so "max per family" is what a
    human reading the file top-down arrives at, without needing to order sessions;
  * Canon_Index carries THREE pointer sources: the frontmatter `updated:` line, the
    `> **Canon latest …**` blockquotes in the body preamble, and the `- **…**` pointer bullets
    in the body preamble (the preamble is everything between the frontmatter and the first
    `# ` heading). B6 exists because at S7-CORE-11 two of these disagreed inside one file.
  * Canon_Index is APPEND-ONLY: every session prepends a bullet and a blockquote and the old
    ones stay as history. So B6 reads the NEWEST BLOCK ONLY of each of the three sources
    (BOOT-ASSERT-2b). The newest block is identified by SESSION ID, not by position — every
    bullet, blockquote and `updated:` segment leads with its session id, and the live file
    has had a backfilled older block placed above the current one. The block is the current
    session (the first `updated:` segment) plus the one `prior:` session it is layered over,
    because the in-progress block is written as a delta ("Kanban v0-33 · everything else as
    the S7-CORE-10 EOS line below") and the EOS block it delegates to is the one that
    restates the full set. Nothing older is read. B1, B3, B4 and B7 keep reading the whole
    file as before.

Families not covered by the alias table (context slims, PDLC record, Gemma prompt) are not
asserted — say so rather than guess.

B8's FAIL scope is the CORE BRIEF SET (SESSION-BOOT.md: "the pointers a session briefs from,
not canon"): the canon folder is shared with other products and eras, so a stale family
outside that set is reported as INFO and never changes the exit code. The set is derived in
core_brief_set() and nowhere else.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import stat
import statistics
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence

HERE = Path(__file__).resolve().parent
DOC_SWEEP = HERE / "doc-sweep.sh"

PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"
ASSERTION_IDS = ["B1", "B2", "B3", "B4", "B5", "B6", "B7", "B8", "B9"]

Version = tuple[int, int]

# `v1-47`, `v2-12 DRAFT`, `v2-12_DRAFT` — never `v1.0` (only the Preference Codex uses dots,
# and it is not a pointer-bearing family).
VERSION_RE = re.compile(r"(?<![A-Za-z0-9])v(\d+)-(\d+)(?![0-9])(?P<draft>[ _]DRAFT)?")
# S6S48 · S7-CORE-11 · S7-OPS-1 · S7-CHAT · S7-FABLE-DIGDEEP
SESSION_RE = re.compile(r"\bS\d+(?:S\d+|(?:-[A-Z]+)+(?:-\d+)?)\b")
# Spectricom_Document_Registry_v5-214.md · spectricom-context-slim-v4-34-infra.md ·
# Spectricom_Product_Roadmap_v2-12_DRAFT.md · Spectricom_Document_Registry_v5-84-DRAFT.md
FILE_RE = re.compile(r"^(?P<stem>.+?)[_-]v(?P<maj>\d+)-(?P<min>\d+)(?P<suffix>[-_][A-Za-z0-9][A-Za-z0-9_-]*)?\.md$")
# B9 residue: a final extension ending in "bak" (.bak, .S7S3bak, .preUSAGE1bak) or a Gemma draft.
BAK_RE = re.compile(r"\.[A-Za-z0-9]*bak$", re.I)
GEMMA_RE = re.compile(r"_DRAFT_GEMMA")
# doc-sweep.sh's latest() ignores these too; they are never "the newest member" of a family.
NOT_A_MEMBER_RE = re.compile(r"BAD|_DRAFT_GEMMA|\.[A-Za-z0-9]*bak$", re.I)
ANCHOR_RE = re.compile(r"git-anchor:\s*([0-9a-f]{7,40})")


def vstr(v: Optional[Version], draft: bool = False) -> str:
    if v is None:
        return "—"
    return f"v{v[0]}-{v[1]}" + (" DRAFT" if draft else "")


def default_canon_dir() -> Optional[Path]:
    """The canon path is READ from doc-sweep.sh's `CANON="…"` line — one source, not two."""
    try:
        text = DOC_SWEEP.read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r'^CANON="([^"]+)"', text, re.M)
    return Path(m.group(1)) if m else None


# ── where a value was read from ──────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Src:
    file: str
    line: int = 0          # 0 → not a line (a directory listing, a git command)

    def __str__(self) -> str:
        return f"{self.file}:{self.line}" if self.line else self.file


@dataclass
class Pointer:
    version: Version
    draft: bool
    src: Src
    text: str              # the snippet the version was read from, for the human


# ── families ─────────────────────────────────────────────────────────────────────────────
@dataclass
class Family:
    key: str                       # printed id
    stem: str                      # regex for the on-disk filename stem (before `_vN-M`)
    aliases: tuple[str, ...]       # regexes; matched against the END of the stripped prefix


# Order matters: the first family whose alias matches the prefix wins. Specific before generic.
STATIC_FAMILIES: list[Family] = [
    Family("Bug Registry", r"SCA_Bug_Registry",
           (r"(?<!Yorsie[_ ])(?<!Mini_Me[_ ])(?<!Mini-Me[_ ])(?:SCA[_ ])?Bug[_ ]Registry", r"(?<![A-Za-z])Bugs")),
    Family("Registry", r"Spectricom_Document_Registry",
           (r"(?<!PDLC[_ ])(?:Spectricom_)?Document[_ ]Registry",
            r"(?<!Bug[_ ])(?<!Document[_ ])(?<![A-Za-z])Registry",
            r"(?<![A-Za-z])Reg")),
    Family("Feature Index", r"SCA_Feature_Index", (r"(?:SCA[_ ])?Feature[_ ]Index", r"(?<![A-Za-z])FI")),
    Family("Coverage Matrix", r"SCA_UAT_Coverage_Matrix", (r"(?:SCA_UAT_)?(?:Coverage[_ ])?Matrix",)),
    Family("Kanban", r"SCP_Kanban", (r"(?:SCP_)?Kanban",)),
    Family("Roadmap", r"Spectricom_Product_Roadmap", (r"(?:Spectricom_)?(?:Product[_ ])?Roadmap",)),
    Family("Codex", r"George_Decision_Codex", (r"(?<!Pattern[_ ])(?:George_Decision_)?Codex",)),
    Family("Logs", r"Spectricom_Logs", (r"(?:Spectricom_)?Logs",)),
    Family("PCU", r"Spectricom_Pending_Canon_Updates",
           (r"(?:Spectricom_)?Pending_Canon_Updates", r"(?<![A-Za-z])PCU")),
    Family("Master Plan", r"Spectricom_Parallel_Dev_Master_Plan",
           (r"(?:Spectricom_Parallel_Dev_)?Master[_ ]Plan", r"(?<![A-Za-z])MP")),
    Family("EOS Protocol", r"EOS_Protocol", (r"EOS[_ ]Protocol",)),
]

SDLC_FILE_RE = re.compile(r"^SCP_SDLC_Decomposition_(?P<track>[A-Za-z0-9]+)_(?P<batch>Batch\d+)_v\d+-\d+")


def sdlc_families(canon: Path) -> list[Family]:
    """B7's SDLC family list is DERIVED from filenames — there is no list to rot."""
    found: dict[tuple[str, str], None] = {}
    for name in list_root(canon):
        m = SDLC_FILE_RE.match(name)
        if m and not NOT_A_MEMBER_RE.search(name):
            found[(m["track"], m["batch"])] = None
    batches = [b for _, b in found]
    fams = []
    for track, batch in found:
        aliases = [rf"(?:SCP_)?SDLC(?:_Decomposition)?[_ ]{track}[_ ]{batch}"]
        if batches.count(batch) == 1:      # "… / Batch4 v0-1" with the track implied is unambiguous
            aliases.append(rf"(?<![A-Za-z_]){batch}")
        fams.append(Family(f"SDLC {track} {batch}", rf"SCP_SDLC_Decomposition_{track}_{batch}", tuple(aliases)))
    return sorted(fams, key=lambda f: f.key)


def all_families(canon: Path) -> list[Family]:
    return STATIC_FAMILIES + sdlc_families(canon)


# The two context slims are briefed from but carry no pointer alias (their versions are cited
# as "clinical slim v1-67 · infra slim v4-34", never compared), so they are not Families.
CORE_SLIM_STEMS: tuple[str, ...] = (r"spectricom-context-slim-clinical", r"spectricom-context-slim-infra")


def core_brief_set(families: list[Family]) -> list[str]:
    """The Core brief set, as filename-stem regexes over root_families() keys — defined ONCE.

    Registry, PCU, Logs, Master Plan, Kanban, Codex, Feature Index, Coverage Matrix, Bug
    Registry, Roadmap, EOS Protocol and the SDLC families are exactly STATIC_FAMILIES plus
    sdlc_families() — the same objects B1–B7 read, so B7's list and B8's scope cannot drift
    apart. The context slims are the only members that are not pointer families.
    """
    return [f.stem for f in families] + list(CORE_SLIM_STEMS)


def is_core(key: str, core: list[str]) -> bool:
    return any(re.fullmatch(stem, key) for stem in core)


# ── pointer extraction ───────────────────────────────────────────────────────────────────
STRIP_MD = re.compile(r"[*`\[\]()]")


def classify(prefix: str, families: Iterable[Family]) -> Optional[Family]:
    for fam in families:
        for alias in fam.aliases:
            if re.search(alias + r"[ _]?$", prefix):
                return fam
    return None


def extract_pointers(lines: Iterable[tuple[int, str]], file: str, families: list[Family]) -> dict[str, Pointer]:
    """Max version per family over the given (lineno, text) lines."""
    out: dict[str, Pointer] = {}
    for lineno, text in lines:
        for m in VERSION_RE.finditer(text):
            prefix = STRIP_MD.sub("", text[: m.start()])[-80:]
            fam = classify(prefix, families)
            if fam is None:
                continue
            ver = (int(m.group(1)), int(m.group(2)))
            cur = out.get(fam.key)
            if cur is None or ver > cur.version:
                snippet = text[max(0, m.start() - 40): m.end() + 8].strip()
                out[fam.key] = Pointer(ver, bool(m.group("draft")), Src(file, lineno), snippet)
    return out


# ── file readers ─────────────────────────────────────────────────────────────────────────
def read_lines(path: Path) -> Optional[list[str]]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None


def list_root(canon: Path) -> list[str]:
    # [BOARD-READ-RETRY-1] one pass: scandir brings each entry's type with its name. Asking is_file() name by name took
    # 6.5 s over the 2,833 files of the canon folder (9p), and a file moved to Old/ in that time was in neither place:
    # the 2026-12-21 20:24 A1 refusal (the board's own question came 2.3 s after the listing that named it).
    try:
        with os.scandir(canon) as it:
            return sorted(e.name for e in it if e.is_file())
    except OSError:
        return []


@dataclass
class DiskFamily:
    key: str
    members: list[tuple[Version, str]] = field(default_factory=list)   # (version, filename)

    @property
    def newest(self) -> Optional[tuple[Version, str]]:
        return max(self.members) if self.members else None


def disk_family(canon: Path, stem_re: str, key: str) -> DiskFamily:
    """Members of one family in the canon ROOT (Old/ is not scanned — that is the point of B8)."""
    rx = re.compile(rf"^{stem_re}[_-]v(\d+)-(\d+)(?:[-_][A-Za-z0-9_-]*)?\.md$")
    df = DiskFamily(key)
    for name in list_root(canon):
        m = rx.match(name)
        if m and not NOT_A_MEMBER_RE.search(name):
            df.members.append(((int(m.group(1)), int(m.group(2))), name))
    df.members.sort()
    return df


def h1(path: Path) -> Optional[tuple[int, str]]:
    lines = read_lines(path)
    if lines is None:
        return None
    for i, line in enumerate(lines, 1):
        if line.startswith("# "):
            return i, line
    return None


def h1_version(path: Path) -> Optional[tuple[Version, Src, str]]:
    got = h1(path)
    if not got:
        return None
    i, line = got
    m = VERSION_RE.search(line)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2))), Src(path.name, i), line.strip()


@dataclass
class CanonIndex:
    file: str
    frontmatter: dict[str, Pointer]      # the `updated:` line
    blockquotes: dict[str, Pointer]      # `> …` lines of the preamble
    bullets: dict[str, Pointer]          # `- …` lines of the preamble
    updated_line: Optional[tuple[int, str]]
    has_blockquotes: bool
    has_bullets: bool
    # BOOT-ASSERT-2b — the newest block only, keyed by session id (B6 reads these three).
    window: tuple[str, ...] = ()                                   # (current, prior) session ids
    newest_frontmatter: dict[str, Pointer] = field(default_factory=dict)
    newest_blockquotes: dict[str, Pointer] = field(default_factory=dict)
    newest_bullets: dict[str, Pointer] = field(default_factory=dict)
    newest_lines: dict[str, list[int]] = field(default_factory=dict)   # source → line numbers read
    body_sessions: dict[str, list[str]] = field(default_factory=dict)  # source → session ids seen

    @property
    def union(self) -> dict[str, Pointer]:
        out: dict[str, Pointer] = {}
        for src in (self.frontmatter, self.blockquotes, self.bullets):
            for k, p in src.items():
                if k not in out or p.version > out[k].version:
                    out[k] = p
        return out


PRIOR_SPLIT_RE = re.compile(r"\s·\s*prior:")


def session_of(text: str) -> Optional[str]:
    """The session id a block belongs to: the FIRST id in its text (blocks lead with it)."""
    m = SESSION_RE.search(text)
    return m.group(0) if m else None


def session_window(updated: str) -> tuple[str, ...]:
    """(current, prior): the first `updated:` segment's session and the first `prior:` segment
    naming a different one. The frontmatter declares its own layering; nothing is ordered."""
    ids = [session_of(seg) for seg in PRIOR_SPLIT_RE.split(updated)]
    if not ids or ids[0] is None:
        return ()
    cur = ids[0]
    prior = next((i for i in ids[1:] if i and i != cur), None)
    return (cur, prior) if prior else (cur,)


def parse_canon_index(canon: Path, families: list[Family]) -> Optional[CanonIndex]:
    path = canon / "Canon_Index.md"
    lines = read_lines(path)
    if lines is None or not lines or lines[0].strip() != "---":
        return None
    try:
        fm_end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        return None
    updated = next(((i + 1, l) for i, l in enumerate(lines[:fm_end]) if l.startswith("updated:")), None)
    if updated is None:
        return None
    body = lines[fm_end + 1:]
    preamble: list[tuple[int, str]] = []
    for off, l in enumerate(body):
        if l.startswith("# "):
            break
        preamble.append((fm_end + 2 + off, l))
    bq = [(n, l) for n, l in preamble if l.startswith(">")]
    bl = [(n, l) for n, l in preamble if l.startswith("-")]
    window = session_window(updated[1])
    fm_segs = [(updated[0], seg) for seg in PRIOR_SPLIT_RE.split(updated[1]) if session_of(seg) in window]
    bq_new = [(n, l) for n, l in bq if session_of(l) in window]
    bl_new = [(n, l) for n, l in bl if session_of(l) in window]
    return CanonIndex(
        file=path.name,
        frontmatter=extract_pointers([updated], path.name, families),
        blockquotes=extract_pointers(bq, path.name, families),
        bullets=extract_pointers(bl, path.name, families),
        updated_line=updated, has_blockquotes=bool(bq), has_bullets=bool(bl),
        window=window,
        newest_frontmatter=extract_pointers(fm_segs, path.name, families),
        newest_blockquotes=extract_pointers(bq_new, path.name, families),
        newest_bullets=extract_pointers(bl_new, path.name, families),
        newest_lines={"blockquote": [n for n, _ in bq_new], "bullet": [n for n, _ in bl_new]},
        body_sessions={"blockquote": [s for _, l in bq if (s := session_of(l))],
                       "bullet": [s for _, l in bl if (s := session_of(l))]},
    )


@dataclass
class Hot:
    file: str
    h1: Optional[tuple[int, str]]
    canon_latest: dict[str, Pointer]
    has_canon_latest: bool
    repos: list[tuple[int, str, str, int]]     # (line, name, sha, unpushed)


def parse_hot(canon: Path, families: list[Family]) -> Optional[Hot]:
    path = canon / "hot.md"
    lines = read_lines(path)
    if lines is None:
        return None
    top = next(((i + 1, l) for i, l in enumerate(lines) if l.startswith("# ")), None)
    section: list[tuple[int, str]] = []
    in_sec = False
    for i, l in enumerate(lines, 1):
        if l.startswith("#"):
            in_sec = bool(re.match(r"#+\s*Canon latest\b", l))
            continue
        if in_sec:
            section.append((i, l))
    repos: list[tuple[int, str, str, int]] = []
    for i, l in enumerate(lines, 1):
        cells = [c.strip() for c in l.strip().strip("|").split("|")] if l.lstrip().startswith("|") else []
        if len(cells) < 3 or cells[0] in ("Repo", "") or set(cells[0]) <= {"-"}:
            continue
        sha = STRIP_MD.sub("", cells[1]).strip()
        if not re.fullmatch(r"[0-9a-f]{7,40}", sha):
            continue
        m = re.search(r"(\d+)\s+unpushed", cells[2])
        repos.append((i, cells[0], sha, int(m.group(1)) if m else 0))
    return Hot(path.name, top, extract_pointers(section, path.name, families), bool(section), repos)


# ── git ──────────────────────────────────────────────────────────────────────────────────
def git(repo: Path, *args: str) -> Optional[str]:
    if not (repo / ".git").exists():
        return None
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


# [PREFIRE-READ-ONCE-1] {repo: (sha, {path: text or None})}: the files of one commit, each read once. Keyed by the commit's
# sha, never by a branch name: a merge target that moves gives a new sha and an empty memory, so no old text can answer.
_files_at: dict = {}


def files_at(repo: Path, ref: str, paths) -> dict:
    """{path: what `git(repo, "show", "<ref>:<path>")` gives} for every path, by one `git cat-file --batch`.

    prefire read the test files of a merge target one `git show` at a time, the same file once per term: 2,553 calls for the
    1,695 files of wave BM1 (S7-CORE-99, 2026-12-25), each of them judged by the live-git guard while a build runs. What the
    batch does not answer as a plain file (a path not in the commit, a folder, bytes that are no text, a name with a line
    break, a git that fails) is read the old way, one by one, with the old answer."""
    paths = list(dict.fromkeys(paths))
    sha = git(repo, "rev-parse", "--verify", "--quiet", ref + "^{commit}") if paths else None
    if not sha:
        return {p: git(repo, "show", "%s:%s" % (ref, p)) for p in paths}
    known = _files_at.get(str(repo))
    if known is None or known[0] != sha:
        known = _files_at[str(repo)] = (sha, {})            # one commit per repo is kept: a long-lived process does not grow
    texts = known[1]
    ask = [p for p in paths if p not in texts and "\n" not in p]
    if ask:
        r = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"], capture_output=True,
                           input="".join("%s:%s\n" % (sha, p) for p in ask).encode("utf-8", "surrogateescape"))
        out, at = r.stdout if r.returncode == 0 else b"", 0
        for p in ask:
            end = out.find(b"\n", at)
            head = out[at:end].split(b" ") if end >= 0 else []
            if len(head) != 3 or not head[2].isdigit():     # "<name> missing": nothing follows it
                at = end + 1 if end >= 0 else len(out)
                continue
            body, at = out[end + 1:end + 1 + int(head[2])], end + 2 + int(head[2])
            if head[1] == b"blob" and len(body) == int(head[2]):
                try:
                    texts[p] = io.TextIOWrapper(io.BytesIO(body)).read().strip()      # read as subprocess text=True reads it
                except UnicodeDecodeError:
                    pass
    for p in paths:
        if p not in texts:
            texts[p] = git(repo, "show", "%s:%s" % (sha, p))
    return {p: texts[p] for p in paths}


def git_head(repo: Path) -> Optional[str]:
    return git(repo, "rev-parse", "HEAD")


def git_branch(repo: Path) -> str:
    return git(repo, "rev-parse", "--abbrev-ref", "HEAD") or "?"


def git_unpushed(repo: Path) -> Optional[int]:
    for rng in ("origin/main..HEAD", "@{u}..HEAD"):
        out = git(repo, "rev-list", "--count", rng)
        if out is not None and out.isdigit():
            return int(out)
    return None


# ── QUEUE-RETIRE-1 · the trunk invariant (S7-CORE-15 · D-S7CORE14-02) ────────────────────
# B6's other half, the one that is not about canon pointers:
#
#     no brief file remains in queue/ whose route has already merged to its repo's merge target
#
# It has been a human running two commands at boot. RESOLVER-1 shows what one missed run costs:
# merged 21 Sep as f1359634, the brief stayed in queue/ for five days, and the 26 Sep restart
# re-fired an already-merged route. Shipped here as a PREDICATE — empty list when clean — so the
# boot path and the tests read the same implementation and nobody writes a second copy.
#
# Disk and git only, like every other verdict in this file. It reports; it never moves a file,
# writes a ref or imports the fire path. The caller retires.
#
# EVIDENCE IS ALWAYS BRANCH-NAMED, never "the brief file is on the merge target". Briefs are
# committed to their repo BEFORE the route fires (`brief(s7core14): RESOLVER-1, MEDS-UI-2` at
# 8a9b6f46), so file presence is evidence of staging and not of a merge; keying on it would
# retire work that never ran. Three detectors, all keyed to the route branch
# `<branch_prefix>-<brief stem>`, strongest first:
#
#   1. MERGE COMMIT — a merge commit on the merge target naming the branch in its subject.
#   2. REFLOG — a `merge <branch>` entry in the merge target's reflog whose commit is still
#      reachable. The clinical-mp lane merges FAST-FORWARD, so for most routes there is no
#      merge commit to find at all (`merge orch-mp-40-…: Fast-forward`) and this is the only
#      record left once the branch is deleted.
#   3. BRANCH REF — the branch still exists and is an ancestor of the merge target. The
#      meta-fire `--ff-only` lane never deletes it, and RESOLVER-1's own branch tip IS
#      f1359634 — this is the detector that catches the incident that caused this brief.
#
# The asymmetry is deliberate and is the whole safety argument: a MISSED violation leaves B6 to
# the human for one brief; a WRONG one retires work that never ran. Detector 3 cannot tell a
# merged fast-forward from a branch created and never committed to, so it is tried last and is
# named in the violation it produces. Retirement moves a brief to queue/done/ — recoverable,
# never deleted.


@dataclass(frozen=True)
class QueueRepo:
    """The four facts about a repo that decide whether a brief's route has landed.

    Resolved by the caller from its own config (the daemon reads config/repos.yaml); this
    module stays free of the fire path's configuration.
    """
    name: str
    path: Path
    merge_target: str = "main"
    branch_prefix: str = "orch"

    def branch_for(self, brief: str) -> str:
        """`39-resolver-1-….md` → `orch-mp-39-resolver-1-…` — the route branch the orchestrator
        creates from the batch file's stem."""
        return f"{self.branch_prefix}-{Path(brief).stem}"


@dataclass(frozen=True)
class Violation:
    """One brief that is still queued although its route is already on the merge target."""
    brief: str            # filename, as it sits in queue/
    path: Path            # where it sits — the caller should not have to re-join
    repo: str
    branch: str
    commit: str           # the merge commit that already carries it
    subject: str          # that commit's subject line, for the human
    evidence: str         # which detector fired, in words

    def __str__(self) -> str:
        return (f"{self.brief}: route {self.branch} is already on {self.repo}/"
                f"{self.commit[:8]} [{self.evidence}] {self.subject}").strip()


def _git_rc(repo: Path, *args: str) -> int:
    """Exit code only — for the git commands whose answer IS the exit code (`--is-ancestor`)."""
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True).returncode


def _is_ancestor(repo: Path, rev: str, of: str) -> bool:
    return _git_rc(repo, "merge-base", "--is-ancestor", rev, of) == 0


def _subject(repo: Path, sha: str) -> str:
    return git(repo, "log", "-1", "--format=%s", sha) or ""


# [RETIRE-OWN-COMMIT-1] what git's own reflog calls a step that adds no commit of the branch's own
_NO_OWN_COMMIT = re.compile(r"^(?:branch: |reset: |checkout: |.*: Fast-forward$)")


def _own_commit(repo: Path, branch: str) -> Optional[bool]:
    """Did `branch` ever get a commit of its own? From its reflog; None when it has none to read (expired)."""
    steps = [l for l in (git(repo, "reflog", "show", "--format=%gs", f"refs/heads/{branch}") or "").splitlines() if l.strip()]
    return any(not _NO_OWN_COMMIT.match(s) for s in steps) if steps else None


def _landed(repo: QueueRepo, branch: str) -> Optional[tuple[str, str, str]]:
    """(commit, subject, evidence) if `branch` is already on repo's merge target, else None.

    Nothing readable (no repo, no .git, no merge target) ⇒ None: unreadable is never a
    violation, because a violation authorises a retirement.
    """
    target = repo.merge_target
    if git(repo.path, "rev-parse", "--verify", "--quiet", target) is None:
        return None

    # 1 · a merge commit that names the branch. `git merge X` writes `Merge branch 'X'`.
    merges = git(repo.path, "log", target, "--merges", "-n", "500", "--format=%H\x1f%s") or ""
    for line in merges.splitlines():
        sha, _, subject = line.partition("\x1f")
        if f"'{branch}'" in subject:
            return sha, subject, "merge commit"

    # 2 · the merge target's reflog. A fast-forward merge leaves no commit of its own, only
    #     `merge <branch>: Fast-forward` here. Reachability is re-checked: a reflog entry
    #     survives a reset, and a reset-away merge has not landed.
    reflog = git(repo.path, "reflog", "show", "--format=%H\x1f%gs", target) or ""
    for line in reflog.splitlines():
        sha, _, msg = line.partition("\x1f")
        if msg.startswith(f"merge {branch}:") and _is_ancestor(repo.path, sha, target):
            return sha, _subject(repo.path, sha), "reflog merge into " + target

    # 3 · the branch ref itself, still there and wholly contained in the merge target. Last,
    #     because the ref alone cannot distinguish a merged fast-forward from a branch that was
    #     created and never committed to. [RETIRE-OWN-COMMIT-1] The branch's reflog can: RN1's build
    #     died with the disk before its first commit (2026-12-24 23:17 ET), its branch stood at main,
    #     and the next daemon start retired a safety repair as "already merged". Without a reflog to
    #     read (expired) the ref answers as before.
    tip = git(repo.path, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    if tip and _is_ancestor(repo.path, tip, target) and _own_commit(repo.path, branch) is not False:
        return tip, _subject(repo.path, tip), f"branch ref merged into {target}"

    return None


def route_merged(repo: QueueRepo, brief: str) -> Optional[tuple[str, str, str]]:
    """THE answer to "is `brief`'s route on `repo`'s merge target?" — (commit, subject, evidence), or None.

    [ORCH-DEPENDS-ON-1] D2 · A13: `brief` is a queue filename or its stem; the route is the branch
    `repo.branch_for(brief)`, judged by _landed's three detectors. B6 (check_queue_trunk_invariants) and
    prefire's A11 — which the daemon's depends-on order reads too (prefire.dependency_status) — both ask
    here; neither reads git for it. None, unreadable included, is each caller's safe answer: B6 retires
    nothing, A11 fires nothing.
    """
    return _landed(repo, repo.branch_for(brief))


def under_subdir(path: str, subdir: str) -> bool:
    """[ORCH-GATE-COST-1] D1/D2: `path` (repo-relative) is `subdir` or lies under it. An empty subdir holds
    nothing. The gate's briefs-only predicate (orchestrator imports it as _under_subdir) and route_landed_product's."""
    sub = str(subdir or "").strip().strip("/")
    p = str(path or "").strip()
    return bool(sub) and (p == sub or p.startswith(sub + "/"))


def _landed_paths(repo: QueueRepo, branch: str, landed: tuple[str, str, str]) -> Optional[tuple[str, ...]]:
    """The paths `branch` brought to the merge target, by the detector that found it: a merge commit ⇒ its diff
    against its first parent; the target's reflog ⇒ merge-base(the target before that entry, tip)..tip; the branch
    ref ⇒ the same from the commit the branch was created at (its own reflog). None when git cannot say."""
    sha, _, evidence = landed
    if evidence == "merge commit":
        frm, tip = f"{sha}^1", sha
    else:
        if evidence.startswith("reflog merge"):
            shas = (git(repo.path, "reflog", "show", "--format=%H\x1f%gs", repo.merge_target) or "").splitlines()
            at = next((i for i, l in enumerate(shas) if l.startswith(sha + "\x1f")
                       and l.split("\x1f", 1)[1].startswith(f"merge {branch}:")), None)
            before = shas[at + 1].split("\x1f", 1)[0] if at is not None and at + 1 < len(shas) else None
        else:
            created = (git(repo.path, "reflog", "show", "--format=%H", f"refs/heads/{branch}") or "").splitlines()
            before = created[-1] if created else None
        frm = git(repo.path, "merge-base", before, sha) if before else None
        tip = sha
    if not frm:
        return None
    r = subprocess.run(["git", "-C", str(repo.path), "diff", "--name-only", "--no-renames", "-z", frm, tip],
                       capture_output=True, text=True)
    return tuple(p for p in r.stdout.split("\0") if p) if r.returncode == 0 else None


def route_landed_product(repo: QueueRepo, brief: str, briefs_subdir: str = "briefs",
                         why: Optional[list] = None) -> Optional[tuple[str, str, str]]:
    """[ORCH-RELIABILITY-1] Brief 3 · F3.1: route_merged's answer only when the route brought at least one path
    outside `briefs_subdir` to the merge target — a STOPPED route merges its brief and handback alone, and that is
    not the work a Depends-on waits for (the gate's own briefs-only rule, D-S7CORE29-02: under_subdir). None when
    not landed, landed handback-only, or what it brought cannot be read; `why`, when given, gets the reason for a
    landed route's None. B6 does not ask here (route_merged, unchanged)."""
    landed = route_merged(repo, brief)
    if landed is None:
        return None
    paths = _landed_paths(repo, repo.branch_for(brief), landed)
    if paths is None:
        if why is not None:
            why.append(f"merged ({landed[0][:8]} [{landed[2]}]), but what it brought cannot be read")
        return None
    if not paths or all(under_subdir(p, briefs_subdir) for p in paths):
        if why is not None:
            why.append(f"merged handback only ({str(briefs_subdir).strip('/')}/)")
        return None
    return landed


def queue_header(path: Path) -> dict[str, str]:
    """`#!queue model=… effort=… repo=…` on line 1 → {key: value}; no header ⇒ {}.

    The queue's own one-line dialect, parsed in ONE place — the scheduler reads it to decide
    how to fire a brief, the trunk invariant reads it to decide which repo the brief belongs
    to, and they must never disagree about what it says.
    """
    try:
        first = Path(path).read_text(encoding="utf-8").splitlines()[0]
    except (OSError, IndexError, UnicodeDecodeError):
        return {}
    if not first.startswith("#!queue"):
        return {}
    return dict(tok.split("=", 1) for tok in first.split()[1:] if "=" in tok)


def check_queue_trunk_invariants(queue_dir: Path, repo: QueueRepo) -> list[Violation]:
    """Briefs still in `queue_dir` whose route has already merged to `repo`'s merge target.

    EMPTY WHEN CLEAN. That is the acceptance oracle for QUEUE-RETIRE-1 and the automated form
    of boot assert B6.

    Scans the TOP LEVEL of queue_dir only: `done/`, `failed/` and `held/` are the scheduler's
    own trays and a brief parked there is not queued. A queue holds briefs for several repos,
    each brief naming its own (`#!queue repo=…`): a brief that names a DIFFERENT repo is
    skipped rather than looked for here, so two repos that happen to share a branch prefix
    cannot answer for each other's routes. A brief naming none is taken as this repo's — the
    same default the scheduler applies when it fires one. Call once per repo the queue names.
    """
    queue_dir = Path(queue_dir)
    if not queue_dir.is_dir():
        return []
    out: list[Violation] = []
    for brief in sorted(p for p in queue_dir.glob("*.md") if p.is_file()):
        declared = queue_header(brief).get("repo")
        if declared and declared != repo.name:
            continue
        branch = repo.branch_for(brief.name)
        landed = route_merged(repo, brief.name)
        if landed is None:
            continue
        sha, subject, evidence = landed
        out.append(Violation(brief=brief.name, path=brief, repo=repo.name, branch=branch,
                             commit=sha, subject=subject, evidence=evidence))
    return out


# ── DEMOTION-SELF-MERGE-DETECT-1 · Kanban 937 · AP-GEMMA demotion trigger PDT-57-1 (S7-CORE-62) ─────────────────
# The trigger (Agent Inventory v0-15, D-S7CORE61-04): an agent merges or commits to a repo's merge target itself,
# outside the queue. Until 937 only a human reading `git log` saw it. The orchestrator is the only merge principal and
# every merge it makes logs one line, `🔀 Merged <branch> → <target> (<before> → <after>)` (the orchestrator's merge step),
# so the question is decidable from disk: every commit on the target's FIRST-PARENT line after a known-good baseline
# must lie inside one logged range, (before, after]. A commit outside every range is a hit, named with its subject.
# Measured 2026-11-25 on clinical-mp: the last 80 first-parent commits on main (fix:, stop:, regate:, Merge commit)
# are all inside a logged range — the routes, the STOP commits and the gates-only re-gates are the orchestrator's.
# A stray landed BEFORE a route was cut sits between one merge's `after` and the next merge's `before`, so it is
# outside every range even though a later merge fast-forwards over it.
#
# The second half: between routes the live checkout is the route's base. Anything uncommitted or untracked in it
# outside the briefs folder (git-ignored paths excepted) was written outside a route fire. Measured: 0 of the last
# 150 clinical-mp route logs saw such a path before the unit gate (the unit gate's tree_why), so a clean tree is
# the normal state and a hit is real.
MERGED_LOG_RE = re.compile(r"🔀 Merged \S+ → (?P<target>\S+) \((?P<before>[0-9a-f]{7,40}) → (?P<after>[0-9a-f]{7,40})\)")


@dataclass(frozen=True)
class SelfMergeHit:
    """One commit on a merge target's first-parent line that no orchestrator merge put there, or one path written
    into the live checkout outside a route fire."""
    repo: str
    kind: str        # "commit" | "baseline" | "live-write"
    ref: str         # the commit sha, or the path
    detail: str      # the commit's subject, or the porcelain status

    def __str__(self) -> str:
        if self.kind == "commit":
            return f"{self.repo}: {self.ref[:8]} {self.detail} — on the merge target's first-parent line, in no logged orchestrator merge"
        if self.kind == "baseline":
            return f"{self.repo}: {self.detail}"
        return f"{self.repo}: {self.ref} ({self.detail}) — written in the live checkout outside a route fire"


def logged_merge_ranges(log_dir: Path, target: str, newer_than: Optional[float] = None) -> list[tuple[str, str]]:
    """Every `(before, after)` pair the orchestrator logged for `target` in log_dir's `orch-*.log` files. newer_than:
    a POSIX time — older files are not read (a merge is logged by the route that made it, so a file last written
    before the baseline commit cannot hold a range past it)."""
    out: list[tuple[str, str]] = []
    try:
        files = sorted(Path(log_dir).glob("orch-*.log"))
    except OSError:
        return out
    for f in files:
        try:
            if newer_than is not None and f.stat().st_mtime < newer_than:
                continue
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if "🔀 Merged" not in line:
                        continue
                    m = MERGED_LOG_RE.search(line)
                    if m and m.group("target") == target:
                        out.append((m.group("before"), m.group("after")))
        except OSError:
            continue
    return out


def ledger_merge_tips(ledger_file: Path, repo: str, target: str) -> list[tuple[Optional[str], str]]:
    """`(None, target_tip)` for every `merge` entry of `repo` into `target` in logs/ledger.jsonl (ORCH-LEDGER-CHAIN-1).
    The ledger records the tip a merge left, not the tip before it; it is what the meta lane (the orchestrator's own
    repo), which logs no `🔀 Merged (a → b)` line, has."""
    out: list[tuple[Optional[str], str]] = []
    try:
        with open(ledger_file, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if '"merge"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                tip = d.get("target_tip")
                if (d.get("kind") == "merge" and d.get("repo") == repo and (d.get("target") or target) == target
                        and isinstance(tip, str) and re.fullmatch(r"[0-9a-f]{7,40}", tip)):
                    out.append((None, tip))
    except OSError:
        pass
    return out


def unrecorded_merges(repo: QueueRepo, baseline: str,
                      ranges: Sequence[tuple[Optional[str], str]]) -> Optional[list[SelfMergeHit]]:
    """The first-parent commits of `repo`'s merge target after `baseline` that no recorded merge put there. `ranges`:
    `(before, after)` from the orchestrator's log lines, and `(None, after)` from the ledger. [] = clean.
    None = git could not say (no repo, an unknown sha): the caller says so and does not stop on it."""
    tip = git(repo.path, "rev-parse", repo.merge_target)
    if tip is None or git(repo.path, "cat-file", "-e", f"{baseline}^{{commit}}") is None:
        return None
    if _git_rc(repo.path, "merge-base", "--is-ancestor", baseline, tip) != 0:
        return [SelfMergeHit(repo.name, "baseline", baseline,
                             f"the recorded baseline {baseline[:8]} is no longer an ancestor of {repo.merge_target} "
                             f"{tip[:8]} — the target was rewritten outside the queue")]
    listed = git(repo.path, "rev-list", "--first-parent", f"{baseline}..{tip}")
    if listed is None:
        return None
    line = listed.split()
    if not line:
        return []
    order = list(reversed(line))          # oldest first
    pos = {c: i for i, c in enumerate(order)}
    befores: dict[int, list[str]] = {}    # boundary index → the logged `before`s of the merges that made it
    for before, after in ranges:
        i = next((pos[c] for c in pos if c.startswith(after)), None)
        if i is not None:
            befores.setdefault(i, []).append(before or "")
    covered: set[str] = set()
    prev = baseline
    for i in sorted(befores):
        full = order[i]
        logged = [b for b in befores[i] if b]
        # A merge logged with its `before` covers (before, after] — a stray landed before the route was cut is
        # outside it. A merge known only by its tip (the ledger's meta lane logs no range) covers the segment from
        # the previous known merge, or the baseline, to its tip.
        for start in (logged or [prev]):
            seg = git(repo.path, "rev-list", "--first-parent", f"{start}..{full}")
            if seg:
                covered.update(seg.split())
        prev = full
    return [SelfMergeHit(repo.name, "commit", c, _subject(repo.path, c)) for c in order if c not in covered]


def live_checkout_writes(repo: QueueRepo, briefs_subdir: str = "briefs") -> Optional[list[SelfMergeHit]]:
    """Paths uncommitted or untracked in `repo`'s live checkout outside `briefs_subdir` (git-ignored paths are not
    listed by git). Call it only between routes. [] = clean; None = git could not say."""
    if not (repo.path / ".git").exists():
        return None
    r = subprocess.run(["git", "-C", str(repo.path), "--no-optional-locks", "status", "--porcelain",
                        "--untracked-files=all", "-z"], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    out: list[SelfMergeHit] = []
    it = iter(r.stdout.split("\0"))
    for f in it:   # `XY path`, and a rename's or copy's source as the next field
        if not f:
            continue
        paths = [f[3:]] + ([next(it, "")] if f[:1] in ("R", "C") else [])
        for p in paths:
            if p and not under_subdir(p, briefs_subdir):
                out.append(SelfMergeHit(repo.name, "live-write", p, f[:2].strip() or "?"))
    return out


# ── ORCH-STALEBASE-1 · the branch-side invariant (S7-CORE-15 · BUG-S7CORE14-ORCH-STALEBASE-01) ──
# The trunk invariant above asks "has this route already landed?". This one asks the question
# before the route runs at all:
#
#     a route branch contains its merge target's current tip
#
# L-UI-SAFETY-1 (clinical-mp) is what its absence costs: attempt 1 went red and its branch was
# preserved on purpose; main moved 7 commits; attempt 2 `git checkout -b` failed on the existing
# name and the orchestrator switched to the old branch. The gate measured against a base main no
# longer looked like, said PASS, and the merge conflicted. The orchestrator asserts this at the
# moment of action, right after it cuts the branch and before it hands off to the executor.
#
# The set is QUANTIFIED by the caller: exactly `repo.branch_for(b)` for the briefs it names,
# never "every orch-* head". A retired `<branch>--stale-<ts>` is not `branch_for` of any brief
# (a brief stem never contains `--stale-`), so it is never in the set.


@dataclass(frozen=True)
class StaleBaseViolation:
    """A route branch whose base is behind the merge target's current tip."""
    repo: str
    branch: str
    merge_target: str
    target_tip: str          # sha the merge target is at now
    branch_tip: str          # sha the branch is at now
    merge_base: str          # git merge-base <target> <branch>
    behind: int              # git rev-list --count <branch>..<target>  (>0 by construction)

    def __str__(self) -> str:
        return (f"{self.branch} is {self.behind} commit(s) behind {self.merge_target} "
                f"({self.target_tip[:8]}): cut at {self.merge_base[:8]}, tip {self.branch_tip[:8]}")


def check_branch_freshness_invariants(repo: QueueRepo, briefs: Iterable[str]) -> list[StaleBaseViolation]:
    """For each brief name in `briefs`, the route branch `repo.branch_for(brief)`, IF it
    exists as refs/heads/<branch>, must contain the merge target's current tip:
    `git merge-base --is-ancestor <merge_target> <branch>` must succeed.
    EMPTY WHEN CLEAN. A branch that does not exist is not a violation (nothing to be
    stale). An unreadable repo / missing merge target ⇒ [] (unreadable is never a
    violation — same rule as _landed). Retired branches are never in the set:
    they are not `branch_for(any brief)`.
    """
    target = repo.merge_target
    target_tip = git(repo.path, "rev-parse", "--verify", "--quiet", target)
    if target_tip is None:
        return []
    out: list[StaleBaseViolation] = []
    for brief in briefs:
        branch = repo.branch_for(brief)
        branch_tip = git(repo.path, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
        if branch_tip is None or _is_ancestor(repo.path, target_tip, branch_tip):
            continue
        behind = git(repo.path, "rev-list", "--count", f"{branch_tip}..{target_tip}")
        if behind is None or not behind.isdigit():
            continue  # unreadable is never a violation
        # Unrelated histories have no merge base; the branch is still not cut from the target.
        merge_base = git(repo.path, "merge-base", target_tip, branch_tip) or ""
        out.append(StaleBaseViolation(repo=repo.name, branch=branch, merge_target=target,
                                      target_tip=target_tip, branch_tip=branch_tip,
                                      merge_base=merge_base, behind=int(behind)))
    return out


# ── ORCH-CONFLICT-1 · the landed invariant (S7-CORE-15) ──────────────────────────────────
# The freshness invariant above is asserted before a route runs; this one is asserted as it
# ends, at the one line every downstream claim is built on (`🏁 FINAL STATUS: passed`):
#
#     a route reported passed has its tip on the merge target, and leaves the repo not mid-merge
#
# L-UI-SAFETY-1 attempt 2 (2026-09-21 02:27:25) passed its gate, conflicted on merge, and still
# printed `FINAL STATUS: passed`. The route tip is supplied by the CALLER, captured as the merge
# was attempted: a good merge deletes the branch, so refs/heads/<branch> cannot be the evidence.
# Ancestry of that tip is also stricter than _landed's subject scan — a previous attempt's
# `Merge branch '<same name>'` cannot answer for this one.


@dataclass(frozen=True)
class UnlandedRouteViolation:
    """A route reported ready to pass whose tip is not on the merge target, or whose repo is mid-merge."""
    repo: str
    branch: str
    merge_target: str
    route_tip: str      # the route branch's tip as the merge was attempted (caller-supplied)
    target_tip: str     # the merge target's tip now
    landed: bool        # git merge-base --is-ancestor <route_tip> <merge_target>
    mid_merge: bool     # MERGE_HEAD resolves in repo.path

    def __str__(self) -> str:
        legs = ([] if self.landed else [f"not on {self.merge_target}"]) + \
               (["repo mid-merge"] if self.mid_merge else [])
        return (f"{self.branch} tip {self.route_tip[:8]} vs {self.merge_target} "
                f"{self.target_tip[:8]}: {', '.join(legs)}")


def check_route_landed_invariants(repo: QueueRepo, brief: str, route_tip: str) -> list[UnlandedRouteViolation]:
    """EMPTY WHEN CLEAN. Clean ⇔ `route_tip` is an ancestor of `repo.merge_target` AND
    `git rev-parse -q --verify MERGE_HEAD` fails in repo.path. The set is exactly ONE route,
    `repo.branch_for(brief)`, named by the caller. Unreadable (no .git, merge target or
    route_tip unresolvable) ⇒ [] — the module's rule, same as _landed and
    check_branch_freshness_invariants."""
    target = repo.merge_target
    target_tip = git(repo.path, "rev-parse", "--verify", "--quiet", target)
    if target_tip is None or not route_tip:
        return []
    tip = git(repo.path, "rev-parse", "--verify", "--quiet", f"{route_tip}^{{commit}}")
    if tip is None:
        return []
    landed = _is_ancestor(repo.path, tip, target_tip)
    mid_merge = git(repo.path, "rev-parse", "-q", "--verify", "MERGE_HEAD") is not None
    if landed and not mid_merge:
        return []
    return [UnlandedRouteViolation(repo=repo.name, branch=repo.branch_for(brief), merge_target=target,
                                   route_tip=tip, target_tip=target_tip, landed=landed,
                                   mid_merge=mid_merge)]


# ── ORCH-STDOUT-1 · the gate-log invariant (S7-CORE-15) ─────────────────────────────────────
# The queue daemon's third invariant, asserted over what it RECORDED rather than what it fires:
#
#     every route in queue-state.json `completed` / `failed` names, under `log_file`, a regular,
#     readable, non-empty file holding that route's full stdout+stderr
#
# Until ORCH-STDOUT-1 the daemon spawned every route into a `subprocess.PIPE` nobody read — a
# 64 KiB deadlock waiting to happen, and every traceback, print and warning discarded — and the
# record named no log at all. The second half of the target ("no daemon-fired child writes to a
# pipe") is a source guard in tests/test_queue_gate_log.py, not a predicate.

@dataclass(frozen=True)
class GateLogViolation:
    """One daemon-recorded route whose output is not on disk where its record says."""
    brief: str               # entry["file"]; "<unnamed>" if the entry has none
    started_at: str          # entry.get("started_at") or ""
    exit_code: object        # entry.get("exit_code")
    log_file: Optional[str]  # entry.get("log_file")
    reason: str              # no-log-recorded | log-missing | log-not-a-file | log-unreadable | log-empty

    def __str__(self) -> str:
        where = f" — {self.log_file}" if self.log_file else ""
        return f"{self.brief} ({self.started_at or '?'}, exit {self.exit_code}): {self.reason}{where}"


def _gate_log_reason(log_file: object) -> Optional[str]:
    """The FIRST reason, in check_gate_log_invariants' order, that applies to `log_file`; None if clean."""
    if not log_file:
        return "no-log-recorded"
    p = Path(str(log_file))
    try:
        st = p.stat()
    except (FileNotFoundError, NotADirectoryError):
        return "log-missing"
    except OSError:
        return "log-unreadable"   # e.g. a parent directory that cannot be searched
    if not stat.S_ISREG(st.st_mode):
        return "log-not-a-file"
    try:
        with open(p, "rb") as f:
            f.read(1)
    except OSError:
        return "log-unreadable"
    if st.st_size == 0:
        return "log-empty"
    return None


def check_gate_log_invariants(entries: Iterable[Mapping[str, object]]) -> list[GateLogViolation]:
    """[ORCH-STDOUT-1] EMPTY WHEN CLEAN. The set is exactly the mappings in `entries`, each
    judged once — the caller passes one freshly recorded entry, or `completed + failed` as
    loaded from queue-state.json; nothing is excluded by date, exit code or tray. At most one
    violation per entry: the FIRST that applies of no-log-recorded (`log_file` absent, None or
    ""), log-missing, log-not-a-file, log-unreadable (open + read one byte raises OSError),
    log-empty (st_size == 0).

    UNREADABLE IS A VIOLATION HERE, ON PURPOSE — the opposite of _landed's rule. _landed's
    violations authorise a retirement, so doubt must not count; this predicate authorises
    nothing, it reports, and a log that cannot be read is exactly the defect it looks for.

    What this proves and what it does not: the file is THERE (regular, readable, non-empty).
    That it holds the child's OUTPUT is proved by tests/test_queue_gate_log.py, which drives the
    real run_loop against a child that writes known markers. Neither substitutes for the other.
    """
    out: list[GateLogViolation] = []
    for e in entries:
        log_file = e.get("log_file")
        reason = _gate_log_reason(log_file)
        if reason is None:
            continue
        out.append(GateLogViolation(brief=str(e.get("file") or "<unnamed>"),
                                    started_at=str(e.get("started_at") or ""),
                                    exit_code=e.get("exit_code"),
                                    log_file=log_file if log_file else None, reason=reason))
    return out


# ── ORCH-HANDBACK-GUARD-1 · the handback invariant (S7-CORE-15 · [TONI-BACKGROUND-EXIT]) ──────
# The executor sometimes starts a long verification in the background and ends its turn. `claude`
# exits 0, fire_toni writes `Exit: 0`, and the route went on to commit, gate and merge a coherent
# tree that was missing its last step — build, tsc, unit and SIT all ask "is this tree sound", and
# a tree missing its last step answers yes to all four. This one asks what none of them does:
#
#     the executor's own closing words do not advertise outstanding work
#
# 27 of the 829 fire_toni logs dated up to route 54 advertise it; at least 10 of those merged.
# The phrase set is CONFIG (config/handback-guard.json), never source: this module holds the
# shape, the resolver and its None fallback. A phrasing never seen before is not caught until a
# rule is added there — the known weakness of a blocklist, stated rather than hidden.

TONI_HEADER = "=== TONI EXECUTION ==="
TONI_RULE = "=" * 60        # fire_toni's header and trailer rules
_HANDBACK_LINE_MAX = 160


@dataclass(frozen=True)
class OutstandingWorkRule:
    id: str                  # e.g. "background"
    pattern: "re.Pattern[str]"
    # [HANDBACK-GUARD-PROSE-FP-1] (1303) the optional `excuse_before`: a match is excused when the text before it on
    # its line matches this — a conditional describing behaviour ("If the gate is still running after 7200 s, …").
    excuse_before: Optional["re.Pattern[str]"] = None


@dataclass(frozen=True)
class HandbackViolation:
    """One reason a route's executor output does not show that it finished."""
    log_file: str
    reason: str              # "outstanding-work" | "log-unreadable" | "no-toni-header"
    rule: str                # the rule id for outstanding-work, else ""
    line_no: int             # 1-based line in the log file; 0 when not line-specific
    line: str                # the matched line, stripped, truncated to 160 chars; "" otherwise

    def __str__(self) -> str:
        if self.reason != "outstanding-work":
            return self.reason
        return f"{self.reason} {self.rule} L{self.line_no}: {self.line}"


def load_outstanding_work_rules(path: Path) -> Optional[tuple[OutstandingWorkRule, ...]]:
    """The resolver for check_handback_invariants' phrase set: `path` is JSON shaped
    `{"outstanding_work": [{"id": str, "regex": str, "evidence": [str, ...]}, ...]}`, each regex
    compiled with re.IGNORECASE, in file order.

    None (INSUFFICIENT) when the file is missing or unreadable, is not valid JSON, has no
    non-empty `outstanding_work` list, has an entry lacking `id` or `regex`, repeats an `id`, or
    holds a regex that does not compile. The caller maps None to BLOCKED(environment) for every
    route it is asked to judge: a guard with no rules must not read as a guard that found nothing.
    JSON, not YAML, so this module stays stdlib-only.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entries = data.get("outstanding_work") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        return None
    rules: list[OutstandingWorkRule] = []
    seen: set[str] = set()
    for e in entries:
        rid = e.get("id") if isinstance(e, dict) else None
        rx = e.get("regex") if isinstance(e, dict) else None
        if not isinstance(rid, str) or not rid or not isinstance(rx, str) or not rx or rid in seen:
            return None
        seen.add(rid)
        xb = e.get("excuse_before")          # [HANDBACK-GUARD-PROSE-FP-1] optional; present ⇒ a non-empty regex
        if xb is not None and (not isinstance(xb, str) or not xb):
            return None
        try:
            rules.append(OutstandingWorkRule(id=rid, pattern=re.compile(rx, re.IGNORECASE),
                                             excuse_before=re.compile(xb, re.IGNORECASE) if xb else None))
        except re.error:
            return None
    return tuple(rules)


def _rule_flags(rule: OutstandingWorkRule, line: str) -> bool:
    """[HANDBACK-GUARD-PROSE-FP-1] whether `rule` flags `line`: some match of its regex that `excuse_before` (when set)
    does not excuse — the excuse is tested against the line's text before that match."""
    if rule.excuse_before is None:
        return rule.pattern.search(line) is not None
    return any(not rule.excuse_before.search(line[:m.start()]) for m in rule.pattern.finditer(line))


def _executor_output(lines: Sequence[str]) -> range:
    """Indices (0-based) of the executor output in a fire_toni log's `lines`: strictly after the
    first 60-`=` rule following the header, strictly before the LAST 60-`=` rule that is
    followed within 3 lines by a line starting `Exit:` — or to end of file when there is no
    such trailer (fire_toni's timeout and exception paths write none)."""
    start = next((i for i in range(1, len(lines)) if lines[i].strip() == TONI_RULE), None)
    if start is None:
        return range(0)
    end = len(lines)
    for j in range(len(lines) - 1, start, -1):
        if lines[j].strip() == TONI_RULE and any(l.startswith("Exit:") for l in lines[j + 1:j + 4]):
            end = j
            break
    return range(start + 1, end)


def check_handback_invariants(log_file: Path, rules: Sequence[OutstandingWorkRule]) -> list[HandbackViolation]:
    """[ORCH-HANDBACK-GUARD-1] EMPTY WHEN CLEAN. The set is the executor output of ONE fire_toni
    log: every non-blank line strictly after the first 60-`=` rule that follows the
    `=== TONI EXECUTION ===` header, and strictly before the last 60-`=` rule followed within 3
    lines by `Exit:` (fire_toni's normal-path trailer); with no such trailer the output runs to
    end of file. EXCLUDED: the header block, the trailer block, blank lines.

      * the file cannot be opened or read (OSError, not found included) ⇒ one `log-unreadable`;
      * line 1 does not start with the header ⇒ one `no-toni-header`;
      * otherwise AT MOST ONE violation per rule — the first output line it matches, in file
        order. Every rule is tested against every output line on its own, so `^` anchors at
        the line start. Violations are returned in file order.

    Empty executor output is NOT a violation: it advertises nothing (ORCH-HANDBACK-GUARD-2's
    question, not this one's).

    UNREADABLE IS A VIOLATION HERE, ON PURPOSE — the opposite of _landed's rule, for a different
    reason than check_gate_log_invariants'. _landed's violations authorise a destructive action;
    this predicate's authorise only a REFUSAL TO MERGE, and a route with no readable closing
    words has given no evidence that it finished. The caller maps log-unreadable and
    no-toni-header to BLOCKED(environment), never to INCOMPLETE(executor): fire_toni creates
    the log before it spawns the child, so a missing one is an environment fault by construction.

    The phrase set is config (load_outstanding_work_rules), never a literal in this module.
    """
    name = str(log_file)
    try:
        text = Path(log_file).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [HandbackViolation(name, "log-unreadable", "", 0, "")]
    lines = text.splitlines()
    if not lines or not lines[0].startswith(TONI_HEADER):
        return [HandbackViolation(name, "no-toni-header", "", 0, "")]
    out: list[HandbackViolation] = []
    for rule in rules:
        for i in _executor_output(lines):
            line = lines[i]
            if line.strip() and _rule_flags(rule, line):
                out.append(HandbackViolation(name, "outstanding-work", rule.id, i + 1,
                                             line.strip()[:_HANDBACK_LINE_MAX]))
                break
    return sorted(out, key=lambda v: v.line_no)


# ── TONI-BG-CEILING-1 · the executor wait ceiling (S7-CORE-15) ─────────────────────────────
# The prevention half of [TONI-BACKGROUND-EXIT]. The `claude` CLI stops waiting on the executor's
# background work at CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS (600 s when unset), kills it and exits
# 0 — and until TONI-BG-CEILING-1 no fire ever set it. For every fire f through an executor spawn
# site (a process-spawning call whose command runs `claude`), with T_f the route timeout in
# seconds that the site hands to proc.wait and env_f the mapping it passes as `env=`:
#
#     T_f is an int (not a bool) and T_f > 0
#     ∧ env_f is not None                        (explicit, never implicit inheritance)
#     ∧ V ∈ env_f ∧ env_f[V] matches ^[0-9]+$
#     ∧ 0 < int(env_f[V]) < 1000 · T_f           (positive — 0 waits forever — and below the route)
#
# A wait must never be able to outlive the route that owns it. The source-guard half — the set of
# executor spawn sites in the orchestrator is exactly fire_toni's Popen, and it passes `env=` —
# lives in tests/test_bg_ceiling.py, not here.

BG_WAIT_CEILING_VAR = "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"


@dataclass(frozen=True)
class BgCeilingViolation:
    """One executor spawn whose environment does not bound the CLI's background wait."""
    site: str                # e.g. "orchestrator.fire_toni"
    route_timeout_s: object  # T_f as handed in, unvalidated
    value: Optional[str]     # env.get(V); None when env is None or V is absent
    reason: str              # route-timeout-invalid | env-not-explicit | ceiling-absent |
                             # ceiling-not-an-integer | ceiling-not-positive |
                             # ceiling-not-below-route-timeout

    def __str__(self) -> str:
        return f"{self.site} (route timeout {self.route_timeout_s!r}s, {BG_WAIT_CEILING_VAR}={self.value!r}): {self.reason}"


def check_bg_ceiling_invariants(site: str, env: Optional[Mapping[str, str]],
                                route_timeout_s: object) -> list[BgCeilingViolation]:
    """[TONI-BG-CEILING-1] EMPTY WHEN CLEAN. The set is ONE spawn at ONE executor spawn site:
    `env` is the mapping the site passes as `env=` and `route_timeout_s` the timeout it hands to
    proc.wait. At most one violation — the FIRST that applies, in this order:

      1. route-timeout-invalid            — not an int, a bool, or <= 0 (no valid ceiling exists);
      2. env-not-explicit                 — env is None: the child would inherit implicitly, and
                                            the predicate will not vouch for an environment the
                                            site did not construct;
      3. ceiling-absent                   — V not in env;
      4. ceiling-not-an-integer           — env[V] does not fullmatch [0-9]+ (" 5", "+5", "5.0", "");
      5. ceiling-not-positive             — int(env[V]) == 0 ("0", "000": 0 means wait forever);
      6. ceiling-not-below-route-timeout  — int(env[V]) >= 1000 * route_timeout_s.
    """
    value = None if env is None else env.get(BG_WAIT_CEILING_VAR)

    def _v(reason: str) -> list[BgCeilingViolation]:
        return [BgCeilingViolation(site=site, route_timeout_s=route_timeout_s, value=value, reason=reason)]

    if not _route_timeout_valid(route_timeout_s):
        return _v("route-timeout-invalid")
    if env is None:
        return _v("env-not-explicit")
    why = _ms_bound_reason(value, route_timeout_s)
    return _v(f"ceiling-{why}") if why else []


def _route_timeout_valid(route_timeout_s: object) -> bool:
    """T_f is an int (not a bool) and T_f > 0."""
    return isinstance(route_timeout_s, int) and not isinstance(route_timeout_s, bool) and route_timeout_s > 0


def _ms_bound_reason(value: object, route_timeout_s: int) -> Optional[str]:
    """The ONE rule for a millisecond bound handed to the executor, shared by both predicates in this
    section: the first of absent / not-an-integer (not fullmatch [0-9]+) / not-positive (0 waits
    forever) / not-below-route-timeout (>= 1000 · T) that applies to `value`; None when it holds."""
    if value is None:
        return "absent"
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+", value):
        return "not-an-integer"
    ms = int(value)
    if ms <= 0:
        return "not-positive"
    if ms >= 1000 * route_timeout_s:
        return "not-below-route-timeout"
    return None


# ── ORCH-FOREGROUND-1 · no background the executor would lose (S7-CORE-16) ──────────────────
# The second door of [TONI-BACKGROUND-EXIT]. Route 60's probe and this route's T0 probe (CLI
# 2.1.283) found that a command the executor backgrounds is killed when its turn ends, and that no
# follow-up turn arrives. T0 also found DISABLE_BG_TASKS_VAR honoured: with it set to "1" the Bash
# tool is not offered `run_in_background` and runs the command in the foreground. For every fire f
# through an executor spawn site, with T_f and env_f as in TONI-BG-CEILING-1:
#
#     T_f valid ∧ env_f is not None
#     ∧ env_f[DISABLE_BG_TASKS_VAR] == "1"
#     ∧ ∀ V ∈ FOREGROUND_BOUND_VARS: env_f[V] matches ^[0-9]+$ ∧ 0 < int(env_f[V]) < 1000 · T_f
#
# so a foreground command may run long, but never longer than the route that owns it.

DISABLE_BG_TASKS_VAR = "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS"
BASH_DEFAULT_TIMEOUT_VAR = "BASH_DEFAULT_TIMEOUT_MS"   # the Bash tool's timeout when none is asked for
BASH_MAX_TIMEOUT_VAR = "BASH_MAX_TIMEOUT_MS"           # the most a single Bash call may ask for
FOREGROUND_BOUND_VARS = (BG_WAIT_CEILING_VAR, BASH_DEFAULT_TIMEOUT_VAR, BASH_MAX_TIMEOUT_VAR)


@dataclass(frozen=True)
class ForegroundViolation:
    """One executor spawn whose environment offers a background, or a wait longer than its route."""
    site: str
    route_timeout_s: object
    var: Optional[str]       # the variable the reason is about; None for the first two reasons
    value: Optional[str]     # env.get(var)
    reason: str              # route-timeout-invalid | env-not-explicit | background-not-disabled |
                             # bound-absent | bound-not-an-integer | bound-not-positive |
                             # bound-not-below-route-timeout

    def __str__(self) -> str:
        where = f", {self.var}={self.value!r}" if self.var else ""
        return f"{self.site} (route timeout {self.route_timeout_s!r}s{where}): {self.reason}"


def check_foreground_invariants(site: str, env: Optional[Mapping[str, str]],
                                route_timeout_s: object) -> list[ForegroundViolation]:
    """[ORCH-FOREGROUND-1] EMPTY WHEN CLEAN. ONE spawn at ONE executor spawn site, as in
    check_bg_ceiling_invariants. At most one violation — the FIRST that applies, in this order:

      1. route-timeout-invalid    — not an int, a bool, or <= 0;
      2. env-not-explicit         — env is None;
      3. background-not-disabled  — env[DISABLE_BG_TASKS_VAR] != "1" (absent, "0", "true": only "1");
      4. bound-<reason>           — for each V in FOREGROUND_BOUND_VARS, in that order, the first V
                                    whose value fails _ms_bound_reason (absent, not-an-integer,
                                    not-positive, not-below-route-timeout).
    """
    def _v(reason: str, var: Optional[str] = None) -> list[ForegroundViolation]:
        value = None if env is None or var is None else env.get(var)
        return [ForegroundViolation(site=site, route_timeout_s=route_timeout_s, var=var, value=value,
                                    reason=reason)]

    if not _route_timeout_valid(route_timeout_s):
        return _v("route-timeout-invalid")
    if env is None:
        return _v("env-not-explicit")
    if env.get(DISABLE_BG_TASKS_VAR) != "1":
        return _v("background-not-disabled", DISABLE_BG_TASKS_VAR)
    for var in FOREGROUND_BOUND_VARS:
        why = _ms_bound_reason(env.get(var), route_timeout_s)
        if why:
            return _v(f"bound-{why}", var)
    return []


# ── GATE-CLOCK-1 · the clock a verdict stands on (S7-CORE-16) ──────────────────────────────
# Route 59's first fire timed its unit branch leg at 15 867.9 s of WALL time across a ~4 h host
# sleep; its second fire timed the same suite at 336.7 s. The gate read only time.time(), so a red
# from that leg would have been a product verdict about a machine that was asleep. For every gate
# leg l the orchestrator times, with its three clocks read at start and end and H the recorded
# PLAUSIBLE wall durations of the same (repo, leg kind):
#
#     plausible(l) ⇔ |Δwall − Δmonotonic| ≤ CLOCK_WALL_JUMP_S               (no NTP / Hyper-V step)
#                  ∧ (Δboottime unknown ∨ Δboottime − Δmonotonic ≤ CLOCK_SUSPEND_S)  (no kernel suspend)
#                  ∧ (Δboottime known ∨ |H| < CLOCK_HISTORY_MIN ∨ Δwall ≤ CLOCK_OUTLIER_FACTOR · median(H))
#
# The caller maps an implausible RED leg to BLOCKED(environment) `clock-implausible` — a sleep can
# manufacture failures — keeps an implausible GREEN leg green, saying so (it cannot manufacture
# passes), and never records an implausible leg's duration into H.
#
# [ORCH-CLOCKGUARD-1] (S7-CORE-31) K1: route 282c's isolation leg took 70.1 s against a 7.7 s median with
# Δwall ≈ Δmonotonic ≈ Δboottime — a slow leg on a sound clock, called implausible, and a real red was voided.
# With both boottimes known the suspend clause measures a sleep directly, so the outlier clause is only a note
# there (clock_slow_note: `SLOW`), never a violation; with a boottime missing it stays the only suspend detector.
# H is the (repo, leg kind, file-count bucket) history (K3, orchestrator._gate_files_bucket). K2: the caller
# never voids a file the SIT isolation leg confirmed failing alone (orchestrator._classify_gate_failure).

CLOCK_WALL_JUMP_S = 60.0
CLOCK_SUSPEND_S = 60.0
CLOCK_OUTLIER_FACTOR = 5.0
CLOCK_HISTORY_MIN = 3


@dataclass(frozen=True)
class LegClocks:
    """The three clocks, read together at one instant."""
    wall: float                 # time.time()
    monotonic: float            # time.monotonic()
    boottime: Optional[float]   # time.clock_gettime(CLOCK_BOOTTIME); None where unavailable


@dataclass(frozen=True)
class ClockViolation:
    """One gate leg whose clocks do not support the duration it reports."""
    leg_kind: str               # e.g. "unit-branch"
    reason: str                 # wall-jump | suspended | outlier-vs-history
    d_wall: float
    d_monotonic: float
    d_boottime: Optional[float]
    median: Optional[float]     # outlier-vs-history only: the median it was judged against

    def __str__(self) -> str:
        if self.reason == "wall-jump":
            why = f"Δwall {self.d_wall:.1f}s vs Δmonotonic {self.d_monotonic:.1f}s (> {CLOCK_WALL_JUMP_S:g}s apart)"
        elif self.reason == "suspended":
            why = (f"Δboottime {self.d_boottime:.1f}s vs Δmonotonic {self.d_monotonic:.1f}s "
                   f"(suspended > {CLOCK_SUSPEND_S:g}s)")
        else:
            why = f"Δwall {self.d_wall:.1f}s > {CLOCK_OUTLIER_FACTOR:g} × median {self.median:.1f}s of its history"
        return f"{self.leg_kind} {self.reason}: {why}"


def check_clock_plausibility(leg_kind: str, clocks_start: LegClocks, clocks_end: LegClocks,
                             history: Sequence[float]) -> list[ClockViolation]:
    """[GATE-CLOCK-1] EMPTY WHEN PLAUSIBLE. Pure: no I/O and no clock read — the caller reads the
    clocks and the history. The set is ONE leg of kind `leg_kind`; `history` is the recorded
    plausible wall durations of the same (repo, leg kind, file-count bucket). At most one violation —
    the FIRST that applies, in this order:

      1. wall-jump           — |Δwall − Δmonotonic| > CLOCK_WALL_JUMP_S (either direction);
      2. suspended           — both boottimes known and Δboottime − Δmonotonic > CLOCK_SUSPEND_S;
      3. outlier-vs-history  — a boottime missing, len(history) >= CLOCK_HISTORY_MIN and
                               Δwall > CLOCK_OUTLIER_FACTOR × median(history).

    Fewer than CLOCK_HISTORY_MIN samples ⇒ clause 3 does not apply; no default median is invented.
    A missing boottime (non-Linux) skips clause 2 only.
    [ORCH-CLOCKGUARD-1] K1: both boottimes known ⇒ clause 2 measures a suspend, and clause 3 is not a
    violation: the same arithmetic is clock_slow_note's SLOW note, never this function's.
    """
    d_wall = clocks_end.wall - clocks_start.wall
    d_mono = clocks_end.monotonic - clocks_start.monotonic
    d_boot = (None if clocks_start.boottime is None or clocks_end.boottime is None
              else clocks_end.boottime - clocks_start.boottime)

    def _v(reason: str, median: Optional[float] = None) -> list[ClockViolation]:
        return [ClockViolation(leg_kind=leg_kind, reason=reason, d_wall=d_wall, d_monotonic=d_mono,
                               d_boottime=d_boot, median=median)]

    if abs(d_wall - d_mono) > CLOCK_WALL_JUMP_S:
        return _v("wall-jump")
    if d_boot is not None and d_boot - d_mono > CLOCK_SUSPEND_S:
        return _v("suspended")
    median = _clock_outlier_median(d_wall, history)
    if median is not None and d_boot is None:
        return _v("outlier-vs-history", median)
    return []


def _clock_outlier_median(d_wall: float, history: Sequence[float]) -> Optional[float]:
    """Clause 3's arithmetic: median(history) when len(history) >= CLOCK_HISTORY_MIN and
    Δwall > CLOCK_OUTLIER_FACTOR × that median; else None."""
    if len(history) < CLOCK_HISTORY_MIN:
        return None
    median = statistics.median(history)
    return median if d_wall > CLOCK_OUTLIER_FACTOR * median else None


def clock_slow_note(leg_kind: str, clocks_start: LegClocks, clocks_end: LegClocks,
                    history: Sequence[float]) -> Optional[str]:
    """[ORCH-CLOCKGUARD-1] K1 · NONE UNLESS SLOW. Pure, like check_clock_plausibility, over the same
    arguments. A leg whose clocks are measured and agree — both boottimes known, no violation — but
    whose Δwall is clause 3's outlier (> CLOCK_OUTLIER_FACTOR × the median of >= CLOCK_HISTORY_MIN
    samples) is slow, not implausible: `<leg> Δwall <x>s > <f> × median <m>s; clocks agree`. A note,
    never a verdict. None for a leg that is not slow, a dormant history, a boottime missing (clause 3
    is then check_clock_plausibility's violation) or a leg that is implausible."""
    if clocks_start.boottime is None or clocks_end.boottime is None:
        return None
    if check_clock_plausibility(leg_kind, clocks_start, clocks_end, history):
        return None
    d_wall = clocks_end.wall - clocks_start.wall
    median = _clock_outlier_median(d_wall, history)
    if median is None:
        return None
    return f"{leg_kind} Δwall {d_wall:.1f}s > {CLOCK_OUTLIER_FACTOR:g} × median {median:.1f}s; clocks agree"


# ── EXECUTOR-DEFAULT-1 · the pipeline's one default executor (S7-CORE-16 · D-S7CORE15-01) ──────
# The model and effort a route runs with when nothing more specific names one. Defined here, once,
# because both processes that need a default already import this module: the orchestrator (the
# direct path) and the queue daemon (a brief with no `#!queue model=… effort=…` header). The daemon
# never loads the orchestrator module, whose load writes a log. Precedence, highest first: the brief's
# `#!queue` header (daemon) or --model/--effort (direct), then TONI_MODEL / TONI_EFFORT in the
# process environment, then these. A value persisted in queue-state.json is not on that list: no
# operator command sets it, it only records what an earlier daemon ran with — which is how an old
# default outlived itself (L-8).

DEFAULT_EXECUTOR_MODEL = "claude-opus-5-6"
DEFAULT_EXECUTOR_EFFORT = "high"
EXECUTOR_ENV = {"model": "TONI_MODEL", "effort": "TONI_EFFORT"}


def executor_default(env: Mapping[str, str]) -> tuple[str, str]:
    """[EXECUTOR-DEFAULT-1] (model, effort) for a route that names neither: TONI_MODEL /
    TONI_EFFORT from `env` where set and non-empty, else DEFAULT_EXECUTOR_MODEL / _EFFORT."""
    return (env.get(EXECUTOR_ENV["model"]) or DEFAULT_EXECUTOR_MODEL,
            env.get(EXECUTOR_ENV["effort"]) or DEFAULT_EXECUTOR_EFFORT)


# ── verdict building ─────────────────────────────────────────────────────────────────────
@dataclass
class Verdict:
    id: str
    title: str
    status: str
    summary: str
    details: list[str] = field(default_factory=list)

    def render(self) -> str:
        head = f"{self.id} {self.status:<7} {self.title} — {self.summary}"
        return "\n".join([head] + [f"      {d}" for d in self.details])


class Builder:
    def __init__(self, id: str, title: str):
        self.id, self.title = id, title
        self.fails: list[str] = []
        self.unknowns: list[str] = []
        self.passes: list[str] = []
        self.infos: list[str] = []
        self.details: list[str] = []

    @staticmethod
    def _row(label: str, value: str, where: str) -> str:
        return f"{label:<44} {value:<22} ← {where}"

    def ok(self, what: str) -> None:
        self.passes.append(what)

    def fail(self, what: str, *rows: tuple[str, str, str]) -> None:
        self.fails.append(what)
        self.details.append(f"FAIL {self.id}: {what}")
        self.details.extend("  " + self._row(*r) for r in rows)

    def unknown(self, what: str, *rows: tuple[str, str, str]) -> None:
        self.unknowns.append(what)
        self.details.append(f"UNKNOWN {self.id}: {what}")
        self.details.extend("  " + self._row(*r) for r in rows)

    def heading(self, text: str) -> None:
        self.details.append(text)

    def info(self, what: str) -> None:
        """Reported, counted, never a fail — the status and the exit code ignore it."""
        self.infos.append(what)
        self.details.append(f"  INFO {self.id}: {what}")

    def verdict(self) -> Verdict:
        if self.fails:
            st, summ = FAIL, f"{len(self.fails)} mismatch(es)" + (f", {len(self.unknowns)} unknown" if self.unknowns else "")
        elif self.unknowns:
            st, summ = UNKNOWN, "; ".join(self.unknowns)
        elif self.passes:
            st, summ = PASS, "; ".join(self.passes)
        else:
            st, summ = UNKNOWN, "nothing was checked"
        if self.infos:
            summ += f" · {len(self.infos)} INFO (not asserted)"
        return Verdict(self.id, self.title, st, summ, self.details)


def where(p: Pointer) -> str:
    return f"{p.src}  «{p.text}»"


# ── the assertions ───────────────────────────────────────────────────────────────────────
@dataclass
class Ctx:
    canon: Path
    repo_root: Path
    families: list[Family]
    ci: Optional[CanonIndex]
    hot: Optional[Hot]

    def fam(self, key: str) -> Family:
        return next(f for f in self.families if f.key == key)

    def disk(self, key: str) -> DiskFamily:
        return disk_family(self.canon, self.fam(key).stem, key)

    def repo(self, name: str) -> Path:
        return self.repo_root / f"spectricom-{name}"

    def listing(self, key: str) -> str:
        return f"{self.canon.name}/ (newest {self.fam(key).stem}_v*.md in canon root)"


def registry_truth(ctx: Ctx, b: Builder) -> Optional[tuple[Version, str, Version, Src]]:
    """(filename version, filename, H1 version, H1 src) of the newest Registry on disk, or None."""
    d = ctx.disk("Registry")
    if not d.newest:
        b.unknown("no Spectricom_Document_Registry_v*.md in canon root", ("Registry on disk", "—", ctx.listing("Registry")))
        return None
    ver, name = d.newest
    got = h1_version(ctx.canon / name)
    if not got:
        b.unknown(f"{name} has no H1 carrying a vN-M", ("Registry H1", "—", f"{name}:1"))
        return None
    return ver, name, got[0], got[1]


def assert_b1(ctx: Ctx) -> Verdict:
    b = Builder("B1", "Registry family agrees (H1 == filename == hot.md == Canon_Index)")
    truth = registry_truth(ctx, b)
    if ctx.hot is None:
        b.unknown("hot.md missing or unreadable", ("hot.md Canon latest", "—", "hot.md"))
    if ctx.ci is None:
        b.unknown("Canon_Index.md missing, or no frontmatter / `updated:` line", ("Canon_Index frontmatter", "—", "Canon_Index.md"))
    if truth is None or ctx.hot is None or ctx.ci is None:
        return b.verdict()
    fver, fname, hver, hsrc = truth
    rows = [("Registry filename", vstr(fver), ctx.listing("Registry")), ("Registry H1", vstr(hver), str(hsrc))]
    hp = ctx.hot.canon_latest.get("Registry")
    cp = ctx.ci.frontmatter.get("Registry")
    if hp is None:
        b.unknown("hot.md `## Canon latest` names no Registry version", *rows, ("hot.md Canon latest", "not cited", "hot.md"))
    if cp is None:
        b.unknown("Canon_Index `updated:` names no Registry version", *rows, ("Canon_Index frontmatter", "not cited", f"Canon_Index.md:{ctx.ci.updated_line[0]}"))
    if hp is None or cp is None:
        return b.verdict()
    rows += [("hot.md Canon latest", vstr(hp.version), where(hp)), ("Canon_Index frontmatter", vstr(cp.version), where(cp))]
    if len({fver, hver, hp.version, cp.version}) == 1:
        b.ok(f"all four say {vstr(fver)}")
    else:
        b.fail("the four Registry pointers disagree", *rows)
    return b.verdict()


def assert_b2(ctx: Ctx) -> Verdict:
    b = Builder("B2", "Feature Index git-anchor == clinical-mp HEAD")
    d = ctx.disk("Feature Index")
    if not d.newest:
        b.unknown("no SCA_Feature_Index_v*.md in canon root", ("Feature Index on disk", "—", ctx.listing("Feature Index")))
        return b.verdict()
    _, name = d.newest
    lines = read_lines(ctx.canon / name)
    m = ANCHOR_RE.search(lines[0]) if lines else None
    if not m:
        b.unknown(f"{name} line 1 carries no `git-anchor:`", ("git-anchor", "—", f"{name}:1"))
        return b.verdict()
    anchor = m.group(1)
    repo = ctx.repo("clinical-mp")
    head = git_head(repo)
    git_where = f"git -C {repo} rev-parse HEAD (branch {git_branch(repo)})"
    if head is None:
        b.unknown("clinical-mp repo missing or not a git repo", ("git-anchor", anchor, f"{name}:1"), ("HEAD", "—", git_where))
        return b.verdict()
    rows = [("git-anchor", anchor, f"{name}:1"), ("HEAD", head[:7], git_where)]
    if head.startswith(anchor):
        b.ok(f"anchor {anchor} == HEAD")
    else:
        b.fail("anchor is not HEAD", *rows)
    return b.verdict()


def session_key(sid: str) -> tuple[str, Optional[int]]:
    m = re.match(r"^(.*?)(\d+)$", sid)
    return (m.group(1), int(m.group(2))) if m else (sid, None)


def assert_b3(ctx: Ctx) -> Verdict:
    b = Builder("B3", "Canon_Index is not lagging (updated: session, and its Registry pointer)")
    if ctx.ci is None:
        b.unknown("Canon_Index.md missing, or no frontmatter / `updated:` line", ("Canon_Index frontmatter", "—", "Canon_Index.md"))
        return b.verdict()
    if ctx.hot is None or ctx.hot.h1 is None:
        b.unknown("hot.md missing or has no H1", ("hot.md H1", "—", "hot.md:1"))
        return b.verdict()
    ln, upd = ctx.ci.updated_line
    first_segment = re.split(r"\s·\s*prior:", upd)[0]
    ci_sid = SESSION_RE.search(first_segment)
    hot_sid = SESSION_RE.search(ctx.hot.h1[1])
    ci_where, hot_where = f"Canon_Index.md:{ln}  «{first_segment[:70]}…»", f"hot.md:{ctx.hot.h1[0]}  «{ctx.hot.h1[1][:70]}»"
    if not ci_sid:
        b.unknown("`updated:` first segment names no session id", ("Canon_Index updated:", "no session id", ci_where))
    if not hot_sid:
        b.unknown("hot.md H1 names no session id", ("hot.md H1", "no session id", hot_where))
    if ci_sid and hot_sid:
        c, h = ci_sid.group(0), hot_sid.group(0)
        ct, cn = session_key(c)
        ht, hn = session_key(h)
        if c == h or (ct == ht and cn is not None and hn is not None and cn == hn + 1):
            b.ok(f"updated: names {c} (hot.md: {h})")
        else:
            b.fail("`updated:` names a session that is not hot.md's session or its successor",
                   ("Canon_Index updated:", c, ci_where), ("hot.md H1", h, hot_where))
    truth = registry_truth(ctx, b)
    cp = ctx.ci.frontmatter.get("Registry")
    if truth and cp is None:
        b.unknown("`updated:` names no Registry version", ("Canon_Index frontmatter", "not cited", f"Canon_Index.md:{ln}"))
    elif truth and cp:
        _, name, hver, hsrc = truth
        if cp.version == hver:
            b.ok(f"frontmatter Registry {vstr(hver)} == Registry H1")
        else:
            b.fail("frontmatter Registry pointer != Registry H1", ("Canon_Index frontmatter", vstr(cp.version), where(cp)), ("Registry H1", vstr(hver), str(hsrc)))
    return b.verdict()


def assert_b4(ctx: Ctx) -> Verdict:
    b = Builder("B4", "Coverage Matrix and Bug Registry H1 == Canon_Index pointer bullet")
    if ctx.ci is None:
        b.unknown("Canon_Index.md missing, or no frontmatter / `updated:` line", ("Canon_Index bullets", "—", "Canon_Index.md"))
        return b.verdict()
    if not ctx.ci.has_bullets:
        b.unknown("Canon_Index preamble has no pointer bullets", ("Canon_Index bullets", "—", "Canon_Index.md (preamble)"))
        return b.verdict()
    for key in ("Coverage Matrix", "Bug Registry"):
        d = ctx.disk(key)
        if not d.newest:
            b.unknown(f"no {ctx.fam(key).stem}_v*.md in canon root", (f"{key} on disk", "—", ctx.listing(key)))
            continue
        _, name = d.newest
        got = h1_version(ctx.canon / name)
        if not got:
            b.unknown(f"{name} has no H1 carrying a vN-M", (f"{key} H1", "—", f"{name}:1"))
            continue
        hver, hsrc, _ = got
        bp = ctx.ci.bullets.get(key)
        if bp is None:
            b.fail(f"{key}: no pointer bullet names it", (f"{key} H1", vstr(hver), str(hsrc)), ("Canon_Index bullet", "not cited", "Canon_Index.md (preamble bullets)"))
        elif bp.version == hver:
            b.ok(f"{key} {vstr(hver)}")
        else:
            b.fail(f"{key}: H1 != pointer bullet", (f"{key} H1", vstr(hver), str(hsrc)), ("Canon_Index bullet", vstr(bp.version), where(bp)))
    return b.verdict()


def assert_b5(ctx: Ctx) -> Verdict:
    b = Builder("B5", "hot.md repo table (HEAD, unpushed) == git live, per repo")
    if ctx.hot is None:
        b.unknown("hot.md missing or unreadable", ("hot.md repo table", "—", "hot.md"))
        return b.verdict()
    if not ctx.hot.repos:
        b.unknown("hot.md has no repo table rows", ("hot.md repo table", "—", "hot.md"))
        return b.verdict()
    for ln, name, sha, unpushed in ctx.hot.repos:
        repo = ctx.repo(name)
        head, live_un = git_head(repo), git_unpushed(repo)
        hot_where = f"hot.md:{ln}"
        git_where = f"git -C {repo} (branch {git_branch(repo)})"
        if head is None:
            b.unknown(f"{name}: repo missing or not a git repo", (f"{name} hot.md", f"{sha} / {unpushed} unpushed", hot_where), (f"{name} git", "—", git_where))
            continue
        if live_un is None:
            b.unknown(f"{name}: no origin/main or upstream to count unpushed against", (f"{name} hot.md", f"{sha} / {unpushed} unpushed", hot_where), (f"{name} git", f"{head[:7]} / ? unpushed", git_where))
            continue
        rows = [(f"{name} hot.md", f"{sha} / {unpushed} unpushed", hot_where), (f"{name} git", f"{head[:7]} / {live_un} unpushed", git_where)]
        if head.startswith(sha) and live_un == unpushed:
            b.ok(f"{name} {sha}/{unpushed}")
        else:
            b.fail(f"{name}: hot.md != git", *rows)
    return b.verdict()


def assert_b6(ctx: Ctx) -> Verdict:
    b = Builder("B6", "Canon_Index frontmatter, blockquote and bullet pointer sets agree (newest block only)")
    if ctx.ci is None:
        b.unknown("Canon_Index.md missing, or no frontmatter / `updated:` line", ("Canon_Index", "—", "Canon_Index.md"))
        return b.verdict()
    if not ctx.ci.has_blockquotes:
        b.unknown("Canon_Index preamble has no `> Canon latest` blockquote", ("Canon_Index blockquotes", "—", "Canon_Index.md (preamble)"))
    if not ctx.ci.has_bullets:
        b.unknown("Canon_Index preamble has no pointer bullets", ("Canon_Index bullets", "—", "Canon_Index.md (preamble)"))
    if not ctx.ci.window:
        b.unknown("`updated:` first segment names no session id — the newest block cannot be identified",
                  ("Canon_Index updated:", "no session id", f"Canon_Index.md:{ctx.ci.updated_line[0]}"))
    if b.unknowns:
        return b.verdict()
    win = " + prior ".join(ctx.ci.window)
    # The body must carry the newest block at all: a frontmatter written for a session whose
    # bullet / blockquote was never written is the S7-CORE-11 mechanism, and it is a FAIL.
    for label, key in (("body bullet", "bullet"), ("body blockquote", "blockquote")):
        if not ctx.ci.newest_lines[key]:
            seen = ctx.ci.body_sessions[key]
            b.fail(f"{label}: no block for the newest session(s) {win} — the body was not written",
                   ("Canon_Index updated: session", win, f"Canon_Index.md:{ctx.ci.updated_line[0]}"),
                   (f"{label} sessions present", ", ".join(dict.fromkeys(seen)) or "none", "Canon_Index.md (preamble)"))
    if b.fails:
        return b.verdict()
    sources = [("frontmatter updated:", ctx.ci.newest_frontmatter),
               ("body blockquote", ctx.ci.newest_blockquotes),
               ("body bullet", ctx.ci.newest_bullets)]
    compared = 0
    for fam in ctx.families:
        present = [(label, s[fam.key]) for label, s in sources if fam.key in s]
        if len(present) < 2:
            continue
        compared += 1
        if len({p.version for _, p in present}) == 1:
            continue
        b.fail(f"{fam.key}: the pointer sets inside Canon_Index disagree",
               *[(f"{fam.key} · {label}", vstr(p.version, p.draft), where(p)) for label, p in present])
    read = ", ".join(f"{k} {'/'.join(map(str, v))}" for k, v in ctx.ci.newest_lines.items())
    if compared == 0:
        b.unknown(f"newest block ({win}) names no family in two or more of the three pointer sets", ("Canon_Index", "—", f"Canon_Index.md lines {read}"))
    elif not b.fails:
        b.ok(f"newest block = {win} (Canon_Index.md:{ctx.ci.updated_line[0]} + {read}); {compared} families agree across the sets that name them")
    return b.verdict()


def assert_b7(ctx: Ctx) -> Verdict:
    b = Builder("B7", "Kanban, SDLC families, Roadmap, Codex: disk newest == hot.md == Canon_Index")
    keys = ["Kanban"] + [f.key for f in ctx.families if f.key.startswith("SDLC ")] + ["Roadmap", "Codex"]
    if not any(k.startswith("SDLC ") for k in keys):
        b.unknown("no SCP_SDLC_Decomposition_*_v*.md in canon root — no SDLC family to assert", ("SDLC on disk", "—", str(ctx.canon)))
    if ctx.hot is None:
        b.unknown("hot.md missing or unreadable", ("hot.md Canon latest", "—", "hot.md"))
    if ctx.ci is None:
        b.unknown("Canon_Index.md missing, or no frontmatter / `updated:` line", ("Canon_Index", "—", "Canon_Index.md"))
    if ctx.hot is None or ctx.ci is None:
        return b.verdict()
    union = ctx.ci.union
    for key in keys:
        d = ctx.disk(key)
        if not d.newest:
            b.unknown(f"{key}: no {ctx.fam(key).stem}_v*.md in canon root", (f"{key} on disk", "—", ctx.listing(key)))
            continue
        dver, dname = d.newest
        hp, cp = ctx.hot.canon_latest.get(key), union.get(key)
        rows = [(f"{key} on disk", vstr(dver), f"{dname}  ({ctx.listing(key)})"),
                (f"{key} hot.md", vstr(hp.version, hp.draft) if hp else "not cited", where(hp) if hp else "hot.md (## Canon latest)"),
                (f"{key} Canon_Index", vstr(cp.version, cp.draft) if cp else "not cited", where(cp) if cp else "Canon_Index.md (frontmatter + preamble)")]
        if hp and cp and hp.version == dver == cp.version:
            b.ok(f"{key} {vstr(dver)}")
        else:
            b.fail(f"{key}: disk / hot.md / Canon_Index disagree", *rows)
    return b.verdict()


def root_families(canon: Path) -> dict[str, list[tuple[Version, str]]]:
    fams: dict[str, list[tuple[Version, str]]] = {}
    for name in list_root(canon):
        m = FILE_RE.match(name)
        if not m or NOT_A_MEMBER_RE.search(name):
            continue
        suffix = re.sub(r"[-_]DRAFT", "", m["suffix"] or "")
        fams.setdefault(m["stem"] + suffix, []).append(((int(m["maj"]), int(m["min"])), name))
    return fams


def assert_b8(ctx: Ctx) -> Verdict:
    b = Builder("B8", "Old/ sweep — exactly one member of each Core brief-set family in the canon root")
    fams = root_families(ctx.canon)
    if not fams:
        b.unknown("no versioned *_vN-M.md file in canon root", ("canon root", "—", str(ctx.canon)))
        return b.verdict()
    core = core_brief_set(ctx.families)
    core_keys = [k for k in sorted(fams) if is_core(k, core)]
    stale_core = {k: sorted(fams[k]) for k in core_keys if len(fams[k]) > 1}
    stale_other = {k: sorted(fams[k]) for k in sorted(fams) if k not in core_keys and len(fams[k]) > 1}
    for key, members in stale_core.items():
        newest = members[-1][1]
        preds = [n for _, n in members[:-1]]
        shown = ", ".join(preds[:4]) + (f", … and {len(preds) - 4} more" if len(preds) > 4 else "")
        b.fail(f"{key}: {len(members)} members in canon root", (f"{key} newest", newest, str(ctx.canon)), (f"{key} predecessors", f"{len(preds)} surviving", shown))
    if stale_other:
        b.heading(f"INFO B8 — not in the Core brief set, reported not asserted "
                  f"({len(stale_other)} of {len(fams) - len(core_keys)} non-Core families have predecessors in the canon root):")
        for key, members in stale_other.items():
            b.info(f"{key}: {len(members)} members in canon root (newest {members[-1][1]})")
    if not b.fails:
        b.ok(f"{len(core_keys)} Core brief-set families in the canon root, one member each")
    return b.verdict()


def assert_b9(ctx: Ctx) -> Verdict:
    b = Builder("B9", "no .bak and no *_DRAFT_GEMMA* residue in the canon root")
    names = list_root(ctx.canon)
    if not names:
        b.unknown("canon root is empty or unreadable", ("canon root", "—", str(ctx.canon)))
        return b.verdict()
    for name in names:
        if BAK_RE.search(name):
            b.fail(f"{name}: .bak residue", ("file", name, str(ctx.canon)), ("rule", "final extension ends in bak", "B9"))
        elif GEMMA_RE.search(name):
            b.fail(f"{name}: _DRAFT_GEMMA residue", ("file", name, str(ctx.canon)), ("rule", "_DRAFT_GEMMA in name", "B9"))
    if not b.fails:
        b.ok(f"{len(names)} root files, no residue (plain _DRAFT is legitimate)")
    return b.verdict()


ASSERTIONS = {"B1": assert_b1, "B2": assert_b2, "B3": assert_b3, "B4": assert_b4, "B5": assert_b5,
              "B6": assert_b6, "B7": assert_b7, "B8": assert_b8, "B9": assert_b9}


def run(canon: Path, repo_root: Path, only: Optional[Iterable[str]] = None) -> list[Verdict]:
    families = all_families(canon)
    ctx = Ctx(canon=canon, repo_root=repo_root, families=families,
              ci=parse_canon_index(canon, families), hot=parse_hot(canon, families))
    ids = [i for i in ASSERTION_IDS if only is None or i in set(only)]
    return [ASSERTIONS[i](ctx) for i in ids]


def summarize(verdicts: list[Verdict]) -> tuple[str, int]:
    n = {s: sum(1 for v in verdicts if v.status == s) for s in (PASS, FAIL, UNKNOWN)}
    line = f"SUMMARY {len(verdicts)} assertions: {n[PASS]} PASS · {n[FAIL]} FAIL · {n[UNKNOWN]} UNKNOWN"
    return line, 0 if n[FAIL] == 0 and n[UNKNOWN] == 0 and verdicts else 1


def render(verdicts: list[Verdict], canon: Path, repo_root: Path) -> tuple[str, int]:
    out = [f"CANON ASSERT — {canon} · repos under {repo_root} · disk+git only"]
    out += [v.render() for v in verdicts]
    line, code = summarize(verdicts)
    out.append(line)
    return "\n".join(out), code


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--canon", type=Path, default=None, help="canon folder (default: CANON= in doc-sweep.sh)")
    ap.add_argument("--repo-root", type=Path, default=Path.home(), help="directory holding spectricom-<repo> checkouts (default: ~)")
    ap.add_argument("--only", default=None, help="comma-separated assertion ids, e.g. B1,B6")
    a = ap.parse_args(argv)
    canon = a.canon or default_canon_dir()
    if canon is None:
        print(f"UNKNOWN: no --canon given and no CANON= line in {DOC_SWEEP}", file=sys.stderr)
        return 2
    only = [s.strip().upper() for s in a.only.split(",")] if a.only else None
    text, code = render(run(canon, a.repo_root, only), canon, a.repo_root)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
