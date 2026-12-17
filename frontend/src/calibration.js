/**
 * CalibrationSpec document readers for the calibration wizard (CalibrationSpec
 * §6 and API Spec §8.5).
 *
 * Every field the wizard reads comes from the published CalibrationSpec schema.
 * The wizard refuses a value the schema or CalibrationSpec §9.3 would reject
 * before it sends a document, and reports values outside the §9.6 recommended
 * ranges as warnings that do not block storing the profile.
 */

import { STOCK_PAGE_FORMATS } from "./editor/document.js";

/** CalibrationSpec §6.2: the connection values `printer.connection` may state. */
export const CALIBRATION_CONNECTIONS = [
  "cups",
  "ipp",
  "usb",
  "network",
  "serial",
  "other",
];

/** CalibrationSpec §6.3: the page formats `target.page_format` may state. */
export const CALIBRATION_TARGET_FORMATS = STOCK_PAGE_FORMATS;

/** CalibrationSpec §6.5: the coordinate spaces `scope` may state. */
export const CALIBRATION_SCOPES = ["page", "label"];

/** CalibrationSpec §6.1: the methods `metadata.calibration_method` may state. */
export const CALIBRATION_METHODS = ["manual", "wizard", "measured", "factory"];

/** The producer name the CalibrationSpec examples give wizard-made profiles. */
export const CALIBRATION_WIZARD_ACTOR = "openlabelserver-calibration-wizard";

function trimmed(raw) {
  return String(raw ?? "").trim();
}

/**
 * One numeric field: `{ value }` for a finite number, `{ value: undefined }`
 * for a blank optional field, or `{ note }` naming the CalibrationSpec rule.
 */
function readNumber(say, raw, { optional = false, exclusiveMinimum, section } = {}) {
  const text = trimmed(raw);
  if (text === "") {
    if (optional) {
      return { value: undefined };
    }
    return { note: `The ${say} must be a number.` };
  }
  const value = Number(text);
  if (!Number.isFinite(value)) {
    return { note: `The ${say} must be a number.` };
  }
  if (exclusiveMinimum !== undefined && value <= exclusiveMinimum) {
    return {
      note: `CalibrationSpec requires the ${say} to be above ${exclusiveMinimum} (§${section}).`,
    };
  }
  return { value };
}

/**
 * CalibrationSpec §6.1: the profile metadata from the form.
 *
 * A replacement keeps the stored id and the `created_at` and `updated_at`
 * timestamps from `priorMetadata`, because the form does not edit them. Optional
 * text left empty is left out of the document.
 */
export function readCalibrationMetadata(values, priorMetadata = null) {
  const id = trimmed(priorMetadata?.id ?? values?.id);
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) {
    return {
      note: "CalibrationSpec requires an id of letters, numbers, underscores and hyphens (§6.1).",
    };
  }
  const name = trimmed(values?.name);
  if (!name) {
    return { note: "CalibrationSpec requires a name for every profile (§6.1)." };
  }
  const metadata = { id, name };
  const description = String(values?.description ?? "");
  if (description) {
    metadata.description = description;
  }
  const tags = String(values?.tags ?? "")
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);
  if (tags.length > 0) {
    metadata.tags = tags;
  }
  const calibratedBy = trimmed(values?.calibrated_by);
  if (calibratedBy) {
    metadata.calibrated_by = calibratedBy;
  }
  const method = trimmed(values?.method);
  if (method) {
    if (!CALIBRATION_METHODS.includes(method)) {
      return {
        note: `CalibrationSpec holds calibration_method as one of ${CALIBRATION_METHODS.join(", ")} (§6.1).`,
      };
    }
    metadata.calibration_method = method;
  }
  for (const stamp of ["created_at", "updated_at"]) {
    if (priorMetadata?.[stamp] !== undefined) {
      metadata[stamp] = priorMetadata[stamp];
    }
  }
  return { metadata };
}

