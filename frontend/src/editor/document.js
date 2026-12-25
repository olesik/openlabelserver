/**
 * The RenderSpec document as the editor walks and edits it (RenderSpec §4–§9).
 *
 * The editor carries no layout of its own. It reads the layers and objects the
 * document holds, and offers the properties RenderSpec publishes for each object
 * type, so a change is a change to the document the server validates and renders.
 */

// RenderSpec §8.1: every RenderObject carries these, whatever its type.
const COMMON_FIELDS = [
  { name: "x", label: "X (mm)", kind: "number" },
  { name: "y", label: "Y (mm)", kind: "number" },
  { name: "rotation", label: "Rotation (degrees)", kind: "number" },
  { name: "scale_x", label: "Scale X", kind: "number" },
  { name: "scale_y", label: "Scale Y", kind: "number" },
  { name: "opacity", label: "Opacity", kind: "number", minimum: 0, maximum: 1 },
  { name: "visible", label: "Visible", kind: "boolean" },
];

// RenderSpec §8.2: the type-specific properties this screen edits. The `points`
// list of a `polyline` or a `polygon` is read from `x,y` pairs separated by spaces,
// in the Add form and in the panel alike. A `group` is edited through its children.
// The `transforms` list §9.1 publishes has its own editor, which the panel shows
// under these fields. The document's `assets` registry is edited in the Assets
// section (§7.2), and its `fonts` registry in the Fonts section (§7.1).
//
// A field of kind `asset` holds the id of an asset the document registers (§8.3),
// which the Add form offers as a choice of the ids its registry names.
//
// `required` marks a property the RenderSpec schema names in this type's
// `required` list, so the panel keeps its value when the field is cleared.
//
// `minimum`, `exclusiveMinimum` and `maximum` carry the numeric bounds the
// RenderSpec schema puts on the property (§8.1, §8.2), so `readFieldNumber()`
// can refuse a value the schema rejects and the panel keeps the stored one.
const TYPE_FIELDS = {
  text: [
    { name: "content", label: "Content", kind: "text", required: true },
    { name: "font_family", label: "Font family", kind: "text" },
    { name: "font_size", label: "Font size (pt)", kind: "number", exclusiveMinimum: 0 },
    { name: "font_weight", label: "Font weight", kind: "text" },
    { name: "font_style", label: "Font style", kind: "text" },
    { name: "color", label: "Colour", kind: "text" },
    { name: "width", label: "Width (mm)", kind: "number", exclusiveMinimum: 0 },
    { name: "height", label: "Height (mm)", kind: "number", exclusiveMinimum: 0 },
    {
      name: "align",
      label: "Align",
      kind: "select",
      options: ["left", "center", "right", "justify"],
    },
    {
      name: "valign",
      label: "Vertical align",
      kind: "select",
      options: ["top", "middle", "bottom"],
    },
    { name: "wrap", label: "Wrap", kind: "boolean" },
    { name: "line_spacing", label: "Line spacing", kind: "number", minimum: 0.5 },
  ],
  rect: [
    { name: "width", label: "Width (mm)", kind: "number", required: true, minimum: 0 },
    { name: "height", label: "Height (mm)", kind: "number", required: true, minimum: 0 },
    { name: "fill_color", label: "Fill colour", kind: "text" },
    { name: "stroke_color", label: "Stroke colour", kind: "text" },
    { name: "stroke_width", label: "Stroke width (mm)", kind: "number", minimum: 0 },
    { name: "rx", label: "Corner radius X (mm)", kind: "number", minimum: 0 },
    { name: "ry", label: "Corner radius Y (mm)", kind: "number", minimum: 0 },
  ],
  circle: [
    { name: "r", label: "Radius (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    { name: "fill_color", label: "Fill colour", kind: "text" },
    { name: "stroke_color", label: "Stroke colour", kind: "text" },
    { name: "stroke_width", label: "Stroke width (mm)", kind: "number", minimum: 0 },
  ],
  ellipse: [
    { name: "rx", label: "Radius X (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    { name: "ry", label: "Radius Y (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    { name: "fill_color", label: "Fill colour", kind: "text" },
    { name: "stroke_color", label: "Stroke colour", kind: "text" },
    { name: "stroke_width", label: "Stroke width (mm)", kind: "number", minimum: 0 },
  ],
  line: [
    { name: "x2", label: "End X (mm)", kind: "number", required: true },
    { name: "y2", label: "End Y (mm)", kind: "number", required: true },
    { name: "stroke_color", label: "Stroke colour", kind: "text" },
    { name: "stroke_width", label: "Stroke width (mm)", kind: "number", exclusiveMinimum: 0 },
  ],
  // §8.2.6 and §8.2.7 hold the shape's `points` as a list of two-number pairs, and
  // the schema requires at least two for a `polyline` and three for a `polygon`, so
  // the Add form and the panel read that list from `x,y` pairs separated by spaces.
  polyline: [
    {
      name: "points",
      label: "Points, as x,y pairs separated by spaces",
      kind: "points",
      required: true,
      minItems: 2,
    },
    { name: "stroke_color", label: "Stroke colour", kind: "text" },
    { name: "stroke_width", label: "Stroke width (mm)", kind: "number", exclusiveMinimum: 0 },
  ],
  polygon: [
    {
      name: "points",
      label: "Points, as x,y pairs separated by spaces",
      kind: "points",
      required: true,
      minItems: 3,
    },
    { name: "fill_color", label: "Fill colour", kind: "text" },
    { name: "stroke_color", label: "Stroke colour", kind: "text" },
    { name: "stroke_width", label: "Stroke width (mm)", kind: "number", minimum: 0 },
  ],
  path: [
    { name: "d", label: "Path commands", kind: "text", required: true },
    { name: "fill_color", label: "Fill colour", kind: "text" },
    { name: "stroke_color", label: "Stroke colour", kind: "text" },
    { name: "stroke_width", label: "Stroke width (mm)", kind: "number", minimum: 0 },
  ],
  image: [
    { name: "asset_id", label: "Asset ID", kind: "asset", required: true },
    { name: "width", label: "Width (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    { name: "height", label: "Height (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    { name: "preserve_aspect_ratio", label: "Keep the aspect ratio", kind: "boolean" },
  ],
  barcode: [
    { name: "content", label: "Content", kind: "text", required: true },
    {
      name: "symbology",
      label: "Symbology",
      kind: "select",
      required: true,
      options: [
        "code128",
        "code39",
        "ean13",
        "ean8",
        "upca",
        "upce",
        "itf",
        "codabar",
        "pdf417",
      ],
    },
    { name: "width", label: "Width (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    { name: "height", label: "Height (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    { name: "draw_text", label: "Draw the caption", kind: "boolean" },
    { name: "color", label: "Bar colour", kind: "text" },
    { name: "background_color", label: "Background colour", kind: "text" },
    { name: "caption_font_family", label: "Caption font family", kind: "text" },
    { name: "caption_font_size", label: "Caption font size (pt)", kind: "number", exclusiveMinimum: 0 },
    { name: "caption_gap", label: "Caption gap (mm)", kind: "number", minimum: 0 },
  ],
  qrcode: [
    { name: "content", label: "Content", kind: "text", required: true },
    { name: "size", label: "Size (mm)", kind: "number", required: true, exclusiveMinimum: 0 },
    {
      name: "error_correction",
      label: "Error correction",
      kind: "select",
      options: ["L", "M", "Q", "H"],
    },
    { name: "color", label: "Colour", kind: "text" },
    { name: "background_color", label: "Background colour", kind: "text" },
  ],
  group: [],
};

/**
 * The properties the panel offers for one object type: the §8.1 common ones, then
 * the §8.2 ones that type publishes. A type the specification does not publish
 * keeps only the common properties.
 *
 * A `transforms` list is not one of them: §9.1 holds it as an array of operations,
 * which the panel edits as a list of its own beside these fields.
 *
 * A `points` list (§8.2.6, §8.2.7) has its field here: the panel shows it as the
 * `x,y` pairs it stores and writes the list back.
 */
export function fieldsFor(type) {
  return [...COMMON_FIELDS, ...(TYPE_FIELDS[type] ?? [])];
}

/**
 * The properties RenderSpec requires of one type (§8.2), which the Add form
 * must fill before an object of that type joins the document.
 */
export function requiredFieldsFor(type) {
  return fieldsFor(type).filter((field) => field.required);
}

/**
 * The point list a `points` field holds, read from the text the form names: pairs
 * of numbers separated by spaces, each pair written `x,y` (`"0,0 10,0 10,5"`
 * becomes `[[0, 0], [10, 0], [10, 5]]`).
 *
 * RenderSpec holds `points` as an array of two-number pairs, so text that does not
 * give a number pair for every point answers null rather than a value the server
 * would reject.
 */
export function pointsOf(text) {
  if (typeof text !== "string" || text.trim() === "") {
    return null;
  }
  const points = [];
  for (const pair of text.trim().split(/\s+/)) {
    const values = pair.split(",");
    if (values.length !== 2) {
      return null;
    }
    const point = values.map((value) => (value.trim() === "" ? NaN : Number(value)));
    if (point.some((value) => !Number.isFinite(value))) {
      return null;
    }
    points.push(point);
  }
  return points;
}

/**
 * A `points` list as the panel shows it: each pair written `x,y`, separated by
 * spaces, the same text the Add form reads. A value that is not a list of pairs
 * answers an empty string.
 */
export function pointsText(points) {
  if (!Array.isArray(points)) {
    return "";
  }
  return points
    .filter((point) => Array.isArray(point))
    .map((point) => point.join(","))
    .join(" ");
}

/**
 * Read the text a `points` field holds, with the least number of points the
 * schema names for the type: two for a `polyline` (§8.2.6) and three for a
 * `polygon` (§8.2.7).
 *
 * Answers the list to write into the document, or the note that says why the text
 * is refused, so a change cannot make a document the server must reject.
 */
export function readPoints(field, text, type) {
  const points = pointsOf(text);
  if (!points) {
    return {
      note: "Points must be x,y number pairs separated by spaces, such as 0,0 10,0 10,5.",
    };
  }
  if (field.minItems && points.length < field.minItems) {
    return { note: `RenderSpec requires ${field.minItems} points for a ${type} object.` };
  }
  return { points };
}

/**
 * RenderSpec §9.1: the operations an object's `transforms` list may hold.
 *
 * Each entry is one operation, applied after the object's own rotation and scale
 * and in the order the list gives. A `translate` and a `scale` name both of their
 * numbers, a `rotate` names its angle and turns about `(cx, cy)` when it names one,
 * and a `matrix` is the six numbers `[a, b, c, d, e, f]` the schema requires of it.
 */
export const TRANSFORM_TYPES = ["translate", "scale", "rotate", "matrix"];

// The numbers each §9.1 operation publishes, with the ones the schema requires.
// A `matrix` starts at the identity, which changes nothing, so the form makes an
// entry at once and the writer changes the numbers that place the object.
const TRANSFORM_FIELDS = {
  translate: [
    { name: "x", label: "X (mm)", required: true },
    { name: "y", label: "Y (mm)", required: true },
  ],
  scale: [
    { name: "sx", label: "Scale X", required: true },
    { name: "sy", label: "Scale Y", required: true },
  ],
  rotate: [
    { name: "angle", label: "Angle (degrees clockwise)", required: true },
    { name: "cx", label: "Centre X (mm), or empty for the origin" },
    { name: "cy", label: "Centre Y (mm), or empty for the origin" },
  ],
  matrix: [
    { name: "a", label: "a", required: true, value: "1" },
    { name: "b", label: "b", required: true, value: "0" },
    { name: "c", label: "c", required: true, value: "0" },
    { name: "d", label: "d", required: true, value: "1" },
    { name: "e", label: "e", required: true, value: "0" },
    { name: "f", label: "f", required: true, value: "0" },
  ],
};

/** The numbers one §9.1 operation names, for the form that makes an entry of it. */
export function transformFieldsFor(type) {
  return TRANSFORM_FIELDS[type] ?? [];
}

/**
 * The `transforms` entry one operation type and the typed values make, or the note
 * that says which value the schema would reject.
 *
 * RenderSpec §9.1 requires both numbers of a `translate` and of a `scale`, the
 * `angle` of a `rotate` and exactly six numbers of a `matrix`, so an entry is made
 * only from values the schema accepts for its type. A `rotate` centre is optional:
 * one the writer leaves out turns about the current origin, as the section says.
 */
export function readTransform(type, values) {
  if (!TRANSFORM_TYPES.includes(type)) {
    return { note: `RenderSpec publishes no ${type} transform operation.` };
  }
  const numbers = {};
  for (const field of transformFieldsFor(type)) {
    const raw = values?.[field.name];
    if (raw === "" || raw === undefined || raw === null) {
      if (field.required) {
        return { note: `RenderSpec requires ${field.name} for a ${type} transform.` };
      }
      continue;
    }
    const value = Number(raw);
    if (!Number.isFinite(value)) {
      return { note: `A ${type} transform needs ${field.name} as a number.` };
    }
    numbers[field.name] = value;
  }
  if (type === "matrix") {
    // §9.1 holds a matrix as its six numbers, in the order the section writes them.
    return { operation: { type, matrix: ["a", "b", "c", "d", "e", "f"].map((name) => numbers[name]) } };
  }
  return { operation: { type, ...numbers } };
}

/** One `transforms` entry as the line the panel lists it on. */
export function describeTransform(operation) {
  const say = (name) => {
    const value = operation?.[name];
    return typeof value === "number" && Number.isFinite(value) ? value : 0;
  };
  switch (operation?.type) {
    case "translate":
      return `translate by ${say("x")}, ${say("y")} mm`;
    case "scale":
      return `scale by ${say("sx")} × ${say("sy")}`;
    case "rotate": {
      const angle = say("angle");
      if (operation.cx === undefined && operation.cy === undefined) {
        return `rotate ${angle}° about the origin`;
      }
      return `rotate ${angle}° about ${say("cx")}, ${say("cy")} mm`;
    }
    case "matrix": {
      const values = Array.isArray(operation.matrix) ? operation.matrix : [];
      return `matrix ${values.join(" ")}`;
    }
    default:
      return String(operation?.type ?? "transform");
  }
}

/**
 * The types RenderSpec publishes, which the Add form can make.
 *
 * `addTypesFor()` answers the ones a document offers, because an `image` needs an
 * asset the document registers. A `group` carries `objects` (§8.2.12), so the form
 * makes it with no child: `addTargetsOf()` names the group as a place a later
 * object joins, and that is how its children are written.
 */
export const ADD_TYPES = [
  "text",
  "rect",
  "circle",
  "ellipse",
  "line",
  "polyline",
  "polygon",
  "path",
  "barcode",
  "qrcode",
  "image",
  "group",
];

/**
 * The types the Add form offers for one document.
 *
 * RenderSpec requires the `asset_id` of an `image` to be the id of an asset the
 * document registers (§8.2.7, §8.3). A document that registers no asset cannot
 * hold an image, so that type is offered only when the registry names an asset.
 * Then the form's asset field offers the ids the registry names as its choices, so
 * Add cannot make an image whose asset the document does not hold.
 */
export function addTypesFor(document) {
  const assets = Array.isArray(document?.assets) ? document.assets : [];
  if (assets.length > 0) {
    return [...ADD_TYPES];
  }
  return ADD_TYPES.filter((type) => type !== "image");
}

/**
 * RenderSpec §7.2: the types an entry of the document's `assets` registry states,
 * and the media types API §8.6 permits for an upload of each.
 */
export const ASSET_TYPES = ["svg", "png", "jpeg"];

const ASSET_TYPE_BY_MEDIA = {
  "image/svg+xml": "svg",
  "image/png": "png",
  "image/jpeg": "jpeg",
};

/**
 * The §7.2 registry type of a stored asset's content type, or null when the media
 * type is not one RenderSpec registers as an asset.
 *
 * API §8.6 permits an upload of a font too, which a `fonts` registry entry rather
 * than an `assets` entry names, so only the three image types become an asset.
 */
export function assetTypeOf(contentType) {
  const media = String(contentType ?? "")
    .split(";", 1)[0]
    .trim()
    .toLowerCase();
  return ASSET_TYPE_BY_MEDIA[media] ?? null;
}

/** The assets the document registers (§7.2), or an empty list when it holds none. */
export function assetsOf(document) {
  return Array.isArray(document?.assets) ? document.assets : [];
}

/**
 * One `assets` registry entry, read from the values a form names: `{ asset }` for an
 * entry RenderSpec accepts, or `{ note }` naming the value it would reject.
 *
 * §7.2 requires an `id`, a `type` of `svg`, `png` or `jpeg`, and a `source`, and
 * holds the id as unique in the registry. A `source` is an absolute HTTPS URL, a
 * local path or a base64 data-URI, so the form refuses an empty one and leaves the
 * form of the source to the writer and the server's validation.
 */
export function readAsset(values, registry = []) {
  const id = String(values?.id ?? "").trim();
  if (!id) {
    return { note: "RenderSpec requires an id for every asset (§7.2)." };
  }
  if ((registry ?? []).some((asset) => asset?.id === id)) {
    return { note: `The document already holds an asset with the id ${id}.` };
  }
  const type = String(values?.type ?? "").trim();
  if (!ASSET_TYPES.includes(type)) {
    return { note: "RenderSpec holds an asset's type as svg, png or jpeg (§7.2)." };
  }
  const source = String(values?.source ?? "").trim();
  if (!source) {
    return { note: "RenderSpec requires a source for every asset (§7.2)." };
  }
  return { asset: { id, type, source } };
}

/**
 * Add one entry to the document's `assets` registry (§7.2).
 *
 * A document that holds no `assets` list gets one, because the property is
 * optional until the first asset joins it. Answers false when there is no
 * document to change.
 */
export function addAsset(document, asset) {
  if (!document) {
    return false;
  }
  if (!Array.isArray(document.assets)) {
    document.assets = [];
  }
  document.assets.push(asset);
  return true;
}

/**
 * Remove the asset with `id` from the document's registry (§7.2).
 *
 * §11 rule 2 requires every `image` object to name an asset the registry holds, so
 * an asset an image names stays and the note says which objects use it. When the
 * last asset goes the empty list goes too, because RenderSpec holds the registry
 * as optional. Answers `{ removed: true }` when it went, or `{ note }` when the
 * document keeps it.
 */
export function removeAsset(document, id) {
  const assets = Array.isArray(document?.assets) ? document.assets : [];
  const index = assets.findIndex((asset) => asset?.id === id);
  if (index < 0) {
    return { note: `The document holds no asset with the id ${id}.` };
  }
  const users = objectsOf(document).filter(
    (entry) => entry.object?.type === "image" && entry.object.asset_id === id,
  );
  if (users.length > 0) {
    const names = users.map((entry) => entry.object.id).join(", ");
    return {
      note: `RenderSpec requires every image to name an asset the registry holds (§11 rule 2), so the editor keeps ${id}: ${names} ${users.length === 1 ? "uses" : "use"} it.`,
    };
  }
  assets.splice(index, 1);
  if (assets.length === 0) {
    delete document.assets;
  }
  return { removed: true };
}

/**
 * RenderSpec §7.1: the style and weight values a font variant publishes.
 *
 * A variant's `style` is `normal`, `italic` or `oblique`, and its `weight` is
 * `normal`, `bold` or a number string from `100` to `900`. The schema holds both
 * as strings, so the form offers those values as choices.
 */
export const FONT_STYLES = ["normal", "italic", "oblique"];
export const FONT_WEIGHTS = [
  "normal",
  "bold",
  "100",
  "200",
  "300",
  "400",
  "500",
  "600",
  "700",
  "800",
  "900",
];

/** The fonts the document registers (§7.1), or an empty list when it holds none. */
export function fontsOf(document) {
  return Array.isArray(document?.fonts) ? document.fonts : [];
}

/**
 * One font variant, read from the values a form names: `{ family, variant }` for
 * an entry RenderSpec accepts, or `{ note }` naming the value it would reject.
 *
 * §7.1 requires a `family`, a `style` of `normal`, `italic` or `oblique`, a
 * `weight` of `normal`, `bold` or `100` to `900`, and a `source` of the TTF or OTF
 * font file. The schema requires at least one variant for every family, and the
 * editor holds one variant per style and weight in a family, so a variant the
 * family already holds is refused too.
 */
export function readFontVariant(values, registry = []) {
  const family = String(values?.family ?? "").trim();
  if (!family) {
    return { note: "RenderSpec requires a family for every font (§7.1)." };
  }
  const style = String(values?.style ?? "").trim();
  if (!FONT_STYLES.includes(style)) {
    return {
      note: "RenderSpec holds a font variant's style as normal, italic or oblique (§7.1).",
    };
  }
  const weight = String(values?.weight ?? "").trim();
  if (!FONT_WEIGHTS.includes(weight)) {
    return {
      note: "RenderSpec holds a font variant's weight as normal, bold or a number from 100 to 900 (§7.1).",
    };
  }
  const source = String(values?.source ?? "").trim();
  if (!source) {
    return { note: "RenderSpec requires a source for every font variant (§7.1)." };
  }
  const entry = (registry ?? []).find((font) => font?.family === family);
  const variants = Array.isArray(entry?.variants) ? entry.variants : [];
  if (variants.some((variant) => variant?.style === style && variant?.weight === weight)) {
    return {
      note: `The font family ${family} already holds a variant with style ${style} and weight ${weight}.`,
    };
  }
  return { family, variant: { style, weight, source } };
}

/**
 * Add one variant to the document's `fonts` registry (§7.1).
 *
 * A family the registry already names gets the variant; a new family starts with
 * this one. A document that holds no `fonts` list gets one, because the property
 * is optional until the first font joins it. Answers false when there is no
 * document to change.
 */
export function addFont(document, family, variant) {
  if (!document) {
    return false;
  }
  if (!Array.isArray(document.fonts)) {
    document.fonts = [];
  }
  const entry = document.fonts.find((font) => font?.family === family);
  if (entry) {
    if (!Array.isArray(entry.variants)) {
      entry.variants = [];
    }
    entry.variants.push(variant);
    return true;
  }
  document.fonts.push({ family, variants: [variant] });
  return true;
}

/**
 * Remove the variant at `index` from the family `family` (§7.1).
 *
 * The schema requires at least one variant for every family, so removing a
 * family's last variant removes the family too, and removing the last family
 * drops `fonts`, which RenderSpec holds as optional. §11 rule 3 makes a font
 * family an object names a `SHOULD`, not a `MUST`, so the family can go even
 * when a `text` or `barcode` object names it and the renderer falls back to a
 * standard family. Answers `{ removed: true }` when it went, or `{ note }` when
 * the document keeps it.
 */
export function removeFontVariant(document, family, index) {
  const fonts = Array.isArray(document?.fonts) ? document.fonts : [];
  const entryIndex = fonts.findIndex((font) => font?.family === family);
  if (entryIndex < 0) {
    return { note: `The document registers no font family named ${family}.` };
  }
  const variants = Array.isArray(fonts[entryIndex].variants) ? fonts[entryIndex].variants : [];
  if (!Number.isInteger(index) || index < 0 || index >= variants.length) {
    return { note: `The font family ${family} holds no variant at place ${index + 1}.` };
  }
  variants.splice(index, 1);
  if (variants.length === 0) {
    fonts.splice(entryIndex, 1);
  }
  if (fonts.length === 0) {
    delete document.fonts;
  }
  return { removed: true };
}

/**
 * RenderSpec §4, §10: the document's `data` rows, each one a record of values a
 * `{{variable}}` placeholder resolves against.
 */
export function dataRowsOf(document) {
  return Array.isArray(document?.data) ? document.data : [];
}

// §10.1: substitution applies to `text.content`, `barcode.content` and
// `qrcode.content` only, and a placeholder is `{{variable_name}}` with the name
// used verbatim, exactly as `renderer/binding.py` reads it.
const CONTENT_TYPES = ["text", "barcode", "qrcode"];
const PLACEHOLDER = /\{\{([^{}]*)\}\}/g;

/**
 * The variable names the document's content refers to, in the order they first
 * appear: every `{{name}}` in the `content` of a `text`, `barcode` or `qrcode`,
 * a group's children included (§10.1).
 */
export function variablesOf(document) {
  const names = [];
  for (const entry of objectsOf(document)) {
    const object = entry?.object;
    if (!CONTENT_TYPES.includes(object?.type) || typeof object.content !== "string") {
      continue;
    }
    for (const match of object.content.matchAll(PLACEHOLDER)) {
      const name = match[1];
      if (name !== "" && !names.includes(name)) {
        names.push(name);
      }
    }
  }
  return names;
}

/**
 * The columns the Data section fills: the variables the document's content uses,
 * then any other key its rows hold, in the order first seen.
 *
 * A row can carry a key no placeholder names yet, and a CSV import can bring
 * columns the document does not use, so both are offered rather than dropped.
 */
export function dataColumnsOf(document) {
  const columns = variablesOf(document);
  for (const row of dataRowsOf(document)) {
    if (!row || typeof row !== "object") {
      continue;
    }
    for (const key of Object.keys(row)) {
      if (!columns.includes(key)) {
        columns.push(key);
      }
    }
  }
  return columns;
}

/** One data row as a line for the list and the Preview row choice. */
export function describeDataRow(row) {
  const entries = Object.entries(row ?? {});
  if (entries.length === 0) {
    return "(no values)";
  }
  return entries
    .map(([key, value]) => `${key}=${value === null || value === undefined ? "" : value}`)
    .join(", ");
}

/**
 * Add one row to the document's `data` list (§4, §10).
 *
 * A document that holds no `data` gets one, because §4 makes the list optional
 * until the first row joins it. Answers false when there is no document.
 */
export function addDataRow(document, values) {
  if (!document) {
    return false;
  }
  if (!Array.isArray(document.data)) {
    document.data = [];
  }
  document.data.push({ ...values });
  return true;
}

/**
 * Remove the data row at `index` from the document.
 *
 * The rest of the list keeps its order. When the last row goes the `data` list
 * goes too, because §4 holds it as optional. Answers true when the row went.
 */
export function removeDataRow(document, index) {
  const rows = dataRowsOf(document);
  if (index < 0 || index >= rows.length) {
    return false;
  }
  rows.splice(index, 1);
  if (rows.length === 0) {
    delete document.data;
  }
  return true;
}

/**
 * Replace the document's `data` list with `rows`.
 *
 * An empty list drops the property, because §4 holds `data` as optional.
 */
export function setDataRows(document, rows) {
  if (!document) {
    return false;
  }
  if (Array.isArray(rows) && rows.length > 0) {
    document.data = rows.map((row) => ({ ...row }));
  } else {
    delete document.data;
  }
  return true;
}

/**
 * Read CSV text into data rows: the first record names the columns, and each
 * later record is one row with a string value for every column.
 *
 * A value may be quoted, with `""` standing for a quote inside it and commas or
 * line breaks allowed between the quotes. An unquoted value is trimmed of the
 * spaces around it. Blank records are skipped. The header names must be non-empty,
 * unique and free of `{` and `}` so a content can name every one as `{{name}}`,
 * and every record must hold as many values as the header names columns. Answers
 * `{ rows }` for text the document can hold, or `{ note }` saying what to fix.
 *
 * CSV values stay strings, which RenderSpec §4 accepts as record values, so a
 * value like `0012` keeps its leading zeros.
 */
export function readDataCsv(text) {
  const source = String(text ?? "").replace(/^\ufeff/, "");
  if (source.trim() === "") {
    return { note: "CSV needs a header row and at least one data row." };
  }
  const records = [];
  let record = [];
  let cell = "";
  let quoted = false;
  let cellQuoted = false;
  let touched = false;
  const finishCell = () => {
    record.push(cellQuoted ? cell : cell.trim());
    cell = "";
    cellQuoted = false;
  };
  const finishRecord = () => {
    finishCell();
    // A blank line (or spaces only) is not a record; a quoted empty value is.
    if (!(record.length === 1 && record[0] === "" && !touched)) {
      records.push(record);
    }
    record = [];
    touched = false;
  };
  for (let at = 0; at < source.length; at += 1) {
    const ch = source[at];
    if (quoted) {
      if (ch === '"') {
        if (source[at + 1] === '"') {
          cell += '"';
          at += 1;
        } else {
          quoted = false;
        }
      } else {
        cell += ch;
      }
      continue;
    }
    if (ch === '"' && cell === "" && !cellQuoted) {
      quoted = true;
      cellQuoted = true;
      touched = true;
      continue;
    }
    if (ch === ",") {
      finishCell();
      touched = true;
      continue;
    }
    if (ch === "\r" || ch === "\n") {
      if (ch === "\r" && source[at + 1] === "\n") {
        at += 1;
      }
      finishRecord();
      continue;
    }
    if (ch !== " " && ch !== "\t") {
      touched = true;
    }
    cell += ch;
  }
  if (quoted) {
    return { note: "The CSV has a quoted value that is not closed." };
  }
  if (cell !== "" || cellQuoted || record.length > 0 || touched) {
    finishRecord();
  }
  if (records.length < 2) {
    return { note: "CSV needs a header row and at least one data row." };
  }
  const names = records[0].map((name) => name.trim());
  if (names.some((name) => name === "")) {
    return { note: "Every CSV column needs a name in the header row." };
  }
  if (new Set(names).size !== names.length) {
    return { note: "CSV column names must be unique." };
  }
  if (names.some((name) => /[{}]/.test(name))) {
    return { note: "A CSV column name cannot hold { or }." };
  }
  const rows = [];
  for (let at = 1; at < records.length; at += 1) {
    const cells = records[at];
    if (cells.length !== names.length) {
      return {
        note: `CSV row ${at + 1} has ${cells.length} ${cells.length === 1 ? "value" : "values"}, but the header names ${names.length} columns.`,
      };
    }
    const row = {};
    names.forEach((name, column) => {
      row[name] = cells[column];
    });
    rows.push(row);
  }
  return { rows };
}

/**
 * Every place a layer gives an object: the layer itself, and every group it holds,
 * at any depth (§8.2.12), in drawing order.
 *
 * `path` is the place's path in the document (`layers[1].objects[2]`), so a place is
 * named by its path. `name` names the place for a reader, from the layer down to the
 * group. `holder` is the layer or group object that holds the object, so the caller
 * pushes into that object's own `objects` array. `layerId` is the layer the place
 * sits in, which is the scope an object's id must be unique in (§11 rule 6), so a
 * group's child shares its layer's ids.
 */
function placesOf(layer, index) {
  const layerPath = `layers[${index}]`;
  const layerName = layer.name ?? layer.id ?? layerPath;
  const places = [
    { path: layerPath, name: layerName, layerId: layer.id ?? layerPath, holder: layer },
  ];
  const visit = (objects, path, names) => {
    (objects ?? []).forEach((object, at) => {
      // A group's `objects` is required, so a document that leaves it out is not one
      // the server accepts and is not a place an object can join.
      if (object?.type !== "group" || !Array.isArray(object.objects)) {
        return;
      }
      const objectPath = `${path}.objects[${at}]`;
      const nested = [...names, object.id ?? `objects[${at}]`];
      places.push({
        path: objectPath,
        name: nested.join(" / "),
        layerId: layer.id ?? layerPath,
        holder: object,
      });
      visit(object.objects, objectPath, nested);
    });
  };
  visit(layer.objects, layerPath, [layerName]);
  return places;
}

/**
 * Every place a new object can join a document: each layer, and every group it
 * holds, at any depth (§8.2.12), in drawing order.
 */
export function addTargetsOf(document) {
  return (document?.layers ?? []).flatMap(placesOf);
}

function walk(objects, layerId, prefix, entries) {
  objects.forEach((object, index) => {
    const path = `${prefix}.objects[${index}]`;
    entries.push({ layerId, path, object });
    if (Array.isArray(object.objects)) {
      walk(object.objects, layerId, path, entries);
    }
  });
}

/**
 * Every object in the document, in the order the renderer draws them.
 *
 * A layer's objects come first, and a `group`'s children directly after the
 * group, with the path of each object so the panel can name where it sits
 * (`layers[1].objects[0].objects[2]`). The objects are the document's own, so an
 * edit made through an entry changes the document that is validated and saved.
 */
export function objectsOf(document) {
  const entries = [];
  (document?.layers ?? []).forEach((layer, index) => {
    walk(layer.objects ?? [], layer.id ?? `layers[${index}]`, `layers[${index}]`, entries);
  });
  return entries;
}

/**
 * The array that holds the object at `path`, and the place it holds it in, where
 * `path` is the one `objectsOf()` gave the object
 * (`layers[1].objects[0].objects[2]`).
 *
 * It answers null when the document no longer holds an object there. The array
 * is the document's own, so a change to it is a change to the document.
 */
export function ownerOf(document, path) {
  const match = /^layers\[(\d+)\](?:\.objects\[(\d+)\])+$/.exec(path ?? "");
  if (!match) {
    return null;
  }
  const indices = [...path.matchAll(/objects\[(\d+)\]/g)].map((found) =>
    Number(found[1]),
  );
  let owner = document?.layers?.[Number(match[1])];
  for (const index of indices.slice(0, -1)) {
    owner = owner?.objects?.[index];
  }
  const index = indices[indices.length - 1];
  if (!Array.isArray(owner?.objects) || index >= owner.objects.length) {
    return null;
  }
  return { objects: owner.objects, index };
}

/**
 * Remove the object at `path` from the document.
 *
 * The object leaves the layer that holds it or the group inside that layer, and
 * the rest of the array keeps its order. An empty layer and an empty group are
 * valid RenderSpec documents, so nothing else changes.
 */
export function removeObject(document, path) {
  const slot = ownerOf(document, path);
  if (!slot) {
    return false;
  }
  slot.objects.splice(slot.index, 1);
  return true;
}

// The distance a copy of an object sits right and down from the object, in mm, so
// the two can be told apart on the canvas.
const DUPLICATE_OFFSET = 2;

/**
 * The id a copy of `id` takes, unique among `taken`: `<id>_copy`, then
 * `<id>_copy_2`, `<id>_copy_3` and so on. A copy of a copy takes the next unused
 * number of the base id, so `title_copy` copies to `title_copy_2`. The new id is
 * added to `taken`, so a copied group gives each child its own unused id.
 */
function copyIdOf(id, taken) {
  const base = id.replace(/_copy(?:_\d+)?$/, "");
  let count = 1;
  let candidate = `${base}_copy`;
  while (taken.has(candidate)) {
    count += 1;
    candidate = `${base}_copy_${count}`;
  }
  taken.add(candidate);
  return candidate;
}

/**
 * Copy the object at `path` and put the copy right after it in the same layer or
 * group (§8.1, §8.2.12).
 *
 * RenderSpec §11 rule 6 keeps an object's id unique in its layer, a group's children
 * counted, so the copy takes the next unused `<id>_copy` id and every child of a
 * copied group takes its own unused id too. The copy sits `DUPLICATE_OFFSET` mm right
 * and down from the object, rounded to two places, so it draws over the object but
 * can be seen and selected apart from it. An `x` or `y` the object leaves out counts
 * as 0, so the offset still applies. Answers the copy and its path in the document,
 * or null when the document holds no object at `path`.
 */
export function duplicateObject(document, path) {
  const slot = ownerOf(document, path);
  const entry = objectsOf(document).find((candidate) => candidate.path === path);
  if (!slot || !entry) {
    return null;
  }
  const taken = new Set(
    objectsOf(document)
      .filter((other) => other.layerId === entry.layerId)
      .map((other) => other.object.id)
      .filter((id) => typeof id === "string"),
  );
  // The copy is a JSON clone, so every nested group and child goes with it.
  const copy = JSON.parse(JSON.stringify(entry.object));
  const rename = (object) => {
    object.id = copyIdOf(typeof object.id === "string" ? object.id : "object", taken);
    if (Array.isArray(object.objects)) {
      object.objects.forEach((child) => rename(child));
    }
  };
  rename(copy);
  const x =
    typeof entry.object.x === "number" && Number.isFinite(entry.object.x)
      ? entry.object.x
      : 0;
  const y =
    typeof entry.object.y === "number" && Number.isFinite(entry.object.y)
      ? entry.object.y
      : 0;
  copy.x = Math.round((x + DUPLICATE_OFFSET) * 100) / 100;
  copy.y = Math.round((y + DUPLICATE_OFFSET) * 100) / 100;
  slot.objects.splice(slot.index + 1, 0, copy);
  const container = path.replace(/\.objects\[\d+\]$/, "");
  return { copy, path: `${container}.objects[${slot.index + 1}]` };
}

/** Whether `object` is `container` itself or holds it, through one of its groups. */
function containsObject(container, object) {
  if (container === object) {
    return true;
  }
  return (container?.objects ?? []).some((child) => containsObject(child, object));
}

/**
 * The places the object at `path` can move to: every layer of the document, and
 * every group those layers hold, at any depth, in drawing order (§6, §8.2.12).
 *
 * Left out are the place that holds it now, which would move nothing, and the object
 * itself when it is a group, with the groups inside it: an object cannot hold
 * itself. A place in a layer that already holds an object with this id is left out
 * too, because §11 rule 6 keeps an object's id unique in its layer, a group's
 * children counted, so the field never offers a move the server must reject.
 */
export function moveTargetsOf(document, path) {
  const entries = objectsOf(document);
  const entry = entries.find((candidate) => candidate.path === path);
  const slot = ownerOf(document, path);
  if (!entry || !slot) {
    return [];
  }
  return (document?.layers ?? []).flatMap(placesOf).filter((place) => {
    if (place.holder.objects === slot.objects) {
      return false;
    }
    if (containsObject(entry.object, place.holder)) {
      return false;
    }
    return !entries.some(
      (other) =>
        other.layerId === place.layerId &&
        other.object !== entry.object &&
        other.object.id === entry.object.id,
    );
  });
}

/**
 * Move the object at `path` into the place `placePath` names, where that path is one
 * `moveTargetsOf()` gave for the same object.
 *
 * The object leaves the layer or group that held it and joins the end of the other
 * place's array, so it draws over the objects already there (§8.1). A place the
 * object cannot join moves nothing. Answers the place it joined, so the screen can
 * say where the object went, or null when the document did not change.
 */
export function moveObjectTo(document, path, placePath) {
  const slot = ownerOf(document, path);
  if (!slot) {
    return null;
  }
  const place = moveTargetsOf(document, path).find(
    (candidate) => candidate.path === placePath,
  );
  if (!place) {
    return null;
  }
  // The place is read before the object leaves its own array, so a place that sits
  // after it keeps its index, and the holder itself stays the same object.
  const [object] = slot.objects.splice(slot.index, 1);
  place.holder.objects.push(object);
  return place;
}

/**
 * Move the object at `path` by `step` places in the array that holds it, where a
 * negative step moves it earlier in drawing order and a positive step later.
 *
 * RenderSpec draws the objects of a layer and of a group in the order the array
 * holds them (§8.1), so this order is the drawing order: a later object covers an
 * earlier one. The object stays in its layer or group. Answers true when it
 * moved, and false when the step would leave the array.
 */
export function moveObject(document, path, step) {
  const slot = ownerOf(document, path);
  if (!slot) {
    return false;
  }
  const to = slot.index + step;
  if (to < 0 || to >= slot.objects.length) {
    return false;
  }
  const [object] = slot.objects.splice(slot.index, 1);
  slot.objects.splice(to, 0, object);
  return true;
}

/**
 * The ids the document's layers hold.
 *
 * RenderSpec §11 rule 6 keeps a layer's `id` unique in the document, where an
 * object's id is unique in its layer, so the layer panel reads this list before it
 * writes an id.
 */
export function layerIdsOf(document) {
  return (document?.layers ?? []).map((layer) => layer.id);
}

/**
 * Add an empty layer at the end of the document's `layers`, so the renderer draws
 * it after every other layer, over the whole page (§6 rule 2).
 *
 * RenderSpec §6 rule 3 requires a layer's `id` and `name` and §11 rule 6 keeps the
 * id unique in the document, so the layer takes `layer_1`, `layer_2` and so on,
 * whichever the document does not hold yet, and that number as its name. The layer
 * is the writer's to rename in the panel, and the Add form fills it. Answers the
 * layer and its place in the array, or null when the document holds no `layers`
 * list.
 */
export function addLayer(document) {
  if (!Array.isArray(document?.layers)) {
    return null;
  }
  const taken = new Set(layerIdsOf(document));
  let count = 1;
  while (taken.has(`layer_${count}`)) {
    count += 1;
  }
  const layer = { id: `layer_${count}`, name: `Layer ${count}`, objects: [] };
  document.layers.push(layer);
  return { index: document.layers.length - 1, layer };
}

/**
 * Remove the layer at `index`, with the objects it holds.
 *
 * RenderSpec requires at least one layer (`minItems: 1` in the schema), so the last
 * layer stays and this answers false. Answers true when the layer went.
 */
export function removeLayer(document, index) {
  const layers = document?.layers;
  if (!Array.isArray(layers) || layers.length <= 1) {
    return false;
  }
  if (index < 0 || index >= layers.length) {
    return false;
  }
  layers.splice(index, 1);
  return true;
}

/**
 * Move the layer at `index` by `step` places in the array, where a negative step
 * moves it earlier in drawing order and a positive step later (§6 rule 2).
 *
 * The layer keeps the objects it holds. Answers true when it moved, and false when
 * the step would leave the array.
 */
export function moveLayer(document, index, step) {
  const layers = document?.layers;
  if (!Array.isArray(layers) || index < 0 || index >= layers.length) {
    return false;
  }
  const to = index + step;
  if (to < 0 || to >= layers.length) {
    return false;
  }
  const [layer] = layers.splice(index, 1);
  layers.splice(to, 0, layer);
  return true;
}

/**
 * RenderSpec §5.1: the page the document renders on, which the sheet form sizes.
 *
 * The schema requires both numbers and requires each to be greater than zero.
 */
export const PAGE_FIELDS = [
  { name: "width", label: "Page width (mm)", say: "page width", unit: "mm", positive: true },
  { name: "height", label: "Page height (mm)", say: "page height", unit: "mm", positive: true },
];

/**
 * RenderSpec §5.2: the properties of the inline `stock`, all eight of which the
 * schema requires when a document states one.
 *
 * A stock changes the rendering mode from page-absolute to stock-grid: the canvas
 * origin becomes the top-left of one label, and the renderer repeats the layers
 * across `rows` × `columns` labels. `say` and `unit` make the sentence the screen
 * says about a change, and `positive`, `whole` and `minimum` are the bounds the
 * schema puts on the number.
 */
export const STOCK_FIELDS = [
  { name: "width", label: "Label width (mm)", say: "label width", unit: "mm", positive: true },
  { name: "height", label: "Label height (mm)", say: "label height", unit: "mm", positive: true },
  { name: "rows", label: "Rows", say: "row count", whole: true },
  { name: "columns", label: "Columns", say: "column count", whole: true },
  { name: "margin_left", label: "Left margin (mm)", say: "left margin", unit: "mm", minimum: 0 },
  { name: "margin_top", label: "Top margin (mm)", say: "top margin", unit: "mm", minimum: 0 },
  { name: "horizontal_pitch", label: "Horizontal pitch (mm)", say: "horizontal pitch", unit: "mm", positive: true },
  { name: "vertical_pitch", label: "Vertical pitch (mm)", say: "vertical pitch", unit: "mm", positive: true },
];

/**
 * The name a note gives a field's value: the label without its unit, in the
 * sentence's lowercase (`"Radius (mm)"` becomes `"radius"`).
 */
function fieldSay(field) {
  const say = String(field.label ?? field.name).replace(/\s*\([^)]*\)\s*$/, "");
  return say.charAt(0).toLowerCase() + say.slice(1);
}

/**
 * One number the properties panel writes, from the text the field holds: `{ value }`
 * for a number RenderSpec accepts, or `{ note }` naming the bound the value breaks,
 * so the panel refuses it and keeps the stored value.
 *
 * The bounds are the schema's (§8.1, §8.2): an object's `opacity` and a `text`'s
 * `line_spacing` name a range, a `circle`'s `r`, an `ellipse`'s `rx` and `ry`, a
 * `text`'s `font_size`, a `barcode`'s or `qrcode`'s size and several stroke widths
 * are above zero, and the other widths, radii and gaps are zero or more.
 */
export function readFieldNumber(field, raw) {
  const say = fieldSay(field);
  const value = readNumber(raw);
  if (value === null) {
    return { note: `The ${say} must be a number, so the editor keeps its value.` };
  }
  if (field.minimum !== undefined && field.maximum !== undefined) {
    if (value < field.minimum || value > field.maximum) {
      return {
        note: `RenderSpec holds the ${say} from ${field.minimum} to ${field.maximum}, so the editor keeps its value.`,
      };
    }
  }
  if (field.minimum !== undefined && value < field.minimum) {
    return {
      note: `RenderSpec requires the ${say} to be ${field.minimum} or more, so the editor keeps its value.`,
    };
  }
  if (field.exclusiveMinimum !== undefined && value <= field.exclusiveMinimum) {
    return {
      note: `RenderSpec requires the ${say} to be above ${field.exclusiveMinimum}, so the editor keeps its value.`,
    };
  }
  if (field.maximum !== undefined && value > field.maximum) {
    return {
      note: `RenderSpec requires the ${say} to be ${field.maximum} or less, so the editor keeps its value.`,
    };
  }
  return { value };
}

/** The number `raw` states, or null for text that is not one. */
function readNumber(raw) {
  if (typeof raw !== "number" && typeof raw !== "string") {
    return null;
  }
  if (typeof raw === "string" && raw.trim() === "") {
    return null;
  }
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

/**
 * One value of the sheet form, from the text the reader typed: `{ value }` for a
 * number the schema accepts, or `{ note }` naming the rule the value breaks, so
 * the screen keeps the stored one.
 *
 * The bounds are the schema's: §5.1 requires a page above zero, and §5.2 requires
 * a label size and a pitch above zero, a whole number of rows and columns of one
 * or more, and margins of zero or more.
 */
export function readSheetField(field, raw) {
  const value = readNumber(raw);
  if (value === null) {
    return { note: `The ${field.say} must be a number.` };
  }
  if (field.whole && (!Number.isInteger(value) || value < 1)) {
    return { note: `The ${field.say} must be a whole number of one or more.` };
  }
  if (field.minimum !== undefined && value < field.minimum) {
    return { note: `The ${field.say} must be ${field.minimum} or more.` };
  }
  if (field.positive && value <= 0) {
    return { note: `The ${field.say} must be above 0.` };
  }
  return { value };
}

/**
 * Add a stock of one label per sheet (§5.2): a label the size of the page in the
 * page's top-left corner, so all eight properties hold a value the schema accepts
 * and the renderer draws the page as it is.
 *
 * A document that already holds a stock, or a page that states no positive size,
 * gives nothing to make the stock from, so both answer null.
 */
export function addStock(document) {
  const width = readNumber(document?.page?.width);
  const height = readNumber(document?.page?.height);
  if (!document || document.stock || !(width > 0) || !(height > 0)) {
    return null;
  }
  document.stock = {
    width,
    height,
    rows: 1,
    columns: 1,
    margin_left: 0,
    margin_top: 0,
    horizontal_pitch: width,
    vertical_pitch: height,
  };
  return document.stock;
}

// API §9.2.1: the StockSpec field each RenderSpec `stock` field reads. The page
// mapping is the same one-to-one under `page`, and a field the table leaves out is
// dropped, as the server drops it.
const STOCK_SOURCES = {
  width: ["label", "width"],
  height: ["label", "height"],
  rows: ["grid", "rows"],
  columns: ["grid", "columns"],
  margin_left: ["margins", "left"],
  margin_top: ["margins", "top"],
  horizontal_pitch: ["pitch", "horizontal"],
  vertical_pitch: ["pitch", "vertical"],
};

/**
 * Put the geometry of one stored stock into the document (API §9.2.1).
 *
 * The API publishes the translation a render job applies when it names a stock, and
 * the server applies the same one (`backend/jobs.py`): every `page` and `stock`
 * field the document states is replaced by the stock's, and a StockSpec field the
 * table leaves out — `label.shape`, `corner_radius`, `printable_area`, the right
 * and bottom margins, `metadata` and `page.format` — appears nowhere. So the
 * document on screen draws what the server would render on that stock, and Save
 * stores that.
 *
 * The document is changed in place, because the screen holds the one it saves.
 * Answers the page and the stock it wrote, or the note that says which value the
 * schema would reject and leaves the document as it was.
 */
export function applyStock(document, stock) {
  const page = {};
  for (const field of PAGE_FIELDS) {
    const read = readSheetField(field, stock?.page?.[field.name]);
    if (read.note) {
      return {
        note: `The stored stock's ${field.say} is not a value RenderSpec accepts, so the document keeps its page and stock.`,
      };
    }
    page[field.name] = read.value;
  }
  const geometry = {};
  for (const field of STOCK_FIELDS) {
    const [section, name] = STOCK_SOURCES[field.name];
    const read = readSheetField(field, stock?.[section]?.[name]);
    if (read.note) {
      return {
        note: `The stored stock's ${field.say} is not a value RenderSpec accepts, so the document keeps its page and stock.`,
      };
    }
    geometry[field.name] = read.value;
  }
  document.page = page;
  document.stock = geometry;
  return { page, stock: geometry };
}

/**
 * The metadata a change states for a stock, as API §8.4's `StockPatch` publishes it:
 * `name` and `description`, and no geometry, because a patch updates metadata only.
 *
 * The patch carries only the fields the writer changed: the operation leaves a field
 * its body omits alone, so an unchanged name is not sent and a stock that states no
 * description is not given an empty one. A cleared description is sent, because the
 * writer asked for it.
 *
 * Answers the body to send, or the note naming the value the schema would reject —
 * §5.1 makes `name` a value every stock states, and an empty one is not a name.
 */
export function readStockChange(values, metadata = {}) {
  const name = String(values?.name ?? "").trim();
  if (!name) {
    return { note: "StockSpec requires a name for every stock (§5.1)." };
  }
  const patch = {};
  if (name !== metadata.name) {
    patch.name = name;
  }
  const description = String(values?.description ?? "");
  if (description !== (metadata.description ?? "")) {
    patch.description = description;
  }
  return { patch };
}

/** StockSpec §5.2: the page formats `page.format` may state. */
export const STOCK_PAGE_FORMATS = ["letter", "a4", "legal", "a5", "roll", "custom"];

/** StockSpec §5.3: the label shapes `label.shape` may state. */
export const STOCK_LABEL_SHAPES = ["rectangle", "rounded-rectangle", "round", "oval"];

/**
 * StockSpec §5.5: the optional right and bottom margins the stock form states.
 * `property` is the name the field writes inside `margins`.
 */
export const MARGIN_EDGE_FIELDS = [
  { name: "margin_right", property: "right", label: "Right margin (mm)", say: "right margin", minimum: 0 },
  { name: "margin_bottom", property: "bottom", label: "Bottom margin (mm)", say: "bottom margin", minimum: 0 },
];

/**
 * StockSpec §5.7: the optional insets of `printable_area`. `property` is the name
 * the field writes inside that object.
 */
export const PRINTABLE_AREA_FIELDS = [
  { name: "printable_left", property: "left", label: "Printable left (mm)", say: "printable left", minimum: 0 },
  { name: "printable_top", property: "top", label: "Printable top (mm)", say: "printable top", minimum: 0 },
  { name: "printable_right", property: "right", label: "Printable right (mm)", say: "printable right", minimum: 0 },
  { name: "printable_bottom", property: "bottom", label: "Printable bottom (mm)", say: "printable bottom", minimum: 0 },
];

/** One optional number of the stock form: `{ value: undefined }` when it is blank. */
function readOptionalStockNumber(field, raw) {
  if (String(raw ?? "").trim() === "") {
    return { value: undefined };
  }
  return readSheetField(field, raw);
}

// StockSpec §6: the geometry inequalities the schema cannot express. The form
// checks them before it sends anything, and backend/validation.py applies the same
// rules when the server stores or replaces a stock.
const GEOMETRY_EPSILON = 1e-9;
const OUTER_MARGIN_TOLERANCE = 0.1;

/** A computed millimetre value with at most three decimal places for a note. */
function geometryMm(value) {
  return Number(value.toFixed(3)).toString();
}

/**
 * The first StockSpec §6 geometry rule the document breaks, or null when it holds
 * every one: pitch at least the label size (§6.3), the grid inside the page
 * (§6.4), explicit outer margins within 0.1 mm of the remaining space (§6.5), a
 * corner radius at most half the smaller label side (§6.6) and a printable area
 * inside the label (§6.7).
 */
function stockGeometryNote(document) {
  const { page, label, grid, margins, pitch } = document;
  if (pitch.horizontal < label.width) {
    return `StockSpec requires the horizontal pitch (${pitch.horizontal} mm) to be at least the label width (${label.width} mm) (§6.3).`;
  }
  if (pitch.vertical < label.height) {
    return `StockSpec requires the vertical pitch (${pitch.vertical} mm) to be at least the label height (${label.height} mm) (§6.3).`;
  }
  const rightEdge =
    margins.left + (grid.columns - 1) * pitch.horizontal + label.width;
  const bottomEdge =
    margins.top + (grid.rows - 1) * pitch.vertical + label.height;
  if (rightEdge > page.width + GEOMETRY_EPSILON) {
    return `StockSpec requires the grid's right edge (${geometryMm(rightEdge)} mm) to be inside the page width (${page.width} mm) (§6.4).`;
  }
  if (bottomEdge > page.height + GEOMETRY_EPSILON) {
    return `StockSpec requires the grid's bottom edge (${geometryMm(bottomEdge)} mm) to be inside the page height (${page.height} mm) (§6.4).`;
  }
  if (margins.right !== undefined) {
    const remaining = page.width - rightEdge;
    if (Math.abs(margins.right - remaining) > OUTER_MARGIN_TOLERANCE + GEOMETRY_EPSILON) {
      return `StockSpec requires the right margin (${margins.right} mm) to match the ${geometryMm(remaining)} mm left by the grid within 0.1 mm (§6.5).`;
    }
  }
  if (margins.bottom !== undefined) {
    const remaining = page.height - bottomEdge;
    if (Math.abs(margins.bottom - remaining) > OUTER_MARGIN_TOLERANCE + GEOMETRY_EPSILON) {
      return `StockSpec requires the bottom margin (${margins.bottom} mm) to match the ${geometryMm(remaining)} mm left by the grid within 0.1 mm (§6.5).`;
    }
  }
  if (label.corner_radius !== undefined) {
    const limit = Math.min(label.width, label.height) / 2;
    if (label.corner_radius > limit + GEOMETRY_EPSILON) {
      return `StockSpec requires the corner radius (${label.corner_radius} mm) to be at most half the smaller label side (${geometryMm(limit)} mm) (§6.6).`;
    }
  }
  const printable = document.printable_area;
  if (printable) {
    const horizontal = (printable.left ?? 0) + (printable.right ?? 0);
    if (horizontal >= label.width) {
      return `StockSpec requires the printable area's left and right insets (${geometryMm(horizontal)} mm) to be smaller than the label width (${label.width} mm) (§6.7).`;
    }
    const vertical = (printable.top ?? 0) + (printable.bottom ?? 0);
    if (vertical >= label.height) {
      return `StockSpec requires the printable area's top and bottom insets (${geometryMm(vertical)} mm) to be smaller than the label height (${label.height} mm) (§6.7).`;
    }
  }
  return null;
}

/**
 * The StockSpec document the form states, from the values it holds (StockSpec §4
 * and §5), under the `id` the operation gives it.
 *
 * Every section StockSpec requires is read through the bounds §6.1 states, and
 * each optional field joins the document only when the writer gave it a value, so
 * a stock without one carries no empty property. The optional metadata (§5.1),
 * page format (§5.2), label shape and corner radius (§5.3), right and bottom
 * margins (§5.5) and printable area (§5.7) are read with the values the schema
 * publishes, and `stockGeometryNote()` then checks the StockSpec §6 geometry
 * rules, so a stock the schema or those rules would reject is not sent. The
 * metadata timestamps are catalog values the form does not edit, so a replacement
 * keeps them from `priorMetadata`.
 *
 * Answers the document to store, or the note naming the value or geometry rule
 * the document breaks.
 */
function readStockDocument(values, id, priorMetadata = {}) {
  const name = String(values?.name ?? "").trim();
  if (!name) {
    return { note: "StockSpec requires a name for every stock (§5.1)." };
  }
  const metadata = { id, name };
  const description = String(values?.description ?? "");
  if (description) {
    metadata.description = description;
  }
  const manufacturer = String(values?.manufacturer ?? "");
  if (manufacturer) {
    metadata.manufacturer = manufacturer;
  }
  const partNumber = String(values?.part_number ?? "");
  if (partNumber) {
    metadata.part_number = partNumber;
  }
  const tags = String(values?.tags ?? "")
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);
  if (tags.length > 0) {
    metadata.tags = tags;
  }
  for (const stamp of ["created_at", "updated_at"]) {
    if (priorMetadata[stamp] !== undefined) {
      metadata[stamp] = priorMetadata[stamp];
    }
  }
  const page = {};
  for (const field of PAGE_FIELDS) {
    const read = readSheetField(field, values?.[`page_${field.name}`]);
    if (read.note) {
      return read;
    }
    page[field.name] = read.value;
  }
  const format = String(values?.page_format ?? "").trim();
  if (format) {
    if (!STOCK_PAGE_FORMATS.includes(format)) {
      return {
        note: `StockSpec holds a page format as one of ${STOCK_PAGE_FORMATS.join(", ")} (§5.2).`,
      };
    }
    page.format = format;
  }
  const document = { stockspec: "1.0", metadata, page };
  for (const section of ["label", "grid", "margins", "pitch"]) {
    document[section] = {};
  }
  for (const field of STOCK_FIELDS) {
    const read = readSheetField(field, values?.[field.name]);
    if (read.note) {
      return read;
    }
    const [section, property] = STOCK_SOURCES[field.name];
    document[section][property] = read.value;
  }
  const shape = String(values?.shape ?? "").trim();
  if (shape) {
    if (!STOCK_LABEL_SHAPES.includes(shape)) {
      return {
        note: `StockSpec holds a label shape as one of ${STOCK_LABEL_SHAPES.join(", ")} (§5.3).`,
      };
    }
    document.label.shape = shape;
  }
  const radius = readOptionalStockNumber({ say: "corner radius", minimum: 0 }, values?.corner_radius);
  if (radius.note) {
    return radius;
  }
  if (radius.value !== undefined) {
    // The schema allows a corner radius only for a rounded rectangle (§6.6).
    if (shape !== "rounded-rectangle") {
      return {
        note: "StockSpec allows a corner radius only when the label shape is rounded-rectangle (§5.3, §6.6).",
      };
    }
    document.label.corner_radius = radius.value;
  }
  for (const field of MARGIN_EDGE_FIELDS) {
    const read = readOptionalStockNumber(field, values?.[field.name]);
    if (read.note) {
      return read;
    }
    if (read.value !== undefined) {
      document.margins[field.property] = read.value;
    }
  }
  const printable = {};
  for (const field of PRINTABLE_AREA_FIELDS) {
    const read = readOptionalStockNumber(field, values?.[field.name]);
    if (read.note) {
      return read;
    }
    if (read.value !== undefined) {
      printable[field.property] = read.value;
    }
  }
  if (Object.keys(printable).length > 0) {
    document.printable_area = printable;
  }
  const geometryNote = stockGeometryNote(document);
  if (geometryNote) {
    return { note: geometryNote };
  }
  return { document };
}

/**
 * The StockSpec document the create form states (StockSpec §4 and §5), with the
 * id the form names.
 *
 * Answers the document to store, or the note naming the value the schema would
 * reject.
 */
export function readStock(values) {
  const id = String(values?.id ?? "").trim();
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) {
    return {
      note: "StockSpec requires an id of letters, numbers, underscores and hyphens (§5.1).",
    };
  }
  return readStockDocument(values, id, {});
}

/**
 * The StockSpec document the replace form states for one stored stock (API §8.4).
 *
 * A replacement keeps the stock's own identity: `metadata.id` stays the stock's
 * id, because `PUT /v1/stocks/{stock_id}` answers `409` when the document names
 * another one (§9.3). The metadata timestamps the stored document states are kept
 * because the form does not edit them, and an optional field the form leaves empty
 * is left out of the document, which replaces the whole stored one.
 *
 * Answers the document to send, or the note naming the value the schema would
 * reject.
 */
export function readStockReplace(values, stock) {
  const document = stock?.document ?? {};
  const id = String(stock?.id ?? document?.metadata?.id ?? "").trim();
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) {
    return {
      note: "StockSpec requires an id of letters, numbers, underscores and hyphens (§5.1).",
    };
  }
  return readStockDocument(values, id, document.metadata ?? {});
}

/**
 * RenderSpec §4.2: the choices the document's `output` object may state for its
 * format, colour space and PDF version, and the smallest rasterization resolution
 * the schema accepts.
 */
export const OUTPUT_FORMATS = ["pdf", "postscript"];
export const OUTPUT_COLOR_SPACES = ["rgb", "cmyk", "grayscale"];
export const OUTPUT_PDF_VERSIONS = ["1.3", "1.4", "1.5", "1.6", "1.7", "a-1b", "a-2b", "a-3b"];
export const MIN_RESOLUTION_DPI = 72;

/**
 * The document name from the form (§4.1): `{ name }` for text that is not blank,
 * or `{ note }` when the name is empty, which §4 requires every document to state.
 *
 * The name is kept as typed, so a space between words is not trimmed away while
 * the writer types.
 */
export function readDocumentName(raw) {
  const text = String(raw ?? "");
  if (text.trim() === "") {
    return {
      note: "RenderSpec requires a name for the document (§4.1), so the editor keeps its value.",
    };
  }
  return { name: text };
}

/**
 * One enumerated `output` property from the form (§4.2): `{ value }` for a value
 * the schema publishes, `{ value: undefined }` for the empty choice that clears
 * the property so the default applies, or `{ note }` for a value it rejects.
 */
export function readOutputChoice(field, raw) {
  const options = {
    format: OUTPUT_FORMATS,
    color_space: OUTPUT_COLOR_SPACES,
    pdf_version: OUTPUT_PDF_VERSIONS,
  }[field];
  if (!options) {
    return { note: `RenderSpec publishes no output property ${field} (§4.2).` };
  }
  const value = String(raw ?? "").trim();
  if (value === "") {
    return { value: undefined };
  }
  if (!options.includes(value)) {
    return {
      note: `RenderSpec holds an output's ${field} as one of ${options.join(", ")} (§4.2), so the editor keeps its value.`,
    };
  }
  return { value };
}

/**
 * The output resolution from the form (§4.2): `{ value }` for a whole number of
 * 72 or more, or `{ note }` for a value the schema rejects.
 */
export function readOutputDpi(raw) {
  const value = readNumber(raw);
  if (value === null || !Number.isInteger(value) || value < MIN_RESOLUTION_DPI) {
    return {
      note: `RenderSpec requires an output resolution of ${MIN_RESOLUTION_DPI} dpi or more as a whole number (§4.2), so the editor keeps its value.`,
    };
  }
  return { value };
}

/**
 * Write one property of the document's `output` object (§4.2), or remove it when
 * `value` is undefined.
 *
 * The property is optional until the first one is written, and an output whose
 * last property goes is dropped too, because §4 holds `output` as optional. A
 * property that is removed leaves the default §4.2 gives it in force, because
 * the renderer applies that default when the document states nothing.
 */
export function setOutputValue(document, field, value) {
  if (!document) {
    return false;
  }
  if (value === undefined) {
    if (document.output && typeof document.output === "object") {
      delete document.output[field];
      if (Object.keys(document.output).length === 0) {
        delete document.output;
      }
    }
    return true;
  }
  if (!document.output || typeof document.output !== "object") {
    document.output = {};
  }
  document.output[field] = value;
  return true;
}

/**
 * The blank RenderSpec document a new template starts from (§4, §5.1, §6): a
 * 100 × 60 mm page and one empty layer, so the schema accepts it before the writer
 * adds anything.
 *
 * §4 requires `renderspec`, `id`, `name`, `page` and `layers`, and the id is the
 * slug it names. The page is one the editor fixes, because RenderSpec names no
 * default page size; the writer changes it, or adds a stock, on the screen. The
 * layer holds no object, and the schema requires no least number of objects in a
 * layer.
 *
 * Answers the document to store, or the note naming the value the schema would
 * reject, so the screen sends no document the server must reject.
 */
export function readBlankTemplate(values) {
  const id = String(values?.id ?? "").trim();
  if (!/^[a-zA-Z0-9_-]+$/.test(id)) {
    return {
      note: "RenderSpec requires an id of letters, numbers, underscores and hyphens (§4).",
    };
  }
  const name = String(values?.name ?? "").trim();
  if (!name) {
    return { note: "RenderSpec requires a name for the document (§4)." };
  }
  return {
    document: {
      renderspec: "1.0",
      id,
      name,
      page: { width: 100, height: 60 },
      layers: [{ id: "layer_1", name: "Layer 1", objects: [] }],
    },
  };
}

/**
 * A one-line description of an object for the outline: what it says or draws.
 */
export function describe(object) {
  const values = [];
  if (typeof object.content === "string" && object.content) {
    values.push(`"${object.content}"`);
  }
  if (typeof object.symbology === "string") {
    values.push(object.symbology);
  }
  if (typeof object.asset_id === "string") {
    values.push(object.asset_id);
  }
  return values.length ? values.join(" ") : "—";
}
