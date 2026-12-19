"""Shared warning format for public Python interfaces retired after 1.0."""

import warnings


def warn_deprecated(
    name: str, replacement: str, *, since: tuple[int, int], removal_major: int
) -> None:
    """Call from the deprecated entry point and document the transition in the changelog."""
    major, minor = since
    if major < 1 or minor < 0 or removal_major <= major or not replacement.strip():
        raise ValueError("Supply a replacement and a later major version for removal.")
    warnings.warn(
        f"{name} is deprecated since {major}.{minor}. Use {replacement}. "
        f"Earliest removal is {removal_major}.0, after at least one minor release with this warning.",
        DeprecationWarning,
        stacklevel=3,
    )
