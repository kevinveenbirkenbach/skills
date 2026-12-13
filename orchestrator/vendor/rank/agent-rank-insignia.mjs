const ranks = Object.freeze([
  ["General", "General", "Generals", "general", 4],
  ["Lieutenant General", "Generalleutnant", "Generals", "general", 3],
  ["Major General", "Generalmajor", "Generals", "general", 2],
  ["Brigadier General", "Brigadegeneral", "Generals", "general", 1],
  ["Colonel", "Oberst", "Field officers", "stab", 3],
  ["Lieutenant Colonel", "Oberstleutnant", "Field officers", "stab", 2],
  ["Major", "Major", "Field officers", "stab", 1],
  ["Staff Captain", "Stabshauptmann", "Captains", "star", 4],
  ["Captain", "Hauptmann", "Captains", "star", 3],
  ["First Lieutenant", "Oberleutnant", "Lieutenants", "star", 2],
  ["Second Lieutenant", "Leutnant", "Lieutenants", "star", 1],
  ["Senior Staff Sergeant", "Oberstabsfeldwebel", "Senior NCOs", "tresse", 3, true],
  ["Staff Sergeant", "Stabsfeldwebel", "Senior NCOs", "tresse", 2, true],
  ["Chief Sergeant", "Hauptfeldwebel", "Senior NCOs", "tresse", 1, true],
  ["Senior Sergeant", "Oberfeldwebel", "Senior NCOs", "tresse", 2],
  ["Sergeant", "Feldwebel", "Senior NCOs", "tresse", 1],
  ["Staff Junior NCO", "Stabsunteroffizier", "Junior NCOs", "tresse", 0, true],
  ["Junior NCO", "Unteroffizier", "Junior NCOs", "tresse", 0],
  ["Staff Corporal", "Stabskorporal", "Enlisted ranks", "angle", 2],
  ["Corporal", "Korporal", "Enlisted ranks", "angle", 1],
  ["Senior Staff Private", "Oberstabsgefreiter", "Enlisted ranks", "stripe", 5],
  ["Staff Private", "Stabsgefreiter", "Enlisted ranks", "stripe", 4],
  ["Chief Private", "Hauptgefreiter", "Enlisted ranks", "stripe", 3],
  ["Senior Private", "Obergefreiter", "Enlisted ranks", "stripe", 2],
  ["Private", "Gefreiter", "Enlisted ranks", "stripe", 1],
  ["Rifleman", "Schütze", "Enlisted ranks", "recruit", 0],
]);

export const RANK_LEVELS = Object.freeze(ranks.map(([name, germanName, group], i) =>
  Object.freeze({ level: i + 1, name, germanName, group }),
));

function rectangle(width, height, radius) {
  return `<rect x="2" y="2" width="${width - 4}" height="${height - 4}" rx="${radius}"/>`;
}

const shapes = new Map([
  ["rounded", [55, 42, 9, (width, height) => rectangle(width, height, 8)]],
  ["capsule", [55, 42, 9, (width, height) => rectangle(width, height, 19)]],
  ["square", [64, 64, 0, (width, height) => rectangle(width, height, 2)]],
  ["rectangle", [36, 68, 4, (width, height) => rectangle(width, height, 2)]],
  ["circle", [64, 64, 0, () => '<circle cx="32" cy="32" r="30"/>']],
  ["hexagon", [64, 64, 0, () => '<path d="M32 2 61 17v30L32 62 3 47V17Z"/>']],
  ["shield", [64, 64, 0, () => '<path d="M4 4h56v29c0 12-10 23-28 29C14 56 4 45 4 33Z"/>']],
]);

const flavors = new Map([
  [undefined, ["Neutral", ""]],
  ["army", ["Army", '<path d="M5 8h20v2.5H5Z"/>']],
  ["air-force", ["Air Force", '<path d="m2 2 13 3 13-3-4 5-9 4-9-4Z"/>']],
  ["navy", ["Navy", '<path d="M6 4h18v2H6Zm-3 5h24v2H3Z"/>']],
  ["medical", ["Medical Service", '<path d="M15 0v12m5-10c-9-3-11 2-5 4 5 1 4 4-3 4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>']],
]);

const shapeAliases = new Map([
  ["abgerundet", "rounded"], ["kapsel", "capsule"], ["eckig", "square"],
  ["rund", "circle"], ["sechseck", "hexagon"], ["schild", "shield"],
]);
const flavorAliases = new Map([
  ["heer", "army"], ["luftwaffe", "air-force"], ["marine", "navy"], ["sanitaet", "medical"],
]);

