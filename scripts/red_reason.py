#!/usr/bin/env python3
# filename: scripts/red_reason.py
"""[RED-BY-ASSERTION-1] Why did the RED run fail? (Kanban 2636; George 2026-12-25 20:31 ET D-5, D-S7CORE98-44; dreams
DR-2026-12-24-5, DR-2026-12-25-5.) A fix's new test shows the fault only when it ran without the fix and failed on an
assertion. A file that fails at import, a missing function, a time limit show nothing but that the fix is not there.

  python3 scripts/red_reason.py <log> [<log> …]      one line; exit 0 when a test failed on an assertion, 1 when none did,
                                                     2 when no log holds a failure that can be read
Reads vitest and pytest output; runs nothing. Counted per test:
  assertion  vitest: AssertionError, a jest-dom `expect(…)` error, a Testing Library query that found nothing or too much, a snapshot
                     that differs, a property that failed
             pytest: AssertionError, `assert …`, `Failed: DID NOT RAISE`, `Failed: …` of pytest.fail
  other      every other error in a test that ran (TypeError: x is not a function, a time limit, …)
  not run    a file that could not be loaded (vitest: a failed suite with no test; pytest: ERROR collecting)
"""
import re
import sys
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")
FILE = r"[\w./@()+-]+\.(?:test|spec)\.[cm]?[jt]sx?"
V_FAIL = re.compile(r"^[ \t]*FAIL[ \t]+(?:\S+[ \t]+)??(" + FILE + r")(?:[ \t]+>[ \t]*(\S.*?))?(?:[ \t]+\[[^\n]*\])?[ \t]*$", re.MULTILINE)
V_ASSERT = re.compile(r"^[ \t]*(?:AssertionError\b|Error: expect\(|TestingLibraryElementError\b|JestAssertionError\b"
                      r"|Error: \[?(?:expect|vitest)\b|Error: Snapshot `|Error: Property failed after |Error: promise (?:rejected|resolved) )", re.MULTILINE)
V_ERROR = re.compile(r"^[ \t]*(?:[A-Z]\w*(?:Error|Exception)\b|Error:|Test timed out)[^\n]*", re.MULTILINE)
P_HEAD = re.compile(r"^_+ (?P<name>(?!_[ _])\S.*?) _+$", re.MULTILINE)            # a long name leaves room for one `_` only
P_ASSERT = re.compile(r"^E[ \t]+(?:AssertionError\b|assert\b|Failed: )", re.MULTILINE)
P_ERROR = re.compile(r"^E[ \t]+(\S[^\n]*)", re.MULTILINE)
P_SUMMARY = re.compile(r"^(FAILED|ERROR) ([\w./-]+\.py)(?:::(\S.*)| - (.*))?$", re.MULTILINE)
P_END = re.compile(r"^=+ (?:short test summary info|[^=\n]*\bin [\d.]+s[^=\n]*) ?=+$", re.MULTILINE)


def _vitest(text: str, out: dict) -> None:
    heads = list(V_FAIL.finditer(text))
    i = 0
    while i < len(heads):
        group = [heads[i]]                          # several names over one block: the same error in each of them
        while i + 1 < len(heads) and not text[heads[i].end():heads[i + 1].start()].strip():
            i += 1
            group.append(heads[i])
        body = text[heads[i].end():heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        first = V_ERROR.search(body)
        asserted = V_ASSERT.search(body)
        said = first.group(0).strip()[:110] if first else "?"
        right = bool(asserted and first and asserted.start() <= first.start())
        for h in group:
            f, test = h.group(1), h.group(2)
            if test is None:
                out["not_run"][f] = said
            else:
                out["tests"].setdefault((f, test), (right, said))
        i += 1


def _pytest(text: str, out: dict) -> None:
    heads, blocks = list(P_HEAD.finditer(text)), {}
    for i, h in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        stop = P_END.search(text, h.end(), end)
        body = text[h.end():stop.start() if stop else end]
        e = P_ERROR.findall(body)
        name = re.sub(r"^ERROR at \w+ of ", "", h.group("name"))
        cls, dot, rest = name.partition("[")
        blocks[cls.replace(".", "::") + dot + rest] = (bool(P_ASSERT.search(body)), e[0][:110] if e else "?")
    for kind, f, rest, why in P_SUMMARY.findall(text):
        if kind == "ERROR" and not rest:
            out["not_run"][f] = (why or "?")[:110]
            continue
        test = max((b for b in blocks if rest == b or rest.startswith(b + " - ")), key=len, default="")     # a name may hold spaces and " - "
        if not test:
            test, _, why = rest.partition(" - ")
        got = blocks.get(test)
        if kind == "ERROR":                     # its set-up failed: the test itself never ran
            out["tests"].setdefault((f, test), (False, got[1] if got else (why or "?")[:110]))
            continue
        out["tests"].setdefault((f, test), got if got and got[1] != "?" else
                                (bool(re.match(r"(?:AssertionError|assert\b|Failed: )", why or "")), (why or "?")[:110]))


def read(texts: list) -> dict:
    """{"read": was a failure found, "asserted": n, "other": [(file, test, error)], "not_run": {file: error}, "files": {file: n}}"""
    raw = {"tests": {}, "not_run": {}}
    for t in texts:
        t = ANSI.sub("", t or "").replace("\r", "")
        _vitest(t, raw)
        _pytest(t, raw)
    files: dict = {f: 0 for f in raw["not_run"]}
    for (f, _), (right, _) in raw["tests"].items():
        files[f] = files.get(f, 0) + right
    return {"read": bool(raw["tests"] or raw["not_run"]), "asserted": sum(files.values()), "files": files,
            "other": [(f, t, why) for (f, t), (right, why) in raw["tests"].items() if not right], "not_run": raw["not_run"]}


def words(got: dict) -> str:
    zero = [f for f, n in sorted(got["files"].items()) if not n]
    out = "%d test(s) on an assertion, %d on another error, %d file(s) could not be loaded" % (
        got["asserted"], len(got["other"]), len(got["not_run"]))
    if zero:
        why = {**{f: w for f, _, w in reversed(got["other"])}, **got["not_run"]}
        out += "; counts 0: " + ", ".join("%s (%s)" % (f, why.get(f, "?")) for f in zero[:4]) + (
            " (+%d more)" % (len(zero) - 4) if len(zero) > 4 else "")
    return out


def main(argv=None) -> int:
    paths = sys.argv[1:] if argv is None else argv
    try:
        got = read([Path(p).read_text(encoding="utf-8", errors="replace") for p in paths])
    except OSError as e:
        print("red_reason: %s" % e)
        return 2
    print("red_reason: " + (words(got) if got["read"] else "no failure that can be read"))
    return 2 if not got["read"] else 0 if got["asserted"] else 1


if __name__ == "__main__":
    sys.exit(main())
