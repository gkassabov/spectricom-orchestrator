"""[GATE-READCOUNT-PINS-1] S7-CORE-91 Lane OE4 (Lane RM1 12-21 04:4x ET, Measured; RA-3: only adds test files).

sim5 (clinical-mp d7937056) added `medplum.searchResources('Library', …)` in a hook three import hops from
src/pages/patient/__tests__/labs-imaging-1-chart.test.tsx, which counts every search a chart load issues; the route
gate ran one and two hops (unit_related_hops: 2), and the 12-21 nightly went red (route 00rm91, row 2174).
repos.yaml `unit_read_count_links: {reads: [regex], markers: [text]}` — a diff whose ADDED source line matches a read
regex runs every suite file holding a read-count marker, at any hop distance.
  RC-1  the sim5 shape: a read added beyond two hops from the chart pin ⇒ the pin joins (hops 2 alone leaves it out)
  RC-2  a source change that adds no read (or only removes one) adds nothing; a test-only diff adds nothing
  RC-3  absent key, ORCH_READ_COUNT_LINKS=off, malformed (bad regex, wrong keys) ⇒ nothing added, nothing said
  RC-4  a pin already chosen is counted as holding a marker but not added twice
  RC-5  the shipped clinical-mp config: the key, its markers match the three measured pins' text, its reads match
        sim5's added line
A real git repository in tmp_path; the suite listing is scripted (no vitest)."""
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

SPY = "  for (const method of ['searchResources', 'searchOne', 'search'] as const) {\n"
FILES = {
    "src/components/sim/useAvail.ts": "export function useAvail(medplum) {\n  return 1;\n}\n",
    "src/components/sim/Compare.tsx": "import { useAvail } from './useAvail';\nexport const C = useAvail;\n",
    "src/pages/patient/tabs/CarePlans.tsx": "import { C } from '../../../components/sim/Compare';\nexport const T = C;\n",
    "src/pages/patient/Chart.tsx": "import { T } from './tabs/CarePlans';\nexport const Chart = T;\n",
    "src/pages/patient/__tests__/chart-reads.test.tsx": "import { Chart } from '../Chart';\n" + SPY,
    "src/components/sim/__tests__/use-avail.test.ts": "import { useAvail } from '../useAvail';\n",
    "src/other/__tests__/unrelated.test.ts": "it('x', () => {});\n",
    "src/other/x.ts": "export const x = 1;\n",
}
PIN = "src/pages/patient/__tests__/chart-reads.test.tsx"
DIRECT = "src/components/sim/__tests__/use-avail.test.ts"
SUITE = [PIN, DIRECT, "src/other/__tests__/unrelated.test.ts"]
CFG = {"reads": [r"\.(?:searchResources|searchOne|search|readResource)\s*\("],
       "markers": ["of ['searchResources', 'searchOne', 'search']", "countByType("]}
READ_LINE = "  return medplum.searchResources('Library', { name: 'x' }, { cache: 'no-cache' });\n"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def make(tmp_path, monkeypatch, change: dict):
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
    for rel, text in change.items():
        (r / rel).write_text(text)
    _git(r, "commit", "-qam", "route")
    monkeypatch.setattr(orchestrator, "_unit_listing", lambda repo_path, cmd: (list(SUITE), None))
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {})
    monkeypatch.delenv("ORCH_READ_COUNT_LINKS", raising=False)
    return types.SimpleNamespace(path=r, diff=orchestrator.BranchDiff(base=base, tip="HEAD", paths=tuple(change)))


def related(repo, **cfg):
    orchestrator.ACTIVE_REPO_CONFIG.clear()
    orchestrator.ACTIVE_REPO_CONFIG.update(cfg)
    files, total, how = orchestrator._unit_related_files(repo.path, "npx vitest list", repo.diff)
    return set(files), how


ADD_READ = {"src/components/sim/useAvail.ts": "export function useAvail(medplum) {\n" + READ_LINE + "}\n"}


