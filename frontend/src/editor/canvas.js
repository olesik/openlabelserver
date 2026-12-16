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
 * - the object's `transforms` list (§9.1) is applied after its scale, in the order
 *   the list gives, so a document that states one draws where the renderer puts
 *   it. The properties panel authors that list, and the canvas draws it as it
 *   stands.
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

/**
 * §9.1: one `transforms` entry as SVG names the same operation, or null for a
 * type §9.1 does not publish, which the server rejects and the canvas cannot draw.
 */
function customOperationOf(operation) {
  switch (operation?.type) {
    case "translate":
      return `translate(${number(operation.x)} ${number(operation.y)})`;
    case "scale":
      return `scale(${number(operation.sx, 1)} ${number(operation.sy, 1)})`;
    case "rotate": {
      const angle = number(operation.angle);
      if (operation.cx === undefined && operation.cy === undefined) {
        return `rotate(${angle})`;
      }
      // §9.1 turns about `(cx, cy)` by moving that point to the origin first.
      const cx = number(operation.cx);
      const cy = number(operation.cy);
      return `translate(${cx} ${cy}) rotate(${angle}) translate(${-cx} ${-cy})`;
    }
    case "matrix": {
      const values = Array.isArray(operation.matrix) ? operation.matrix : [];
      const identity = [1, 0, 0, 1, 0, 0];
      const parts = identity.map((fallback, at) => number(values[at], fallback));
      return `matrix(${parts.join(" ")})`;
    }
    default:
      return null;
  }
}

/** §9.1: the object's `transforms` list, in the order the list gives it. */
function customTransformOf(object) {
  const list = Array.isArray(object?.transforms) ? object.transforms : [];
  return list.map(customOperationOf).filter(Boolean).join(" ");
}

/**
 * §9: the object's place, rotation, scale and `transforms`, in its parent's space.
 * The custom list is applied last, as `M_parent × T × R × S × M_custom` states.
 */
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
  parts.push(customTransformOf(object));
  return parts.filter(Boolean).join(" ");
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

/** §9's affine map `[a c e; b d f]`, which places one object inside its parent. */
const IDENTITY = { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 };

/** The product `outer × inner` of two affine maps, as RenderSpec §9 composes them. */
function compose(outer, inner) {
  const e = inner.e ?? 0;
  const f = inner.f ?? 0;
  return {
    a: outer.a * inner.a + outer.c * inner.b,
    b: outer.b * inner.a + outer.d * inner.b,
    c: outer.a * inner.c + outer.c * inner.d,
    d: outer.b * inner.c + outer.d * inner.d,
    e: outer.a * e + outer.c * f + (outer.e ?? 0),
    f: outer.b * e + outer.d * f + (outer.f ?? 0),
  };
}

/** A move by `(x, y)` millimetres, which stretches nothing. */
function shift(x, y) {
  return { a: 1, b: 0, c: 0, d: 1, e: x, f: y };
}

/** A turn of `degrees` clockwise about the origin (§9). */
function rotationMatrix(degrees) {
  const angle = (degrees * Math.PI) / 180;
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  return { a: cos, b: sin, c: -sin, d: cos, e: 0, f: 0 };
}

/**
 * §9.1: one `transforms` entry as an affine map, or the identity for a type §9.1
 * does not publish, which the server rejects and the canvas cannot draw.
 */
function operationMatrixOf(operation) {
  switch (operation?.type) {
    case "translate":
      return shift(number(operation.x), number(operation.y));
    case "scale":
      return {
        a: number(operation.sx, 1),
        b: 0,
        c: 0,
        d: number(operation.sy, 1),
        e: 0,
        f: 0,
      };
    case "rotate": {
      const turned = rotationMatrix(number(operation.angle));
      if (operation.cx === undefined && operation.cy === undefined) {
        return turned;
      }
      // §9.1 turns about `(cx, cy)` by moving that point to the origin first.
      const cx = number(operation.cx);
      const cy = number(operation.cy);
      return compose(compose(shift(cx, cy), turned), shift(-cx, -cy));
    }
    case "matrix": {
      const values = Array.isArray(operation.matrix) ? operation.matrix : [];
      return {
        a: number(values[0], 1),
        b: number(values[1], 0),
        c: number(values[2], 0),
        d: number(values[3], 1),
        e: number(values[4], 0),
        f: number(values[5], 0),
      };
    }
    default:
      return IDENTITY;
  }
}

