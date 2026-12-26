# Canonical working repository

The local Git checkout at `$env:USERPROFILE\Documents\Codex\OpticLens` is the canonical source for independent Phase 7 review and any later authorized implementation. Confirm it with `git status` and `git log` before editing. The original `<LOCAL_PROJECT>` tree is a preserved backup and local source for excluded generated artifacts, not a second development tree.

Use the canonical checkout for all code, test and documentation changes. Do not copy source changes back into the backup or edit both trees. A future agent should compare the original frozen artifact checksums against `docs/integrity/` and the saved deliverables when using evidence from the backup. Local `.env`, virtual environments, model weights, generated datasets and Docker volumes are intentionally outside Git. Configure a new private `.env` from `.env.example` when running the checkout; do not commit it.

The first commit imports the genuine accepted Phase 5 archive, with eight portable-path documentation edits. The second imports the accepted current Phase 5B/6 source. Neither commit fabricates earlier phase states or dates. Phase 7A requires explicit owner authorization; phase acceptance precedes each later local commit. No automatic push or public repository creation is authorized.
