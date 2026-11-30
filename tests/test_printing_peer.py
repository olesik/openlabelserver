"""The CUPS/IPP peer the printing tests discover printers from.

API §8.9's printers are the queues a CUPS server reports, so the printing work
needs a server with at least one queue where the tests run. The
specification-test job starts `cupsd` with one driverless queue pointing at
`ippeveprinter` and names it in `CUPS_SERVER`; these tests hold that environment
to its promise, so a job that lost the peer fails instead of checking nothing.

`OPENLABEL_CUPS_REQUIRED` is the caller saying the peer must be there. Without it
the tests skip on a machine that has no CUPS, which is a Windows development host
or any developer without a queue; with it — CI sets it — a missing `lpstat`,
`CUPS_SERVER` or queue fails the job. `lpstat` is a CUPS client that speaks IPP,
so the check asks a server rather than a responder written beside the tests.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import NoReturn

import pytest

# The CUPS convention: the variable naming the server a client queries, and the
# endpoint every CUPS client uses when the variable is unset.
SERVER_VARIABLE = "CUPS_SERVER"
DEFAULT_SERVER = "localhost:631"
# The caller's statement that the peer must exist; CI sets it, a development
# host that has no CUPS leaves it unset.
REQUIRED_VARIABLE = "OPENLABEL_CUPS_REQUIRED"


def _required() -> bool:
    value = os.environ.get(REQUIRED_VARIABLE, "").strip().lower()
    return value not in {"", "0", "false", "no"}


def _skip_or_fail(reason: str) -> NoReturn:
    """Report a peer that is not there: a failure when it was required, else a skip."""

    if _required():
        pytest.fail(f"{reason} ({REQUIRED_VARIABLE} is set)")
    pytest.skip(f"{reason}; set {REQUIRED_VARIABLE} to fail instead")


def _lpstat(*arguments: str) -> subprocess.CompletedProcess[str]:
    """Ask the named CUPS server, the way every CUPS client asks it."""

    executable = shutil.which("lpstat")
    if executable is None:
        _skip_or_fail("lpstat is not installed, so no CUPS server was queried")
    server = os.environ.get(SERVER_VARIABLE, "").strip() or DEFAULT_SERVER
    return subprocess.run(
        [executable, "-h", server, *arguments],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        # CUPS clients translate their answer, and the assertions read it.
        env={**os.environ, "LANG": "C", "LC_ALL": "C"},
    )


def test_the_cups_server_answers() -> None:
    completed = _lpstat("-r")

    assert completed.returncode == 0, completed.stderr
    assert "scheduler is running" in completed.stdout


def test_the_cups_server_reports_a_queue_for_an_ipp_printer() -> None:
    completed = _lpstat("-v")

    assert completed.returncode == 0, completed.stderr
    devices = [
        line.split(": ", 1)[1] for line in completed.stdout.splitlines() if ": " in line
    ]
    assert devices, f"the CUPS server reports no queue: {completed.stdout!r}"
    assert all(device.startswith("ipp://") for device in devices), devices
