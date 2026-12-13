"""[PREFIRE-SCAN-LITERAL-GREP-1] L-799 (dr1 FAIL(product) 2026-12-13 07:05: a prefire message named a script a scan-guard
test forbids in script text); S7-CORE-82 retro dream candidate "scan-literal grep"; RA-3 (George 2026-11-28 10:13 ET
"yes on ra 1-8": a change that only adds a check).

At enqueue prefire finds the tests under `scan_literal_roots` that read source text (`read_text(`) and the quoted names
they hold; a name a non-test line of the brief's patch adds makes that test one to run: it is named in the
'## DRY RUN (pasted)' block or under '## RULE #8'.
  SL-1  an added script line holding a name a scan test quotes ⇒ "SCANLIT ❌ PREFIRE-SCAN-LITERAL-GREP" naming it;
        a test that quotes the name without reading source text is not asked for
  SL-2  the scan test named in the DRY RUN block ⇒ no problem, a "✅" summary
  SL-3  the scan test named under RULE #8 ⇒ no problem
  SL-4  an added line holding no quoted name ⇒ ✅ 0; a patch adding only test lines ⇒ "adds no non-test line"
  SL-5  a name held by more than scan_literal_max_tests scan tests is too common, said
  SL-6  the name is matched as a whole token (`heavy_legs` is not `heavy_leg`)
  SL-7  the shipped config: orchestrator reads tests; clinical-mp has no key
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

NAME = "heavy" + "_leg"
FILES = {
    "scripts/gate.py": "def run():\n    return 1\n",
    "tests/test_scan_guard.py": ("from pathlib import Path\n\ndef test_s():\n    t = Path('scripts/gate.py').read_text()\n"
                                 "    assert '%s' not in t and 'common_name' not in t\n" % NAME),
    "tests/test_scan_two.py": ("from pathlib import Path\n\ndef test_t():\n"
                               "    t = ''.join(p.read_text() for p in Path('.').glob('*.py'))\n"
                               "    assert 'other_name' in t or 'common_name' in t\n"),
    "tests/test_plain.py": "def test_p():\n    assert '%s' == '%s'\n" % (NAME, NAME),
    "tests/test_reads_fixture.py": ("def test_f(tmp_path):\n    (tmp_path / 'a').write_text('x')\n"
                                    "    assert (tmp_path / 'a').read_text() != '%s'\n" % NAME),
}


def patch(path: str, plus: str) -> str:
    return ("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1,1 +1,2 @@\n def run():\n+%s\n"
            % (path, path, path, path, plus))


ADD = patch("scripts/gate.py", "    note = 'see %s first'" % NAME)


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def sl(tmp_path, monkeypatch):
    repo = tmp_path / "orch"
    for p, t in FILES.items():
        (repo / p).parent.mkdir(parents=True, exist_ok=True)
        (repo / p).write_text(t)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "base")
    cfg = tmp_path / "repos.yaml"

    def config(**extra):
        entry = {"project_dir": str(repo), "merge_target": "main", "scan_literal_roots": ["tests"]}
        entry.update(extra)
        cfg.write_text(yaml.safe_dump({"repos": {"orchestrator": entry}}))
        prefire._floor_cache.clear()
    config()
    monkeypatch.setattr(prefire, "REPOS_CONFIG", cfg)
    monkeypatch.setenv("HOME", str(tmp_path))
    for env in ("PREFIRE_DRY_FLOOR", "PREFIRE_SIT_STRINGS", "PREFIRE_SCAN_LITERALS", "PREFIRE_MOUNT_READS"):
        monkeypatch.delenv(env, raising=False)
    (tmp_path / "_eos").mkdir()
    n = [0]

    def brief(text: str, rule8: str = "No grant.", dry: str = "- nothing") -> Path:
        n[0] += 1
        pp = tmp_path / "_eos" / f"p{n[0]}.patch"
        pp.write_text(text)
        b = tmp_path / f"b{n[0]}.md"
        b.write_text(f"#!queue model=m effort=high repo=orchestrator\n\n# T\n\n## G-LINES\n- apply `~/_eos/p{n[0]}.patch`\n\n"
                     f"## RULE #8\n{rule8}\n\n## DRY RUN (pasted)\n{dry}\n\n## STOP\n(a) x\n")
        return b
    return brief, config


def _scan(problems):
    return [p for p in problems if p.startswith("SCANLIT")]


def _said(said):
    return [s for s in said if s.startswith("SCANLIT")][0]


def test_sl1_added_name_a_scan_test_quotes_refuses(sl):
    brief, _ = sl
    problems, _ = prefire.dry_floor_judge(brief(ADD))
    scan = _scan(problems)
    assert len(scan) == 1 and "SCANLIT ❌ PREFIRE-SCAN-LITERAL-GREP" in scan[0] and "tests/test_scan_guard.py" in scan[0]
    assert "scripts/gate.py" in scan[0], scan


def test_sl2_named_in_the_dry_run_passes(sl):
    brief, _ = sl
    problems, said = prefire.dry_floor_judge(brief(ADD, dry="- `python3 -m pytest -q tests/test_scan_guard.py` → 1 passed"))
    assert _scan(problems) == []
    assert "✅ PREFIRE-SCAN-LITERAL-GREP" in _said(said) and "2 scan test(s)" in _said(said) and "1 hold" in _said(said)


def test_sl3_named_under_rule8_passes(sl):
    brief, _ = sl
    rule8 = "- `tests/test_scan_guard.py` — not affected: ran unedited on the patched tree (1 passed)\n"
    assert _scan(prefire.dry_floor_judge(brief(ADD, rule8))[0]) == []


def test_sl4_nothing_to_ask(sl):
    brief, _ = sl
    problems, said = prefire.dry_floor_judge(brief(patch("scripts/gate.py", "    x = 2")))
    assert _scan(problems) == [] and "0 hold" in _said(said)
    problems, said = prefire.dry_floor_judge(brief(patch("tests/test_plain.py", "    note = '%s'" % NAME)))
    assert _scan(problems) == [] and "adds no non-test line" in _said(said)


def test_sl5_too_common_is_said(sl):
    brief, config = sl
    text = patch("scripts/gate.py", "    p = 'common_name'")
    assert len(_scan(prefire.dry_floor_judge(brief(text))[0])) == 2          # default cap 3: both scan tests asked
    config(scan_literal_max_tests=1)
    problems, said = prefire.dry_floor_judge(brief(text))
    assert _scan(problems) == [], problems
    assert "too common (> scan_literal_max_tests 1)" in _said(said) and "'common_name' in 2" in _said(said), said


def test_sl6_whole_token_only(sl):
    brief, _ = sl
    problems, _ = prefire.dry_floor_judge(brief(patch("scripts/gate.py", "    note = '%ss'" % NAME)))
    assert _scan(problems) == []


def test_sl7_shipped_config():
    shipped = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
    assert shipped["orchestrator"]["scan_literal_roots"] == ["tests"]
    assert "scan_literal_roots" not in shipped["clinical-mp"]
