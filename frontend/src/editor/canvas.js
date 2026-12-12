/**
 * The objects of a RenderSpec document as the editor's read-only canvas draws
 * them (RenderSpec §3, §5, §8 and §9).
 *
 * The canvas is a guide, not the rendered page: it draws the primitives the
 * document holds at the place the document puts them, in the order the renderer
 * draws them, so an edit can be seen without a render job. It has no fonts, no
 * barcode symbol and no asset pixels, so it cannot show what the renderer will
 * print; Preview, beside the form, does that.
 *
 * The geometry mirrors `renderer/objects.py`, the reference implementation, and
 * the Transform Model of §9:
 *
 * - `x` and `y` translate an object inside its parent, so an object draws in its
 *   own millimetres and a group's children draw inside the group's transform.
 * - `rotation` turns the object about its own anchor, and `scale_x` and
 *   `scale_y` scale it there.
 * - a `rect` starts at its anchor, a `circle` and an `ellipse` sit about it, and
 *   a `line` runs from it to `(x2, y2)`. A `group` draws nothing itself.
 * - `visible: false` on a layer or an object, and `opacity` on either, keep the
 *   page the renderer would draw.
 *
 * `transforms` (§9's ordered list) is not applied: the editor does not author
 * that list, and the canvas would have to interpret each operation to draw it.
 *
 * Each shape also carries the box it fills and the matrix its own millimetres take
 * to the page, so a resize handle on the box can turn the distance a pointer
 * travels back into the object's own millimetres.
 */

const MM_PER_POINT = 25.4 / 72;

// RenderSpec §8.2.10 names 0.80 as the em-box baseline fraction for a caption
// set like a top-aligned `text`, so the canvas sets a text run's baseline from
// the same fraction.
const BASELINE = 0.8;

// §8.2.2-§8.2.8: the line weight an object draws with when it names none.
const STROKE_WIDTH = 1.0;

/** The width and height of the plane the canvas draws, in millimetres. */
export function canvasPageOf(document) {
  const stock = document?.stock;
  const width = stock ? stock.width : document?.page?.width;
  const height = stock ? stock.height : document?.page?.height;
  return {
    width: typeof width === "number" ? width : 0,
    height: typeof height === "number" ? height : 0,
    stock: Boolean(stock),
  };
}

function number(value, fallback = 0) {
  return typeof value === "number" && Number.isFinite(value) ? value : fallback;
}

/** §9: the object's place, rotation and scale, in its parent's space. */
function transformOf(object) {
  const parts = [];
  const x = number(object.x);
  const y = number(object.y);
  if (x !== 0 || y !== 0) {
    parts.push(`translate(${x} ${y})`);
  }
  const rotation = number(object.rotation);
  if (rotation !== 0) {
    parts.push(`rotate(${rotation})`);
  }
  const scaleX = number(object.scale_x, 1);
  const scaleY = number(object.scale_y, 1);
  if (scaleX !== 1 || scaleY !== 1) {
    parts.push(`scale(${scaleX} ${scaleY})`);
  }
  return parts.join(" ");
}

function join(...parts) {
  return parts.filter(Boolean).join(" ");
}

/** The colours one shape paints with, and whether it paints with none. */
function paintOf(fill, stroke, strokeWidth = STROKE_WIDTH) {
  const attrs = {};
  const painted = fill && fill !== "none";
  const outlined = stroke && stroke !== "none";
  attrs.fill = painted ? fill : "none";
  if (outlined) {
    attrs.stroke = stroke;
    attrs["stroke-width"] = number(strokeWidth, STROKE_WIDTH);
  }
  return { attrs, empty: !painted && !outlined };
}

function textOf(object) {
  const size = number(object.font_size, 10) * MM_PER_POINT;
  const width = typeof object.width === "number" ? object.width : null;
  const height = typeof object.height === "number" ? object.height : null;
  let baseline = BASELINE * size;
  if (height !== null && object.valign === "middle") {
    baseline = (height - size) / 2 + BASELINE * size;
  } else if (height !== null && object.valign === "bottom") {
    baseline = height - (1 - BASELINE) * size;
  }
  let x = 0;
  let anchor = "start";
  if (width !== null && object.align === "center") {
    x = width / 2;
    anchor = "middle";
  } else if (width !== null && object.align === "right") {
    x = width;
    anchor = "end";
  }
  return {
    element: "text",
    attrs: {
      x,
      y: baseline,
      "font-size": size,
      "text-anchor": anchor,
      // §8.2.1's defaults, so a bold or italic run looks as the document asks and
      // the browser's own face stands in for the font the renderer embeds.
      "font-family": object.font_family ?? "Helvetica",
      "font-weight": object.font_weight ?? "normal",
      "font-style": object.font_style ?? "normal",
      fill: object.color && object.color !== "none" ? object.color : "#000000",
    },
    empty: false,
    text: typeof object.content === "string" ? object.content : "",
  };
}

