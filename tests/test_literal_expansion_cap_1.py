"""[LITERAL-EXPANSION-CAP-1] S7-CORE-76 — the unit gate's removed-literal read (unit_related_literals, TWO-HOP-RELATED-1)
added 1811 files for route 1275 from ONE literal, '@medplum/fhirtypes' — a module specifier on a removed import line,
present in 2159 of 3053 test files — so the related set was 1969/2755 and the unit leg timed out twice (> 900 s).
A literal is read only when it can be a pin: never one on an import / require line or shaped like a module or path
specifier; never one in more test files than unit_related_literal_max_hits (default 50); and when the read would add
more than unit_related_literal_max_files (default 150), it adds nothing — the one- and two-hop sets stand. Each literal
left out is logged and counted on the scope line. A scratch git repo in tmp_path; the suite listing is faked.

  X-1 (RED)     the 1275 case: a removed `import type … from '@medplum/fhirtypes'` line, 60 test files hold the
                specifier → none added; the scope line says it was left out; the log names it
  X-2 (RED)     the same specifier as a plain removed string (not on an import line) → left out as specifier-shaped
  X-3 (RED)     a real text literal in 51 test files (> 50) → left out as too common; in 50 → all 50 added
  X-4 (RED)     two text literals, 2 files each, max_files 3 → the read adds nothing; the scope line says why
  X-5 (RED)     unit_related_literal_max_hits: 100 lets 60 in; a malformed value is a warning and the default
  X-6 (control) TWO-HOP-RELATED-1's pin case: a phrase in 1 test is still added, the scope line word for word
  X-7 (RED)     two hops still widen when the literal read is left out (unit_related_hops: 2 kept, as George approved)
"""
import logging
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

PHRASE = "Baseline either test label old"
SPEC = "@medplum/fhirtypes"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def make(tmp_path, monkeypatch, before: str, after: str, extra: dict):
    """A repo whose route changes src/lib/a.ts from `before` to `after`; `extra` = more files (tests in the suite)."""
    r = tmp_path / "repo"
    files = {"src/lib/a.ts": before, "src/lib/helper.ts": "import { label } from './a';\nexport const h = label;\n",
             "src/lib/__tests__/direct.test.ts": "import { label } from '../a';\n",
             "src/lib/__tests__/two.test.ts": "import { h } from '../helper';\n", **extra}
    for rel, text in files.items():
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        (r / rel).write_text(text)
    _git(r.parent, "init", "-q", str(r))
    for k, v in (("user.email", "t@t"), ("user.name", "t")):
        _git(r, "config", k, v)
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "main")
    base = _git(r, "rev-parse", "HEAD")
    (r / "src/lib/a.ts").write_text(after)
    _git(r, "commit", "-qam", "route")
    suite = sorted(p for p in files if p.endswith(".test.ts"))
    monkeypatch.setattr(orchestrator, "_unit_listing", lambda repo_path, cmd: (list(suite), None))
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {})
    return types.SimpleNamespace(path=r, diff=orchestrator.BranchDiff(base=base, tip="HEAD", paths=("src/lib/a.ts",)))


def related(repo, **cfg):
    orchestrator.ACTIVE_REPO_CONFIG.clear()
    orchestrator.ACTIVE_REPO_CONFIG.update({"unit_related_literals": True, **cfg})
    files, total, how = orchestrator._unit_related_files(repo.path, "npx vitest list", repo.diff)
    return set(files), how


def pins(n: int, text: str, prefix: str = "pin") -> dict:
    return {f"src/lib/__tests__/{prefix}{i}.test.ts": text for i in range(n)}


D, T2 = "src/lib/__tests__/direct.test.ts", "src/lib/__tests__/two.test.ts"
IMPORT_BEFORE = f"import type {{ Patient }} from '{SPEC}';\nexport const label = 'x';\n"
IMPORT_AFTER = "export const label = 'x';\n"


