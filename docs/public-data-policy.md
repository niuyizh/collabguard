# Public data policy

## Included

- frozen task definitions and configurations;
- project-authored source and regression tests;
- completed formal online campaigns and short paid interventions;
- deterministic offline replays and fixed candidate patches;
- complete included trajectories, with machine-specific path redaction;
- mock reproductions and sanitized logs for the two upstream issues.

## Kept local

- real `.env` files and API credentials;
- mutable workspaces and benchmark checkouts;
- virtual environments, caches, Docker layers, and model weights;
- scratch task-audit directories and duplicate ZIP bundles;
- incomplete debug runs that were never designated as formal experiments.

The original source archive remains unchanged. Public path redactions are
recorded in `docs/public-redaction-manifest.json` with both SHA-256 values.

