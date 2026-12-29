"""Errors that are shown to the user as a plain message, without a traceback."""


class AEPError(Exception):
    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


class NotFoundError(AEPError):
    """Something the user asked for does not exist."""


class LockedError(AEPError):
    """The user has not unlocked this yet."""


class NotConfiguredError(AEPError):
    """A feature needs setup that has not been done."""


class Cancelled(AEPError):
    """The user cancelled the action."""
