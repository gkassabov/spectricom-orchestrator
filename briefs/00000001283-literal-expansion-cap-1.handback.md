# LITERAL-EXPANSION-CAP-1 (Kanban 1283) — handback

## STATUS: DONE

**Commit:** `3333373` on `orch-orch-00000001283-literal-expansion-cap-1` (base `663f61e`, which is an ancestor of HEAD).
Changed files: `orchestrator.py` (+64 −7) and `tests/test_literal_expansion_cap_1.py` (new, +139). No existing test changed, and `config/repos.yaml` is unchanged.

## A0 (at HEAD `663f61e`, before any edit)
1. `_UNIT_LITERAL_MAX = 200   # literals read per route` → 1 line, `orchestrator.py:5130` ✔
2. `def _unit_literal_hits(repo_path: Path, diff: "BranchDiff", suite, chosen: set) -> tuple:` → 1 line, `:5181` ✔
3. `capped = len(lits) > _UNIT_LITERAL_MAX` → 1 line, `:5198` ✔
4. `+ (f", capped at {_UNIT_LITERAL_MAX}" if capped else "") + ")")` → 1 line, `:5233` ✔
5. `unit_related_literal_max` → 0 lines ✔

## G-1
- `sha256sum ~/_eos/s7core76/orch/lit/pLITCAP.patch` → `aa983e83d77f57bfb5d8787b7d9970c7ecfb8694fe8e8aacbe716f0ac70052ce` (matches)
- `git apply --include='tests/test_literal_expansion_cap_1.py'` → RED (below)
- `git apply --exclude='tests/test_literal_expansion_cap_1.py'` → applied
- `git apply -R --check` → exit 0
- `python3 -m py_compile orchestrator.py tests/test_literal_expansion_cap_1.py` → exit 0 (this is the compile check; the repo has no typecheck)

## RED / GREEN
- **RED** (base `orchestrator.py` with the new test in place): `python3 -m pytest -q -p no:cacheprovider tests/test_literal_expansion_cap_1.py` → exit 1, **10 failed, 2 passed** (the passes are the controls X-3[50-50] and X-6)
- **GREEN** (whole patch): same command → exit 0, **12 passed**

## P-1
12 passed (see GREEN).

## P-2: not run by the executor
The fire instructions allow only test files the executor added or changed, run by path, and forbid running a related set. P-2 lists four existing files (`tests/test_two_hop_related_1.py`, `tests/test_unit_related.py`, `tests/test_unit_related_extra.py`, `tests/test_unit_listing_prefix.py`). The gate runs the full orchestrator suite, which includes them. The dry run recorded 86 passed for P-2. This run made no edits to those files or to the code they test beyond the verbatim patch.

## P-3
`git diff --name-only 663f61e | grep -v '^tests/'` → `orchestrator.py`

## STOP checks
(a) RED was red at the base as expected · (b) no change outside the allowed files · (c) no existing assertion changed · (d) all five A0 lines matched · (e) `663f61e` is an ancestor of HEAD and the patch applied cleanly. No STOP condition was hit.
