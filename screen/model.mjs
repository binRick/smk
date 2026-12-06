// Pure helpers for the broadcast screen: no DOM, no clock.

export const DIRECTIONS = ["left", "right", "up", "down"];
export const BUTTON_ORDER = [...DIRECTIONS, "accel", "brake", "item", "hop"]; // the referee's GAME_BUTTONS order
const ARROWS = { up: "↑", down: "↓", left: "←", right: "→" };
const NAMES = { accel: "ACCEL", brake: "BRAKE", item: "ITEM", hop: "HOP" };

/** The buttons in pad order (directions first), without unknown names or repeats. */
export function ordered(buttons) {
  const set = new Set(buttons);
  return BUTTON_ORDER.filter(b => set.has(b));
}

/** "← + ACCEL", "→ + ACCEL + HOP", "← steer", "↓ aim" (up and down aim a thrown item), or "" for no buttons. */
function label(buttons) {
  const b = ordered(buttons);
  const dirs = b.filter(x => x in ARROWS).map(x => ARROWS[x]);
  const acts = b.filter(x => x in NAMES).map(x => NAMES[x]);
  if (acts.length) return [...dirs, ...acts].join(" + ");
  if (!dirs.length) return "";
  const verb = b.includes("left") || b.includes("right") ? "steer" : "aim";
  return `${dirs.join(" + ")} ${verb}`;
}

/** Runs of identical frames, merged into labelled segments. */
export function mergeSegments(plan) {
  const segs = [];
  plan.forEach((frame, i) => {
    const buttons = ordered(frame);
    const last = segs[segs.length - 1];
    if (last && last.buttons.join() === buttons.join()) last.length += 1;
    else segs.push({ start: i, length: 1, buttons, label: label(buttons) || "nothing" });
  });
  return segs;
}

export function holdingText(buttons) {
  return label(buttons) || "(nothing)";
}

/** Bar heights 0..1 for answer times, clipped at cap seconds. */
export function sparkHeights(values, cap = 6) {
  return values.map(v => Math.min(1, Math.max(0, v / cap)));
}

const pad2 = n => String(n).padStart(2, "0");

/** Race time (centiseconds) as the game shows it: 0'44"67; "—" before the first facts. */
export function formatRaceTime(cs) {
  if (cs === null || cs === undefined) return "—";
  const c = Math.max(0, Math.floor(cs));
  return `${Math.floor(c / 6000)}'${pad2(Math.floor(c / 100) % 60)}"${pad2(c % 100)}`;
}

/** 1 -> "1st", 2 -> "2nd"; "—" when unknown. */
export function ordinal(n) {
  if (n === null || n === undefined) return "—";
  const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${n}${s}`;
}

/** Real time: "0:33", "1:02:05". */
export function formatReal(s) {
  const t = Math.floor(Math.max(0, s) + 1e-6);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60;
  return h ? `${h}:${pad2(m)}:${pad2(sec)}` : `${m}:${pad2(sec)}`;
}

/** Seconds a pending answer has been thought about so far. */
export function pendingSeconds(since_ms, now_ms) {
  return Math.max(0, (now_ms - since_ms) / 1000);
}
