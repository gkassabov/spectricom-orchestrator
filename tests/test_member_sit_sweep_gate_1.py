"""[MEMBER-SIT-SWEEP-GATE-1] rule #21 as code: a member read-path change runs every member-token SIT — S7-CORE-88
Lane OR3 (Lane RM 19:00 Measured gap: MFT1 fc587e30 and C31G a9c7c0c4 gated "sit: no SIT file relates", the 12-18
nightly went red on member-vitals-read-1); RA-3 (only adds SIT files to a gate).

  MS-1  a changed read proxy (server/fhir-proxy.ts) adds every SIT holding a marker — all three markers — not the rest
  MS-2  a `when` glob: a src/lib/fhir member filter, src/lib/release, a server/ member guard, the read-map doc
  MS-3  `from`: a changed non-test file the read proxy directly imports joins (read from the code); one it does not
        import does not
  MS-4  test-only diffs (__tests__, *.test.*, sit/) are not a read-path change
  MS-5  absent key, ORCH_MEMBER_READ_LINKS=off, malformed (one warning), a failed read ⇒ nothing added
  MS-6  _sit_related_files carries (g): the MFT1 diff and the C31G diff (their real changed-file lists) select the
        member-token SITs that the one-hop rule left out; the how-line says so
  MS-7  only adds: with the key the related set is a superset of the set without it; files already chosen by (f) are
        not counted twice
  (the shipped clinical-mp key and its test arrive with MEMBER-SIT-SWEEP-ON-1, route 00000or3b: until then (g) is
  dark — no key, nothing added)
"""
import logging
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import orchestrator  # noqa: E402

READS = {"when": ["server/fhir-proxy.ts", "server/allowlist*.ts", "server/member-*.ts", "src/lib/release/**",
                  "src/lib/fhir/member-*.ts", "docs/portal-read-map.md"],
         "from": ["server/fhir-proxy.ts"],
         "markers": ["member-sit-views", "Spectricom Member", "buildMemberAccessPolicy"]}
POLICY = {"when": ["src/lib/release/member-access-policy.ts"], "markers": ["member-sit-views", "Spectricom Member"]}
VITALS = "sit/integration/member-vitals-read-1.integration.test.ts"
NOTICES = "sit/integration/member-notices-view-1.integration.test.ts"
PRECEDENT = "sit/integration/provider-precedent.integration.test.ts"
PLAIN = "sit/integration/labs-plain.integration.test.ts"
SUITE = [VITALS, NOTICES, PRECEDENT, PLAIN]
MFT1 = ("briefs/00mft1-member-free-text-bundle-1.handback.md", "server/__tests__/hrt-order-member-bff-1.test.ts",
        "server/__tests__/member-free-text-bff-1.test.ts", "server/__tests__/member-free-text-census-1.test.ts",
        "server/fhir-proxy.ts", "src/lib/fhir/__tests__/member-free-text-1.test.ts", "src/lib/fhir/member-free-text.ts")
C31G = ("briefs/0000000c31g-member-privacy-release-gates-bundle-1.handback.md",
        "server/__tests__/member-free-text-deep-scan-1.test.ts",
        "src/components/care-plans/__tests__/signed-plan-readback-1.test.tsx",
        "src/lib/fhir/__tests__/member-free-text-elements-1.test.ts", "src/lib/fhir/member-free-text.ts",
        "src/lib/release/__tests__/release-clock-scan-1.test.ts", "src/lib/release/release-wait-queue.ts")


def _w(root: Path, files: dict):
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    _w(tmp_path, {
        "server/fhir-proxy.ts": ("import { strip } from '../src/lib/fhir/member-free-text';\n"
                                 "import { project } from '../src/lib/orders/member-order-projection';\n"
                                 "import { hide } from './member-hide-list';\n"),
        "server/router.ts": "import { createFhirProxy } from './fhir-proxy';\n",
        "server/member-hide-list.ts": "export const hide = 1;\n",
        "src/lib/fhir/member-free-text.ts": "export const strip = 1;\n",
        "src/lib/orders/member-order-projection.ts": "export const project = 1;\n",
        "src/lib/orders/order-codes.ts": "export const c = 1;\n",
        "src/lib/release/release-wait-queue.ts": "export const q = 1;\n",
        "src/lib/release/member-access-policy.ts": "export const p = 1;\n",
        VITALS: "import { createBffServer } from '../../server/router';\nimport { m } from './member-sit-views';\n",
        NOTICES: "// bound to the live `Spectricom Member` AccessPolicy\n",
        PRECEDENT: "import { buildMemberAccessPolicy } from '../../src/lib/release/member-access-policy';\n",
        PLAIN: "it('x', () => {});\n"})
    monkeypatch.delenv(orchestrator.SIT_MEMBER_READ_LINKS_VAR, raising=False)
    monkeypatch.delenv(orchestrator.SIT_MEMBER_POLICY_LINKS_VAR, raising=False)
    monkeypatch.delenv(orchestrator.RELATED_HELPER_LINKS_VAR, raising=False)
    return tmp_path


def cfg(monkeypatch, **kv):
    monkeypatch.setattr(orchestrator, "ACTIVE_REPO_CONFIG", kv)


def links(tree, changed, chosen=()):
    return orchestrator._sit_member_read_links(tree, SUITE, set(changed), set(chosen))


