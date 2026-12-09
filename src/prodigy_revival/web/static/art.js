// Original pixel artwork for Prodigy Classic Revival, drawn in code with the 16-color EGA palette.
// Nothing here is copied from the historical service; it is drawn in a period style.

export const EGA = {
  black: "#000000", blue: "#0000aa", green: "#00aa00", cyan: "#00aaaa", red: "#aa0000", magenta: "#aa00aa",
  brown: "#aa5500", lgray: "#aaaaaa", dgray: "#555555", lblue: "#5555ff", lgreen: "#55ff55", lcyan: "#55ffff",
  lred: "#ff5555", lmagenta: "#ff55ff", yellow: "#ffff55", white: "#ffffff",
};
const C = EGA;

// Make a crisp canvas of w x h logical pixels, displayed at `scale`.
export function pixelCanvas(w, h, scale = 2, label = "") {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  c.style.width = `${w * scale}px`; c.style.height = `${h * scale}px`;
  c.className = "px";
  if (label) { c.setAttribute("role", "img"); c.setAttribute("aria-label", label); } else { c.setAttribute("aria-hidden", "true"); }
  const g = c.getContext("2d");
  g.imageSmoothingEnabled = false;
  return [c, g];
}

function r(g, col, x, y, w = 1, h = 1) { g.fillStyle = col; g.fillRect(x, y, w, h); }
function disc(g, col, cx, cy, rad) {
  for (let y = -rad; y <= rad; y++) for (let x = -rad; x <= rad; x++) if (x * x + y * y <= rad * rad + rad * 0.6) r(g, col, cx + x, cy + y);
}
function line(g, col, x0, y0, x1, y1) {
  const n = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0)) || 1;
  for (let i = 0; i <= n; i++) r(g, col, Math.round(x0 + (x1 - x0) * i / n), Math.round(y0 + (y1 - y0) * i / n));
}
function cloud(g, x, y, body = C.white, shade = C.lgray) {
  disc(g, shade, x + 7, y + 6, 5); disc(g, shade, x + 14, y + 4, 6); disc(g, shade, x + 20, y + 7, 4);
  r(g, shade, x + 3, y + 7, 21, 5);
  disc(g, body, x + 7, y + 5, 4); disc(g, body, x + 14, y + 3, 5); disc(g, body, x + 20, y + 6, 3);
  r(g, body, x + 4, y + 6, 19, 4);
}
function sun(g, cx, cy, rad = 6) {
  for (let a = 0; a < 8; a++) {
    const dx = Math.round(Math.cos(a * Math.PI / 4) * (rad + 4)), dy = Math.round(Math.sin(a * Math.PI / 4) * (rad + 4));
    line(g, C.yellow, cx + Math.round(dx * 0.7), cy + Math.round(dy * 0.7), cx + dx, cy + dy);
  }
  disc(g, C.brown, cx, cy, rad); disc(g, C.yellow, cx - 1, cy - 1, rad - 1);
}

