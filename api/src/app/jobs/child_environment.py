"""The environment of a program that a job starts."""

from __future__ import annotations

import os

from pydantic_settings import BaseSettings

__all__ = ["environment_without"]


def environment_without(settings: type[BaseSettings]) -> dict[str, str]:
    """This process's environment without the variables ``settings`` reads: they hold secrets that
    the started program has no use for."""
    names = {name.upper() for name in settings.model_fields}
    return {name: value for name, value in os.environ.items() if name.upper() not in names}