/** §9.1: the object's `transforms` list as one affine map, in the order it gives. */
function customMatrixOf(object) {
  const list = Array.isArray(object?.transforms) ? object.transforms : [];
  return list.reduce(
    (matrix, operation) => compose(matrix, operationMatrixOf(operation)),
    IDENTITY,
  );
}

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
 * The matrix an object's own millimetres take to the page: the parent's matrix
 * times `T(x, y) × R(θ) × S(sx, sy) × M_custom` (§9).
 *
 * The translation stays in, because a turn and a scale measure the pointer's place
 * about the object's anchor, and an anchor inside a group is not the page origin. A
 * drag and a resize read the linear part of this map, which a translation leaves as
 * it is.
 */
function matrixOf(object, parent) {
  const angle = (number(object.rotation) * Math.PI) / 180;
  const cos = Math.cos(angle);
  const sin = Math.sin(angle);
  const scaleX = number(object.scale_x, 1);
  const scaleY = number(object.scale_y, 1);
  const turnedScaled = {
    a: cos * scaleX,
    b: sin * scaleX,
    c: -sin * scaleY,
    d: cos * scaleY,
    e: 0,
    f: 0,
  };
  return compose(
    compose(
      compose(parent, shift(number(object.x), number(object.y))),
      turnedScaled,
    ),
    customMatrixOf(object),
  );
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

function walk(objects, prefix, parentTransform, parentMatrix, parentOpacity, shapes) {
  (objects ?? []).forEach((object, index) => {
    const path = `${prefix}.objects[${index}]`;
    if (object.visible === false) {
      return;
    }
    const transform = join(parentTransform, transformOf(object));
    const opacity = parentOpacity * number(object.opacity, 1);
    // The matrix the object's own millimetres take to the page, which its children
    // and a resize of the object itself both read.
    const page = matrixOf(object, parentMatrix);
    const shape = shapeOf(object);
    if (shape) {
      shapes.push({
        path,
        id: object.id,
        type: object.type,
        transform,
        opacity,
        parent: parentMatrix,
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
 * selects the object the outline shows at that path, and carries the matrix that
 * places the layer or group holding it on the page, so a drag moves it in that
 * space, a turn and a scale measure about its anchor there, and the matrix its own
 * millimetres take to the page, so a resize changes its size there.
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

/** Two decimal places, as the duplicate and drag offsets round, for a frame's place text. */
function roundPlace(value) {
  return Math.round(value * 100) / 100;
}

/**
 * RenderSpec §5.2: the label frames a stock lays out on the page, in row-major
 * order, which is the order §10.2 assigns data records to them.
 *
 * Each frame's top-left corner is
 * `(margin_left + column * horizontal_pitch, margin_top + row * vertical_pitch)`,
 * as §5.2's Stock-Grid Layout Calculation states, and its size is the stock's
 * `width` × `height`. `outside` marks a frame that extends past the page's right
 * or bottom edge, so the writer can see the overflow before printing; floating
 * point noise below a billionth of a millimetre counts as on the edge. The list
 * is empty when the document holds no stock, or a stock whose size or grid is
 * not one the schema accepts.
 */
export function sheetFramesOf(document) {
  const stock = document?.stock;
  const page = document?.page;
  if (!stock || !page) {
    return [];
  }
  const width = number(stock.width);
  const height = number(stock.height);
  const rows = number(stock.rows);
  const columns = number(stock.columns);
  if (
    !(width > 0) ||
    !(height > 0) ||
    !Number.isInteger(rows) ||
    rows < 1 ||
    !Number.isInteger(columns) ||
    columns < 1
  ) {
    return [];
  }
  const marginLeft = number(stock.margin_left);
  const marginTop = number(stock.margin_top);
  const horizontalPitch = number(stock.horizontal_pitch);
  const verticalPitch = number(stock.vertical_pitch);
  const pageWidth = number(page.width);
  const pageHeight = number(page.height);
  const edge = 1e-9;
  const frames = [];
  for (let row = 0; row < rows; row += 1) {
    for (let column = 0; column < columns; column += 1) {
      const x = marginLeft + column * horizontalPitch;
      const y = marginTop + row * verticalPitch;
      frames.push({
        index: frames.length + 1,
        row,
        column,
        x,
        y,
        width,
        height,
        at: `${roundPlace(x)}, ${roundPlace(y)} mm`,
        outside:
          x < -edge ||
          y < -edge ||
          x + width > pageWidth + edge ||
          y + height > pageHeight + edge,
      });
    }
  }
  return frames;
}