def test_rc1_a_read_added_three_hops_away_runs_the_read_count_pin(tmp_path, monkeypatch):
    repo = make(tmp_path, monkeypatch, ADD_READ)
    files, how = related(repo, unit_related_hops=2)
    assert PIN not in files, "fixture: the pin must sit beyond two hops"
    files, how = related(repo, unit_related_hops=2, unit_read_count_links=CFG)
    assert files == {DIRECT, PIN}, files
    assert (", + 1 read-count pin(s) for an added FHIR read (1 hold a marker; unit_read_count_links: added in "
            "src/components/sim/useAvail.ts; any hop distance)") in how, how


def test_rc2_no_added_read_adds_nothing(tmp_path, monkeypatch):
    repo = make(tmp_path, monkeypatch, {"src/components/sim/useAvail.ts": "export function useAvail(m) {\n  return 2;\n}\n"})
    files, how = related(repo, unit_read_count_links=CFG)
    assert files == {DIRECT} and "read-count" not in how, (files, how)
    t = tmp_path / "t"
    t.mkdir()
    repo = make(t, monkeypatch, {DIRECT: "import { useAvail } from '../useAvail';\n" + READ_LINE})
    files, how = related(repo, unit_read_count_links=CFG)        # a test-only diff: not a source read
    assert PIN not in files and "read-count" not in how, (files, how)


def test_rc2b_a_removed_read_is_not_an_added_one(tmp_path, monkeypatch):
    FILES_R = dict(FILES)
    try:
        FILES["src/components/sim/useAvail.ts"] = "export function useAvail(medplum) {\n" + READ_LINE + "}\n"
        repo = make(tmp_path, monkeypatch, {"src/components/sim/useAvail.ts": "export function useAvail(m) {\n}\n"})
    finally:
        FILES.clear()
        FILES.update(FILES_R)
    files, how = related(repo, unit_read_count_links=CFG)
    assert PIN not in files and "read-count" not in how, (files, how)


@pytest.mark.parametrize("cfg", [None, "off", {"reads": ["("], "markers": ["x"]}, {"reads": [], "markers": ["x"]},
                                 {"reads": ["x"]}, {"reads": ["x"], "markers": ["y"], "extra": 1}, ["x"]])
def test_rc3_absent_off_malformed_add_nothing(tmp_path, monkeypatch, caplog, cfg):
    repo = make(tmp_path, monkeypatch, ADD_READ)
    if cfg is None:
        files, how = related(repo)
    elif cfg == "off":
        monkeypatch.setenv("ORCH_READ_COUNT_LINKS", "off")
        files, how = related(repo, unit_read_count_links=CFG)
    else:
        files, how = related(repo, unit_read_count_links=cfg)
        assert any("unit_read_count_links is malformed" in r.getMessage() for r in caplog.records)
    assert files == {DIRECT} and "read-count" not in how, (files, how)


def test_rc4_a_chosen_pin_is_not_added_twice(tmp_path, monkeypatch):
    repo = make(tmp_path, monkeypatch, ADD_READ)
    orchestrator.ACTIVE_REPO_CONFIG.update(unit_read_count_links=CFG)
    added, said = orchestrator._read_count_links(repo.path, repo.diff, SUITE, set(SUITE), {PIN})
    assert added == set() and "+ 0 read-count pin(s)" in said and "(1 hold a marker;" in said, said


def test_rc5_shipped_clinical_config_reads_sim5_and_marks_the_measured_pins():
    rc = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]["clinical-mp"]["unit_read_count_links"]
    assert set(rc) == {"reads", "markers"}
    sim5 = "      .then(() => medplum.searchResources('Library', PLATFORM_FLAG_SEARCH, { cache: 'no-cache' }))"
    assert any(re.search(x, sim5) for x in rc["reads"])
    assert any(re.search(x, "const { data } = useSearch('Patient', q);") for x in rc["reads"])
    assert not any(re.search(x, "const total = items.length;") for x in rc["reads"])
    pins = ["  for (const method of ['searchResources', 'searchOne', 'search'] as const) {",      # labs-imaging-1-chart, labs-live-1
            "  for (const method of ['searchResources', 'searchResourcePages'] as const) {",       # wearable-lane
            "function countByType(calls: SearchCall[]): Record<string, number> {"]
    for p in pins:
        assert any(m in p for m in rc["markers"]), p
