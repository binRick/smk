// An SNES pad as an SVG string, labelled with Super Mario Kart's buttons. Each button element carries data-btn (its
// SNES name or pad direction); a held button has class "on" and fill = the seat colour on that same element.

const IDLE = "#262d37", IDLE_EDGE = "#343c48", INK = "#0b0e12", GLYPH = "#56606d", TEXT = "#c4ccd6", UNUSED = "#4b5563";
const FONT = 'font-family="Avenir Next Condensed,Avenir Next,Helvetica,sans-serif" font-weight="800"';

// SNES button -> the game button it is mapped to (B = accel, Y = brake, A = item; X is not used).
const FACE = [
  { btn: "X", game: null, cx: 178, cy: 41 },
  { btn: "Y", game: "brake", cx: 152, cy: 66 },
  { btn: "A", game: "item", cx: 204, cy: 66 },
  { btn: "B", game: "accel", cx: 178, cy: 91 },
];
const DPAD = [
  { btn: "up", x: 55, y: 39, arrow: "M64 43 l5 7 h-10z" },
  { btn: "down", x: 55, y: 75, arrow: "M64 89 l5 -7 h-10z" },
  { btn: "left", x: 37, y: 57, arrow: "M41 66 l7 -5 v10z" },
  { btn: "right", x: 73, y: 57, arrow: "M87 66 l-7 -5 v10z" },
];
const SHOULDERS = [{ btn: "L", game: null, x: 18 }, { btn: "R", game: "hop", x: 156 }];

function look(on, color) {
  return on
    ? `class="btn on" fill="${color}" stroke="${color}" style="filter:drop-shadow(0 0 5px ${color})"`
    : `class="btn" fill="${IDLE}" stroke="${IDLE_EDGE}"`;
}

export function controllerSvg(color, held) {
  const h = new Set(held);
  const parts = ['<svg class="pad" viewBox="0 0 240 120" xmlns="http://www.w3.org/2000/svg">'];
  for (const s of SHOULDERS) {
    const on = s.game !== null && h.has(s.game);
    const text = s.game ? `${s.btn} · ${s.game.toUpperCase()}` : s.btn;
    parts.push(`<rect data-btn="${s.btn}" ${look(on, color)} x="${s.x}" y="0" width="66" height="24" rx="10" stroke-width="1.5"/>`,
      `<text x="${s.x + 33}" y="11" text-anchor="middle" font-size="9" letter-spacing="1" ${FONT} fill="${on ? INK : s.game ? TEXT : UNUSED}">${text}</text>`);
  }
  parts.push('<rect x="3" y="14" width="234" height="104" rx="52" fill="#141920" stroke="#2c3440" stroke-width="2"/>',
    `<rect x="55" y="57" width="18" height="18" fill="${IDLE}"/>`);
  for (const d of DPAD) {
    const on = h.has(d.btn);
    parts.push(`<rect data-btn="${d.btn}" ${look(on, color)} x="${d.x}" y="${d.y}" width="18" height="18" rx="3" stroke-width="0"/>`,
      `<path d="${d.arrow}" fill="${on ? INK : GLYPH}"/>`);
  }
  parts.push(`<rect x="99" y="80" width="17" height="6" rx="3" fill="${IDLE}" transform="rotate(-25 107 83)"/>`,
    `<rect x="123" y="80" width="17" height="6" rx="3" fill="${IDLE}" transform="rotate(-25 131 83)"/>`);
  for (const f of FACE) {
    const on = f.game !== null && h.has(f.game);
    const text = f.game ? f.game.toUpperCase() : f.btn;
    parts.push(`<circle data-btn="${f.btn}" ${look(on, color)} cx="${f.cx}" cy="${f.cy}" r="${f.game ? 15 : 11}" stroke-width="1.5"/>`,
      `<text x="${f.cx}" y="${f.cy + 3}" text-anchor="middle" font-size="${f.game ? 8.5 : 8}" ${FONT} fill="${on ? INK : f.game ? TEXT : UNUSED}">${text}</text>`);
  }
  parts.push("</svg>");
  return parts.join("");
}