/** CalibrationSpec §6.2: the logical printer identity the profile corrects. */
export function readCalibrationPrinter(values) {
  const identifier = trimmed(values?.printer_identifier);
  if (!/^[a-zA-Z0-9_.:-]+$/.test(identifier)) {
    return {
      note: "CalibrationSpec requires a printer identifier of letters, numbers, underscores, dots, colons and hyphens (§6.2).",
    };
  }
  const printer = { identifier };
  const make = trimmed(values?.printer_make);
  if (make) {
    printer.make = make;
  }
  const model = trimmed(values?.printer_model);
  if (model) {
    printer.model = model;
  }
  const connection = trimmed(values?.printer_connection);
  if (connection) {
    if (!CALIBRATION_CONNECTIONS.includes(connection)) {
      return {
        note: `CalibrationSpec holds connection as one of ${CALIBRATION_CONNECTIONS.join(", ")} (§6.2).`,
      };
    }
    printer.connection = connection;
  }
  const driver = trimmed(values?.printer_driver);
  if (driver) {
    printer.driver = driver;
  }
  return { printer };
}

/**
 * CalibrationSpec §6.3: the optional media or stock target. An absent or empty
 * target is left out of the document, so the profile applies to every job on
 * the printer.
 */
export function readCalibrationTarget(values) {
  const target = {};
  const stockId = trimmed(values?.target_stock_id);
  if (stockId) {
    if (!/^[a-zA-Z0-9_-]+$/.test(stockId)) {
      return {
        note: "CalibrationSpec holds target.stock_id as letters, numbers, underscores and hyphens (§6.3).",
      };
    }
    target.stock_id = stockId;
  }
  const format = trimmed(values?.target_page_format);
  if (format) {
    if (!CALIBRATION_TARGET_FORMATS.includes(format)) {
      return {
        note: `CalibrationSpec holds target.page_format as one of ${CALIBRATION_TARGET_FORMATS.join(", ")} (§6.3).`,
      };
    }
    target.page_format = format;
  }
  const mediaType = trimmed(values?.target_media_type);
  if (mediaType) {
    target.media_type = mediaType;
  }
  return { target: Object.keys(target).length > 0 ? target : undefined };
}

/**
 * CalibrationSpec §6.4 and §6.5: the compensating transform and coordinate space.
 *
 * Scale is either uniform or separate x and y values, never both (§9.3), so the
 * form uses a mode. Values outside the §9.6 recommended ranges return warnings
 * but are still valid transforms.
 */
export function readCalibrationTransform(values) {
  const scope = trimmed(values?.scope) || "page";
  if (!CALIBRATION_SCOPES.includes(scope)) {
    return {
      note: `CalibrationSpec holds scope as one of ${CALIBRATION_SCOPES.join(", ")} (§6.5).`,
    };
  }
  const transform = {};

  const offset = {};
  const offsetX = readNumber("offset x", values?.offset_x, {
    optional: true,
    section: "6.4.1",
  });
  if (offsetX.note) {
    return offsetX;
  }
  if (offsetX.value !== undefined) {
    offset.x = offsetX.value;
  }
  const offsetY = readNumber("offset y", values?.offset_y, {
    optional: true,
    section: "6.4.1",
  });
  if (offsetY.note) {
    return offsetY;
  }
  if (offsetY.value !== undefined) {
    offset.y = offsetY.value;
  }
  if (Object.keys(offset).length > 0) {
    transform.offset = offset;
  }

  const scaleMode = trimmed(values?.scale_mode);
  if (scaleMode === "uniform") {
    const uniform = readNumber("uniform scale", values?.scale_uniform, {
      exclusiveMinimum: 0,
      section: "6.4.2",
    });
    if (uniform.note) {
      return uniform;
    }
    transform.scale = { uniform: uniform.value };
  } else if (scaleMode === "separate") {
    const x = readNumber("horizontal scale", values?.scale_x, {
      exclusiveMinimum: 0,
      section: "6.4.2",
    });
    if (x.note) {
      return x;
    }
    const y = readNumber("vertical scale", values?.scale_y, {
      exclusiveMinimum: 0,
      section: "6.4.2",
    });
    if (y.note) {
      return y;
    }
    transform.scale = { x: x.value, y: y.value };
  } else if (scaleMode) {
    return {
      note: "CalibrationSpec holds scale as uniform or separate x and y (§6.4.2).",
    };
  }

  const rotation = {};
  const angle = readNumber("rotation angle", values?.rotation_angle, {
    optional: true,
    section: "6.4.3",
  });
  if (angle.note) {
    return angle;
  }
  if (angle.value !== undefined) {
    rotation.angle = angle.value;
  }
  const origin = {};
  const originX = readNumber("rotation origin x", values?.origin_x, {
    optional: true,
    section: "6.4.3",
  });
  if (originX.note) {
    return originX;
  }
  if (originX.value !== undefined) {
    origin.x = originX.value;
  }
  const originY = readNumber("rotation origin y", values?.origin_y, {
    optional: true,
    section: "6.4.3",
  });
  if (originY.note) {
    return originY;
  }
  if (originY.value !== undefined) {
    origin.y = originY.value;
  }
  if (Object.keys(origin).length > 0) {
    rotation.origin = origin;
  }
  if (Object.keys(rotation).length > 0) {
    transform.rotation = rotation;
  }

  // CalibrationSpec §9.6: outside these ranges SHOULD generate warnings but MUST
  // NOT alone cause conformance failure.
  const warnings = [];
  if (offset.x !== undefined && Math.abs(offset.x) > 50) {
    warnings.push(
      `Offset x (${offset.x} mm) is outside the recommended range of -50 to 50 mm (§9.6).`,
    );
  }
  if (offset.y !== undefined && Math.abs(offset.y) > 50) {
    warnings.push(
      `Offset y (${offset.y} mm) is outside the recommended range of -50 to 50 mm (§9.6).`,
    );
  }
  const scaleValues =
    transform.scale?.uniform !== undefined
      ? [["Uniform scale", transform.scale.uniform]]
      : [
          ["Horizontal scale", transform.scale?.x],
          ["Vertical scale", transform.scale?.y],
        ];
  for (const [say, value] of scaleValues) {
    if (value !== undefined && (value < 0.95 || value > 1.05)) {
      warnings.push(
        `${say} (${value}) is outside the recommended range of 0.95 to 1.05 (§9.6).`,
      );
    }
  }
  if (rotation.angle !== undefined && Math.abs(rotation.angle) > 5) {
    warnings.push(
      `Rotation angle (${rotation.angle}°) is outside the recommended range of -5 to 5° (§9.6).`,
    );
  }
  return { transform, scope, warnings };
}

