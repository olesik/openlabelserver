# PH Physical Print Measurement Procedure and Record Format

This document is the published measurement procedure and record format for the physical print requirements `PH-101` to `PH-105` of [ConformanceSpec v1.0](specification.md), Section 13.2.

The requirement text and pass/fail limits remain authoritative in [specification.md](specification.md). This document adds the steps, the definitions of the measured values and the format of the record a test operator fills in. It adds no new requirement.

## 1. Equipment and material

1. The published registration fixture: [examples/registration_fixture.json](examples/registration_fixture.json). It is a RenderSpec document on a 100.0 x 150.0 mm page with:
   - a full-label border whose outer stroke edge meets the page edge;
   - a horizontal crosshair from `(0.0, 75.0)` to `(100.0, 75.0)` mm;
   - a vertical crosshair from `(50.0, 25.0)` to `(50.0, 125.0)` mm.
2. The implementation under test, to render the fixture to PDF or PostScript.
3. The printer and the stock under test.
4. A measuring device that can read length and angle with an accuracy of `0.1` mm or better. Record the device and its accuracy in `hardware.measuring_device` and `hardware.accuracy_mm`.
5. The stock's declared conditioning time, or the printer media instructions when the stock declares none.

## 2. Printing the samples

1. Render the fixture with the implementation under test. Compute the SHA-256 digest of `registration_fixture.json` and record it in `fixture.sha256`.
2. Print at `100%` scale (1:1). Turn off printer-driver scaling and fit-to-page. Use the stock and media under test and record them.
3. Let the printed output condition before measuring, as the media requires. Record the conditioning step and time in `conditioning`.
4. Use these print sets:
   - **Baseline set**: five printed copies of the fixture under the same conditions. Use this set for `PH-101`, `PH-102`, `PH-103`, and as the before-calibration set for `PH-105`.
   - **Feed set**: ten consecutive labels printed in one run with the fixture. Use this set for `PH-104`.
   - **After-calibration set**: after applying the selected calibration profile, print five new copies of the fixture under the same conditions. Use this set for `PH-105`.

If the baseline set cannot serve as the before-calibration set, print and measure a separate before-calibration set of five copies.

## 3. Measurement definitions

Measure from the top and left edges of the printed label or media. The nominal geometry is:

| Feature | Nominal position or length |
| :--- | :--- |
| Page top-left | `(0.0, 0.0)` mm |
| Vertical crosshair X | `50.0` mm from the left edge |
| Horizontal crosshair Y | `75.0` mm from the top edge |
| Crosshair crossing | `(50.0, 75.0)` mm |
| Horizontal arm length | `100.0` mm |
| Vertical arm length | `100.0` mm |
| Border outer edge | page edge on all four sides |

For each measured copy, record these values:

| Record field | Definition |
| :--- | :--- |
| `x_offset_mm` | Measured X of the vertical crosshair centreline minus `50.0` mm. |
| `y_offset_mm` | Measured Y of the horizontal crosshair centreline minus `75.0` mm. |
| `horizontal_length_mm` | Measured length of the horizontal crosshair arm between its outer ends (nominal `100.0` mm). |
| `vertical_length_mm` | Measured length of the vertical crosshair arm between its outer ends (nominal `100.0` mm). |
| `skew_deg` | Angle of the horizontal crosshair arm relative to the top media edge, in degrees. Positive is clockwise (toward positive Y). |

For each of the ten labels in the feed set, record:

| Record field | Definition |
| :--- | :--- |
| `label` | Label number from `1` to `10` in print order. |
| `y_position_mm` | Measured Y of the horizontal crosshair centreline from the top edge of that label. |

Use millimetres for lengths and degrees for angles. Compute derived values from the unrounded measurements.

## 4. Calculations

- **Median**: sort the five sample values and take the third value.
- **Scale error**: for each axis,
  - `horizontal_scale_error_pct = (median_horizontal_length_mm - 100.0) / 100.0 * 100`
  - `vertical_scale_error_pct = (median_vertical_length_mm - 100.0) / 100.0 * 100`
- **Feed spread**: `y_spread_mm = max(y_position_mm) - min(y_position_mm)` over the ten feed labels.

Record the median of each sample field for the baseline set and for both the before and after sets. Record the ten feed positions and the spread.

## 5. Requirements and pass/fail limits

| ID | Five-sample median used | Published pass/fail limit |
| :--- | :--- | :--- |
| `PH-101` | `x_offset_mm`, `y_offset_mm` | Pass when `|median x_offset_mm| <= 0.5` mm and `|median y_offset_mm| <= 0.5` mm. |
| `PH-102` | `horizontal_scale_error_pct`, `vertical_scale_error_pct` | Pass when `|median horizontal_scale_error_pct| <= 0.5%` and `|median vertical_scale_error_pct| <= 0.5%` over the nominal `100.0` mm target. |
| `PH-103` | `skew_deg` | Pass when `|median skew_deg| <= 0.2` degrees. |
| `PH-104` | None. Use the ten-label feed spread. | Pass when `y_spread_mm <= 0.3` mm across ten consecutive labels. |
| `PH-105` | Before- and after-calibration `x_offset_mm`, `y_offset_mm` | Pass when the after-calibration `|median x_offset_mm| <= 0.5` mm and `|median y_offset_mm| <= 0.5` mm. Record the before values for comparison. |

The limits in this table reproduce Section 13.2 of ConformanceSpec v1.0. If this table and the specification differ, the specification wins and the difference must be fixed through the RFC process.

## 6. Record format

The record is a JSON document described by [ph_measurement_schema.json](ph_measurement_schema.json). A worked example is [examples/ph_measurement_record.json](examples/ph_measurement_record.json).

Top-level fields:

| Field | Meaning |
| :--- | :--- |
| `conformance` | ConformanceSpec version, `"1.0"`. |
| `recorded_at` | UTC timestamp in ISO 8601 form, for example `2026-12-18T12:00:00Z`. |
| `implementation` | `name` and `version` of the implementation under test. |
| `fixture` | `id` (`"ph_registration_fixture"`) and the `sha256` digest of the fixture file. |
| `hardware` | `printer`, optional `printer_identifier`, `stock`, `media`, `measuring_device`, and `accuracy_mm` (maximum `0.1`). |
| `conditioning` | The conditioning step and time applied before measurement. |
| `registration` | The five baseline samples and their medians. |
| `feed` | The ten feed labels, their `y_position_mm` values, and `y_spread_mm`. |
| `calibration` | The calibration profile (`id`, optional `path` and `sha256`), the five before samples and medians, and the five after samples and medians. |
| `results` | One entry per requirement `PH-101` to `PH-105`, each with `status`, `limit`, and `measured`. |

Each `results` entry holds:

- `status`: `"pass"` or `"fail"`, decided by the published limit.
- `limit`: the published limit, recorded with the fixed values the schema requires.
- `measured`: the computed values the decision uses.

The `measured` values must agree with the calculated medians and spread from the samples. A record is complete only when:

1. It validates against [ph_measurement_schema.json](ph_measurement_schema.json).
2. Every stored median, scale error, and feed spread equals the value calculated from its samples.
3. Every `results` entry copies the matching calculated values and its `status` agrees with the published limit.