function boxOf(fill, stroke, width, height, extra = {}) {
  const { attrs, empty } = paintOf(fill, stroke, extra.stroke_width);
  return {
    element: "rect",
    attrs: {
      x: number(extra.x),
      y: number(extra.y),
      width: number(width),
      height: number(height),
      ...(extra.rx ? { rx: number(extra.rx) } : {}),
      ...(extra.ry ? { ry: number(extra.ry) } : {}),
      ...attrs,
    },
    empty,
  };
}

/**
 * The primitive one object draws, in its own millimetres, or null for a `group`,
 * which draws only its children.
 */
function shapeOf(object) {
  switch (object.type) {
    case "rect":
      return boxOf(object.fill_color, object.stroke_color, object.width, object.height, {
        rx: object.rx,
        ry: object.ry,
        stroke_width: object.stroke_width,
      });
    case "circle": {
      const { attrs, empty } = paintOf(object.fill_color, object.stroke_color, object.stroke_width);
      return {
        element: "circle",
        attrs: { cx: 0, cy: 0, r: number(object.r), ...attrs },
        empty,
      };
    }
    case "ellipse": {
      const { attrs, empty } = paintOf(object.fill_color, object.stroke_color, object.stroke_width);
      return {
        element: "ellipse",
        attrs: { cx: 0, cy: 0, rx: number(object.rx), ry: number(object.ry), ...attrs },
        empty,
      };
    }
    case "line":
      return {
        element: "line",
        attrs: {
          x1: 0,
          y1: 0,
          x2: number(object.x2),
          y2: number(object.y2),
          stroke: object.stroke_color && object.stroke_color !== "none" ? object.stroke_color : "#000000",
          "stroke-width": number(object.stroke_width, STROKE_WIDTH),
        },
        empty: false,
      };
    case "polyline": {
      const points = (object.points ?? []).map((point) => point.join(",")).join(" ");
      return {
        element: "polyline",
        attrs: {
          points,
          fill: "none",
          stroke: object.stroke_color && object.stroke_color !== "none" ? object.stroke_color : "#000000",
          "stroke-width": number(object.stroke_width, STROKE_WIDTH),
        },
        empty: points === "",
      };
    }
    case "polygon": {
      const { attrs, empty } = paintOf(object.fill_color, object.stroke_color, object.stroke_width);
      const points = (object.points ?? []).map((point) => point.join(",")).join(" ");
      return { element: "polygon", attrs: { points, ...attrs }, empty: empty || points === "" };
    }
    case "path": {
      const { attrs, empty } = paintOf(object.fill_color, object.stroke_color, object.stroke_width);
      return {
        element: "path",
        attrs: { d: typeof object.d === "string" ? object.d : "", ...attrs },
        empty: empty || !object.d,
      };
    }
    case "text":
      return textOf(object);
    case "image":
      // The canvas has no asset pixels; it shows the viewport the document asks
      // for, so the object can be seen and selected where the renderer places it.
      return {
        ...boxOf("none", "#7a7a7a", object.width, object.height),
        element: "rect",
        empty: true,
      };
    // A barcode and a qrcode draw bars or modules, and the canvas has neither the
    // symbol nor the module grid. It draws the background the document names and a
    // dashed guide over the area the symbol fills, so the shape never claims a
    // solid border the renderer does not draw.
    case "barcode":
      return {
        ...boxOf(object.background_color ?? "#ffffff", "none", object.width, object.height),
        element: "rect",
        empty: true,
      };
    case "qrcode":
      return {
        ...boxOf(object.background_color ?? "#ffffff", "none", object.size, object.size),
        element: "rect",
        empty: true,
      };
    default:
      return null;
  }
}

/** The linear part of §9's `T(x, y) × R(θ) × S(sx, sy)`, without the translation. */
const IDENTITY = { a: 1, b: 0, c: 0, d: 1 };

