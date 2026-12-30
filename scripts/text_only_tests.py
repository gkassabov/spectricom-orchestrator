#!/usr/bin/env python3
# filename: scripts/text_only_tests.py
"""[LIST-GUARDS-ONCE-1] The tests of a clinical-mp tree that only read the program's text, listed by script (S7-CORE-102 Lane WV108;
Kanban 2852; DR-2026-12-27-1; George 2026-12-26 10:05 ET question 18, widened to every build 2026-12-27 09:38 ET "Yes", JT-2).

Such a test walks the source folders and holds a list: which files may write a visit, which pages a role may open. A build that adds
a file goes red on it, at its gate, after an hour. It takes no store, no page and no server, so all of them run in about a minute.

What counts: a *.test.ts(x) / *.spec.ts(x) under src, server or scripts that walks folders (readdir, globSync, import.meta.glob) and,
comments aside, draws no page, has no store or fetch, listens on no port, starts no program, stands in for nothing and writes nothing.
In doubt a test is left out, with the reason; the route gate runs it as before.

    python3 scripts/text_only_tests.py <tree> [--patch P] [--why]
        one path a line; --patch leaves out what the patch adds or edits (those run anyway); --why: the ones left out and the reason.
        Exit 0 a list · 1 none in this tree · 2 the tree cannot be read. It reads files and nothing else.
"""
import argparse
import os
import re
import sys
from pathlib import Path

ROOTS = ("src", "server", "scripts")
SKIP = {"node_modules", ".git", "dist", "build", "coverage"}
TEST = re.compile(r"\.(?:test|spec)\.tsx?$")
WALK = re.compile(r"readdirSync|readdir\(|globSync|import\.meta\.glob")
NOT = (("page", re.compile(r"@testing-library|\brender\(|renderHook|createRoot")),
       ("store", re.compile(r"from ['\"]@medplum/mock['\"]|new (?:Mock|Medplum)Client|(?:await|return) fetch\(|globalThis\.fetch")),
       ("server", re.compile(r"\.listen\(|createServer|supertest|\binject\(")),
       ("program", re.compile(r"child_process|execSync|execFile|\bspawn")),
       ("stand-in", re.compile(r"\bvi\.(?:mock|fn|spyOn|stubGlobal|stubEnv|useFakeTimers)\b")),
       ("writes", re.compile(r"writeFile|mkdtemp|mkdirSync|rmSync|unlinkSync")))
_COMMENTS = re.compile(r"/\*[\s\S]*?\*/|(?m:^\s*//.*$)")
_DIFF = re.compile(r"^diff --git a/\S+ b/(\S+)$", re.MULTILINE)


def listing(tree, own=()) -> tuple:
    """(the tests that only read text, {a walking test left out: why}) of `tree`; raises OSError when it is no folder."""
    tree, own = Path(tree), set(own)
    if not tree.is_dir():
        raise OSError("%s is no folder" % tree)
    yes, no = [], {}
    for root in ROOTS:
        for at, dirs, files in os.walk(tree / root):
            dirs[:] = sorted(d for d in dirs if d not in SKIP)
            for name in sorted(files):
                if not TEST.search(name):
                    continue
                p = Path(at) / name
                text = p.read_text(encoding="utf-8", errors="replace")
                if not WALK.search(text):
                    continue
                rel, bare = p.relative_to(tree).as_posix(), _COMMENTS.sub("", text)
                why = [k for k, r in NOT if r.search(bare)] or ([] if WALK.search(bare) else ["walks in a comment only"])
                if rel in own:
                    no[rel] = ["in the patch"]
                elif why:
                    no[rel] = why
                else:
                    yes.append(rel)
    return sorted(yes), no


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="text_only_tests.py", description=__doc__.split("\n")[0])
    ap.add_argument("tree")
    ap.add_argument("--patch")
    ap.add_argument("--why", action="store_true")
    a = ap.parse_args(argv)
    try:
        own = _DIFF.findall(Path(os.path.expanduser(a.patch)).read_text(encoding="utf-8", errors="replace")) if a.patch else ()
        yes, no = listing(a.tree, own)
    except OSError as e:
        print("text_only_tests: %s" % e, file=sys.stderr)
        return 2
    print("\n".join(yes))
    if a.why:
        print("\n".join("left out: %s — %s" % (f, ", ".join(w)) for f, w in sorted(no.items())))
    return 0 if yes else 1


if __name__ == "__main__":
    sys.exit(main())