// --- weather symbols (32x32) --------------------------------------------------------------------
export function weatherIcon(kind, scale = 2) {
  const label = { sun: "Sunny", partly: "Partly cloudy", cloudy: "Cloudy", rain: "Rain", snow: "Snow", storm: "Thunderstorms", fog: "Fog", wind: "Windy", none: "Conditions" }[kind] || "Weather";
  const [c, g] = pixelCanvas(32, 32, scale, label);
  switch (kind) {
    case "sun": sun(g, 16, 16, 7); break;
    case "partly": sun(g, 11, 11, 6); cloud(g, 5, 14); break;
    case "cloudy": cloud(g, 1, 6, C.lgray, C.dgray); cloud(g, 5, 14); break;
    case "rain": cloud(g, 3, 3, C.lgray, C.dgray);
      for (let i = 0; i < 6; i++) line(g, C.lblue, 6 + i * 4, 18 + (i % 2) * 3, 4 + i * 4, 23 + (i % 2) * 3); break;
    case "snow": cloud(g, 3, 3, C.white, C.lgray);
      for (const [x, y] of [[7, 19], [14, 22], [21, 19], [10, 27], [18, 28], [25, 25]]) {
        r(g, C.white, x - 1, y, 3, 1); r(g, C.white, x, y - 1, 1, 3); r(g, C.lcyan, x, y);
      } break;
    case "storm": cloud(g, 3, 3, C.lgray, C.dgray);
      for (const [x, y] of [[13, 15], [12, 16], [11, 17], [10, 18], [14, 18], [13, 19], [12, 20], [11, 21], [10, 22], [9, 23]]) r(g, C.yellow, x, y, 3, 1);
      line(g, C.lblue, 22, 18, 20, 23); line(g, C.lblue, 26, 18, 24, 23); break;
    case "fog": for (let i = 0; i < 5; i++) r(g, i % 2 ? C.lgray : C.white, 3 + (i % 2) * 3, 8 + i * 4, 24, 2); break;
    case "wind": for (const [y, w] of [[9, 22], [15, 26], [21, 18]]) { r(g, C.white, 3, y, w, 2); r(g, C.white, 3 + w, y - 2, 2, 2); } break;
    default: cloud(g, 3, 9, C.lgray, C.dgray);
  }
  return c;
}

// --- section icons (24x24) ----------------------------------------------------------------------
export function sectionIcon(kind, scale = 2) {
  const [c, g] = pixelCanvas(24, 24, scale, kind);
  const box = (col) => { r(g, C.black, 1, 1, 22, 22); r(g, col, 2, 2, 20, 20); };
  switch (kind) {
    case "news": box(C.white);
      r(g, C.black, 4, 4, 16, 3); for (let i = 0; i < 6; i++) r(g, C.dgray, 4, 9 + i * 2, i % 3 === 2 ? 10 : 16, 1);
      r(g, C.lblue, 14, 9, 6, 5); break;
    case "weather": box(C.lblue); sun(g, 9, 9, 4); cloud(g, 6, 11); break;
    case "sports": box(C.green); disc(g, C.brown, 12, 12, 7); line(g, C.white, 8, 12, 16, 12);
      for (let x = 9; x <= 15; x += 2) r(g, C.white, x, 11, 1, 3); break;
    case "markets": box(C.black); for (let i = 0; i < 4; i++) r(g, C.dgray, 3, 5 + i * 4, 18, 1);
      line(g, C.lgreen, 3, 18, 8, 13); line(g, C.lgreen, 8, 13, 12, 15); line(g, C.lgreen, 12, 15, 20, 5); break;
    case "mail": box(C.lcyan); r(g, C.white, 4, 7, 16, 11); r(g, C.black, 4, 7, 16, 1); r(g, C.black, 4, 17, 16, 1);
      line(g, C.black, 4, 7, 12, 13); line(g, C.black, 19, 7, 12, 13); r(g, C.red, 15, 9, 3, 3); break;
    case "boards": box(C.brown); r(g, C.white, 4, 5, 7, 6); r(g, C.yellow, 13, 6, 7, 6); r(g, C.lcyan, 6, 13, 8, 7);
      r(g, C.red, 7, 5, 1, 1); r(g, C.red, 16, 6, 1, 1); r(g, C.red, 10, 13, 1, 1); break;
    case "shop": box(C.magenta); r(g, C.yellow, 5, 9, 14, 11); r(g, C.brown, 5, 9, 14, 1);
      line(g, C.white, 8, 9, 9, 5); line(g, C.white, 9, 5, 15, 5); line(g, C.white, 15, 5, 16, 9); break;
    case "games": box(C.red); r(g, C.white, 5, 5, 14, 14); r(g, C.black, 5, 5, 14, 1);
      for (const [x, y] of [[8, 8], [15, 8], [11, 11], [8, 15], [15, 15]]) r(g, C.black, x, y, 2, 2); break;
    case "member": box(C.cyan); disc(g, C.yellow, 12, 8, 3); r(g, C.blue, 7, 13, 10, 7); r(g, C.yellow, 11, 13, 2, 3); break;
    case "help": box(C.yellow); r(g, C.blue, 9, 5, 6, 2); r(g, C.blue, 14, 6, 2, 5); r(g, C.blue, 11, 11, 4, 2);
      r(g, C.blue, 11, 13, 2, 3); r(g, C.blue, 11, 18, 2, 2); break;
    case "service": box(C.lgray); r(g, C.blue, 5, 5, 14, 3); r(g, C.white, 5, 9, 14, 10); r(g, C.blue, 7, 11, 10, 1); r(g, C.blue, 7, 14, 7, 1); break;
    case "sysop": box(C.dgray); disc(g, C.lgray, 12, 12, 7); disc(g, C.dgray, 12, 12, 3);
      for (const [x, y] of [[11, 3], [11, 19], [3, 11], [19, 11]]) r(g, C.lgray, x, y, 3, 3); break;
    default: box(C.lgray);
  }
  return c;
}