export const BADGE_SHAPES = Object.freeze([...shapes.keys()]);
export const BADGE_FLAVORS = Object.freeze([...flavors.keys()].filter(Boolean));
export const BADGE_THEMES = Object.freeze(["neutral", "ceremonial", "legible"]);

const rankAccents = new Map([
  ["Generals", ["#ffd681", "#694200", "12 3 2 3"]],
  ["Field officers", ["#e6f0ff", "#324661", "9 3"]],
  ["Captains", ["#ffba94", "#712d14", "7 2 1 2"]],
  ["Lieutenants", ["#afe0ff", "#164c73", "5 3"]],
  ["Senior NCOs", ["#bcebd7", "#185341", "4 2"]],
  ["Junior NCOs", ["#e1ccff", "#4d2a77", "3 3"]],
  ["Enlisted ranks", ["#d8e2a2", "#49540b", "2 4"]],
]);

const symbolPaths = [
  "M4 1C1 1 1 3 1 7s0 6 3 6 3-2 3-6 0-6-3-6Z",
  "M1.3 3.2 4.5 1v12m-2.9 0h5.2",
  "M1 3.7C1 .2 7 .1 7 3.6c0 2.8-6 5.2-6 9.4h6",
  "M1 2.5C3-.3 7 1 7 3.8 7 5.6 5.9 7 4 7c1.9 0 3 1 3 3s-2.8 4.1-6 1.8",
  "M5.5 1 1 8.7h6.4M5.7 5.4V13",
  "M7 1H1.5v5.7C4 4.9 7 6.3 7 9.5c0 3.2-3.6 4.7-6 2.5",
  "M6.7 1.8C2.5-.8.9 3.2 1 8.7c.1 4 2.2 4.9 4.1 4.2C8.5 11.6 7.2 5 3.6 6.2 2.3 6.6 1.4 7.5 1 8.7",
  "M1 1h6L2.6 13",
  "M4 7C.2 5.9 0 1 4 1s3.8 4.9 0 6C-.2 8.1-.1 13 4 13s4.2-4.9 0-6Z",
  "M1.3 12.2c4.2 2.6 5.8-1.4 5.7-6.9C6.9 1.3 4.8.4 2.9 1.1-.5 2.4.8 9 4.4 7.8 5.7 7.4 6.6 6.5 7 5.3",
  "M.7 13 4 1l3.3 12M1.7 9h4.6",
  "M1.2 13V1h2.5c4.4 0 4.5 5.8.2 5.8H1.2m2.8 0c4.6 0 4.4 6.2 0 6.2H1.2",
  "M6.9 2.7C5.4 0 1 .3 1 6.9s4.3 7 5.9 4.4",
  "M1.3 13V1h1.9C6 1 7 3.2 7 7s-1 6-3.8 6Z",
  "M7 1H1.2v12H7M1.2 6.8h4.5",
  "M7 1H1.2v12m0-6.2h4.5",
  "M6.8 2.6C5.3 0 1 .3 1 7s5 7.2 6 4.1V7.5H4.4",
  "M1.1 1v12M6.9 1v12M1.1 7h5.8",
  "M1.3 1h5.4M4 1v12m-2.7 0h5.4",
  "M2.4 1H7v8.4c0 4.4-5.3 4.8-6.1 1",
  "M1.2 1v12M6.8 1 1.2 7l5.8 6",
  "M1.3 1v12H7",
  "M.9 13V1L4 7l3.1-6v12",
  "M1 13V1l6 12V1",
  "M4 1C1.2 1 .8 3.5.8 7s.4 6 3.2 6 3.2-2.5 3.2-6S6.8 1 4 1Z",
  "M1.3 13V1h2.5c4.3 0 4.3 6.3 0 6.3H1.3",
  "M4 1C1.2 1 .8 3.5.8 7s.4 6 3.2 6 3.2-2.5 3.2-6S6.8 1 4 1Zm.8 9.1L7.5 13",
  "M1.3 13V1h2.5c4.3 0 4.3 6.3 0 6.3H1.3m2.9 0L7 13",
  "M6.8 2.3C4-1.2-.2 2.3 1.5 5.2c1 1.7 4 1.7 5.1 3.4 2 3.1-2.7 6.2-5.7 2.9",
  "M.6 1h6.8M4 1v12",
  "M1 1v8.2c0 5 6 5 6 0V1",
  "M.8 1 4 13 7.2 1",
  "M.6 1 2 13 4 6l2 7L7.4 1",
  "M1 1l6 12M7 1 1 13",
  "M.8 1 4 7l3.2-6M4 7v6",
  "M1 1h6L1 13h6",
];

