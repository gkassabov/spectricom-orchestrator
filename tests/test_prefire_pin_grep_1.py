"""[PREFIRE-PIN-GREP-1] rule #8's grep half as code — weekly retro 12-04→12-11 §6 fix 2 / §13 PIN-REACH;
George 2026-12-11 "agree with recom" (RA-3); Roadmap v2-125 §4DC.

At enqueue prefire greps the brief repo's merge target for TEST files holding what the brief's patch changes (an
exported symbol on a removed / changed line, a removed literal >= 16 chars, a changed module's path, a touched helper)
and refuses unless each hit is named under '## RULE #8' (a re-pin / grant, or '<file> — not affected: <reason>').
  PG-1  an exported symbol a test holds, not named under RULE #8 ⇒ "PIN ❌ PREFIRE-PIN-GREP" naming the test file
  PG-2  the same file named under RULE #8 ⇒ no problem, a "✅" summary counting it
  PG-3  'not affected' with no reason ⇒ refused; with >= 3 words of reason ⇒ passes
  PG-4  a removed literal a test pins ⇒ refused; a literal on an import line is not read
  PG-5  a changed module reached by `import(` through an alias path ⇒ refused
  PG-6  a test the patch itself changes is the patch's own — not asked for
  PG-7  a term in more test files than pin_grep_max_hits is too common: not read, said
  PG-8  not judged: PREFIRE_PIN_GREP=off (None), no pin_grep_roots, no patch named (said)
  PG-9  a python route: a changed top-level def a test names ⇒ refused; `from <module> import` too
  PG-10 fails closed: git cannot answer at the merge target ⇒ refused
  PG-11 check() runs it only with enqueue=True (a queued brief is never set aside by it)
  PG-12 the shipped config: clinical-mp roots src/server/scripts/sit, orchestrator tests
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

SRC = ("export function computeDueLabel(x: number) {\n  return 'Omega-3 index due in six weeks';\n}\n"
       "export const OTHER_THING = 1;\n")
T_SYMBOL = "import { computeDueLabel } from '../due';\nit('a', () => expect(computeDueLabel(1)).toBe(1));\n"
T_LITERAL = "it('b', () => expect(x).toBe('Omega-3 index due in six weeks'));\n"
T_DYNAMIC = "it('c', async () => { const m = await import('@/lib/clinical/due'); expect(m).toBeTruthy(); });\n"
T_PLAIN = "it('d', () => expect(1).toBe(1));\n"

PATCH_SYMBOL = """diff --git a/src/lib/clinical/due.ts b/src/lib/clinical/due.ts
--- a/src/lib/clinical/due.ts
+++ b/src/lib/clinical/due.ts
@@ -1,1 +1,1 @@
-export function computeDueLabel(x: number) {
+export function computeDueLabel(x: number, y = 0) {
"""
PATCH_LITERAL = """diff --git a/src/lib/clinical/due.ts b/src/lib/clinical/due.ts
--- a/src/lib/clinical/due.ts
+++ b/src/lib/clinical/due.ts
@@ -2,1 +2,1 @@
-  return 'Omega-3 index due in six weeks';
+  return 'Omega-3 index due soon';
"""


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def pin(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    files = {"src/lib/clinical/due.ts": SRC,
             "src/lib/clinical/__tests__/due-symbol.test.ts": T_SYMBOL,
             "src/lib/other/__tests__/due-literal.test.ts": T_LITERAL,
             "src/pages/__tests__/due-dynamic.test.tsx": T_DYNAMIC,
             "src/pages/__tests__/plain.test.ts": T_PLAIN,
             "scripts/admission.py": "def admit(x):\n    return x\n",
             "tests/test_admission.py": "from admission import admit\n\ndef test_a():\n    assert admit(1) == 1\n"}
    for p, t in files.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {
        "clinical-mp": {"project_dir": str(repo), "merge_target": "main", "pin_grep_roots": ["src", "scripts"]},
        "orchestrator": {"project_dir": str(repo), "merge_target": "main", "pin_grep_roots": ["tests"]},
        "bare": {"project_dir": str(repo), "merge_target": "main"}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_PIN_GREP", raising=False)
    prefire._pin_cache.clear()
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(patch: str, rule8: str = "None: no existing test is edited.", repo_name: str = "clinical-mp",
              name_patch: bool = True) -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(patch)
        b = tmp_path / f"b{n[0]}.md"
        ref = f"`~/_eos/p{n[0]}.patch`" if name_patch else "(no patch)"
        b.write_text(f"#!queue model=m effort=high repo={repo_name}\n\n# T\n\n## G-LINES\n- apply {ref}\n\n"
                     f"## RULE #8\n{rule8}\n\n## STOP\n(a) x\n")
        return b
    return brief, repo, tmp_path, cfg


def test_pg1_unnamed_symbol_hit_refuses(pin):
    brief, *_ = pin
    problems, said = prefire.pin_grep_judge(brief(PATCH_SYMBOL))
    assert said is None
    assert any("PIN ❌ PREFIRE-PIN-GREP" in p and "src/lib/clinical/__tests__/due-symbol.test.ts" in p
               and "computeDueLabel" in p for p in problems), problems
    assert not any("plain.test.ts" in p for p in problems)


def test_pg2_named_hit_passes(pin):
    brief, *_ = pin
    b = brief(PATCH_SYMBOL, "- `src/lib/clinical/__tests__/due-symbol.test.ts` — re-pinned: the new arg defaults to 0.\n"
                            "- `src/pages/__tests__/due-dynamic.test.tsx` — not affected: it only loads the module.\n")
    problems, said = prefire.pin_grep_judge(b)
    assert problems == []
    assert said.startswith("✅ PREFIRE-PIN-GREP") and "2 test file(s) hold one" in said, said


def test_pg3_not_affected_needs_a_reason(pin):
    brief, *_ = pin
    rule = "- `due-symbol.test.ts` — not affected\n- `src/pages/__tests__/due-dynamic.test.tsx` — not affected: loads only the module.\n"
    problems, _ = prefire.pin_grep_judge(brief(PATCH_SYMBOL, rule))
    assert len(problems) == 1 and "with no reason" in problems[0] and "due-symbol.test.ts" in problems[0]
    rule = rule.replace("— not affected\n", "— not affected: the default keeps its call.\n", 1)
    assert prefire.pin_grep_judge(brief(PATCH_SYMBOL, rule))[0] == []


def test_pg4_removed_literal_hit_refuses(pin):
    brief, *_ = pin
    problems, _ = prefire.pin_grep_judge(brief(PATCH_LITERAL))
    assert any("src/lib/other/__tests__/due-literal.test.ts" in p and "removed literal" in p for p in problems), problems
    words, fixed = prefire.pin_terms(prefire.pin_patch_changes(
        "diff --git a/src/x.ts b/src/x.ts\n--- a/src/x.ts\n+++ b/src/x.ts\n@@ -1,1 +1,1 @@\n"
        "-import { a } from '@medplum/fhirtypes-and-more';\n+import { a } from 'b';\n"))
    assert "@medplum/fhirtypes-and-more" not in fixed and words == {}


def test_pg5_dynamic_import_of_a_changed_module_refuses(pin):
    brief, *_ = pin
    problems, _ = prefire.pin_grep_judge(brief(PATCH_LITERAL, "- `due-literal.test.ts` — re-pinned to the new words.\n"))
    assert any("src/pages/__tests__/due-dynamic.test.tsx" in p and "clinical/due" in p for p in problems), problems
    assert any("due-symbol.test.ts" in p and "specifier ending in /due" in p for p in problems), problems


def test_pg6_a_test_the_patch_changes_is_its_own(pin):
    brief, *_ = pin
    patch = PATCH_LITERAL + ("diff --git a/src/lib/other/__tests__/due-literal.test.ts "
                             "b/src/lib/other/__tests__/due-literal.test.ts\n--- a/x\n+++ b/x\n@@ -1,1 +1,1 @@\n-a\n+b\n")
    problems, _ = prefire.pin_grep_judge(brief(patch, "- `due-dynamic.test.tsx` — not affected: loads only the module.\n"
                                                      "- `due-symbol.test.ts` — not affected: the label is unchanged.\n"))
    assert problems == []


def test_pg7_too_common_term_is_said_not_read(pin):
    brief, _, _, cfg = pin
    data = yaml.safe_load(cfg.read_text())
    data["repos"]["clinical-mp"]["pin_grep_max_hits"] = 1
    data["repos"]["clinical-mp"]["pin_grep_roots"] = ["src"]
    cfg.write_text(yaml.safe_dump(data))
    (_, repo, _, _) = pin
    for p in ("src/a/__tests__/one.test.ts", "src/a/__tests__/two.test.ts"):
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text("computeDueLabel()\n")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "more")
    problems, said = prefire.pin_grep_judge(brief(PATCH_SYMBOL, "- `due-dynamic.test.tsx` — not affected: loads only the module.\n"))
    assert problems == []
    assert "too common to be a pin" in said and "'computeDueLabel' in 3" in said, said


def test_pg8_not_judged(pin, monkeypatch):
    brief, *_ = pin
    assert prefire.pin_grep_judge(brief(PATCH_SYMBOL, repo_name="bare")) == (
        [], "— not judged: repos.yaml has no pin_grep_roots for repo bare")
    problems, said = prefire.pin_grep_judge(brief(PATCH_SYMBOL, name_patch=False))
    assert problems == [] and said.startswith("— not judged: the brief names no readable patch")
    monkeypatch.setenv("PREFIRE_PIN_GREP", "off")
    assert prefire.pin_grep_judge(brief(PATCH_SYMBOL)) == ([], None)


def test_pg9_python_symbols_and_module_import(pin):
    brief, *_ = pin
    patch = ("diff --git a/scripts/admission.py b/scripts/admission.py\n--- a/scripts/admission.py\n"
             "+++ b/scripts/admission.py\n@@ -1,1 +1,1 @@\n-def admit(x):\n+def admit(x, y=0):\n")
    problems, _ = prefire.pin_grep_judge(brief(patch, repo_name="orchestrator"))
    assert any("tests/test_admission.py" in p and "admit" in p for p in problems), problems
    words, fixed = prefire.pin_terms(prefire.pin_patch_changes(patch))
    assert "admit" in words and "from admission import" in fixed and "import admission" in fixed


def test_pg10_git_failure_fails_closed(pin):
    brief, repo, tmp_path, cfg = pin
    data = yaml.safe_load(cfg.read_text())
    data["repos"]["clinical-mp"]["merge_target"] = "no-such-branch"
    cfg.write_text(yaml.safe_dump(data))
    problems, said = prefire.pin_grep_judge(brief(PATCH_SYMBOL))
    assert said is None and len(problems) == 1 and "fails closed" in problems[0] and "git grep" in problems[0]


def test_pg11_check_runs_it_only_at_enqueue(pin, monkeypatch):
    brief, *_ = pin
    b = brief(PATCH_SYMBOL)
    monkeypatch.setattr(prefire, "pin_grep_judge", lambda f: (["PIN ❌ sentinel"], None))
    assert "PIN ❌ sentinel" not in prefire.check(b)
    assert "PIN ❌ sentinel" in prefire.check(b, enqueue=True)


def test_pg12_shipped_config():
    shipped = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    assert shipped["clinical-mp"]["pin_grep_roots"] == ["src", "server", "scripts", "sit"]
    assert shipped["orchestrator"]["pin_grep_roots"] == ["tests"]
