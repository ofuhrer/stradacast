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

## Compatibility during early development

Until the maintainer announces external adoption, breaking changes are acceptable.
Prefer a clean change over a compatibility shim. Update affected clients, examples
and tests together. Document changes to persisted formats, bump affected schema
versions and reject incompatible inputs clearly. Preserve tagged releases and
reproducible evidence. Revisit deprecation policy before onboarding external users.
