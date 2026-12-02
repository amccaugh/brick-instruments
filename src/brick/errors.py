"""The package's exceptions.

In their own module so that ``mainframe`` and ``modules`` can both raise
them without importing each other, which they otherwise would have to.
"""

__all__ = ['BrickError', 'EepromError', 'SlotError']


class BrickError(Exception):
    """A command failed, or the board said something unexpected."""


class EepromError(BrickError):
    """A record could not be read or written."""


class SlotError(BrickError):
    """A slot holds nothing usable, or not what was asked for."""
