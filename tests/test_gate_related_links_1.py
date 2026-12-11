"""[GATE-RELATED-LINKS-1] the merged route's gate reaches what it can break — weekly retro 12-04→12-11 §6 fix 3 /
§13 PIN-REACH; George 2026-12-11 "agree with recom" (RA-3); Roadmap v2-125 §4DC.

  RL-1  (a) a test importing the same mock / fixture helper as a changed test joins the set; one that does not, not
  RL-2  (a) a helper the branch changes links its importers (the SIT leg has no one-hop for it outside server/)
  RL-3  (a) a helper imported by more than max_files suite files is too common: nothing added, said
  RL-4  (a) absent key, ORCH_HELPER_LINKS=off, malformed (one warning) ⇒ nothing added, nothing said
  RL-5  (b) a diff touching a member AccessPolicy path adds every SIT file holding a marker; another diff adds none
  RL-6  (b) absent, ORCH_POLICY_LINKS=off, malformed (one warning) ⇒ nothing added
  RL-7  _sit_related_files carries (e) and (f): a policy change and a shared-helper change select their files
  RL-8  _unit_related_files calls the helper links between the declared extras and the always-run guards
  RL-9  the shipped clinical-mp config: helper globs + max_files 40, policy paths + markers
"""
import inspect
import logging
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

HELPER = "src/test-utils/mock-fhir.ts"
CHANGED = "src/a/__tests__/one.test.ts"
SIBLING = "src/b/__tests__/two.test.ts"
OTHER = "src/c/__tests__/three.test.ts"
LINKS = {"globs": ["*mock*", "**/fixtures/**"], "max_files": 5}
POLICY = {"when": ["src/lib/release/member-access-policy.ts"], "markers": ["member-sit-views", "Spectricom Member"]}
S1, S2, S3 = (f"sit/integration/{x}.integration.test.ts" for x in ("m1", "m2", "plain"))


def _w(root: Path, files: dict):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    _w(tmp_path, {HELPER: "export const m = 1;\n",
                  CHANGED: "import { m } from '../../test-utils/mock-fhir';\n",
                  SIBLING: "import { m } from '../../test-utils/mock-fhir';\n",
                  OTHER: "import { x } from '../x';\n", "src/c/x.ts": "export const x = 1;\n",
                  "src/lib/release/member-access-policy.ts": "export const p = 1;\n",
                  "sit/integration/member-sit-views.ts": "export const v = 1;\n",
                  S1: "import { v } from './member-sit-views';\n",
                  S2: "// bound to the live `Spectricom Member` AccessPolicy\n", S3: "it('x', () => {});\n"})
    monkeypatch.delenv(orchestrator.RELATED_HELPER_LINKS_VAR, raising=False)
    monkeypatch.delenv(orchestrator.SIT_MEMBER_POLICY_LINKS_VAR, raising=False)
    return tmp_path


def cfg(monkeypatch, **kv):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", kv)


SUITE = [CHANGED, SIBLING, OTHER]


def test_rl1_shared_helper_links_the_sibling(tree, monkeypatch):
    cfg(monkeypatch, related_helper_links=LINKS)
    added, said = orchestrator._helper_links(tree, SUITE, set(SUITE), {CHANGED}, {CHANGED}, "Unit")
    assert added == {SIBLING}
    assert said == ", + 1 sharing a mock / fixture helper with the change (related_helper_links: 1 helper(s))"


def test_rl2_a_changed_helper_links_its_importers(tree, monkeypatch):
    cfg(monkeypatch, related_helper_links=LINKS)
    added, said = orchestrator._helper_links(tree, SUITE, set(SUITE), {HELPER}, set(), "SIT", "; ")
    assert added == {CHANGED, SIBLING} and said.startswith("; + 2 sharing")


def test_rl3_too_common_helper_is_said_not_added(tree, monkeypatch, caplog):
    cfg(monkeypatch, related_helper_links={**LINKS, "max_files": 1})
    with caplog.at_level(logging.INFO):
        added, said = orchestrator._helper_links(tree, SUITE, set(SUITE), {CHANGED}, {CHANGED}, "Unit")
    assert added == set()
    assert "1 too common (> 1): src/test-utils/mock-fhir.ts (2)" in said
    assert any("too common to be a link" in r.getMessage() for r in caplog.records)