def test_ms1_read_proxy_change_adds_every_marker_sit(tree, monkeypatch):
    cfg(monkeypatch, sit_member_read_links=READS)
    added, said = links(tree, {"server/fhir-proxy.ts"})
    assert added == {VITALS, NOTICES, PRECEDENT}
    assert said == ("; + 3 member-token SIT(s) for a member read-path change (3 hold a marker; sit_member_read_links: "
                    "touched server/fhir-proxy.ts; rule #21, never capped)")


@pytest.mark.parametrize("path", ["src/lib/fhir/member-free-text.ts", "src/lib/release/release-wait-queue.ts",
                                  "server/member-hide-list.ts", "server/allowlist.generated.ts",
                                  "docs/portal-read-map.md"])
def test_ms2_when_globs(tree, monkeypatch, path):
    cfg(monkeypatch, sit_member_read_links=READS)
    added, said = links(tree, {path})
    assert added == {VITALS, NOTICES, PRECEDENT} and f"touched {path};" in said


def test_ms3_from_reads_the_proxy_imports(tree, monkeypatch):
    cfg(monkeypatch, sit_member_read_links=READS)
    added, said = links(tree, {"src/lib/orders/member-order-projection.ts"})
    assert added == {VITALS, NOTICES, PRECEDENT} and "touched src/lib/orders/member-order-projection.ts;" in said
    assert links(tree, {"src/lib/orders/order-codes.ts"}) == (set(), "")
    cfg(monkeypatch, sit_member_read_links={**READS, "from": []})
    assert links(tree, {"src/lib/orders/member-order-projection.ts"}) == (set(), "")


def test_ms4_test_only_diffs_are_not_a_read_path_change(tree, monkeypatch):
    cfg(monkeypatch, sit_member_read_links=READS)
    for p in ("src/lib/release/__tests__/release-clock-scan-1.test.ts", "server/__tests__/member-free-text-bff-1.test.ts",
              "src/lib/fhir/member-free-text.test.ts", "sit/integration/member-sit-views.ts", VITALS):
        assert links(tree, {p}) == (set(), ""), p


def test_ms5_absent_off_malformed_failed(tree, monkeypatch, caplog):
    changed = {"server/fhir-proxy.ts"}
    cfg(monkeypatch)
    assert links(tree, changed) == (set(), "")
    cfg(monkeypatch, sit_member_read_links=READS)
    monkeypatch.setenv(orchestrator.SIT_MEMBER_READ_LINKS_VAR, "off")
    assert links(tree, changed) == (set(), "")
    monkeypatch.delenv(orchestrator.SIT_MEMBER_READ_LINKS_VAR)
    for bad in ({"when": ["x"]}, {"when": [], "markers": ["m"]}, {**READS, "extra": 1}, {**READS, "from": "x"}, ["x"]):
        caplog.clear()
        cfg(monkeypatch, sit_member_read_links=bad)
        with caplog.at_level(logging.WARNING):
            assert links(tree, changed) == (set(), "")
        assert sum("sit_member_read_links is malformed" in r.getMessage() for r in caplog.records) == 1
    cfg(monkeypatch, sit_member_read_links=READS)
    monkeypatch.setattr(orchestrator, "_member_read_hits", lambda *a: 1 / 0)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert links(tree, changed) == (set(), "")
    assert sum("sit_member_read_links not applied" in r.getMessage() for r in caplog.records) == 1


@pytest.mark.parametrize("paths", [MFT1, C31G], ids=["mft1-fc587e30", "c31g-a9c7c0c4"])
def test_ms6_sit_related_files_selects_what_mft1_and_c31g_missed(tree, monkeypatch, paths):
    plan = orchestrator.SitPlan(files=SUITE)
    diff = orchestrator.BranchDiff(base="b" * 40, tip="HEAD", paths=paths)
    cfg(monkeypatch, sit_list_cmd="npx vitest list --config vitest.sit.config.ts", sit_member_policy_links=POLICY)
    before, how0 = orchestrator._sit_related_files(tree, plan, diff)
    assert before == [] and how0.startswith("0 directly import a changed server/ file (one hop)")
    cfg(monkeypatch, sit_list_cmd="npx vitest list --config vitest.sit.config.ts", sit_member_policy_links=POLICY,
        sit_member_read_links=READS)
    files, how = orchestrator._sit_related_files(tree, plan, diff)
    assert files == [VITALS, NOTICES, PRECEDENT]
    assert "+ 3 member-token SIT(s) for a member read-path change" in how


def test_ms7_only_adds_and_never_double_counts(tree, monkeypatch):
    plan = orchestrator.SitPlan(files=SUITE)
    diff = orchestrator.BranchDiff(base="b" * 40, tip="HEAD",
                                   paths=("src/lib/release/member-access-policy.ts", "server/fhir-proxy.ts"))
    cfg(monkeypatch, sit_list_cmd="x", sit_member_policy_links=POLICY)
    without, _ = orchestrator._sit_related_files(tree, plan, diff)
    cfg(monkeypatch, sit_list_cmd="x", sit_member_policy_links=POLICY, sit_member_read_links=READS)
    with_g, how = orchestrator._sit_related_files(tree, plan, diff)
    assert set(without) <= set(with_g) and without == [VITALS, NOTICES] and with_g == [VITALS, NOTICES, PRECEDENT]
    assert "+ 2 member-token SIT(s) for a member AccessPolicy change" in how
    assert "+ 1 member-token SIT(s) for a member read-path change (3 hold a marker;" in how

