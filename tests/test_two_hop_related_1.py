"""TWO-HOP-RELATED-1 (Kanban 1053; O-3, George 2026-12-07 10:36 ET "o-3 approved"; L-640, L-701, L-719).

The route gate's unit related set was one hop: a pin test that imports a module that imports the changed file was not
selected, and four routes merged green into a red main / nightly. repos.yaml `unit_related_hops: 2` (or 3) adds the
suite files that import a tracked source file that imports a changed file (or, at 3, one more source step);
`unit_related_literals: true` adds the suite files that hold, verbatim, a string literal (>= 16 chars) a changed source
file's removed lines held. Absent ⇒ one hop, as before; malformed or failed ⇒ one warning and the one-hop set.
A real git repository in tmp_path; the suite listing is scripted (no vitest).
"""
import logging
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

OLD = "Baseline either test label old"
FILES = {
    "src/lib/a.ts": f"export const label = '{OLD}';\nexport const short = 'tiny';\n",
    "src/lib/helper.ts": "import { label } from './a';\nexport const h = label;\n",
    "src/lib/deep.ts": "import { h } from './helper';\nexport const d = h;\n",
    "src/lib/far.ts": "import { d } from './deep';\nexport const f = d;\n",
    "src/lib/__tests__/direct.test.ts": "import { label } from '../a';\n",
    "src/lib/__tests__/two.test.ts": "import { h } from '../helper';\n",
    "src/lib/__tests__/three.test.ts": "import { d } from '../deep';\n",
    "src/lib/__tests__/four.test.ts": "import { f } from '../far';\n",
    "src/lib/__tests__/pin.test.ts": f"expect(hash).toBe(sha('{OLD}'));\n",
    "src/lib/__tests__/short.test.ts": "expect(x).toBe('tiny');\n",
    "src/lib/__tests__/unrelated.test.ts": "import { z } from '../z';\n",
    "src/lib/z.ts": "export const z = 1;\n",
}
SUITE = ["src/lib/__tests__/direct.test.ts", "src/lib/__tests__/two.test.ts", "src/lib/__tests__/three.test.ts",
         "src/lib/__tests__/four.test.ts", "src/lib/__tests__/pin.test.ts", "src/lib/__tests__/short.test.ts",
         "src/lib/__tests__/unrelated.test.ts"]
D, T2, T3, PIN = SUITE[0], SUITE[1], SUITE[2], SUITE[4]


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    for rel, text in FILES.items():
        (r / rel).parent.mkdir(parents=True, exist_ok=True)
        (r / rel).write_text(text)
    _git(r.parent, "init", "-q", str(r))
    for k, v in (("user.email", "t@t"), ("user.name", "t")):
        _git(r, "config", k, v)
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "main")
    base = _git(r, "rev-parse", "HEAD")
    (r / "src/lib/a.ts").write_text("export const label = 'Baseline either-test label new';\nexport const short = 'tiny2';\n")
    _git(r, "commit", "-qam", "route")
    monkeypatch.setattr(orchestrator, "_unit_listing", lambda repo_path, cmd: (list(SUITE), None))
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {})
    return types.SimpleNamespace(path=r, diff=orchestrator.BranchDiff(base=base, tip="HEAD", paths=("src/lib/a.ts",)))


def related(repo, **cfg):
    orchestrator.ACTIVE_REPO_CONFIG.clear()
    orchestrator.ACTIVE_REPO_CONFIG.update(cfg)
    files, total, how = orchestrator._unit_related_files(repo.path, "npx vitest list", repo.diff)
    return set(files), how


class TestHops:
    def test_h1_no_key_is_one_hop_as_before(self, repo):
        files, how = related(repo)
        assert files == {D}, files
        assert "hops away" not in how and "literal" not in how, how

    def test_h2_two_hops_adds_the_importer_of_an_importer_only(self, repo):
        files, how = related(repo, unit_related_hops=2)
        assert files == {D, T2}, files
        assert ", + 1 up to 2 hops away (unit_related_hops: 2; via 1 source file(s) that import a changed file)" in how, how

    def test_h3_three_hops_goes_one_source_step_further(self, repo):
        files, how = related(repo, unit_related_hops=3)
        assert files == {D, T2, T3}, files
        assert "+ 2 up to 3 hops away (unit_related_hops: 3; via 2 source file(s)" in how, how

    @pytest.mark.parametrize("bad", [0, 4, "2", True, 2.5, [2]])
    def test_h4_a_malformed_value_is_a_warning_and_one_hop(self, repo, caplog, bad):
        with caplog.at_level(logging.WARNING, logger="orch"):
            files, how = related(repo, unit_related_hops=bad)
        assert files == {D}, files
        assert any("unit_related_hops must be 1, 2 or 3" in r.getMessage() for r in caplog.records)

    def test_h5_a_failed_source_listing_is_a_warning_and_one_hop(self, repo, caplog, monkeypatch):
        monkeypatch.setattr(orchestrator, "_unit_tracked_sources", lambda repo_path: None)
        with caplog.at_level(logging.WARNING, logger="orch"):
            files, how = related(repo, unit_related_hops=2)
        assert files == {D}, files
        assert any("unit_related_hops not applied" in r.getMessage() for r in caplog.records)

    def test_h6_a_far_file_not_in_the_suite_listing_is_not_added(self, repo, monkeypatch):
        monkeypatch.setattr(orchestrator, "_unit_listing", lambda repo_path, cmd: ([D, PIN], None))
        files, _ = related(repo, unit_related_hops=2)
        assert files == {D}, files

    def test_h7_a_deleted_changed_file_still_reaches_two_hops(self, repo):
        (repo.path / "src/lib/a.ts").unlink()
        _git(repo.path, "commit", "-qam", "delete a")
        files, _ = related(repo, unit_related_hops=2)
        assert T2 in files, files


class TestLiterals:
    def test_l1_a_test_pinning_a_removed_literal_is_added(self, repo):
        files, how = related(repo, unit_related_literals=True)
        assert files == {D, PIN}, files
        assert ", + 1 pinning a removed literal (unit_related_literals: 1 literal(s) read)" in how, how

    def test_l2_a_literal_under_16_chars_is_not_read(self, repo):
        files, _ = related(repo, unit_related_literals=True)
        assert "src/lib/__tests__/short.test.ts" not in files

    def test_l3_off_unless_exactly_true(self, repo):
        for v in (None, "true", 1):
            files, how = related(repo, unit_related_literals=v)
            assert PIN not in files and "literal" not in how, (v, how)

    def test_l4_with_both_keys_both_widen(self, repo):
        files, how = related(repo, unit_related_hops=2, unit_related_literals=True)
        assert files == {D, T2, PIN}, files


class TestShippedConfig:
    def test_c1_clinical_mp_runs_one_hop_and_the_literal_read(self):
        c = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]
        assert c["clinical-mp"]["unit_related_hops"] == 1  # D-S7CORE98-11, George 2026-12-25 (was 2, O-3 of 12-07)
        assert c["clinical-mp"]["unit_related_literals"] is True
        for name, repo in c.items():
            if name != "clinical-mp":
                assert "unit_related_hops" not in repo and "unit_related_literals" not in repo, name
