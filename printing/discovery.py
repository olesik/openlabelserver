"""Printer discovery: every queue a CUPS server reports, with its capabilities (§8.9).

API §8.9 publishes a printer as the queue a CUPS server reports, and its `Printer`
and `PrinterCapabilities` schemas are two halves of the same answer: what the queue
is, and what media, resolution, colour and sides it accepts. `printing.cups` speaks
IPP for one half at a time, so one pass asks the listing once and then one
capabilities question per queue — which is what records a printer whole, rather than
in two walks that could disagree about which queues exist.

A queue that the listing reported and that then answers as absent is left out: the
scheduler had it when the listing was built and no longer has it when its attributes
are asked for, so there is no capabilities answer to record, and reporting the queue
anyway would store one nothing published. A server that cannot be reached, or that
answers an IPP failure, is the client's error and is not caught here — a caller that
reported "no printers" for a server that never answered would hide the failure.
"""

from __future__ import annotations

from dataclasses import dataclass

from printing import cups


@dataclass(frozen=True)
class DiscoveredQueue:
    """One queue discovery found: the printer §8.9 publishes and its capabilities."""

    printer: cups.DiscoveredPrinter
    capabilities: cups.PrinterCapabilities


def discover(client: cups.CupsClient) -> tuple[DiscoveredQueue, ...]:
    """Every queue `client` reports, each with the capabilities it publishes."""

    queues = []
    for printer in client.get_printers():
        capabilities = client.get_capabilities(printer.identifier)
        if capabilities is not None:
            queues.append(DiscoveredQueue(printer, capabilities))
    return tuple(queues)
