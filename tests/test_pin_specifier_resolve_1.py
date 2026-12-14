"""PIN-SPECIFIER-RESOLVE-1 + PIN-LIST-ALL-1 (S7-CORE-83 Lane B; RA-3 — an orchestrator change that only sharpens a check;
George 2026-11-28 10:13 ET "yes on ra 1-8").

LAK1 (00lak1) was refused on 17 care-gap tests: its patch changed src/lib/outreach/scheduler.ts and the tests import
src/lib/cds/care-gaps/scheduler — PREFIRE-PIN-GREP's "/scheduler'" suffix term matched another module.
  PR-1  a relative specifier that resolves to ANOTHER module with the same name is not a hit; one that resolves to the
        changed module is; the ✅ summary counts the resolved-away hit
  PR-2  `@/x` resolves as `src/x` (an alias to another module is not a hit); an unknown alias or package still counts
  PR-7  narrows only: a term's "too common" cut is taken on its count before resolving (no hidden hit is newly named)
  PR-3  PREFIRE_PIN_RESOLVE=off restores the plain suffix match, said in the summary
  PR-4  a changed `<dir>/index.ts` is reached by a relative `../<dir>` specifier
  PR-5  `--pins` lists every PIN problem, uncapped; the capped refusal names the command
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

OUT_SCHED = "export function runOutreach(x: number) {\n  return x;\n}\n"
GAP_SCHED = "export function runCareGapScan(x: number) {\n  return x;\n}\n"
PATCH_OUT = """diff --git a/src/lib/outreach/scheduler.ts b/src/lib/outreach/scheduler.ts
--- a/src/lib/outreach/scheduler.ts
+++ b/src/lib/outreach/scheduler.ts
@@ -2,1 +2,1 @@
-  return x;
+  return x + 0;
"""
PATCH_INDEX = """diff --git a/src/lib/foo/index.ts b/src/lib/foo/index.ts
--- a/src/lib/foo/index.ts
+++ b/src/lib/foo/index.ts
@@ -1,1 +1,1 @@
-export const FOO_VALUE = 1;
+export const FOO_VALUE = 2;
"""


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def pin(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    files = {
        "src/lib/outreach/scheduler.ts": OUT_SCHED,
        "src/lib/cds/care-gaps/scheduler.ts": GAP_SCHED,
        "src/lib/foo/index.ts": "export const FOO_VALUE = 1;\n",
        "src/lib/cds/care-gaps/__tests__/gap.test.ts": "import { runCareGapScan } from '../scheduler';\nit('g', () => expect(runCareGapScan(1)).toBe(1));\n",
        "sit/integration/gap-live.integration.test.ts": "import { runCareGapScan } from '../../src/lib/cds/care-gaps/scheduler';\nit('s', () => expect(1).toBe(1));\n",
        "src/lib/outreach/__tests__/out.test.ts": "import { runOutreach } from '../scheduler';\nit('o', () => expect(runOutreach(1)).toBe(1));\n",
        "src/pages/__tests__/alias.test.ts": "import { runCareGapScan } from '@/lib/cds/care-gaps/scheduler';\nit('a', () => expect(1).toBe(1));\n",
        "src/pages/__tests__/pkg.test.ts": "import { x } from '#lib/scheduler';\nit('p', () => expect(1).toBe(1));\n",
        "src/lib/__tests__/foo-index.test.ts": "import { FOO_VALUE } from '../foo';\nit('f', () => expect(FOO_VALUE).toBe(1));\n",
    }
    for i in range(12):
        files[f"src/lib/outreach/__tests__/many-{i:02d}.test.ts"] = "import { runOutreach } from '../scheduler';\nit('m', () => expect(1).toBe(1));\n"
    for p, t in files.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {
        "clinical-mp": {"project_dir": str(repo), "merge_target": "main", "pin_grep_roots": ["src", "sit"]}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_PIN_GREP", raising=False)
    monkeypatch.delenv("PREFIRE_PIN_RESOLVE", raising=False)
    monkeypatch.setattr(prefire, "_PIN_ALL", [True])                 # every problem (PR-5 tests the cap)
    prefire._pin_cache.clear()
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(patch: str, rule8: str = "None: no existing test is edited.") -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(patch)
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo=clinical-mp\n\n# T\n\n## G-LINES\n- apply `~/_eos/p{n[0]}.patch`\n\n"
                     f"## RULE #8\n{rule8}\n\n## STOP\n(a) x\n")
        return b
    return brief


def _named(problems):
    return sorted({p.split(" — ")[1].split(" ")[0] for p in problems if "holds what" in p})


def test_pr1_same_name_other_module_is_not_a_hit(pin):
    problems, _ = prefire._pin_judge(pin(PATCH_OUT))
    named = _named(problems)
    assert "src/lib/outreach/__tests__/out.test.ts" in named, named
    assert "src/lib/cds/care-gaps/__tests__/gap.test.ts" not in named, named
    assert "sit/integration/gap-live.integration.test.ts" not in named, named
    rule = "".join(f"- `{f}` — not affected: imports the outreach scheduler only for a smoke run.\n" for f in named)
    problems, said = prefire._pin_judge(pin(PATCH_OUT, rule))
    assert problems == [], problems
    assert "specifier hit(s) resolved to another module, not read" in said, said


def test_pr2_alias_resolved_unknown_alias_counts(pin):
    problems, _ = prefire._pin_judge(pin(PATCH_OUT))
    named = _named(problems)
    assert "src/pages/__tests__/alias.test.ts" not in named and "src/pages/__tests__/pkg.test.ts" in named, named
    assert prefire.pin_specifier_reaches("sit/a.test.ts", "x('src/lib/outreach/scheduler')", "/scheduler'", {"src/lib/outreach/scheduler.ts"})


def test_pr3_kill_switch_restores_the_suffix_match(pin, monkeypatch):
    monkeypatch.setenv("PREFIRE_PIN_RESOLVE", "off")
    problems, _ = prefire._pin_judge(pin(PATCH_OUT))
    named = _named(problems)
    assert "src/lib/cds/care-gaps/__tests__/gap.test.ts" in named and "sit/integration/gap-live.integration.test.ts" in named, named
    rule = "".join(f"- `{f}` — not affected: a smoke import of a scheduler module.\n" for f in named)
    problems, said = prefire._pin_judge(pin(PATCH_OUT, rule))
    assert problems == [] and "PREFIRE_PIN_RESOLVE=off" in said, (problems, said)


def test_pr4_index_module_reached_by_its_folder(pin):
    problems, _ = prefire._pin_judge(pin(PATCH_INDEX))
    assert "src/lib/__tests__/foo-index.test.ts" in _named(problems)
    assert prefire.pin_specifier_reaches("src/lib/__tests__/x.test.ts", "import a from '../foo';", "/foo'", {"src/lib/foo/index.ts"})
    assert not prefire.pin_specifier_reaches("src/x/__tests__/y.test.ts", "import a from '../foo';", "/foo'", {"src/lib/foo/index.ts"})


def test_pr5_pins_lists_every_problem(pin, monkeypatch):
    b = pin(PATCH_OUT)
    monkeypatch.setattr(prefire, "_PIN_ALL", [False])
    capped, _ = prefire._pin_judge(b)
    assert len(capped) == prefire.PIN_SHOWN + 1 and "--pins <brief>` lists every one" in capped[-1], capped[-1]
    monkeypatch.setattr(prefire, "_PIN_ALL", [True])
    prefire._pin_cache.clear()
    every, _ = prefire._pin_judge(b)
    assert len(every) == 14 and not any("more test file" in p for p in every), len(every)
    assert '["--pins"]' in (ROOT / "prefire.py").read_text().replace("'", '"')


def test_pr6_sitstr_capped_names_pins_and_pins_lists_every_one(monkeypatch):
    """PR-6 the SIT-string floor check caps the same way: the cap line names `--pins`, and `--pins` mode lists every file."""
    from types import SimpleNamespace
    monkeypatch.delenv(prefire.SITSTR_ENV, raising=False)
    monkeypatch.setattr(prefire, "_floor_source", lambda p: True)
    monkeypatch.setattr(prefire, "_floor_rendered", lambda path, body: ["Hold the result from the patient"])
    many = {f"sit/integration/x{i:02d}.integration.test.ts" for i in range(12)}
    monkeypatch.setattr(prefire, "_floor_grep", lambda *a, **k: {"Hold the result from the patient": set(many)})
    changes = {"src/components/a.tsx": {"kind": "modified", "plus": ["x"], "minus": [], "bodies": []}}
    q = SimpleNamespace(path=".", merge_target="main")
    entry = {prefire.SITSTR_KEY: ["sit"], prefire.SITSTR_MAX_KEY: 100}
    monkeypatch.setattr(prefire, "_PIN_ALL", [False])
    capped, _ = prefire.sit_string_judge(Path("b.md"), changes, q, entry, [])
    assert len(capped) == prefire.PIN_SHOWN + 1 and "--pins <brief>` lists every one" in capped[-1], capped[-1]
    monkeypatch.setattr(prefire, "_PIN_ALL", [True])
    every, _ = prefire.sit_string_judge(Path("b.md"), changes, q, entry, [])
    assert len(every) == 12 and not any("more file(s)" in p for p in every), len(every)


def test_pr7_too_common_cut_is_taken_before_resolving(pin, tmp_path):
    cfg = tmp_path / "repos.yaml"
    c = yaml.safe_load(cfg.read_text())
    c["repos"]["clinical-mp"]["pin_grep_max_hits"] = 16          # "/scheduler'" is in 17 test files before resolving
    cfg.write_text(yaml.safe_dump(c))
    prefire._pin_cache.clear()
    problems, _ = prefire._pin_judge(pin(PATCH_OUT))
    named = _named(problems)
    assert "src/pages/__tests__/pkg.test.ts" not in named, named   # reached only through the too-common term
    rule = "".join(f"- `{f}` — not affected: imports the outreach scheduler only for a smoke run.\n" for f in named)
    problems, said = prefire._pin_judge(pin(PATCH_OUT, rule))
    assert problems == [] and "\"/scheduler'\" in 17" in said, (problems, said)
