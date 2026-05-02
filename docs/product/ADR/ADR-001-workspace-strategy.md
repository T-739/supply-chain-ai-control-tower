# ADR-001: Workspace Strategy

## Status

Accepted (M0.5). Resolves RFC §25 Q1.

## Context

Productization needs a working directory that is unambiguously separate from
the final course / B5 baseline. Two candidates were considered:

1. Continue working inside the original `supply-chain-twin-D3_pathc` workspace
   (the closeout repo for the course submission).
2. Work inside a copied workspace, `supply-chain-ai-control-tower`, while
   leaving `supply-chain-twin-D3_pathc` untouched as the course / B5 baseline.

The recon report (`CODE_RECON_REPORT.md`) confirms the workspace this slice
runs in is the copied workspace, on branch `main`, sitting on the B5 closeout
commit `a0c2492 B5 closeout baseline`.

## Decision

Productization work happens inside the copied
`supply-chain-ai-control-tower` workspace.

`supply-chain-twin-D3_pathc` is preserved as the course / B5 baseline and is
not modified by any productization slice. A future GitHub project may be
created from the productization workspace once the control tower work
stabilizes (target: after M5–M7 are complete and the demo is reproducible).

The starting commit of the productization workstream is frozen by the tag
`productization-baseline-from-b5`, created on the clean B5 baseline HEAD
**before** any M0 productization document is committed (see
`CODE_RECON_REPORT.md` §9 and `PRODUCT_ACCEPTANCE_MATRIX.md` §6).

## Rationale

- Keeping the course / B5 baseline untouched protects the submission record
  and the reproducibility story for the existing thesis-grade artifacts.
- A copied workspace preserves the full git history (B1–B5 closeout
  commits), which is essential context for the productization work and for
  later narrative documents (M8).
- A separate workspace lets the productization stack add new top-level
  directories (`backend_ops/`, `frontend_ops/`, `shared/`, `demo_data/`)
  without polluting the baseline.
- Deferring the GitHub-project decision until after the product backbone
  exists avoids re-organizing the repo twice.

## Consequences

- All future Claude Code coding slices reference paths relative to the
  copied workspace.
- Cross-references to the original baseline must use the
  `supply-chain-twin-D3_pathc` name; no slice may assume access to that
  workspace at runtime.
- The baseline tag becomes a stable rollback point. It must not be moved or
  deleted.
- Adding a remote / pushing to GitHub is a deliberate, separate decision and
  is out of scope for v0.1 milestones M0–M7.

## Non-goals

- Creating a remote GitHub project in M0 or M1.
- Deleting or modifying `supply-chain-twin-D3_pathc`.
- Any cross-workspace symlinks or shared editable installs.

## Follow-up checks

- M1 entry gate (`PRODUCT_ACCEPTANCE_MATRIX.md` §6) verifies that the tag
  exists and sits on the clean B5 HEAD before M0 docs are committed on top.
- The recon report's §11 checklist remains the authoritative pre-flight for
  this ADR.
