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

## 7. Building a record and suggesting a CalibrationSpec profile

The helper [tests/conformance/ph_helper.py](../../tests/conformance/ph_helper.py) turns raw readings into a validated record and suggests a CalibrationSpec profile from the calibration-before medians. It validates the record and the suggested profile against their published schemas, rejects non-finite values, wrong sample counts, wrong feed label order and a fixture digest that does not match the published fixture.

The raw readings use the same fields as the record, with the raw `samples` in `registration`, `feed` and `calibration` and without the derived `median`, `y_spread_mm` or `results` values. The helper computes those values from the samples; it also ignores them if they are present in the input. When `fixture` is omitted, it uses `ph_registration_fixture` and the SHA-256 digest of [examples/registration_fixture.json](examples/registration_fixture.json). When `recorded_at` is omitted, it uses the current UTC time.

```bash
python3 tests/conformance/ph_helper.py raw_readings.json \
  --record ph_measurement_record.json \
  --profile suggested_calibration.json
```

The record goes to stdout unless `--record PATH` names a file. `--profile PATH` also writes the suggested CalibrationSpec profile. `--profile-id`, `--profile-name`, `--printer-identifier`, `--calibrated-by` and `--scope` override the defaults. The default profile id comes from `calibration.profile.id` and the default printer identifier comes from `hardware.printer_identifier`, then `hardware.printer`. A printer identifier with characters outside the CalibrationSpec pattern needs `--printer-identifier`.

The suggested profile corrects the measured error in `calibration.before.median`, which is the before-calibration set `PH-105` uses:

- `transform.offset.x = -x_offset_mm` and `transform.offset.y = -y_offset_mm` (CalibrationSpec §6.4.1: the correction is the inverse of the measured error).
- `transform.scale.x = 100.0 / horizontal_length_mm` and `transform.scale.y = 100.0 / vertical_length_mm` (the inverse of the measured length ratio over the nominal `100.0` mm arm).
- `transform.rotation.angle = -skew_deg` (the inverse of the measured clockwise skew).

The profile has `metadata.calibration_method: "measured"`, `metadata.calibrated_by: "openlabelserver-ph-helper"` by default, `scope: "page"` by default and `enabled: true`. It does not set a `target`, so it applies to the identified printer at CalibrationSpec §8 precedence level 3 unless a target is added. The suggestion is a starting correction, not proof of conformance: apply it, print a new after-calibration set and use `PH-105` to verify the residual error.