// The properties a resize on the canvas changes, one pair for a type whose size is
// a width and a height and one name for a type whose size is a single number. A
// type this list does not name has no size to change: a `line` runs between two
// points, a `polyline` and a `polygon` hold `points`, a `path` holds its commands,
// and a `group` draws only its children.
const SIZE_FIELDS = {
  rect: ["width", "height"],
  text: ["width", "height"],
  image: ["width", "height"],
  barcode: ["width", "height"],
  ellipse: ["rx", "ry"],
  circle: ["r"],
  qrcode: ["size"],
};

/**
 * The properties a resize on the canvas changes for one object type (§8.2), or
 * null when the type publishes no size the canvas can change.
 */
export function resizeFieldsOf(type) {
  return SIZE_FIELDS[type] ?? null;
}

/**
 * The matrix an object's own millimetres take to its parent's, composed into the
 * matrix the parent already had: `parent × R(θ) × S(sx, sy)`.
 *
 * The translation stays out, so the drag can turn a distance on the page into a
 * distance in the layer or group that holds the object.
 */
function linearOf(object, parent) {
  const angle = (number(object.rotation) * Math.PI) / 180;
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  const scaleX = number(object.scale_x, 1);
  const scaleY = number(object.scale_y, 1);
  const a = cos * scaleX;
  const b = sin * scaleX;
  const c = -sin * scaleY;
  const d = cos * scaleY;
  return {
    a: parent.a * a + parent.c * b,
    b: parent.b * a + parent.d * b,
    c: parent.a * c + parent.c * d,
    d: parent.b * c + parent.d * d,
  };
}

/**
 * The box one object fills in its own millimetres, so a resize handle has a corner
 * to sit on, or null when the canvas cannot tell: the box is read from the size the
 * document states, so a type the editor cannot resize and a size the document leaves
 * out have none.
 */
function boundsOf(object) {
  const size = (name) =>
    typeof object[name] === "number" && Number.isFinite(object[name]) ? object[name] : null;
  switch (object.type) {
    case "rect":
    case "text":
    case "image":
    case "barcode": {
      const width = size("width");
      const height = size("height");
      return width === null || height === null ? null : { x: 0, y: 0, width, height };
    }
    // A circle and an ellipse sit about their anchor, so their box starts a radius
    // before it.
    case "circle": {
      const r = size("r");
      return r === null ? null : { x: -r, y: -r, width: 2 * r, height: 2 * r };
    }
    case "ellipse": {
      const rx = size("rx");
      const ry = size("ry");
      return rx === null || ry === null
        ? null
        : { x: -rx, y: -ry, width: 2 * rx, height: 2 * ry };
    }
    case "qrcode": {
      const side = size("size");
      return side === null ? null : { x: 0, y: 0, width: side, height: side };
    }
    default:
      return null;
  }
}

function walk(objects, prefix, parentTransform, parentLinear, parentOpacity, shapes) {
  (objects ?? []).forEach((object, index) => {
    const path = `${prefix}.objects[${index}]`;
    if (object.visible === false) {
      return;
    }
    const transform = join(parentTransform, transformOf(object));
    const opacity = parentOpacity * number(object.opacity, 1);
    // The matrix the object's own millimetres take to the page, which its children
    // and a resize of the object itself both read.
    const page = linearOf(object, parentLinear);
    const shape = shapeOf(object);
    if (shape) {
      shapes.push({
        path,
        id: object.id,
        type: object.type,
        transform,
        opacity,
        parent: parentLinear,
        page,
        box: boundsOf(object),
        title: `${object.id} (${object.type})`,
        ...shape,
      });
    }
    if (Array.isArray(object.objects)) {
      walk(object.objects, path, transform, page, opacity, shapes);
    }
  });
}

/**
 * Everything the canvas draws: the plane, and each object's shape in drawing
 * order with the transform that places it.
 *
 * The order is the order the renderer draws in: layers first to last, then the
 * objects of a layer in the order the array holds them, with a group's children
 * after the group. Each shape names the object's path, so a click on the canvas
 * selects the object the outline shows at that path, and carries the matrix of
 * the layer or group that holds it, so a drag moves it in that space, and the
 * matrix its own millimetres take to the page, so a resize changes its size there.
 */
export function canvasShapesOf(document) {
  const shapes = [];
  (document?.layers ?? []).forEach((layer, index) => {
    if (layer.visible === false) {
      return;
    }
    walk(
      layer.objects,
      `layers[${index}]`,
      "",
      IDENTITY,
      number(layer.opacity, 1),
      shapes,
    );
  });
  return shapes;
}