/**
 * The CalibrationSpec document the wizard states (CalibrationSpec §5 and §6).
 *
 * Answers `{ document, warnings }`, or `{ note }` naming the value the schema or
 * CalibrationSpec validation rule would reject. A replacement passes the stored
 * metadata as `priorMetadata` to keep its id and timestamps.
 */
export function readCalibration(values, priorMetadata = null) {
  const metadata = readCalibrationMetadata(values, priorMetadata);
  if (metadata.note) {
    return metadata;
  }
  const printer = readCalibrationPrinter(values);
  if (printer.note) {
    return printer;
  }
  const target = readCalibrationTarget(values);
  if (target.note) {
    return target;
  }
  const correction = readCalibrationTransform(values);
  if (correction.note) {
    return correction;
  }
  const document = {
    calibrationspec: "1.0",
    metadata: metadata.metadata,
    printer: printer.printer,
  };
  if (target.target) {
    document.target = target.target;
  }
  document.transform = correction.transform;
  document.scope = correction.scope;
  document.enabled = values?.enabled !== false;
  return { document, warnings: correction.warnings };
}

/** The CalibrationSpec document a replacement states for one stored profile (API §8.5). */
export function readCalibrationReplace(values, profile) {
  const metadata = profile?.document?.metadata ?? {};
  return readCalibration(values, {
    ...metadata,
    id: profile?.id ?? metadata.id ?? "",
  });
}

/**
 * The metadata patch a change states, as OpenAPI's `CalibrationPatch` publishes
 * it: `name`, `description` and `enabled`, and only the fields the writer
 * changed, because the operation leaves a field its body omits alone.
 */
export function readCalibrationChange(values, document = {}) {
  const name = trimmed(values?.name);
  if (!name) {
    return { note: "CalibrationSpec requires a name for every profile (§6.1)." };
  }
  const patch = {};
  if (name !== (document?.metadata?.name ?? "")) {
    patch.name = name;
  }
  const description = String(values?.description ?? "");
  if (description !== (document?.metadata?.description ?? "")) {
    patch.description = description;
  }
  const enabled = Boolean(values?.enabled);
  if (enabled !== (document?.enabled !== false)) {
    patch.enabled = enabled;
  }
  return { patch };
}