def test_x1_the_1275_case_an_import_specifier_is_not_read(tmp_path, monkeypatch, caplog):
    repo = make(tmp_path, monkeypatch, IMPORT_BEFORE, IMPORT_AFTER, pins(60, f"import type {{ Task }} from '{SPEC}';\n"))
    with caplog.at_level(logging.INFO, logger="orch"):
        files, how = related(repo)
    assert files == {D}, f"{len(files)} files: the specifier must add none"
    assert ", + 0 pinning a removed literal (unit_related_literals: 0 literal(s) read), 1 literal(s) left out " \
           f"('{SPEC}': on an import / require line)" in how, how
    assert any(f"literal '{SPEC}' not read — on an import / require line" in r.getMessage() for r in caplog.records)


def test_x2_a_specifier_shaped_string_is_not_read(tmp_path, monkeypatch):
    repo = make(tmp_path, monkeypatch, f"export const pkg = '{SPEC}/r4';\nexport const label = 'x';\n", IMPORT_AFTER,
                pins(3, f"expect(pkg).toBe('{SPEC}/r4');\n"))
    files, how = related(repo)
    assert files == {D} and "shaped like a module or path specifier" in how, how


@pytest.mark.parametrize("n, added", [(51, 0), (50, 50)])
def test_x3_a_literal_in_more_than_50_test_files_is_too_common(tmp_path, monkeypatch, n, added):
    repo = make(tmp_path, monkeypatch, f"export const label = '{PHRASE}';\n", "export const label = 'new';\n",
                pins(n, f"expect(x).toBe('{PHRASE}');\n"))
    files, how = related(repo)
    assert len(files - {D}) == added, how
    if added == 0:
        assert "in 51 test files > unit_related_literal_max_hits 50" in how, how


def test_x4_a_read_over_max_files_adds_nothing(tmp_path, monkeypatch, caplog):
    other = "A second pinned sentence of text"
    repo = make(tmp_path, monkeypatch, f"export const a = '{PHRASE}';\nexport const b = '{other}';\n",
                "export const a = 1;\n", {**pins(2, f"'{PHRASE}'\n", "p"), **pins(2, f"'{other}'\n", "q")})
    with caplog.at_level(logging.INFO, logger="orch"):
        files, how = related(repo, unit_related_literal_max_files=3)
    assert files == {D}, files
    assert "+ 0 pinning a removed literal (unit_related_literals: 2 literal(s) read), 1 literal(s) left out" in how, how
    assert any("it would add 4 files > unit_related_literal_max_files 3" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("bad", [0, -1, "50", True, 2.5])
def test_x5_the_caps_are_config_keys(tmp_path, monkeypatch, caplog, bad):
    repo = make(tmp_path, monkeypatch, f"export const label = '{PHRASE}';\n", "export const label = 'new';\n",
                pins(60, f"expect(x).toBe('{PHRASE}');\n"))
    files, _ = related(repo, unit_related_literal_max_hits=100)
    assert len(files - {D}) == 60
    with caplog.at_level(logging.WARNING, logger="orch"):
        files, _ = related(repo, unit_related_literal_max_hits=bad)
    assert files == {D}
    assert any("unit_related_literal_max_hits must be a positive whole number" in r.getMessage() for r in caplog.records)


def test_x6_a_real_pin_is_still_added_word_for_word(tmp_path, monkeypatch):
    repo = make(tmp_path, monkeypatch, f"export const label = '{PHRASE}';\n", "export const label = 'new';\n",
                pins(1, f"expect(hash).toBe(sha('{PHRASE}'));\n"))
    files, how = related(repo)
    assert files == {D, "src/lib/__tests__/pin0.test.ts"}, files
    assert ", + 1 pinning a removed literal (unit_related_literals: 1 literal(s) read)" in how and "left out" not in how


def test_x7_two_hops_still_widen_when_the_literal_read_is_left_out(tmp_path, monkeypatch):
    repo = make(tmp_path, monkeypatch, IMPORT_BEFORE, IMPORT_AFTER, pins(60, f"import type {{ Task }} from '{SPEC}';\n"))
    files, how = related(repo, unit_related_hops=2)
    assert files == {D, T2}, files
    assert "+ 1 up to 2 hops away" in how and "1 literal(s) left out" in how, how
