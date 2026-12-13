"""[BRIEF-SCAFFOLD-AUTOFILL-1] dream DR-2026-12-13-3; George 2026-12-13 06:34 ET "Aligned on all DRs".
  AF-1  an Estimated runtime under 30 min is raised to 30-40; at or above the floor it is untouched
  AF-2  a PIN hit the author's leg ran gets one honest RULE #8 line; a hit it did not run is TO REVIEW, never written
  AF-3  after --write, PREFIRE-PIN-GREP passes on the brief when every hit ran
  AF-4  without --write nothing is written; exit 0 only when nothing is left and prefire's enqueue check passes
"""
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import brief_autofill as af  # noqa: E402
import prefire  # noqa: E402

SRC = "export function computeDueLabel(x: number) {\n  return x;\n}\n"
PATCH = """diff --git a/src/lib/clinical/due.ts b/src/lib/clinical/due.ts
--- a/src/lib/clinical/due.ts
+++ b/src/lib/clinical/due.ts
@@ -1,1 +1,1 @@
-export function computeDueLabel(x: number) {
+export function computeDueLabel(x: number, y = 0) {
"""


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def env(tmp_path, monkeypatch):
    repo = tmp_path / "cmp"
    files = {"src/lib/clinical/due.ts": SRC,
             "src/lib/clinical/__tests__/a.test.ts": "it('a', () => computeDueLabel(1));\n",
             "src/lib/clinical/__tests__/b.test.ts": "it('b', () => computeDueLabel(2));\n"}
    for p, t in files.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"
    cfg.write_text(yaml.safe_dump({"repos": {"clinical-mp": {"project_dir": str(repo), "merge_target": "main",
                                                             "pin_grep_roots": ["src"]}}}))
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PREFIRE_PIN_GREP", raising=False)
    prefire._pin_cache.clear()
    (tmp_path / "_eos").mkdir()
    (tmp_path / "_eos" / "p.patch").write_text(PATCH)
    b = tmp_path / "b.md"
    b.write_text("#!queue model=m effort=high repo=clinical-mp\n\n# T\n\n## Estimated runtime: 20-25 min\n\n"
                 "## G-LINES\n- apply `~/_eos/p.patch`\n\n## RULE #8\nNo grant.\n\n## STOP\n(a) x\n")
    ran = tmp_path / "ran.txt"
    ran.write_text("src/lib/clinical/__tests__/a.test.ts\n")
    return b, ran


def test_af1_runtime_floor():
    t, said = af.raise_runtime("## Estimated runtime: 20-25 min\n")
    assert t == "## Estimated runtime: 30-40 min\n" and said
    t, said = af.raise_runtime("## Estimated runtime: 45-60 min\n")
    assert t == "## Estimated runtime: 45-60 min\n" and said == []


def test_af2_only_ran_hits_are_written(env, monkeypatch, capsys):
    b, ran = env
    monkeypatch.setattr(prefire, "check", lambda f, enqueue=False: [])
    assert af.main([str(b), "--ran", str(ran), "--leg", "pin", "--result", "2 passed", "--write"]) == 1
    out = capsys.readouterr().out
    text = b.read_text()
    assert "- `src/lib/clinical/__tests__/a.test.ts` — not affected: ran unedited on the patched tree in the author's " \
           "pin leg (2 passed)" in text
    assert "b.test.ts" not in text and "TO REVIEW: src/lib/clinical/__tests__/b.test.ts" in out
    assert "## Estimated runtime: 30-40 min" in text
    assert text.index("a.test.ts") < text.index("## STOP")


def test_af3_prefire_pin_passes_after_write(env, monkeypatch):
    b, ran = env
    ran.write_text("src/lib/clinical/__tests__/a.test.ts src/lib/clinical/__tests__/b.test.ts")
    monkeypatch.setattr(prefire, "check", lambda f, enqueue=False: [])
    assert af.main([str(b), "--ran", str(ran), "--write"]) == 0
    prefire._pin_cache.clear()
    assert prefire.pin_grep_judge(b)[0] == []


def test_af4_dry_and_check_failures(env, monkeypatch):
    b, ran = env
    before = b.read_text()
    ran.write_text("src/lib/clinical/__tests__/a.test.ts src/lib/clinical/__tests__/b.test.ts")
    monkeypatch.setattr(prefire, "check", lambda f, enqueue=False: [])
    assert af.main([str(b), "--ran", str(ran)]) == 1 and b.read_text() == before
    monkeypatch.setattr(prefire, "check", lambda f, enqueue=False: ["A1 KANBAN — sentinel"])
    assert af.main([str(b), "--ran", str(ran), "--write"]) == 1
    assert af.main([str(b) + ".missing"]) == 2
