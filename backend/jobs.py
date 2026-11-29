"""Effective RenderSpec construction for job submissions (API §9.2.1, §9.2.2).

A job that names a stock does not render the document it was submitted with: §9.2
replaces the document's page and label geometry with the StockSpec's, and §9.2.2
gives the order — start from the template or inline document, apply the translation,
set the job's `data`, then validate the result against RenderSpec. This module is that
construction, and the translation is the normative table of §9.2.1 rather than a second
mapping: every RenderSpec `page` and `stock` field is copied from the one StockSpec
field the table names, and the StockSpec fields the table leaves out are dropped.

Nothing here decides whether a document is acceptable: the caller validates the result
against the published RenderSpec schema with `backend/validation.py`, so the rules this
pipeline reports are §5.4's `stock-translation-failed` when the translated geometry is
what failed, and the schema's own errors otherwise.
"""

from __future__ import annotations

import copy
from typing import Any

# API §9.2.1: the translation table. Each RenderSpec `stock` field reads the named
# StockSpec field; the page mapping is the same one-to-one under `page`.
TRANSFORMED = {
    "width": ("label", "width"),
    "height": ("label", "height"),
    "rows": ("grid", "rows"),
    "columns": ("grid", "columns"),
    "margin_left": ("margins", "left"),
    "margin_top": ("margins", "top"),
    "horizontal_pitch": ("pitch", "horizontal"),
    "vertical_pitch": ("pitch", "vertical"),
}

# The geometry §9.2.1 translates: fields of the RenderSpec root it replaces.
TRANSLATED_ROOTS = ("page", "stock")


def translate(stock: dict[str, Any]) -> dict[str, Any]:
    """The RenderSpec `page` and `stock` a StockSpec document translates to (§9.2.1).

    A StockSpec field the document leaves out produces no RenderSpec field: the
    translation does not invent a value, so the schema reports the missing one rather
    than the pipeline guessing at it.
    """

    page = stock.get("page") or {}
    translated: dict[str, Any] = {
        "page": {
            name: page[name] for name in ("width", "height") if name in page
        }
    }
    geometry: dict[str, Any] = {}
    for target, (source, field) in TRANSFORMED.items():
        section = stock.get(source) or {}
        if field in section:
            geometry[target] = section[field]
    translated["stock"] = geometry
    return translated


def effective(document: dict[str, Any], stock: dict[str, Any]) -> dict[str, Any]:
    """The document a job renders with `stock`, built in the §9.2.2 order.

    The document is copied rather than edited: it is the stored template or the
    submission's own body, and the effective document is a second one (§9.2.2 step 1).
    Inline geometry is discarded by replacing `page` and `stock`, which is what §9.2
    requires when both name a stock.
    """

    body = copy.deepcopy(document)
    geometry = translate(stock)
    for root in TRANSLATED_ROOTS:
        body[root] = geometry[root]
    return body
