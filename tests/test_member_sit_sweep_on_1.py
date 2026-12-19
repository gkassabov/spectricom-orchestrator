"""[MEMBER-SIT-SWEEP-ON-1] the clinical-mp `sit_member_read_links` key that turns on (g) MEMBER-SIT-SWEEP-GATE-1 —
S7-CORE-88 Lane OR3, route 00000or3b (rule #21: policy-changing routes sweep every member-token SIT, never capped).

  MO-1  the shipped clinical-mp key: the read proxy in `when` and `from`, its allowlists and member guards, the read-map
        and release-map docs and their generators, src/lib/release/**, the src/lib/fhir member filters; markers = (f)'s
        two + buildMemberAccessPolicy; (f) sit_member_policy_links itself unchanged
  MO-2  with the shipped key, the MFT1 and C31G changed-file lists (fc587e30, a9c7c0c4) select every marker SIT of a
        small tree through _sit_related_files — member-vitals-read-1 among them; a non-member diff selects none
"""
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

CMP = yaml.safe_load((ROOT / "config" / "repos.yaml").read_text())["repos"]["clinical-mp"]
VITALS = "sit/integration/member-vitals-read-1.integration.test.ts"
PRECEDENT = "sit/integration/provider-precedent.integration.test.ts"
PLAIN = "sit/integration/labs-plain.integration.test.ts"
MFT1 = ("server/__tests__/member-free-text-bff-1.test.ts", "server/fhir-proxy.ts",
        "src/lib/fhir/__tests__/member-free-text-1.test.ts", "src/lib/fhir/member-free-text.ts")
C31G = ("src/lib/fhir/member-free-text.ts", "src/lib/release/__tests__/release-clock-scan-1.test.ts",
        "src/lib/release/release-wait-queue.ts")
OTHER = ("src/components/theme/appearance.tsx", "src/components/theme/__tests__/appearance.test.tsx")


def test_mo1_shipped_clinical_mp_key():
    r = CMP["sit_member_read_links"]
    for g in ("server/fhir-proxy.ts", "server/allowlist*.ts", "server/member-*.ts", "src/lib/release/**",
              "src/lib/fhir/member-*.ts", "docs/portal-read-map.md", "docs/portal-release-map.md",
              "scripts/gen-member-allowlist.ts", "scripts/gen-member-release-map.ts"):
        assert g in r["when"], g
    assert r["from"] == ["server/fhir-proxy.ts"]
    assert r["markers"] == ["member-sit-views", "Spectricom Member", "buildMemberAccessPolicy"]
    assert CMP["sit_member_policy_links"]["markers"] == ["member-sit-views", "Spectricom Member"]


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for rel, text in {
            "server/fhir-proxy.ts": "import { strip } from '../src/lib/fhir/member-free-text';\n",
            "server/router.ts": "import { createFhirProxy } from './fhir-proxy';\n",
            "src/lib/fhir/member-free-text.ts": "export const strip = 1;\n",
            VITALS: "import { createBffServer } from '../../server/router';\nimport { m } from './member-sit-views';\n",
            PRECEDENT: "import { buildMemberAccessPolicy } from '../../src/lib/release/member-access-policy';\n",
            PLAIN: "it('x', () => {});\n"}.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for v in (orchestrator.SIT_MEMBER_READ_LINKS_VAR, orchestrator.SIT_MEMBER_POLICY_LINKS_VAR,
              orchestrator.RELATED_HELPER_LINKS_VAR):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", CMP)
    return tmp_path


@pytest.mark.parametrize("paths,want", [(MFT1, [VITALS, PRECEDENT]), (C31G, [VITALS, PRECEDENT]), (OTHER, [])],
                         ids=["mft1-fc587e30", "c31g-a9c7c0c4", "non-member"])
def test_mo2_shipped_key_selects_member_sits(tree, paths, want):
    plan = orchestrator.SitPlan(files=[VITALS, PRECEDENT, PLAIN])
    files, how = orchestrator._sit_related_files(tree, plan, orchestrator.BranchDiff(base="b" * 40, tip="HEAD",
                                                                                      paths=paths))
    assert files == want
    assert ("member-token SIT(s) for a member read-path change" in how) == bool(want)
