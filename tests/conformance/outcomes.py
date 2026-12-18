"""Case outcomes that are not a plain pass or fail.

A case whose environment lacks the hardware it needs reports `not-tested` with
the reason ConformanceSpec CR-5 asks for. The runner catches `NotTested` and
writes that reason into the report instead of turning the missing hardware into
a failure.
"""

from __future__ import annotations


class NotTested(Exception):
    """A case the environment cannot execute, with the CR-5 reason to report."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