// --- advertisement art (96x56) per category -----------------------------------------------------
export function adArt(category, scale = 1) {
  const [c, g] = pixelCanvas(96, 56, scale, "");
  const bg = { computers: C.blue, modems: C.black, software: C.magenta, electronics: C.dgray, entertainment: C.black,
    finance: C.green, house: C.brown, mailorder: C.red, travel: C.lblue }[category] || C.blue;
  r(g, bg, 0, 0, 96, 56);
  const monitor = (x, y) => {
    r(g, C.lgray, x, y, 40, 30); r(g, C.dgray, x + 3, y + 3, 34, 22); r(g, C.blue, x + 4, y + 4, 32, 20);
    for (let i = 0; i < 4; i++) r(g, i ? C.white : C.yellow, x + 7, y + 7 + i * 4, i ? 20 - i * 3 : 26, 2);
    r(g, C.lgray, x + 14, y + 30, 12, 3); r(g, C.lgray, x + 6, y + 33, 28, 3);
  };
  switch (category) {
    case "computers": monitor(10, 8); r(g, C.lgray, 54, 30, 34, 14); r(g, C.dgray, 58, 34, 14, 2); r(g, C.lgreen, 80, 34, 3, 2);
      r(g, C.lgray, 54, 46, 34, 6); for (let i = 0; i < 8; i++) r(g, C.dgray, 56 + i * 4, 47, 3, 2); break;
    case "modems": r(g, C.lgray, 18, 22, 60, 16); r(g, C.dgray, 18, 36, 60, 3);
      ["#ff5555", "#55ff55", "#55ff55", "#ffff55", "#55ff55"].forEach((col, i) => r(g, col, 26 + i * 9, 27, 4, 3));
      for (let i = 0; i < 4; i++) { r(g, C.lcyan, 12 - i * 2, 8 + i * 3, 2 + i * 2, 1); r(g, C.lcyan, 82, 8 + i * 3, 2 + i * 2, 1); }
      line(g, C.yellow, 48, 6, 48, 18); break;
    case "software": for (let i = 0; i < 3; i++) {
        const x = 14 + i * 24, y = 10 + (i % 2) * 6;
        r(g, C.black, x, y, 22, 26); r(g, [C.lcyan, C.yellow, C.lgreen][i], x + 1, y + 1, 20, 24); r(g, C.lgray, x + 5, y + 1, 12, 8);
        r(g, C.white, x + 3, y + 13, 16, 9); r(g, C.blue, x + 5, y + 15, 12, 1); r(g, C.blue, x + 5, y + 18, 8, 1);
      } break;
    case "electronics": r(g, C.black, 16, 12, 64, 32); r(g, C.lgray, 18, 14, 60, 28); r(g, C.lgreen, 22, 18, 30, 12);
      r(g, C.black, 24, 21, 26, 2); r(g, C.black, 24, 25, 18, 2);
      for (let i = 0; i < 4; i++) for (let j = 0; j < 3; j++) r(g, C.dgray, 56 + i * 5, 18 + j * 6, 4, 4); break;
    case "entertainment": for (let i = 0; i < 12; i++) r(g, i % 2 ? C.yellow : C.lred, 4 + i * 8, 4, 4, 3);
      r(g, C.red, 6, 10, 84, 40); r(g, C.black, 12, 14, 72, 32); sun(g, 34, 28, 5);
      disc(g, C.white, 62, 28, 6); disc(g, C.black, 64, 26, 5); for (let i = 0; i < 12; i++) r(g, i % 2 ? C.yellow : C.lred, 4 + i * 8, 50, 4, 3); break;
    case "finance": r(g, C.white, 10, 10, 76, 36); r(g, C.green, 12, 12, 72, 32); disc(g, C.lgreen, 48, 28, 10);
      r(g, C.green, 46, 20, 4, 16); r(g, C.white, 44, 22, 8, 2); r(g, C.white, 44, 27, 8, 2); r(g, C.white, 44, 32, 8, 2);
      for (const x of [16, 74]) { r(g, C.lgreen, x, 16, 6, 6); r(g, C.lgreen, x, 34, 6, 6); } break;
    case "house": r(g, C.lblue, 0, 0, 96, 40); r(g, C.green, 0, 40, 96, 16); r(g, C.white, 30, 22, 36, 22);
      for (let i = 0; i < 14; i++) r(g, C.red, 28 + i, 22 - i, 40 - i * 2, 1); r(g, C.brown, 44, 32, 8, 12);
      r(g, C.lcyan, 34, 27, 7, 6); r(g, C.lcyan, 55, 27, 7, 6); sun(g, 82, 10, 4); break;
    case "mailorder": for (let i = 0; i < 3; i++) { const x = 10 + i * 28, y = 14 + (i % 2) * 8;
        r(g, C.brown, x, y, 24, 22); r(g, C.yellow, x, y, 24, 2); r(g, C.yellow, x + 11, y, 2, 22); r(g, C.white, x + 3, y + 8, 6, 4); } break;
    case "travel": r(g, C.blue, 0, 36, 96, 20); for (let i = 0; i < 6; i++) r(g, C.lblue, 6 + i * 16, 40 + (i % 2) * 6, 8, 1);
      sun(g, 74, 14, 6); r(g, C.white, 14, 16, 40, 4); r(g, C.white, 30, 10, 6, 16); r(g, C.white, 48, 13, 4, 4);
      r(g, C.lred, 14, 17, 40, 1); break;
    default: monitor(28, 8);
  }
  return c;
}

