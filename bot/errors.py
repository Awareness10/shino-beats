from __future__ import annotations


class ShinoError(Exception):
    """Base class for shino-beats errors."""


class ConfigError(ShinoError):
    """Missing or invalid configuration or token."""


class ResolveError(ShinoError):
    """A query could not be resolved; str() is a user-facing message."""
