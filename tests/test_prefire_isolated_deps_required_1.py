"""[PREFIRE-ISOLATED-DEPS-REQUIRED-1] BUG-S7CORE22-Y02 — a brief whose patch or ALLOWED FILES change a package.json or
a lockfile must carry '## Isolated deps: true' (the 5aa1c54 opt-in), else prefire refuses it, naming the file and the
header to add. A brief that changes no such file is not judged and its verdict is unchanged."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import orchestrator  # noqa: E402
import prefire  # noqa: E402
from test_opex_prefire import brief, canon  # noqa: E402,F401  (canon: the autouse scratch canon)

ISO = "## Isolated deps: true\n"


def isodeps(fails):
    return [f for f in fails if f.startswith("ISODEPS")]


# ── ID-1 · the existing passing brief fixture (test_opex_prefire.brief) is unaffected ────────────────────────────
def test_ID1_a_brief_changing_no_manifest_is_unchanged(tmp_path):
    b = brief(tmp_path, allowed="`prefire.py`, `tests/test_opex_prefire.py`")
    assert prefire.dependency_manifest_paths(b) == []
    assert prefire.check(b) == []
    assert prefire.isodeps_problems(b) == []


# ── ID-2 · each manifest / lockfile in ALLOWED FILES, any repo folder, is refused without the header ─────────────
@pytest.mark.parametrize("path", ["package.json", "package-lock.json", "yorsie/package.json", "yorsie/package-lock.json",
                                  "server/pnpm-lock.yaml", "apps/web/yarn.lock", "npm-shrinkwrap.json"])
def test_ID2_a_manifest_or_lockfile_without_the_header_is_refused_naming_both(tmp_path, path):
    fails = prefire.check(brief(tmp_path, allowed="`src/x.ts` · `%s`" % path))
    got = isodeps(fails)
    assert len(got) == 1, fails
    assert got[0].startswith("ISODEPS ❌ PREFIRE-ISOLATED-DEPS-REQUIRED-1 — the brief changes %s," % path)
    assert "'## Isolated deps: true'" in got[0] and "BUG-S7CORE22-Y02" in got[0]
    assert fails == got, "nothing else changes"


# ── ID-3 · the header clears it, read the way the orchestrator reads it ─────────────────────────────────────────
@pytest.mark.parametrize("line", ["## Isolated deps: true", "## Isolated deps: True", "## Isolated deps: `true`",
                                  "## Isolated deps: **true**", "##Isolated deps:true"])
def test_ID3_the_header_clears_it(tmp_path, line):
    b = brief(tmp_path, allowed="`package.json` · `package-lock.json`", header=line + "\n")
    assert prefire.isolated_deps_declared(b) is orchestrator.parse_isolated_deps(b) is True
    assert prefire.check(b) == []


@pytest.mark.parametrize("line", ["## Isolated deps: false", "## Isolated deps: yes", "Isolated deps: true", ""])
def test_ID3_a_header_the_orchestrator_would_not_act_on_does_not_clear_it(tmp_path, line):
    b = brief(tmp_path, allowed="`yorsie/package.json`", header=(line + "\n") if line else "")
    assert prefire.isolated_deps_declared(b) is orchestrator.parse_isolated_deps(b) is False
    assert len(isodeps(prefire.check(b))) == 1


def test_ID3_a_header_past_the_window_does_not_clear_it(tmp_path):
    b = brief(tmp_path, allowed="`package.json`")
    b.write_text(b.read_text(encoding="utf-8") + "\n" + "x" * prefire.ISODEPS_WINDOW + "\n" + ISO, encoding="utf-8")
    assert prefire.isolated_deps_declared(b) is orchestrator.parse_isolated_deps(b) is False
    assert len(isodeps(prefire.check(b))) == 1


# ── ID-4 · a saved patch that changes a lockfile is read too ─────────────────────────────────────────────────────
PATCH = ("diff --git a/yorsie/package-lock.json b/yorsie/package-lock.json\n"
         "--- a/yorsie/package-lock.json\n+++ b/yorsie/package-lock.json\n@@ -1 +1 @@\n-{}\n+{ }\n")


def test_ID4_a_patch_changing_a_lockfile_is_judged(tmp_path, monkeypatch):
    b = brief(tmp_path, allowed="`src/x.ts`")
    monkeypatch.setattr(prefire, "_pin_patch_texts", lambda f: [PATCH])
    assert prefire.dependency_manifest_paths(b) == ["yorsie/package-lock.json"]
    assert len(isodeps(prefire.check(b))) == 1
    b.write_text(b.read_text(encoding="utf-8").replace("## Kanban:", ISO + "## Kanban:"), encoding="utf-8")
    assert isodeps(prefire.check(b)) == []


# ── ID-5 · read-only and lookalikes are not changes ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("allowed", ["`src/x.ts`\nRead only: `package.json`", "`src/package.json.ts`",
                                     "`docs/package-json-notes.md`"])
def test_ID5_read_only_and_lookalikes_are_not_judged(tmp_path, allowed):
    b = brief(tmp_path, allowed=allowed)
    assert prefire.dependency_manifest_paths(b) == []
    assert isodeps(prefire.check(b)) == []


# ── ID-6 · the kill switch skips it and says so ─────────────────────────────────────────────────────────────────
def test_ID6_off_skips_and_says_so(tmp_path, monkeypatch, capsys):
    b = brief(tmp_path, allowed="`package.json`")
    monkeypatch.setenv(prefire.ISODEPS_ENV, "off")
    assert isodeps(prefire.check(b)) == []
    prefire.report(b)
    assert "PREFIRE_ISODEPS=off — ISODEPS (PREFIRE-ISOLATED-DEPS-REQUIRED-1" in capsys.readouterr().out
