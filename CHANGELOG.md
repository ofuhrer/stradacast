# Changelog

## 0.1.0.dev0 · unreleased

- Added local directory and MeteoSwiss OGD inputs, static road preparation, four scenario simulations, member and probability products, CLI and Python interfaces.
- Introduced version 1 persistence contracts and the experimental column-1 solver. No previous released data formats exist.
- Added snowfall-limit mask diagnostics, explicit shortwave split corrections and local spill storage for large forcing arrays.
- Forcing version 2 uses only positive forecast leads. Regenerate old checkpoints and rerun prepare to capture neighbouring tunnel portals when filtering by road ID or category.
- Added per-variable coverage, diagnostic native temperatures, layer depths and event metadata. Invalid output requests fail before retrieval.
- Parameter version 2 fixes sparse overrides of heavy asphalt, concrete and bridge decks. Compare archived resolved profiles before rerunning. If the material differs, regenerate affected checkpoints. To reproduce version 1 parameters, specify the complete material recorded in that manifest.
- A single ensemble policy now covers continuous statistics, conditions, states and joint events. Invalid member coordinates are rejected before selection.
- Added offline cohort selection, paired model comparisons, issue-time persistence and wetness, ice and snow event verification. Select a cohort before passing private tables to the report CLI.
- Preflight checks minimum checkpoint and temporary storage and validates material stability. CLI errors include affected inputs and a remedy. A tested Python guide covers both orchestration and individual components.
- Separated surface process laws from the native integrator. Research builds can replace individual laws and identify their engine in the restart contract. Default equations and engine identity are unchanged.
- National throughput and independent skill remain unverified. No operational release.