// Exception: These visual bounds include stroke caps and curve extrema. Remeasure them when changing the corresponding paths.
const symbolBounds = [
  [-0.07685, -0.075, 8.1537, 14.15],
  [0.225, -0.0749, 7.65, 14.1499],
  [-0.075, -0.05057, 8.15, 14.1256],
  [-0.075, -0.12846, 8.15, 13.9629],
  [-0.07492, -0.075, 8.54992, 14.15],
  [-0.075, -0.075, 8.15, 14.1846],
  [-0.08021, -0.08794, 8.23526, 14.2694],
  [-0.075, -0.075, 8.14995, 14.15],
  [-0.18761, -0.075, 8.37522, 14.15],
  [-0.15505, -0.18148, 8.23526, 14.2694],
  [-0.375, -0.0747, 8.75, 14.1497],
  [0.125, -0.075, 8.32541, 14.15],
  [-0.075, 0.0342, 8.05, 13.8245],
  [0.225, -0.075, 7.85, 14.15],
  [0.125, -0.075, 7.95, 14.15],
  [0.125, -0.075, 7.95, 14.15],
  [-0.075, 0.0157, 8.15, 13.9707],
  [0.025, -0.075, 7.95, 14.15],
  [0.225, -0.075, 7.55, 14.15],
  [-0.175, -0.075, 8.25, 14.1451],
  [0.125, -0.075, 7.95, 14.15],
  [0.225, -0.075, 7.85, 14.15],
  [-0.175, -0.07467, 8.35, 14.1497],
  [-0.075, -0.075, 8.15, 14.15],
  [-0.275, -0.075, 8.55, 14.15],
  [0.225, -0.075, 7.875, 14.15],
  [-0.275, -0.075, 8.85, 14.15],
  [0.225, -0.075, 7.875, 14.15],
  [-0.175, -0.19594, 8.3244, 14.1684],
  [-0.475, -0.075, 8.95, 14.15],
  [-0.075, -0.075, 8.15, 14.1],
  [-0.275, -0.075, 8.55, 14.1497],
  [-0.475, -0.075, 8.95, 14.1496],
  [-0.075, -0.075, 8.15, 14.15],
  [-0.275, -0.075, 8.55, 14.15],
  [-0.075, -0.075, 8.15, 14.15],
];
const rankBounds = [
  [2, 0.148, 26, 23.852],
  [2, 0.26, 26, 23.74],
  [2, 3.6, 26, 20.4],
  [2, 2.28, 26, 21.72],
  [2, 0.26, 26, 20.74],
  [2, 3.6, 26, 17.4],
  [2, 2.28, 26, 18.72],
  [2.1828, 1.6628, 25.6344, 19.9144],
  [4.286, 1.786, 21.428, 17.028],
  [4.66, 5.46, 20.68, 9.68],
  [8.708, 4.008, 12.584, 12.584],
  [2.75, 1.5, 24.5, 17.75],
  [2.75, 1.5, 24.5, 17.75],
  [2.75, 1.5, 24.5, 17.75],
  [2.75, 3.5, 24.5, 15.75],
  [2.75, 3.5, 24.5, 15.75],
  [2.75, 2.75, 24.5, 17.5],
  [2.75, 3.75, 24.5, 15.5],
  [5, 4.5, 20, 13.2],
  [5, 7.5, 20, 7.2],
  [0.1, 3, 27.4, 16],
  [2.6, 3, 22.4, 16],
  [5.1, 3, 17.4, 16],
  [7.6, 3, 12.4, 16],
  [10.1, 3, 7.4, 16],
  [9.95, 5.95, 10.1, 10.1],
];
const deviceBounds = {
  "army": [5, 8, 20, 2.5],
  "air-force": [2, 2, 26, 9],
  "navy": [3, 4, 24, 7],
  "medical": [10.7487, -0.85, 10.1013, 13.7],
};

const starPositions = [
  [],
  [[15, 8, 1.3]],
  [[10, 8, 1], [20, 8, 1]],
  [[15, 4, .85], [9, 12, .85], [21, 12, .85]],
  [[15, 3.8, .83], [7, 9.2, .83], [23, 9.2, .83], [15, 14.6, .83]],
];

