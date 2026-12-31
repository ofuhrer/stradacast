# StradaCast core

Read [system architecture](docs/guide/system.md) and the [developer guide](docs/guide/development.md).
Preserve standalone preparation, explicit-cycle execution and result reading. Keep deployment,
viewer and restricted evaluation dependencies out of the installed core.

Sibling checkouts may include `stradacast-workflow`, `stradacast-frontend` and
`stradacast-verification`. Read the target repository's instructions before editing it.
Use separate branches or worktrees for concurrent changes. Keep private observations,
internal paths and credentials out of commits and examples.

Use the pinned lockfiles. Run the offline example in docs/guide/usage.md for changes to
execution. For guide edits build with `UV_PROJECT_ENVIRONMENT=.work/guide-venv uv run --locked --python 3.13 --no-dev --group docs sphinx-build -W -b html docs/guide .work/guide`
in a separate Python 3.13 environment. Coordinate changes to data contracts with their readers.

## Fast development on main

No forecasters or external users currently depend on a stable interface.
Personal deployment by the maintainer does not change this policy. Revisit it
when the maintainer identifies a forecaster or external consumer who needs stability.

- Land small, tested fixes, improvements and breaking changes on main promptly.
  No deprecation window or major release is required. Remove obsolete interfaces,
  flags, fallbacks and their tests when replacing them. Prefer one current path.
- Keep the workflow, verification and frontend on the latest StradaCast core.
  With each core change, exercise all three against the candidate. At release,
  pin the same tagged commit in both Python lockfiles and refresh the viewer
  exporter, examples and integration tests. Avoid floating dependencies.
  Keep historical verification campaigns pinned to their original builds.
- Update affected clients, tests, examples and documentation together.
  Record breaking changes and how to regenerate affected data. Version changed
  formats and reject incompatible inputs clearly. Preserve tags and research evidence.
- Keep scientific checks, provenance and private data boundaries intact. Merging
  a change does not establish forecast skill or authorize publication or deployment.
