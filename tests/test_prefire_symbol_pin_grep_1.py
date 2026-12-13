"""[PREFIRE-SYMBOL-PIN-GREP-1] dream DR-2026-12-13-2; George 2026-12-13 06:34 ET "Aligned on all DRs".

PREFIRE-PIN-GREP also reads the exported symbol (or top-level python def / class) whose BODY a changed line sits in —
three reds on 12-12/13 pinned a function's behaviour by name while only its body changed.
  SB-1  a body-only change of an exported function a test names, unnamed under RULE #8 ⇒ refused, "body of" said
  SB-2  the hunk header's function context names the symbol when no declaration line is in the hunk
  SB-3  a change after a top-level closing line is not charged to the symbol above it
  SB-4  python: a changed line inside a top-level def names it; a later top-level line ends it
  SB-5  PREFIRE_PIN_BODIES=off ⇒ no body terms, said in the summary
  SB-6  blank / comment / import lines and a new file name no body; every path carries a "bodies" list
  SB-7  a body term in more test files than pin_grep_body_max_hits is too common: not read, said
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import prefire  # noqa: E402

SRC = ("export function computeDueLabel(x: number) {\n  const y = x + 1;\n  return y;\n}\n\n"
       "export const OTHER_THING = 1;\n")
T_SYMBOL = "import { computeDueLabel } from '../due';\nit('a', () => expect(computeDueLabel(1)).toBe(2));\n"
T_OTHER = "import { OTHER_THING } from '../due';\nit('b', () => expect(OTHER_THING).toBe(1));\n"

BODY = """diff --git a/src/lib/clinical/due.ts b/src/lib/clinical/due.ts
--- a/src/lib/clinical/due.ts
+++ b/src/lib/clinical/due.ts
@@ -1,4 +1,4 @@
 export function computeDueLabel(x: number) {
-  const y = x + 1;
+  const y = x + 2;
   return y;
 }
