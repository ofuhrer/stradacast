# Changelog

## 0.1.0.dev0 · unreleased

- Added local directory and MeteoSwiss OGD inputs, static road preparation, four scenario simulations, member and probability products, CLI and Python interfaces.
- Introduced version 1 persistence contracts and the experimental column-1 solver. No previous released data formats exist.
- Added snowfall-limit mask diagnostics, explicit shortwave split corrections and local spill storage for large forcing arrays.
- Forcing version 2 uses only positive forecast leads. Regenerate old checkpoints and rerun prepare to capture neighbouring tunnel portals when filtering by road ID or category.
- Added per-variable coverage, diagnostic native temperatures, layer depths and event metadata. Invalid output requests fail before retrieval.
- National throughput and independent skill remain unverified. No operational release.
