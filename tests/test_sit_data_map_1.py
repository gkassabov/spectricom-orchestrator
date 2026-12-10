# filename: tests/test_sit_data_map_1.py
"""SIT-DATA-MAP-1 — the route gate selects SIT files for cadence / template / seed paths through a declared map.

LESSONS L-744 / D-S7CORE77-16 (George 2026-12-09 19:18 ET "Yes to P1–P5"): the SIT leg relates a SIT file to a diff only
by a direct import of a changed server/ file, the branch's own SIT changes and sit_core_files. 1306r (cadence.ts) and
1287r (materialize-care-plan.ts) gated "sit: no SIT file relates" → the 12-09 nightly found 3 NEW FAILURES in the SIT
files that read them. repos.yaml `sit_related_extra` (the shape of `unit_related_extra`) declares the edge.

  SD-1  a diff path matching a rule's `when` glob adds its SIT files; the scope line says `+ N declared (…)`
  SD-2  an unrelated diff is unchanged and says nothing new
  SD-3  a named file the suite does not enumerate is said and skipped
  SD-4  a malformed entry is one warning; the set is as before
  SD-5  `when_named_in`: a tracked file the doc names in backticks
  SD-6  the real clinical-mp entry relates the 12-09 nightly's three files (and longevity-cadence) to cadence.ts and
        materialize-care-plan.ts
"""
import logging
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

A, B, C = (f"sit/integration/{x}.integration.test.ts" for x in "abc")
LIST = {"sit_list_cmd": "npx vitest list --config vitest.sit.config.ts"}


def _w(root: Path, files: dict):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


@pytest.fixture
def tree(tmp_path):
    _w(tmp_path, {"server/router.ts": "x\n", "src/lib/cadence.ts": "x\n",
                  A: "import { r } from '../../server/router';\n", B: "import { p } from './harness';\n", C: "x\n"})
    return tmp_path, orchestrator.SitPlan(files=[A, B, C])


def diff(*paths):
    return orchestrator.BranchDiff(base="b" * 40, tip="HEAD", paths=paths)


def cfg(monkeypatch, rules):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {**LIST, orchestrator.SIT_RELATED_EXTRA_KEY: rules})


def msgs(caplog):
    return [r.getMessage() for r in caplog.records]


def test_sd1_a_declared_path_adds_its_sit_files(tree, monkeypatch):
    root, plan = tree
    cfg(monkeypatch, [{"when": ["src/lib/cadence.ts"], "add": [B, C]}])
    files, how = orchestrator._sit_related_files(root, plan, diff("src/lib/cadence.ts"))
    assert files == [B, C], files
    assert "+ 2 declared (sit_related_extra: src/lib/cadence.ts → " in how and "touched src/lib/cadence.ts" in how, how


def test_sd1_with_the_one_hop_rule_beside_it(tree, monkeypatch):
    root, plan = tree
    cfg(monkeypatch, [{"when": ["src/**/*.ts"], "add": [A, B]}])
    files, how = orchestrator._sit_related_files(root, plan, diff("server/router.ts", "src/lib/cadence.ts"))
    assert files == [A, B] and "+ 1 declared" in how, (files, how)


def test_sd2_an_unrelated_diff_is_unchanged(tree, monkeypatch):
    root, plan = tree
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", dict(LIST))
    before = orchestrator._sit_related_files(root, plan, diff("server/router.ts"))
    cfg(monkeypatch, [{"when": ["src/lib/cadence.ts"], "add": [B]}])
    assert orchestrator._sit_related_files(root, plan, diff("server/router.ts")) == before


def test_sd3_an_unknown_file_is_said_and_skipped(tree, monkeypatch, caplog):
    root, plan = tree
    cfg(monkeypatch, [{"when": ["src/lib/cadence.ts"], "add": ["sit/integration/nope.integration.test.ts", C]}])
    with caplog.at_level(logging.WARNING, logger="orch"):
        files, _ = orchestrator._sit_related_files(root, plan, diff("src/lib/cadence.ts"))
    assert files == [C] and any("does not enumerate" in m and "nope" in m for m in msgs(caplog))


@pytest.mark.parametrize("rules", ["x", [{"when": ["a"]}], [{"add": [B]}], [{"when": "a", "add": [B]}],
                                   [{"when": ["a"], "add": [B], "extra": 1}]])
def test_sd4_a_malformed_entry_is_a_warning_and_the_set_as_before(tree, monkeypatch, caplog, rules):
    root, plan = tree
    cfg(monkeypatch, rules)
    with caplog.at_level(logging.WARNING, logger="orch"):
        files, how = orchestrator._sit_related_files(root, plan, diff("src/lib/cadence.ts"))
    assert files == [] and "declared" not in how and any("sit_related_extra is malformed" in m for m in msgs(caplog))


def test_sd5_when_named_in_a_doc(tree, monkeypatch):
    root, plan = tree
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _w(root, {"docs/map.md": "| x | `src/lib/cadence.ts:3` |\n"})
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    cfg(monkeypatch, [{"when_named_in": "docs/map.md", "add": [C]}])
    files, how = orchestrator._sit_related_files(root, plan, diff("src/lib/cadence.ts"))
    assert files == [C] and "or named in docs/map.md" in how


def test_sd6_the_real_clinical_mp_map(tree, monkeypatch):
    root, _ = tree
    real = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text(encoding="utf-8"))["repos"]["clinical-mp"]
    want = ["sit/integration/assign-default-baseline-v1.integration.test.tsx",
            "sit/integration/longevity-baseline-v1.integration.test.ts",
            "sit/integration/longevity-cadence-config.integration.test.ts",
            "sit/integration/longevity-cadence.integration.test.ts"]
    plan = orchestrator.SitPlan(files=want + [A])
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", {**LIST, orchestrator.SIT_RELATED_EXTRA_KEY:
                                                             real[orchestrator.SIT_RELATED_EXTRA_KEY]})
    for path in ("src/lib/clinical/longevity/cadence.ts", "src/lib/clinical/care-plans/materialize-care-plan.ts",
                 "src/lib/clinical/longevity/baseline-v1-template.ts", "scripts/seed-longevity-baseline-v1.ts"):
        files, _ = orchestrator._sit_related_files(root, plan, diff(path))
        assert files == want, (path, files)
    assert orchestrator._sit_related_files(root, plan, diff("src/lib/other.ts"))[0] == []
