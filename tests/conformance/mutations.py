#!/usr/bin/env python3
"""Mutation checks that keep the renderer conformance cases honest.

A conformance case that cannot fail proves nothing: it reports the same `pass`
whether the renderer honours the requirement or ignores it. Each `Mutation`
below applies one named renderer breakage — a group's matrix, its opacity or its
visibility dropped, a creation timestamp written into the artifact, one font
subset cached across documents, the PostScript writer leaving out the first bar
it paints, its Type 42 font pointing a glyph at `.notdef`, and its `pdf417`
losing one stacked row — and requires the case that owns that property to report
it.

Every mutation is judged on three things:

* the case passes before the breakage, so a case that was already failing cannot
  be credited with catching it;
* the case fails while the breakage is applied; and
* the reported detail names the breakage (`expect`), so a failure for an
  unrelated reason does not count either.

A mutation names one module attribute and the function that replaces it, and
`_patched` restores the original in a `finally` block, so one breakage cannot
leak into the next case or into the same interpreter afterwards.

Usage:
    python3 tests/conformance/mutations.py            # every mutation
    python3 tests/conformance/mutations.py --filter alpha

The script exits non-zero when a breakage goes uncaught.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import renderer_cases  # noqa: E402

from renderer import composition, fonts, pdf, postscript  # noqa: E402
from renderer.plan import Fill  # noqa: E402

Result = tuple[bool, str]


@dataclass(frozen=True)
class Mutation:
    """One named renderer breakage, the case that must catch it, and its evidence."""

    name: str
    requirement: str
    check: str
    expect: str
    module: Any
    attribute: str
    breakage: Callable[[Any], Any]


@dataclass(frozen=True)
class Outcome:
    """What one mutation produced: caught or not, with the case's own detail."""

    mutation: Mutation
    caught: bool
    detail: str


@contextmanager
def _patched(module: Any, attribute: str, breakage: Callable[[Any], Any]) -> Iterator[None]:
    """Replace one renderer attribute for the block, then restore it."""

    original = getattr(module, attribute)
    setattr(module, attribute, breakage(original))
    try:
        yield
    finally:
        setattr(module, attribute, original)


def _group_matrix_ignored(real: Callable[..., Any]) -> Callable[..., Any]:
    """A group's children land in the parent's frame, not the group's."""

    def object_matrix(obj: Any, parent: Any) -> Any:
        if obj.get("type") == "group":
            return parent
        return real(obj, parent)

    return object_matrix


def _alpha_dropped(_real: Callable[..., Any]) -> Callable[..., float]:
    """Every layer, group and object paints at full opacity."""

    return lambda value: 1.0


def _visibility_ignored(_real: Callable[..., Any]) -> Callable[..., bool]:
    """A `visible: false` layer, group or object is drawn anyway."""

    return lambda value: False


def _timestamp_injected(real: Callable[..., bytes]) -> Callable[..., bytes]:
    """The PDF writer stamps the creation time the artifact must never carry."""

    def write(*args: Any, **kwargs: Any) -> bytes:
        return real(*args, **kwargs).replace(
            b"%%EOF", b"% /CreationDate (D:20261125000000Z)\n%%EOF"
        )

    return write


def _black_fill(operation: Any) -> bool:
    """Whether one plan operation fills black, which is how a bar is drawn."""

    return (
        isinstance(operation, Fill)
        and operation.colour.space == "rgb"
        and not any(operation.colour.values)
    )


def _first_bar_dropped(real: Callable[..., list[str]]) -> Callable[..., list[str]]:
    """Only the PostScript artifact leaves out the first bar it paints.

    In the `RO-114` document the first black fill is the barcode's first bar: the
    PDF paints it, the PostScript artifact leaves the page white there, and the
    two rasters differ by the bar's area, so the case has to fail.
    """

    dropped = False

    def op(operation: Any, faces: Any) -> list[str]:
        nonlocal dropped
        if not dropped and _black_fill(operation):
            dropped = True
            return []
        return real(operation, faces)

    return op


def _type42_glyph_dropped(real: Callable[..., list[str]]) -> Callable[..., list[str]]:
    """Only the PostScript face sends its first `CharStrings` entry to `.notdef`.

    In the `RO-114` document that entry is a glyph of the run set in the registered
    face: the encoding still selects the same name, but the `loca` index it lands
    on is glyph 0, so the PostScript artifact paints `.notdef` where the PDF's
    subset paints the letter, and the two rasters differ over that glyph's area.
    """

    dropped = False

    def type42(face: Any) -> list[str]:
        nonlocal dropped
        lines = real(face)
        if not dropped:
            for index, line in enumerate(lines):
                fields = line.split()
                if line.startswith("/c") and len(fields) == 3 and fields[1] != "0":
                    lines[index] = f"{fields[0]} 0 def"
                    dropped = True
                    break
        return lines

    return type42


