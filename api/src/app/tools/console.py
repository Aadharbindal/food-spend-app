"""Printing file names safely, the one way every tool does it."""

__all__ = ["console_name"]


def console_name(name: str) -> str:
    """A file name safe to print: non-ASCII and control characters are escaped.

    File names are untrusted text, and a Windows console (cp1252) cannot encode all of them.
    """
    return ascii(name)[1:-1]
