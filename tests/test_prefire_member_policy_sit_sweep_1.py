"""[PREFIRE-MEMBER-POLICY-SIT-SWEEP-1] L-847 (MPR1 clinical-mp d11ecf5f, merged eda5ce96 2026-12-16: it changed
src/lib/release/member-access-policy.ts and scripts/gen-member-allowlist.ts, and the SIT member-revinclude-audit — which
builds a test copy of buildMemberAccessPolicy() — went red at main, ORF1 Kanban 1845); George 2026-12-16 21:41 ET "agree
with all recs"; RA-3 (a change that only adds a refusal).

At enqueue prefire refuses a brief whose patch changes the member policy source (repos.yaml `member_policy_sweep.sources`
globs, or a non-test file holding the symbol at the merge target) unless its '## DRY RUN (pasted)' block carries the
source-mode switch (`mode`) and names every test file under `roots` that holds the symbol — at the merge target or on a
line the patch adds.
  MS-1  a policy-source patch with no sweep in the DRY RUN ⇒ two "MPSWEEP ❌" lines: no source-mode line; the tests named
  MS-2  the source-mode run naming every policy-building test ⇒ no problem, a "✅" summary with the count
  MS-3  the mode line present, one test not named ⇒ one problem naming it ("1 of 2")
  MS-4  a patch touching no policy source ⇒ not judged, no line
  MS-5  a non-glob source that holds the symbol at the merge target is a policy source too
  MS-6  a test the patch adds holding the symbol is required; a test the patch deletes is not
  MS-7  a helper (not a test file) and a file outside `roots` holding the symbol are not required
  MS-8  a malformed key fails closed; PREFIRE_MEMBER_POLICY_SWEEP=off skips it; no readable patch ⇒ not judged, said
  MS-9  check() runs it only with enqueue=True
  MS-10 the shipped config: clinical-mp declares it (symbol, mode, the five source globs); orchestrator does not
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

SYM = "buildMemberAccessPolicy"
FILES = {
    "src/lib/release/member-access-policy.ts": f"export function {SYM}() {{\n  return {{}};\n}}\n",
    "scripts/apply-rulings.ts": f"import {{ {SYM} }} from '../src/lib/release/member-access-policy';\n{SYM}();\n",
    "sit/integration/member-revinclude-audit.integration.test.ts": f"const built = {SYM}();\n",
    "src/lib/release/__tests__/member-policy-coverage.test.ts": f"it('c', () => {SYM}());\n",
    "sit/integration/member-sit-views.ts": f"export const v = () => {SYM}();\n",
    "sit/integration/old-policy.integration.test.ts": "it('o', () => 1);\n",
    "briefs/old-brief.md": f"{SYM} was changed here\n",
    "src/pages/Other.tsx": "export const x = 1;\n",
}
REQUIRED = ["sit/integration/member-revinclude-audit.integration.test.ts",
            "src/lib/release/__tests__/member-policy-coverage.test.ts"]
CFG = {"sources": ["src/lib/release/member-access-policy.ts", "scripts/gen-member-allowlist.ts"], "symbol": SYM,
       "roots": ["src", "scripts", "server", "sit"], "mode": "SIT_MEMBER_POLICY=source"}


def patch(path: str, plus: str = "+  // narrowed", kind: str = "modified") -> str:
    head = f"diff --git a/{path} b/{path}\n"
    if kind == "added":
        return head + f"new file mode 100644\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,1 @@\n{plus}\n"
    if kind == "deleted":
        return head + f"deleted file mode 100644\n--- a/{path}\n+++ /dev/null\n@@ -1,1 +0,0 @@\n-x\n"
    return head + f"--- a/{path}\n+++ b/{path}\n@@ -1,1 +1,2 @@\n x\n{plus}\n"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def ms(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    for p, t in FILES.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"

    def config(sweep=CFG):
        entry = {"project_dir": str(repo), "merge_target": "main"}
        if sweep is not None:
            entry["member_policy_sweep"] = sweep
        cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": entry}}))
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_MEMBER_POLICY_SWEEP", raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text: str, dry: str = "- nothing") -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(text)
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo=clinical-mp\n\n# T\n\n## G-LINES\n- apply `~/_eos/p{n[0]}.patch`\n\n"
                     f"## DRY RUN (pasted)\n{dry}\n\n## STOP\n(a) x\n")
        return b
    return brief, config


SWEEP = ("- source-mode sweep: `SIT_MEMBER_POLICY=source npx vitest run --config vitest.sit.config.ts "
         "sit/integration/member-revinclude-audit.integration.test.ts` → exit 0 (4 passed) · "
         "`npx vitest run member-policy-coverage.test.ts` → exit 0 (9 passed)")
POLICY = patch("src/lib/release/member-access-policy.ts")


def test_ms1_policy_change_without_the_sweep_refuses(ms):
    brief, _ = ms
    problems, said = prefire.member_policy_sweep_judge(brief(POLICY))
    print("[MS-1]", problems)
    assert said is None and len(problems) == 2, problems
    assert all(p.startswith("MPSWEEP ❌ PREFIRE-MEMBER-POLICY-SIT-SWEEP") for p in problems)
    assert "SIT_MEMBER_POLICY=source" in problems[0] and "src/lib/release/member-access-policy.ts" in problems[0]
    assert "2 of 2" in problems[1] and all(t in problems[1] for t in REQUIRED)


def test_ms2_full_source_mode_sweep_passes(ms):
    brief, _ = ms
    problems, said = prefire.member_policy_sweep_judge(brief(POLICY, SWEEP))
    assert problems == [], problems
    assert said.startswith("✅ PREFIRE-MEMBER-POLICY-SIT-SWEEP") and "all 2 test file(s)" in said, said


def test_ms3_one_test_not_named(ms):
    brief, _ = ms
    dry = "- `SIT_MEMBER_POLICY=source npx vitest run sit/integration/member-revinclude-audit.integration.test.ts` → exit 0"
    problems, _ = prefire.member_policy_sweep_judge(brief(POLICY, dry))
    assert len(problems) == 1 and "1 of 2" in problems[0], problems
    assert "member-policy-coverage.test.ts" in problems[0] and "member-revinclude-audit" not in problems[0]


def test_ms4_other_change_not_judged(ms):
    brief, _ = ms
    assert prefire.member_policy_sweep_judge(brief(patch("src/pages/Other.tsx"))) == ([], None)


def test_ms5_a_symbol_holder_is_a_policy_source(ms):
    brief, _ = ms
    problems, _ = prefire.member_policy_sweep_judge(brief(patch("scripts/apply-rulings.ts")))
    assert problems and "scripts/apply-rulings.ts" in problems[0], problems
    gen, _ = prefire.member_policy_sweep_judge(brief(patch("scripts/gen-member-allowlist.ts")))
    assert gen and "scripts/gen-member-allowlist.ts" in gen[0], gen


def test_ms6_added_test_required_deleted_test_not(ms):
    brief, _ = ms
    text = (POLICY + patch("sit/integration/new-policy.integration.test.ts", f"+const p = {SYM}();", "added")
            + patch("src/lib/release/__tests__/member-policy-coverage.test.ts", kind="deleted"))
    problems, _ = prefire.member_policy_sweep_judge(brief(text, "- SIT_MEMBER_POLICY=source run: nothing named"))
    assert len(problems) == 1 and "2 of 2" in problems[0], problems
    assert "sit/integration/new-policy.integration.test.ts" in problems[0]
    assert "member-policy-coverage" not in problems[0]


def test_ms7_helpers_and_outside_roots_not_required(ms):
    brief, _ = ms
    problems, said = prefire.member_policy_sweep_judge(brief(POLICY, SWEEP))
    assert problems == [] and "all 2" in said
    bare, _ = prefire.member_policy_sweep_judge(brief(POLICY))
    assert "member-sit-views" not in bare[1] and "old-brief" not in bare[1] and "old-policy" not in bare[1]


def test_ms8_fails_closed_off_and_no_patch(ms, monkeypatch, tmp_path):
    brief, config = ms
    config({"sources": [], "symbol": SYM, "roots": ["src"], "mode": "x"})
    bad, _ = prefire.member_policy_sweep_judge(brief(POLICY))
    assert len(bad) == 1 and "fails closed" in bad[0], bad
    config()
    monkeypatch.setenv("PREFIRE_MEMBER_POLICY_SWEEP", "off")
    assert prefire.member_policy_sweep_judge(brief(POLICY)) == ([], None)
    monkeypatch.delenv("PREFIRE_MEMBER_POLICY_SWEEP")
    b = tmp_path / "nopatch.md"
    b.write_text("#!queue model=m effort=high repo=clinical-mp\n\n# T\n")
    problems, said = prefire.member_policy_sweep_judge(b)
    assert problems == [] and "not judged" in said
    config(None)
    assert prefire.member_policy_sweep_judge(brief(POLICY)) == ([], None)


def test_ms9_check_runs_it_only_at_enqueue(ms, monkeypatch):
    brief, _ = ms
    b = brief(POLICY)
    monkeypatch.setattr(prefire, "member_policy_sweep_judge", lambda f: (["MPSWEEP ❌ sentinel"], None))
    assert "MPSWEEP ❌ sentinel" not in prefire.check(b)
    assert "MPSWEEP ❌ sentinel" in prefire.check(b, enqueue=True)


def test_ms10_shipped_config():
    repos = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    sweep = repos["clinical-mp"]["member_policy_sweep"]
    assert sweep["symbol"] == SYM and sweep["mode"] == "SIT_MEMBER_POLICY=source"
    assert set(sweep["sources"]) == {"src/lib/release/member-access-policy.ts",
                                     "src/lib/release/member-policy-map.generated.ts",
                                     "scripts/ensure-member-access-policy.ts", "scripts/gen-member-release-map.ts",
                                     "scripts/gen-member-allowlist.ts"}
    assert set(sweep["roots"]) == {"src", "scripts", "server", "sit"}
    assert prefire._mpsweep_cfg(sweep) is not None
    assert "member_policy_sweep" not in (repos.get("orchestrator") or {})
