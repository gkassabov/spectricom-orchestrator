# PILOT-DEPLOY-SAFETY-BUNDLE-1 — handback (Kanban 2133, 2134, 2135)

## STATUS: DONE

Commit: `6172278` on `orch-orch-00000n5-pilot-deploy-safety-bundle-1` — the saved patch applied verbatim (1 edited, 3 new). No G-2 fix was needed.

## Predecessor
- `git merge-base --is-ancestor 9a602708 HEAD` → rc=0

## A0 · as built (at HEAD before any edit)
1. `git ls-files scripts/deploy_agentic.py tests/test_deploy_agentic_1.py tests/test_deploy_tree_collision_1.py` → no output
2. `git grep -n -F 'def daemon_tree_problem(' -- scripts/pilot_refresh.py` → no output
3. `git grep -n -F 'return Path(cfg["daemon_trees_dir"]) / sha' -- scripts/pilot_refresh.py` → `scripts/pilot_refresh.py:235:    return Path(cfg["daemon_trees_dir"]) / sha` (one line)
4. `git grep -n -F '"history_keep": 20,' -- scripts/pilot_refresh.py` → `scripts/pilot_refresh.py:77:    "history_keep": 20,` (one line)

## G-1
- sha256: `b640f00b71e369a7f84752dd3c37a06ad4fa3d8eb1d36c339b4a2c575bdd355c` (matches)
- RED (`git apply --include='tests/*'`, two new test files on main's code): **6 failed, 8 errors in 0.36s**
- `git apply -R --include='tests/*'` → clean tree; `git apply <patch>` → 1 edited, 3 new; `git apply -R --check <patch>` → exit 0

## PREDICATES
- **P-1:** `python3 -m pytest -q tests/test_deploy_agentic_1.py tests/test_deploy_tree_collision_1.py` → **14 passed in 0.28s**, 0 failed
- **P-2:** none (the patch changes no test file outside P-1)
- **P-3:** `python3 -m py_compile scripts/pilot_refresh.py scripts/deploy_agentic.py` → rc=0
- **P-4:** smoke, read-only:
  - `python3 scripts/deploy_agentic.py status` → exit 0:
    `spectricom-agentic-daemon active · dev agentic daemon pin c94588ce is 3 commit(s) behind clinical-mp main c4e2032e — redeploy: python3 scripts/deploy_agentic.py deploy c4e2032e`
  - `python3 scripts/deploy_agentic.py deploy "$(git -C ~/spectricom-clinical-mp rev-parse main)" --dry-run` → exit 0, one line:
    `deploy-agentic: would deploy c4e2032e: tree /home/gkassa/sca-agentic/dev-c4e2032e3e2d997a3d89f1be2a25dc42a50cec26 (git worktree add --detach); links .env + node_modules -> /home/gkassa/spectricom-clinical-mp; verify them; repoint /home/gkassa/bin/spectricom-agentic-daemon.sh dev-c94588ce0018e81bd85f0c37e8bd8685c7cc1d1b -> dev-c4e2032e3e2d997a3d89f1be2a25dc42a50cec26 (backup spectricom-agentic-daemon.sh.dev-c94588ce0018e81bd85f0c37e8bd8685c7cc1d1b); restart spectricom-agentic-daemon; wait <= 60 s for active + 15 s settle; restore dev-c94588ce0018e81bd85f0c37e8bd8685c7cc1d1b if not active`
  - No file was written (`state/deploy-agentic.*` absent; `git status` showed only the route's files). Nothing was restarted.
- **P-5:** `git diff --stat main` → only the ALLOWED files:
  ```
   scripts/deploy_agentic.py             | 362 ++++++++++++++++++++++++++++++++++
   scripts/pilot_refresh.py              |  70 ++++++-
   tests/test_deploy_agentic_1.py        | 207 +++++++++++++++++++
   tests/test_deploy_tree_collision_1.py | 114 +++++++++++
   4 files changed, 750 insertions(+), 3 deletions(-)
  ```

## Notes
- The pinset was not run. Per the brief's test scope, the route gate runs it.
- The live launcher's `cd` line now names `dev-c94588ce…` (Gemma's 06:43 redeploy). The brief's LIVE RUN says pin `c94588ce`, and `status` reads it the same way.
- F- lines: none.