def test_rl4_absent_off_malformed(tree, monkeypatch, caplog):
    cfg(monkeypatch)
    assert orchestrator._helper_links(tree, SUITE, set(SUITE), {CHANGED}, {CHANGED}, "Unit") == (set(), "")
    cfg(monkeypatch, related_helper_links=LINKS)
    monkeypatch.setenv(orchestrator.RELATED_HELPER_LINKS_VAR, "off")
    assert orchestrator._helper_links(tree, SUITE, set(SUITE), {CHANGED}, {CHANGED}, "Unit") == (set(), "")
    monkeypatch.delenv(orchestrator.RELATED_HELPER_LINKS_VAR)
    cfg(monkeypatch, related_helper_links={"globs": "*mock*"})
    with caplog.at_level(logging.WARNING):
        assert orchestrator._helper_links(tree, SUITE, set(SUITE), {CHANGED}, {CHANGED}, "Unit") == (set(), "")
    assert sum("related_helper_links is malformed" in r.getMessage() for r in caplog.records) == 1


def test_rl5_policy_change_adds_member_token_sits(tree, monkeypatch):
    cfg(monkeypatch, sit_member_policy_links=POLICY)
    added, said = orchestrator._sit_policy_links(tree, [S1, S2, S3], {"src/lib/release/member-access-policy.ts"}, set())
    assert added == {S1, S2}
    assert said == ("; + 2 member-token SIT(s) for a member AccessPolicy change (sit_member_policy_links: touched "
                    "src/lib/release/member-access-policy.ts)")
    assert orchestrator._sit_policy_links(tree, [S1, S2, S3], {"src/c/x.ts"}, set()) == (set(), "")


def test_rl6_policy_absent_off_malformed(tree, monkeypatch, caplog):
    changed = {"src/lib/release/member-access-policy.ts"}
    cfg(monkeypatch)
    assert orchestrator._sit_policy_links(tree, [S1, S2], changed, set()) == (set(), "")
    cfg(monkeypatch, sit_member_policy_links=POLICY)
    monkeypatch.setenv(orchestrator.SIT_MEMBER_POLICY_LINKS_VAR, "off")
    assert orchestrator._sit_policy_links(tree, [S1, S2], changed, set()) == (set(), "")
    monkeypatch.delenv(orchestrator.SIT_MEMBER_POLICY_LINKS_VAR)
    cfg(monkeypatch, sit_member_policy_links={"when": ["x"]})
    with caplog.at_level(logging.WARNING):
        assert orchestrator._sit_policy_links(tree, [S1, S2], changed, set()) == (set(), "")
    assert sum("sit_member_policy_links is malformed" in r.getMessage() for r in caplog.records) == 1


def test_rl7_sit_related_files_carries_e_and_f(tree, monkeypatch):
    cfg(monkeypatch, sit_list_cmd="npx vitest list --config vitest.sit.config.ts",
        related_helper_links={"globs": ["*sit-views*"], "max_files": 5}, sit_member_policy_links=POLICY)
    plan = orchestrator.SitPlan(files=[S1, S2, S3])
    diff = orchestrator.BranchDiff(base="b" * 40, tip="HEAD", paths=("src/lib/release/member-access-policy.ts",))
    files, how = orchestrator._sit_related_files(tree, plan, diff)
    assert files == [S1, S2] and "member-token SIT(s)" in how
    diff = orchestrator.BranchDiff(base="b" * 40, tip="HEAD", paths=("sit/integration/member-sit-views.ts",))
    files, how = orchestrator._sit_related_files(tree, plan, diff)
    assert files == [S1] and "sharing a mock / fixture helper" in how


def test_rl8_unit_related_files_calls_the_links():
    src = inspect.getsource(orchestrator._unit_related_files)
    assert src.index("_unit_related_extra(") < src.index("_helper_links(") < src.index("_unit_always(")
    assert "links_said" in src.split("return files")[1]


def test_rl9_shipped_clinical_mp_config():
    cmp = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]["clinical-mp"]
    assert cmp["related_helper_links"]["max_files"] == 40 and "*mock*" in cmp["related_helper_links"]["globs"]
    assert "src/lib/release/member-access-policy.ts" in cmp["sit_member_policy_links"]["when"]
    assert cmp["sit_member_policy_links"]["markers"] == ["member-sit-views", "Spectricom Member"]