"""
HEADER_ONLY = """diff --git a/src/lib/clinical/due.ts b/src/lib/clinical/due.ts
--- a/src/lib/clinical/due.ts
+++ b/src/lib/clinical/due.ts
@@ -2,2 +2,2 @@ export function computeDueLabel(x: number) {
-  const y = x + 1;
+  const y = x + 2;
   return y;
"""
AFTER_END = """diff --git a/src/lib/clinical/due.ts b/src/lib/clinical/due.ts
--- a/src/lib/clinical/due.ts
+++ b/src/lib/clinical/due.ts
@@ -3,3 +3,4 @@ export function computeDueLabel(x: number) {
   return y;
 }
+const LOCAL = 3;
 
"""
PY = """diff --git a/scripts/admission.py b/scripts/admission.py
--- a/scripts/admission.py
+++ b/scripts/admission.py
@@ -1,3 +1,4 @@
 def admit(x):
-    return x
+    return x + 1
+LIMIT = 4
"""
QUIET = """diff --git a/src/lib/clinical/due.ts b/src/lib/clinical/due.ts
--- a/src/lib/clinical/due.ts
+++ b/src/lib/clinical/due.ts
@@ -1,2 +1,4 @@ export function computeDueLabel(x: number) {
+  // a note
+
+import { z } from 'zod';
   const y = x + 1;
diff --git a/src/lib/clinical/fresh.ts b/src/lib/clinical/fresh.ts
new file mode 100644
--- /dev/null
+++ b/src/lib/clinical/fresh.ts
@@ -0,0 +1,3 @@
+export function freshThing() {
+  return 1;
+}
"""


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def pin(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    files = {"src/lib/clinical/due.ts": SRC,
             "src/lib/clinical/__tests__/due-symbol.test.ts": T_SYMBOL,
             "src/lib/clinical/__tests__/due-other.test.ts": T_OTHER,
             "scripts/admission.py": "def admit(x):\n    return x\n",
             "tests/test_admission.py": "from admission import admit\n\ndef test_a():\n    assert admit(1) == 1\n",
             "tests/test_limit.py": "def test_l():\n    LIMIT = 4\n    assert LIMIT\n"}
    for p, t in files.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {
        "clinical-mp": {"project_dir": str(repo), "merge_target": "main", "pin_grep_roots": ["src"]},
        "orchestrator": {"project_dir": str(repo), "merge_target": "main", "pin_grep_roots": ["tests"]}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_PIN_GREP", raising=False)
    monkeypatch.delenv("PREFIRE_PIN_BODIES", raising=False)
    prefire._pin_cache.clear()
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(patch: str, rule8: str = "None: no existing test is edited.", repo_name: str = "clinical-mp") -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(patch)
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo={repo_name}\n\n# T\n\n## G-LINES\n- apply `~/_eos/p{n[0]}.patch`"
                     f"\n\n## RULE #8\n{rule8}\n\n## STOP\n(a) x\n")
        return b
    return brief


def test_sb1_body_change_refuses_unnamed_test(pin):
    problems, said = prefire.pin_grep_judge(pin(BODY))
    assert said is None
    assert any("due-symbol.test.ts" in p and "body of `computeDueLabel` changed" in p for p in problems), problems
    assert not any("due-other.test.ts" in p and "body of" in p for p in problems), problems
    ok = pin(BODY, ("- `src/lib/clinical/__tests__/due-symbol.test.ts` — re-pinned: y is now x + 2.\n"
          "- `src/lib/clinical/__tests__/due-other.test.ts` — not affected: it reads OTHER_THING only.\n"))
    assert prefire.pin_grep_judge(ok)[0] == []


def test_sb2_hunk_header_context_names_the_symbol():
    c = prefire.pin_patch_changes(HEADER_ONLY)["src/lib/clinical/due.ts"]
    assert c["bodies"] == ["computeDueLabel"]
    words, _ = prefire.pin_terms({"src/lib/clinical/due.ts": c})
    assert "computeDueLabel" in words and "body of" in words["computeDueLabel"]


def test_sb3_change_after_top_level_end_is_not_charged():
    c = prefire.pin_patch_changes(AFTER_END)["src/lib/clinical/due.ts"]
    assert c["bodies"] == []


def test_sb4_python_def_body_and_top_level_end(pin):
    c = prefire.pin_patch_changes(PY)["scripts/admission.py"]
    assert c["bodies"] == ["admit"]
    problems, _ = prefire.pin_grep_judge(pin(PY, repo_name="orchestrator"))
    assert any("tests/test_admission.py" in p and "body of `admit` changed" in p for p in problems), problems


def test_sb5_off_switch_drops_body_terms(pin, monkeypatch):
    monkeypatch.setenv("PREFIRE_PIN_BODIES", "off")
    words, _ = prefire.pin_terms(prefire.pin_patch_changes(BODY))
    assert "computeDueLabel" not in words
    problems, said = prefire.pin_grep_judge(pin(BODY))
    assert not any("body of" in p for p in problems), problems
    problems, said = prefire.pin_grep_judge(pin(BODY, ("- `src/lib/clinical/__tests__/due-symbol.test.ts` — re-pinned: y is now x + 2.\n"
          "- `src/lib/clinical/__tests__/due-other.test.ts` — not affected: it reads OTHER_THING only.\n")))
    assert problems == [] and "PREFIRE_PIN_BODIES=off" in said, (problems, said)


def test_sb6_quiet_lines_and_new_files_name_no_body():
    ch = prefire.pin_patch_changes(QUIET)
    assert ch["src/lib/clinical/due.ts"]["bodies"] == []
    assert ch["src/lib/clinical/fresh.ts"]["kind"] == "added"
    words, _ = prefire.pin_terms(ch)
    assert "freshThing" not in words and "computeDueLabel" not in words
    assert all("bodies" in v for v in prefire.pin_patch_changes(BODY + PY).values())


def test_sb7_body_term_has_its_own_common_cap(pin, tmp_path):
    cfg = prefire.REPOS_CONFIG
    data = yaml.safe_load(cfg.read_text())
    data["repos"]["clinical-mp"]["pin_grep_body_max_hits"] = 1
    data["repos"]["clinical-mp"]["pin_grep_roots"] = ["src/lib/clinical/__tests__"]
    cfg.write_text(yaml.safe_dump(data))
    repo = Path(data["repos"]["clinical-mp"]["project_dir"])
    (repo / "src/lib/clinical/__tests__/due-again.test.ts").write_text(
        "it('c', () => expect(computeDueLabel(2)).toBe(3));\n")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "more")
    prefire._pin_cache.clear()
    problems, said = prefire.pin_grep_judge(pin(BODY, (
        "- `src/lib/clinical/__tests__/due-symbol.test.ts` — not affected: module path only here.\n"
        "- `src/lib/clinical/__tests__/due-other.test.ts` — not affected: it reads OTHER_THING only.\n")))
    assert problems == [], problems
    assert "too common" in said and "computeDueLabel" in said and "pin_grep_body_max_hits 1" in said, said