// --- product illustration (64x48) per department ------------------------------------------------
export function productArt(dept, scale = 2) {
  const [c, g] = pixelCanvas(64, 48, scale, `${dept} illustration`);
  r(g, C.white, 0, 0, 64, 48); r(g, C.lgray, 0, 40, 64, 8);
  switch (dept) {
    case "computers": r(g, C.lgray, 14, 6, 36, 26); r(g, C.blue, 18, 9, 28, 18); r(g, C.lcyan, 21, 12, 14, 2);
      r(g, C.dgray, 10, 33, 44, 6); r(g, C.lgray, 26, 32, 12, 2); break;
    case "electronics": r(g, C.black, 8, 10, 48, 26); r(g, C.dgray, 10, 12, 30, 22); r(g, C.lcyan, 12, 14, 26, 18);
      disc(g, C.lgray, 47, 18, 4); disc(g, C.lgray, 47, 29, 3); break;
    case "software": r(g, C.black, 16, 4, 32, 36); r(g, C.yellow, 17, 5, 30, 34); r(g, C.red, 17, 5, 30, 8); r(g, C.white, 21, 18, 22, 3); r(g, C.blue, 21, 25, 16, 2); break;
    case "books": r(g, C.red, 12, 10, 12, 30); r(g, C.blue, 24, 6, 10, 34); r(g, C.green, 34, 12, 12, 28); r(g, C.brown, 46, 14, 8, 26);
      for (const x of [14, 26, 36, 48]) r(g, C.yellow, x, 18, 4, 1); break;
    case "music": disc(g, C.black, 32, 22, 16); disc(g, C.dgray, 32, 22, 12); disc(g, C.red, 32, 22, 5); disc(g, C.white, 32, 22, 1); break;
    case "appliances": r(g, C.lgray, 18, 4, 28, 36); r(g, C.dgray, 18, 16, 28, 1); r(g, C.dgray, 40, 7, 2, 6); r(g, C.dgray, 40, 20, 2, 10); break;
    case "toys": r(g, C.red, 10, 24, 14, 14); r(g, C.yellow, 24, 24, 14, 14); r(g, C.blue, 17, 10, 14, 14); r(g, C.green, 38, 24, 14, 14);
      for (const [x, y] of [[15, 29], [29, 29], [22, 15], [43, 29]]) r(g, C.white, x, y, 4, 4); break;
    case "office": r(g, C.dgray, 10, 18, 44, 18); r(g, C.lgray, 14, 10, 36, 10); r(g, C.white, 18, 4, 28, 10); r(g, C.black, 14, 26, 36, 2); break;
    default: r(g, C.lgray, 16, 8, 32, 30);
  }
  return c;
}