def _pdf417_row_dropped(real: Callable[..., list[str]]) -> Callable[..., list[str]]:
    """Only the PostScript artifact leaves out one stacked row of the symbol.

    In the `RO-114` document the first black fill placed at or below 43 mm is a bar
    of the `pdf417`'s first row, and every bar of that row carries the same page
    position, so dropping them all turns one row white in the PostScript artifact
    alone; the PDF keeps the row and the rasters differ over its band.
    """

    row: float | None = None

    def op(operation: Any, faces: Any) -> list[str]:
        nonlocal row
        if _black_fill(operation):
            top = operation.matrix.f
            if row is None and top >= 43.0:
                row = top
            if row is not None and abs(top - row) < 1e-9:
                return []
        return real(operation, faces)

    return op


def _subset_cache_miskeyed(real: Callable[..., Any]) -> Callable[..., Any]:
    """One subset serves every document, so a smaller glyph set reuses the first."""

    cached: list[Any] = []

    def subset(self: Any, characters: Any) -> Any:
        if not cached:
            cached.append(real(self, characters))
        return cached[0]

    return subset


MUTATIONS: tuple[Mutation, ...] = (
    Mutation(
        name="group_matrix",
        requirement="RT-117",
        check="renderspec_group_inheritance",
        expect="landed at",
        module=composition,
        attribute="object_matrix",
        breakage=_group_matrix_ignored,
    ),
    Mutation(
        name="dropped_alpha",
        requirement="RT-108",
        check="renderspec_effective_alpha",
        expect="alpha",
        module=composition,
        attribute="_opacity",
        breakage=_alpha_dropped,
    ),
    Mutation(
        name="ignored_visibility",
        requirement="RT-107",
        check="renderspec_hidden_suppresses_drawing",
        expect="draw list carries",
        module=composition,
        attribute="_hidden",
        breakage=_visibility_ignored,
    ),
    Mutation(
        name="injected_timestamp",
        requirement="RO-110",
        check="renderspec_output_has_no_timestamps",
        expect="/CreationDate",
        module=pdf,
        attribute="write",
        breakage=_timestamp_injected,
    ),
    Mutation(
        name="postscript_bar",
        requirement="RO-114",
        check="renderspec_cross_format_rasters",
        expect="paint differently",
        module=postscript,
        attribute="_op",
        breakage=_first_bar_dropped,
    ),
    Mutation(
        name="postscript_glyph",
        requirement="RO-114",
        check="renderspec_cross_format_rasters",
        expect="paint differently",
        module=postscript,
        attribute="_type42",
        breakage=_type42_glyph_dropped,
    ),
    Mutation(
        name="pdf417_row",
        requirement="RO-114",
        check="renderspec_cross_format_rasters",
        expect="paint differently",
        module=postscript,
        attribute="_op",
        breakage=_pdf417_row_dropped,
    ),
    Mutation(
        name="miskeyed_subset_cache",
        requirement="DT-105",
        check="renderspec_identifiers_are_content_derived",
        expect="smaller character set keeps",
        module=fonts.Sfnt,
        attribute="subset",
        breakage=_subset_cache_miskeyed,
    ),
)


def _check(name: str) -> Callable[[], Result]:
    """The conformance case one mutation names."""

    case = getattr(renderer_cases, name, None)
    if case is None:
        raise SystemExit(f"the case {name!r} is not in renderer_cases")
    return case


def run(mutations: Sequence[Mutation] = MUTATIONS) -> list[Outcome]:
    """Run every mutation: the case must pass, then fail and say why."""

    outcomes: list[Outcome] = []
    for mutation in mutations:
        case = _check(mutation.check)
        passed, detail = case()
        if not passed:
            outcomes.append(Outcome(mutation, False, f"the unbroken case already fails: {detail}"))
            continue
        with _patched(mutation.module, mutation.attribute, mutation.breakage):
            passed, detail = case()
        if passed:
            outcomes.append(Outcome(mutation, False, f"the case still passes: {detail}"))
        elif mutation.expect not in detail:
            outcomes.append(
                Outcome(mutation, False, f"the case failed without naming it: {detail}")
            )
        else:
            outcomes.append(Outcome(mutation, True, detail))
    return outcomes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--filter", default="", help="only mutations whose name contains this text")
    args = parser.parse_args(argv)

    chosen = tuple(mutation for mutation in MUTATIONS if args.filter in mutation.name)
    if not chosen:
        print(f"no mutation matches {args.filter!r}", file=sys.stderr)
        return 2

    outcomes = run(chosen)
    for outcome in outcomes:
        mutation = outcome.mutation
        status = "PASS" if outcome.caught else "FAIL"
        print(
            f"{status}  {mutation.name:21} {mutation.requirement:7} "
            f"{mutation.check:38} {outcome.detail}"
        )

    uncaught = [outcome for outcome in outcomes if not outcome.caught]
    caught = len(outcomes) - len(uncaught)
    print(f"\n{caught}/{len(outcomes)} breakages were caught by their cases.")
    return 1 if uncaught else 0


if __name__ == "__main__":
    raise SystemExit(main())