function star(x, y, scale) {
  return `<path transform="translate(${x} ${y}) scale(${scale})" d="M0-4.4 1.6-1.6 4.4 0 1.6 1.6 0 4.4-1.6 1.6-4.4 0-1.6-1.6Z"/>`;
}

function officerMark(style, count) {
  const stars = starPositions[count].map(([x, y, scale]) => star(x, y, scale)).join("");
  if (style === "star") {
    return `<g transform="translate(-1.5 1.5) scale(1.1)">${stars}</g>`;
  }
  const wreath = '<path d="M2 7c1 7 5 12 13 14C23 19 27 14 28 7l-4.3 2-1.6 5.2-7.1 4-7.1-4L6.3 9Z"/>';
  const lower = style === "general" ? '<path d="M9 22h12v2H9Z"/>' : "";
  return `${wreath}${lower}${stars}`;
}

function chevrons(count, start, halfWidth, spacing) {
  return Array.from({ length: count }, (_, i) => {
    const y = start + i * spacing;
    return `<path d="M${15 - halfWidth} ${y} 15 ${y - 4.5} ${15 + halfWidth} ${y}v2.7L15 ${y - 1.8} ${15 - halfWidth} ${y + 2.7}Z"/>`;
  }).join("");
}

function nonOfficerMark(style, count, device) {
  if (style === "angle") return chevrons(count, count === 1 ? 12 : 9, 10, 6);
  if (style === "recruit") {
    return '<circle cx="15" cy="11" r="4" fill="none" stroke="currentColor" stroke-width="2.1"/>';
  }
  if (style === "stripe") {
    return Array.from({ length: count }, (_, i) => {
      const x = 14.4 - (count - 1) * 2.5 + i * 5;
      return `<path d="M${x} 3h3.1l-4.3 16h-3.1Z"/>`;
    }).join("");
  }
  if (count === 0 && device) {
    return '<rect x="4" y="4" width="22" height="15" rx="2" fill="none" stroke="currentColor" stroke-width="2.5"/>';
  }
  const frame = '<path d="M4 5v10a3 3 0 0 0 3 3h16a3 3 0 0 0 3-3V5" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>';
  return `${frame}${chevrons(count, device ? 6 : 8, 6, 4)}${device ? star(15, 16, .64) : ""}`;
}

const navyBands = [
  [4, 2, 2, 2], [4, 2, 2], [4, 2], [4],
  [2, 2, 4, 2], [2, 4, 2], [2, 1, 2],
  [2, 2, 2, 2], [2, 2, 2], [2, 2], [2],
];

function bandStackHeight(bands) {
  return bands.reduce((total, width) => total + width, 0) + (bands.length - 1) * 2.4;
}

function navyOfficerMark(level) {
  const bands = navyBands[level - 1];
  let y = 11 - bandStackHeight(bands) / 2;
  return bands.map((height) => {
    const rect = `<rect x="4" y="${y.toFixed(2)}" width="22" height="${height}"/>`;
    y += height + 2.4;
    return rect;
  }).join("");
}

function rankMark(level, flavor, device) {
  const [, , , style, count, crossed] = ranks[level - 1];
  const officer = level <= 11;
  const mark = officer
    ? (flavor === "navy" ? navyOfficerMark(level) : officerMark(style, count))
    : nonOfficerMark(style, count, crossed);
  return device
    ? `<g transform="translate(3 0) scale(.8)">${mark}</g><g transform="translate(5.7 17) scale(.62)">${device}</g>`
    : mark;
}

function luminance(color) {
  const channels = color.slice(1).match(/../g).map((hex) => Number.parseInt(hex, 16) / 255);
  const linear = channels.map((channel) =>
    channel <= .04045 ? channel / 12.92 : ((channel + .055) / 1.055) ** 2.4,
  );
  return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2];
}

export function formatRankPriority({ priority, digits, base = 10 }) {
  if (!Number.isInteger(digits) || digits < 1 || digits > 5) {
    throw new RangeError("digits must be an integer from 1 to 5.");
  }
  if (!Number.isInteger(base) || base < 2 || base > 36) {
    throw new RangeError("base must be an integer from 2 to 36.");
  }
  if (!Number.isInteger(priority) || priority < 0 || priority >= base ** digits) {
    throw new RangeError(`priority must be a non-negative integer that fits in ${digits} ${digits === 1 ? "digit" : "digits"} in base ${base}.`);
  }
  return priority.toString(base).toUpperCase().padStart(digits, "0");
}