// --- service logo for the sign-on screen (original, not a historical logo) -----------------------
export function logoArt(scale = 3) {
  const [c, g] = pixelCanvas(64, 40, scale, "Service emblem: a terminal with signal arcs");
  r(g, C.lgray, 14, 10, 36, 24); r(g, C.dgray, 17, 13, 30, 16); r(g, C.blue, 18, 14, 28, 14);
  r(g, C.yellow, 21, 17, 18, 2); r(g, C.white, 21, 21, 12, 2); r(g, C.lcyan, 21, 25, 16, 1);
  r(g, C.lgray, 26, 34, 12, 2); r(g, C.lgray, 18, 36, 28, 3);
  for (let i = 1; i <= 3; i++) {
    for (let a = -3; a <= 3; a++) {
      const ang = -Math.PI / 2 + a * 0.22;
      r(g, i === 3 ? C.lred : C.yellow, Math.round(32 + Math.cos(ang) * (4 + i * 3)), Math.round(9 + Math.sin(ang) * (4 + i * 3)));
    }
  }
  return c;
}

// --- envelope used by the NEW MAIL indicator ----------------------------------------------------
export function envelope(scale = 2) {
  const [c, g] = pixelCanvas(14, 10, scale, "New mail");
  r(g, C.white, 0, 0, 14, 10); r(g, C.black, 0, 0, 14, 1); r(g, C.black, 0, 9, 14, 1); r(g, C.black, 0, 0, 1, 10); r(g, C.black, 13, 0, 1, 10);
  line(g, C.black, 1, 1, 7, 6); line(g, C.black, 12, 1, 7, 6);
  return c;
}

// --- playing card (40x56) -----------------------------------------------------------------------
export function cardArt(rank, suit, hidden = false, scale = 1) {
  const [c, g] = pixelCanvas(40, 56, scale, hidden ? "Face-down card" : `${rank} of ${suit}`);
  r(g, C.black, 0, 0, 40, 56);
  if (hidden) {
    r(g, C.blue, 1, 1, 38, 54);
    for (let y = 3; y < 54; y += 4) for (let x = 3 + (y % 8 ? 2 : 0); x < 38; x += 4) r(g, C.lblue, x, y, 2, 2);
    return c;
  }
  r(g, C.white, 1, 1, 38, 54);
  const red = suit === "♥" || suit === "♦";
  g.fillStyle = red ? C.red : C.black;
  g.font = "bold 12px monospace"; g.textBaseline = "top";
  g.fillText(rank, 3, 3);
  g.font = "bold 22px serif"; g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText(suit, 20, 31);
  return c;
}
