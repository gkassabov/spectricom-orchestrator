"""[PREFIRE-PIN-GREP-SCAN-CALLS-1] dream DR-2026-12-14-1 (extends PREFIRE-SYMBOL-PIN-GREP-1); RA-3 (George 2026-11-28
10:13 ET "yes on ra 1-8": a change that only adds a check).

Three FAIL(product) re-cuts (dr1, apgc, phrd1) sat in tests no PIN term reaches: a test that reads the source tree as
text, and a test that counts the calls of a function the patch newly calls. At enqueue two floor greps ask for them in
the '## DRY RUN (pasted)' block or under '## RULE #8':
  PSC-1  GUARD: a test that reads source text and walks a root covering a changed path ⇒ "GUARD ❌" naming it; a walker
         whose roots miss the path, and a reader that neither walks nor quotes a changed file, are not asked for
  PSC-2  GUARD: a walker whose roots miss the path but which holds a code name an added line holds ⇒ asked for
  PSC-3  GUARD: a reader quoting a changed file by name ⇒ asked for; a walker with no folder literal reads as the whole repo
  PSC-4  named in the DRY RUN, under RULE #8, or in a list file a passing DRY RUN line names ⇒ no problem; a list file on
         a line with a failed count names nothing
  PSC-5  CALLS: a test that counts calls, names a newly called function (as a call, a quoted name or a member) and
         imports a changed file ⇒ "CALLS ❌"; prose, no count, or no import ⇒ not asked for
  PSC-6  CALLS: a newly called function handed a client (`readX(medplum, …)`) newly reaches the client's methods
  PSC-7  new_calls: declarations, imports, keywords and builtins are not calls; only an increase counts
  PSC-8  kill switches PREFIRE_GUARD_TESTS=off / PREFIRE_CALL_COUNTS=off, said; too common said
  PSC-9  the shipped config: orchestrator and clinical-mp carry guard_test_roots and call_count_pins
A temp git repo stands in for the brief's repo (its `main`); config/repos.yaml and HOME are tmp_path.
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

FILES = {
    "src/lib/orders.ts": "export function listOrders() {\n  return [];\n}\n",
    "src/lib/audit.ts": "export function logAudit() {\n  return 1;\n}\n",
    "other/tool.ts": "export const t = 1;\n",
    "src/lib/__tests__/readers-guard.test.ts": (
        "import { readFileSync, readdirSync } from 'node:fs';\nconst SRC = join(ROOT, 'src');\n"
        "test('g', () => { for (const f of readdirSync(SRC)) readFileSync(f, 'utf8'); });\n"),
    "src/lib/__tests__/other-guard.test.ts": (
        "import { readFileSync, readdirSync } from 'node:fs';\nconst D = join(ROOT, 'other');\n"
        "test('o', () => { readdirSync(D).map((f) => readFileSync(f, 'utf8')).join('').includes('hold_marker'); });\n"),
    "src/lib/__tests__/fixture-reader.test.ts": (
        "import { readFileSync } from 'node:fs';\ntest('f', () => { readFileSync('fixtures/a.json', 'utf8'); });\n"),
    "src/lib/__tests__/quotes-file.test.ts": (
        "import { readFileSync } from 'node:fs';\ntest('q', () => { readFileSync(join(__dirname, '../audit.ts'), 'utf8'); });\n"),
    "src/lib/__tests__/orders-count.test.ts": (
        "import { listOrders } from '../orders';\nimport * as audit from '../audit';\n"
        "test('c', () => { const s = vi.spyOn(audit, 'logAudit'); listOrders(); expect(s).toHaveBeenCalledTimes(1); });\n"),
    "src/lib/__tests__/orders-prose.test.ts": (
        "import { listOrders } from '../orders';\n// the logAudit word in prose only\n"
        "test('p', () => { expect(listOrders()).toHaveLength(0); expect(x).toHaveBeenCalledTimes(0); });\n"),
    "src/lib/__tests__/no-count.test.ts": (
        "import { listOrders } from '../orders';\ntest('n', () => { logAudit(); expect(listOrders()).toEqual([]); });\n"),
    "src/lib/__tests__/no-import.test.ts": (
        "test('i', () => { const s = vi.spyOn(a, 'logAudit'); expect(s).toHaveBeenCalledTimes(1); });\n"),
    "src/lib/__tests__/client-count.test.ts": (
        "import { listOrders } from '../orders';\n"
        "test('m', () => { const s = vi.spyOn(medplum, 'searchResources'); listOrders(); "
        "expect(s.mock.calls.length).toBe(1); });\n"),
}


def patch(path: str, plus: str) -> str:
    return ("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1,2 +1,3 @@\n export function listOrders() {\n+%s\n"
            "   return [];\n" % (path, path, path, path, plus))


CALL = patch("src/lib/orders.ts", "  logAudit();")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def ps(tmp_path, monkeypatch):
    repo = tmp_path / "mp"
    for p, t in FILES.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"

    def config(**extra):
        entry = {"project_dir": str(repo), "merge_target": "main", "guard_test_roots": ["src"],
                 "call_count_pins": {"roots": ["src"], "client_args": ["medplum"], "client_calls": ["searchResources"]}}
        entry.update(extra)
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": entry}}))
        prefire._floor_cache.clear()
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    for env in ("PREFIRE_DRY_FLOOR", "PREFIRE_GUARD_TESTS", "PREFIRE_CALL_COUNTS"):
        monkeypatch.delenv(env, raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text: str, rule8: str = "No grant.", dry: str = "- nothing") -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(text)
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo=clinical-mp\n\n# T\n\n## G-LINES\n- apply `~/_eos/p{n[0]}.patch`\n\n"
                     f"## RULE #8\n{rule8}\n\n## DRY RUN (pasted)\n{dry}\n\n## STOP\n(a) x\n")
        return b
    return brief, config, tmp_path


def _tag(problems, tag):
    return [p for p in problems if p.startswith(tag)]


def _named(problems, tag):
    return sorted(f for p in _tag(problems, tag) for f in FILES if f in p.split(" — ", 1)[1].split(" ")[0])


def _said(said, tag):
    return [s for s in said if s.startswith(tag)][0]


def test_psc1_walker_covering_a_changed_path(ps):
    brief, _, _ = ps
    problems, _ = prefire.dry_floor_judge(brief(patch("src/lib/orders.ts", "  const n = 2;")))
    guard = _tag(problems, "GUARD")
    assert "src/lib/__tests__/readers-guard.test.ts" in _named(problems, "GUARD"), guard
    assert all("GUARD ❌ PREFIRE-PIN-GREP-SCAN-CALLS" in g for g in guard)
    assert "walks src, covering src/lib/orders.ts" in [g for g in guard if "readers-guard" in g][0]
    assert "src/lib/__tests__/other-guard.test.ts" not in _named(problems, "GUARD")       # roots miss
    assert "src/lib/__tests__/fixture-reader.test.ts" not in _named(problems, "GUARD")    # reads, no walk, no quote


def test_psc2_walker_holding_an_added_name(ps):
    brief, _, _ = ps
    problems, _ = prefire.dry_floor_judge(brief(patch("src/lib/orders.ts", "  const m = 'hold_marker';")))
    line = [g for g in _tag(problems, "GUARD") if "other-guard" in g]
    assert line and "holds 'hold_marker', which the patch adds to src/lib/orders.ts" in line[0], problems


def test_psc3_quoting_reader_and_whole_repo_walker(ps):
    brief, _, _ = ps
    p = patch("src/lib/audit.ts", "  const z = 3;").replace("export function listOrders() {", "export function logAudit() {")
    problems, _ = prefire.dry_floor_judge(brief(p))
    line = [g for g in _tag(problems, "GUARD") if "quotes-file" in g]
    assert line and "quotes src/lib/audit.ts" in line[0], problems
    roots = prefire.guard_roots("src/lib/__tests__/x.test.ts", "readdirSync(ROOT); read_text()", {"src", "other"})
    assert roots is None                                       # no folder literal: read as the whole repo (fails closed)
    assert prefire.guard_roots("src/lib/__tests__/x.test.ts", "join(__dirname, '../..')", {"src"}) == {"src"}


def test_psc4_named_in_dry_rule8_or_list_file(ps):
    brief, _, tmp = ps
    p = patch("src/lib/orders.ts", "  const n = 2;")
    dry = "- `npx vitest run src/lib/__tests__/readers-guard.test.ts` → 1 passed"
    assert "src/lib/__tests__/readers-guard.test.ts" not in _named(prefire.dry_floor_judge(brief(p, dry=dry))[0], "GUARD")
    rule8 = "- `src/lib/__tests__/readers-guard.test.ts` — not affected: ran unedited on the patched tree"
    assert "src/lib/__tests__/readers-guard.test.ts" not in _named(prefire.dry_floor_judge(brief(p, rule8))[0], "GUARD")
    lst = tmp / "_eos" / "guards.txt"
    lst.write_text("src/lib/__tests__/readers-guard.test.ts\nsrc/lib/__tests__/quotes-file.test.ts\n")
    problems, said = prefire.dry_floor_judge(brief(p, dry="- guard set `~/_eos/guards.txt` (2 files) → 2 passed rc 0"))
    assert _tag(problems, "GUARD") == [], problems
    assert "✅ PREFIRE-PIN-GREP-SCAN-CALLS (guard tests)" in _said(said, "GUARD")
    problems, _ = prefire.dry_floor_judge(brief(p, dry="- guard set `~/_eos/guards.txt` → 1 failed, 1 passed"))
    assert "src/lib/__tests__/readers-guard.test.ts" in _named(problems, "GUARD")


def test_psc5_counting_test_of_a_new_call(ps):
    brief, _, _ = ps
    problems, _ = prefire.dry_floor_judge(brief(CALL))
    calls = _tag(problems, "CALLS")
    assert _named(problems, "CALLS") == ["src/lib/__tests__/orders-count.test.ts"], calls
    assert "names `logAudit` (newly called in src/lib/orders.ts)" in calls[0] and "imports src/lib/orders.ts" in calls[0]
    rule8 = "- `src/lib/__tests__/orders-count.test.ts` — not affected: ran unedited on the patched tree"
    assert _tag(prefire.dry_floor_judge(brief(CALL, rule8))[0], "CALLS") == []


def test_psc6_client_handed_call_reaches_client_methods(ps):
    brief, _, _ = ps
    problems, _ = prefire.dry_floor_judge(brief(patch("src/lib/orders.ts", "  readOrders(medplum, 'x');")))
    line = [c for c in _tag(problems, "CALLS") if "client-count" in c]
    assert line and "`searchResources` (newly called in src/lib/orders.ts (through readOrders(medplum…)))" in line[0], problems


def test_psc7_new_calls_reads_only_new_calls():
    ch = prefire._floor_patch_lines(
        "diff --git a/src/a.ts b/src/a.ts\n--- a/src/a.ts\n+++ b/src/a.ts\n@@ -1,3 +1,6 @@\n"
        "-  doOld();\n-  keepIt();\n+  keepIt();\n+  if (x) { doNew(); }\n+export function declared(a) {\n"
        "+import { thing } from './thing';\n+  // commentCall();\n+  items.map((i) => i);\n")
    assert sorted(prefire.new_calls(ch)) == ["doNew"]


def test_psc8_kill_switches_and_too_common(ps, monkeypatch):
    brief, config, _ = ps
    monkeypatch.setenv("PREFIRE_GUARD_TESTS", "off")
    monkeypatch.setenv("PREFIRE_CALL_COUNTS", "off")
    problems, said = prefire.dry_floor_judge(brief(CALL))
    assert _tag(problems, "GUARD") == [] and _tag(problems, "CALLS") == []
    assert "skipped: PREFIRE_GUARD_TESTS=off" in _said(said, "GUARD")
    assert "skipped: PREFIRE_CALL_COUNTS=off" in _said(said, "CALLS")
    monkeypatch.delenv("PREFIRE_GUARD_TESTS")
    monkeypatch.delenv("PREFIRE_CALL_COUNTS")
    config(call_count_pins={"roots": ["src"], "max_tests": 1, "client_args": ["medplum"],
                            "client_calls": ["searchResources"]})
    problems, said = prefire.dry_floor_judge(brief(patch("src/lib/orders.ts", "  listOrders();")))
    assert _tag(problems, "CALLS") == [], problems           # listOrders is named by 3 counting tests > 1
    assert "too common (> call_count_pins.max_tests 1): listOrders in 3" in _said(said, "CALLS"), said
    config(call_count_pins="nope")
    assert "fails closed" in _tag(prefire.dry_floor_judge(brief(CALL))[0], "CALLS")[0]


def test_psc9_shipped_config():
    shipped = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    assert shipped["orchestrator"]["guard_test_roots"] == ["tests"]
    assert shipped["orchestrator"]["call_count_pins"]["roots"] == ["tests"]
    assert shipped["clinical-mp"]["guard_test_roots"] == ["src", "server", "scripts", "sit"]
    assert shipped["clinical-mp"]["call_count_pins"]["client_args"] == ["medplum"]
    assert "searchResources" in shipped["clinical-mp"]["call_count_pins"]["client_calls"]