function symbolPath(digit, base) {
  const zeroSlash = digit === "0" && base >= 25 ? "M2.4 9.4l3.2-4.8" : "";
  return symbolPaths[Number.parseInt(digit, 36)] + zeroSlash;
}

function renderDigits(label, width, height, base) {
  const horizontal = width > height;
  const x = horizontal ? (width + 36) / 2 : width / 2;
  const y = horizontal ? 11 : height / 2 + 1;
  const scale = horizontal ? 1 : .77;
  const spacing = 9.2;
  const centerOffset = (label.length - 1) * spacing / 2;
  const paths = Array.from(label, (digit, i) => {
    const offset = i * spacing - centerOffset - 4;
    return `<path d="${symbolPath(digit, base)}" transform="translate(${offset} 0)"/>`;
  }).join("");
  return `<g transform="translate(${x} ${y}) scale(${scale} 1.42)" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">${paths}</g>`;
}

function emblemBounds(level, flavor) {
  const navyHeight = flavor === "navy" && level <= navyBands.length
    ? bandStackHeight(navyBands[level - 1])
    : 0;
  const [x, y, width, height] = navyHeight
    ? [4, 11 - navyHeight / 2, 22, navyHeight]
    : rankBounds[level - 1];
  if (!flavor) return [x, y, width, height];
  const [dx, dy, dw, dh] = deviceBounds[flavor];
  const left = Math.min(3 + x * .8, 5.7 + dx * .62);
  const top = Math.min(y * .8, 17 + dy * .62);
  const right = Math.max(3 + (x + width) * .8, 5.7 + (dx + dw) * .62);
  const bottom = Math.max((y + height) * .8, 17 + (dy + dh) * .62);
  return [left, top, right - left, bottom - top];
}

function legibleLayout({ label, base, level, flavor, shape, badgeWidth, badgeHeight }) {
  const horizontal = badgeWidth > badgeHeight;
  const inkHeight = horizontal ? 28 : 20;
  const glyphs = Array.from(label, digit => symbolBounds[Number.parseInt(digit, 36)]);
  const spacing = horizontal ? 1.4 : 1.05;
  const spaces = (glyphs.length - 1) * spacing;
  const naturalWidth = glyphs.reduce((sum, [, , width]) => sum + width, 0);
  const maxLabelWidth = shape === "shield" ? 36 : badgeWidth - 16;
  const scaleX = horizontal ? 1.16 : Math.min(.85, (maxLabelWidth - spaces) / naturalWidth);
  const labelWidth = naturalWidth * scaleX + spaces;
  const [markX, markY, markWidth, markHeight] = emblemBounds(level, flavor);
  const markScaleY = inkHeight / markHeight;
  const markScaleX = Math.min(markScaleY, 26 / markWidth);
  const emblemWidth = markWidth * markScaleX;
  const gap = 4;
  const contentWidth = emblemWidth + gap + labelWidth;
  const padding = shape === "capsule" ? 9 : 5;
  const width = horizontal ? Math.max(badgeHeight + 1, Math.ceil(contentWidth + 2 * padding)) : badgeWidth;
  const margin = (width - contentWidth) / 2;
  const emblemLeft = horizontal ? margin : (width - emblemWidth) / 2;
  const emblemTop = horizontal ? (badgeHeight - inkHeight) / 2 : badgeHeight / 2 - 25;
  const labelTop = horizontal ? emblemTop : badgeHeight / 2 - 2;
  let next = horizontal ? margin + emblemWidth + gap : (width - labelWidth) / 2;
  const paths = glyphs.map(([x, y, width, height], index) => {
    const scaleY = inkHeight / height;
    const left = next - x * scaleX;
    next += width * scaleX + spacing;
    return `<path d="${symbolPath(label[index], base)}" transform="translate(${left} ${labelTop - y * scaleY}) scale(${scaleX} ${scaleY})"/>`;
  }).join("");
  return {
    width,
    position: `translate(${emblemLeft - markX * markScaleX} ${emblemTop - markY * markScaleY}) scale(${markScaleX} ${markScaleY})`,
    number: `<g class="rank-badge__label" fill="none" stroke="currentColor" stroke-width="2.15" stroke-linecap="round" stroke-linejoin="round">${paths}</g>`,
  };
}

