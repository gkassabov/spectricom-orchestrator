#!/usr/bin/env python3
# filename: scripts/light_probe.py
"""[LIGHT-PROBE-OWN-TESTS-1] The door of the light probe: only test files the patch adds or edits go through it.

Why (S7-CORE-100 Lane AU100, Kanban 2704; George 2026-12-26 10:05 ET, question 21; the rule is his of 2026-12-25 09:57 ET, D-S7CORE98-09):
no older test runs before the queue. The test slot keeps to it; the light probe beside the slot is each lane's own script, and in the
night to 12-26 lanes ran older neighbour files in it.

    python3 scripts/light_probe.py <copy> <test file>... -- <command>...     runs the command when every file is the patch's own
    python3 scripts/light_probe.py <copy> <test file>...                     says so alone: exit 0
    ... --patch <file.patch>      before the copy: the patch says what is its own (a tester whose copy has it committed)

Own: a file the copy's working tree adds or edits against its last commit, or one the patch file adds or edits. A tester's own new
case in his copy is such a file. Every other file is refused, by name, with the rule's words, and NOTHING of the call runs: exit 3.
What cannot be read (no such copy, no git, no patch) is refused too: exit 3. A wrong call: exit 2. Else the command's own exit.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

RULE = ("no older test runs before the queue, on any route (George 2026-12-25 09:57 ET, D-S7CORE98-09): read it, and name each hit "
        "by file and line; the route gate runs it once")
# a file the patch adds or edits; a deleted one has no b/, and one moved word for word has the "to" line alone
_HEAD = re.compile(r"^(?:--- (?:a/.*|/dev/null)\n\+\+\+ b/|(?:rename|copy) to )(.+)$", re.MULTILINE)
REFUSED = 3


def own_by_tree(copy: Path) -> set:
    """Added or edited in the working tree against its last commit; a deleted file is no test of the patch."""
    out = set()
    for argv in (["diff", "--name-only", "-z", "--no-renames", "--diff-filter=AMT", "HEAD", "--"], ["ls-files", "-z", "--others", "--exclude-standard"]):
        r = subprocess.run(["git", "-C", str(copy), *argv], capture_output=True, timeout=60)
        if r.returncode != 0:
            raise ValueError("%s is not a copy that git can read" % copy)
        out |= {n.decode("utf-8", "replace") for n in r.stdout.split(b"\0") if n}
    return out


def own_by_patch(patch: str) -> set:
    return {m.group(1).rstrip("\t") for m in _HEAD.finditer(Path(os.path.expanduser(patch)).read_text(encoding="utf-8", errors="replace"))}


def not_own(copy: Path, files: list, patch: str = "") -> list:
    """The files of the call, as named, that are not the patch's own."""
    top = subprocess.run(["git", "-C", str(copy), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=60)
    if top.returncode != 0 or Path(top.stdout.strip()).resolve() != copy.resolve():
        raise ValueError("%s is not a copy of its own that git can read" % copy)
    own = own_by_tree(copy) | (own_by_patch(patch) if patch else set())
    return [f for f in files if not _is_own(copy, f, own)]


def _is_own(copy: Path, name: str, own: set) -> bool:
    try:
        full = (copy / name).resolve()
        return full.is_file() and str(full.relative_to(copy.resolve())) in own
    except (OSError, ValueError):
        return False


def main(argv: list) -> int:
    patch, command = "", []
    if "--" in argv:
        at = argv.index("--")
        argv, command = argv[:at], argv[at + 1:]
        if not command:
            argv = []
    if argv[:1] == ["--patch"]:
        patch, argv = (argv[1], argv[2:]) if len(argv) > 1 else ("", [])
    if len(argv) < 2 or any(a.startswith("-") for a in argv):
        print("light_probe: [--patch <file>] <copy> <test file>... [-- <command>...]", file=sys.stderr)
        return 2
    copy, files = Path(os.path.expanduser(argv[0])), argv[1:]
    try:
        older = not_own(copy, files, patch)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print("light_probe: refused, nothing run: what is the patch's own could not be read (%s)" % e, file=sys.stderr)
        return REFUSED
    if older:
        for f in older:
            print("light_probe: refused, nothing run: %s is no test this patch adds or edits; %s" % (f, RULE), file=sys.stderr)
        return REFUSED
    print("light_probe: %d file(s), all the patch's own" % len(files))
    sys.stdout.flush()
    return subprocess.call(command) if command else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