function colorsFor(group, color, theme) {
  const background = luminance(color);
  const lightInk = background < .179;
  const ink = lightInk ? "#ffffff" : "#000000";
  if (theme !== "ceremonial") return [ink, ink, ""];

  const [lightAccent, darkAccent, trim] = rankAccents.get(group);
  const accent = lightInk ? lightAccent : darkAccent;
  const foreground = luminance(accent);
  const contrast = (Math.max(background, foreground) + .05) /
    (Math.min(background, foreground) + .05);
  return [ink, contrast >= 3 ? accent : ink, trim];
}

export function renderRankBadge({ level, digits, priority, shape, color, flavor, base = 10, theme = "neutral" }) {
  if (!Number.isInteger(level) || level < 1 || level > ranks.length) {
    throw new RangeError(`level must be an integer from 1 to ${ranks.length}.`);
  }
  const label = formatRankPriority({ priority, digits, base });
  const shapeName = shapeAliases.get(shape) ?? shape;
  const flavorKey = flavorAliases.get(flavor) ?? flavor;
  const themeName = theme === "festlich" ? "ceremonial" : theme;
  if (!shapes.has(shapeName)) throw new RangeError("Unsupported shape.");
  if (!flavors.has(flavorKey)) throw new RangeError("Unsupported flavor.");
  if (!BADGE_THEMES.includes(themeName)) throw new RangeError("Unsupported theme.");
  if (typeof color !== "string" || color.length !== 7 || !/^#[0-9a-f]{6}$/i.test(color)) {
    throw new TypeError("color must be a hexadecimal color in #RRGGBB format.");
  }

  const [minimum, height, digitWidth, drawOutline] = shapes.get(shapeName);
  const legible = themeName === "legible";
  const badgeWidth = minimum + digitWidth * label.length;
  const layout = legible
    ? legibleLayout({ label, base, level, flavor: flavorKey, shape: shapeName, badgeWidth, badgeHeight: height })
    : null;
  const width = layout?.width ?? badgeWidth;
  const horizontal = width > height;
  const outline = drawOutline(width, height);
  const [flavorName, device] = flavors.get(flavorKey);
  const { name, group } = RANK_LEVELS[level - 1];
  const [ink, accent, trim] = colorsFor(group, color, themeName);
  const priorityTitle = base === 10 ? label : `${priority}, displayed as ${label} in base ${base}`;
  const title = `Level ${level}, ${name}, priority ${priorityTitle}${flavorKey ? `, ${flavorName}` : ""}`;
  const number = layout?.number ?? renderDigits(label, width, height, base);
  const separator = horizontal ? "M39 10v22" : `M${width / 2 - 14} ${height / 2}h28`;
  const divider = legible ? "" : `\n    <path d="${separator}" fill="none" stroke="currentColor" stroke-opacity=".46" stroke-width="1"/>`;
  const mark = rankMark(level, flavorKey, device);
  const position = layout?.position ?? (horizontal ? "translate(8 8)" : `translate(${width / 2 - 15} ${height / 2 - 25})`);
  const ornament = trim
    ? `<g class="rank-badge__trim" fill="none" stroke="${accent}" style="stroke:var(--rank-badge-trim,${accent})" stroke-width="1.25" stroke-dasharray="${trim}" stroke-linecap="round" stroke-opacity=".82">${outline}</g>`
    : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" class="rank-badge" data-rank-badge="" data-theme="${themeName}" data-base="${base}" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-label="${title}">
  <title>${title}</title>
  <g class="rank-badge__body" fill="${color}" stroke="#111827" style="fill:var(--rank-badge-fill,${color});stroke:var(--rank-badge-edge,#111827)" stroke-width="1.5" stroke-linejoin="round">${outline}</g>${ornament ? "\n  " + ornament : ""}
  <g class="rank-badge__content" color="${ink}" style="color:var(--rank-badge-ink,${ink})" fill="currentColor">
    <g class="rank-badge__rank" color="${accent}" style="color:var(--rank-badge-accent,var(--rank-badge-ink,${accent}))" transform="${position}">${mark}</g>${divider}
    ${number}
  </g>
</svg>`;
}

export function createRankBadge(options) {
  const parsed = new DOMParser().parseFromString(renderRankBadge(options), "image/svg+xml");
  return document.importNode(parsed.documentElement, true);
}
