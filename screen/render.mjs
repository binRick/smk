// Draws one ScreenState into the page. The same state always gives the same DOM.
import { mergeSegments, holdingText, sparkHeights, formatRaceTime, formatReal, ordinal, pendingSeconds } from "./model.mjs";
import { controllerSvg } from "./controller.mjs";

const SPARK_SLOTS = 36;
const SPARK_CAP_S = 6;
const NEAR_LIMIT_S = 15; // a bar this slow is near the 20 s answer limit
const MAP_SIZE = 1024; // course units across a course map
const MAP_CELL = 8; // the minimap's point grid (referee/screen_state.py MINIMAP_STEP)
const DEFAULT_FRAMES = 12;
const LONG_SAY = 110; // characters; a longer sentence is set smaller so 200 characters still fit the card

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const secs = s => `${Number(s).toFixed(2)} s`;
const title = s => String(s).toLowerCase().replace(/(^|[-\s])(\w)/g, (m, sep, ch) => sep + ch.toUpperCase());

const SIDE_HTML = `
  <div class="who" data-k="who"></div>
  <div class="now" data-k="now"></div>
  <div class="hist" data-k="hist"></div>
  <div class="padbox"><div class="padwrap" data-k="pad"></div><div class="padcap"><span class="lbl">Holding</span><span class="hold" data-k="hold"></span></div></div>
  <div class="sparkw"><div class="lbl" data-k="sparklbl"></div><div class="spark" data-k="spark"></div></div>
  <div class="stats" data-k="stats"></div>`;

const SKELETON = `
  <div class="abs bug">
    <div class="plate l" data-k="plate-left"></div>
    <div class="mid">
      <div class="t"><span class="lbl">Race time</span><span class="mono" data-k="race"></span></div>
      <div class="score"><div class="lbl" data-k="label"></div><div class="cond big" data-k="score"></div></div>
      <div class="t r"><span class="lbl">Real time</span><span class="mono" data-k="real"></span></div>
    </div>
    <div class="plate r" data-k="plate-right"></div>
  </div>
  <div class="abs game"><img data-k="img" alt=""></div>
  <aside class="abs info">
    <div class="lbl" data-k="course"></div>
    <div class="map" data-k="map"></div>
    <div class="kart" data-k="kart-left"></div>
    <div class="kart" data-k="kart-right"></div>
    <div class="splits" data-k="splits"></div>
  </aside>
  <section class="abs side l" data-k="side-left">${SIDE_HTML}</section>
  <section class="abs side r" data-k="side-right">${SIDE_HTML}</section>
  <div class="abs tape">
    <div class="tape-head"><span class="lbl">Next <span data-k="tape-n"></span> frames · each AI's plan</span><span class="lbl" data-k="tape-where"></span></div>
    <div class="tape-body">
      <div class="tape-names" data-k="tape-names"></div>
      <div class="track" data-k="track"></div>
    </div>
  </div>`;

const views = new WeakMap();

function view(root) {
  let v = views.get(root);
  if (v) return v;
  root.classList.add("mk-screen");
  root.innerHTML = SKELETON;
  const pick = (el, k) => el.querySelector(`[data-k="${k}"]`);
  const side = el => Object.fromEntries(["who", "now", "hist", "pad", "hold", "sparklbl", "spark", "stats"].map(k => [k, pick(el, k)]));
  const sl = pick(root, "side-left"), sr = pick(root, "side-right");
  v = {
    plates: { left: pick(root, "plate-left"), right: pick(root, "plate-right") },
    race: pick(root, "race"), label: pick(root, "label"), score: pick(root, "score"), real: pick(root, "real"),
    img: pick(root, "img"), sideEls: { left: sl, right: sr }, sides: { left: side(sl), right: side(sr) },
    tapeN: pick(root, "tape-n"), tapeWhere: pick(root, "tape-where"), tapeNames: pick(root, "tape-names"),
    track: pick(root, "track"), course: pick(root, "course"), map: pick(root, "map"),
    karts: { left: pick(root, "kart-left"), right: pick(root, "kart-right") }, splits: pick(root, "splits"),
  };
  views.set(root, v);
  return v;
}

/** Set an element's markup only when it changed, so 60 fps redraws touch only what moved. */
function put(el, html) {
  if (el.__mk !== html) {
    el.innerHTML = html;
    el.__mk = html;
  }
}

function setColor(el, color) {
  if (el.style.getPropertyValue("--c") !== color) el.style.setProperty("--c", color);
}

const pending = p => p.pending_since_ms !== null && p.pending_since_ms !== undefined;

function plate(p, side) {
  const tag = `<span class="seat">${esc(p.side)}</span>`;
  const name = `<span class="cond">${esc(p.driver_label)}</span>`;
  return side === "left" ? name + tag : tag + name;
}

function whoHtml(p) {
  const sub = [p.driver_label ? `drives ${title(p.driver_label)}` : "", p.model, p.effort ? `${p.effort} effort` : ""]
    .filter(Boolean).map(esc).join(" · ");
  return `<div class="cond name">${esc(p.ai)}</div><div class="sub">${sub}</div>`;
}

function nowHtml(p, decision, now_ms) {
  if (pending(p)) {
    const t = pendingSeconds(p.pending_since_ms, now_ms).toFixed(1);
    return `<div class="meta"><span class="lbl hi">Decision ${esc(decision)} · thinking</span><span class="mono"></span></div>`
      + `<div class="q thinking">THINKING… <span class="mono">${t} s</span></div>`;
  }
  const c = p.current;
  if (!c) return `<div class="meta"><span class="lbl hi">Waiting</span><span class="mono"></span></div><div class="q quiet">No decision yet.</div>`;
  if (c.status !== "ok") {
    return `<div class="meta"><span class="lbl hi">Decision ${esc(c.decision)} · ${esc(c.status)}</span><span class="mono">${secs(c.seconds)}</span></div>`
      + `<div class="q quiet">Stood still: ${esc(c.status)}.</div>`;
  }
  return `<div class="meta"><span class="lbl hi">Decision ${esc(c.decision)} · says</span><span class="mono">${secs(c.seconds)}</span></div>`
    + `<div class="q${c.say.length > LONG_SAY ? " long" : ""}">“${esc(c.say)}”</div>`;
}

function histHtml(p) {
  // While thinking, the last answer moves down into the history so it stays on screen.
  const items = (pending(p) && p.current ? [p.current, ...p.previous] : p.previous).slice(0, 2);
  return items.map(h => {
    const text = h.status === "ok" ? esc(h.say) : `<em>stood still: ${esc(h.status)}</em>`;
    return `<div class="h"><b>#${esc(h.decision)} · ${secs(h.seconds)}</b>${text}</div>`;
  }).join("");
}

function sparkHtml(p) {
  const values = p.spark.slice(-SPARK_SLOTS);
  const heights = sparkHeights(values, SPARK_CAP_S);
  const bars = values.map((v, i) => {
    const cls = [v >= NEAR_LIMIT_S ? "near" : "", v > SPARK_CAP_S ? "over" : "", i === values.length - 1 ? "last" : ""]
      .filter(Boolean).join(" ");
    return `<i${cls ? ` class="${cls}"` : ""} style="height:${(heights[i] * 100).toFixed(1)}%"></i>`;
  });
  const empty = Array(SPARK_SLOTS - values.length).fill('<i class="empty"></i>');
  return bars.concat(empty).join("");
}

function sparkLabel(p) {
  const near = p.spark.slice(-SPARK_SLOTS).some(v => v >= NEAR_LIMIT_S);
  return `Thinking time · last ${SPARK_SLOTS} · top = ${SPARK_CAP_S} s${near ? ' · <span class="near">red ≥ 15 s</span>' : ""}`;
}

function statsHtml(st) {
  const median = st.median_s === null || st.median_s === undefined ? "—" : `${Number(st.median_s).toFixed(2)}s`;
  const cell = (v, k) => `<div><div class="v">${v}</div><div class="k">${k}</div></div>`;
  return cell(`${st.answered}/${st.total}`, "answered") + cell(median, "median") + cell(`${st.late}·${st.broken}`, "late·broken");
}

function rowHtml(p, n) {
  if (p.plan_status === "late" || p.plan_status === "broken") {
    return `<div class="row" style="--c:${esc(p.color)}"><div class="seg idle" style="left:0;width:100%">stood still: ${esc(p.plan_status)}</div></div>`;
  }
  const segs = mergeSegments(p.plan).map(s => {
    const end = s.start + s.length;
    const width = end >= n ? `${(s.length / n) * 100}%` : `calc(${(s.length / n) * 100}% - .2cqw)`;
    return `<div class="seg${s.buttons.length ? "" : " idle"}" style="left:${(s.start / n) * 100}%;width:${width}">${esc(s.label)}</div>`;
  });
  return `<div class="row${p.plan_status === "pending" ? " pending" : ""}" style="--c:${esc(p.color)}">${segs.join("")}</div>`;
}

function trackHtml(panels, frameIndex, n) {
  const rows = rowHtml(panels.left, n) + rowHtml(panels.right, n);
  const anyPlan = panels.left.plan.length || panels.right.plan.length;
  if (frameIndex === null || frameIndex === undefined) {
    return rows + (anyPlan ? '<div class="played" style="width:100%"></div>' : "");
  }
  const w = 100 / n;
  return rows + `<div class="played" style="width:${frameIndex * w}%"></div>`
    + `<div class="nowcol" style="left:${frameIndex * w}%;width:${w}%"></div>`;
}

function tapeWhere(state) {
  const { decision, decisions_total: total, frame_index: fi } = state.tape;
  const waiting = ["left", "right"].map(s => state.panels[s]).filter(pending).map(p => esc(p.ai));
  const d = `decision ${esc(decision)}${total ? ` of ${esc(total)}` : ""}`;
  if (waiting.length) return `${d} · <span class="wait">waiting for ${waiting.join(" · ")}</span>`;
  const n = Math.max(state.panels.left.plan.length, state.panels.right.plan.length) || DEFAULT_FRAMES;
  return fi === null || fi === undefined ? d : `frame ${fi + 1} of ${n} · ${d}`;
}

function mapHtml(points, karts, order) {
  const cells = points.map(([x, y]) => `M${x} ${y}h${MAP_CELL}v${MAP_CELL}h-${MAP_CELL}z`).join("");
  const dots = order.map(p => karts[p.side]).filter(k => k && k.x !== null && k.x !== undefined).reverse() // left on top
    .map(k => `<circle cx="${k.x}" cy="${k.y}" r="44" fill="${esc(k.color)}" stroke="#07090c" stroke-width="14"/>`).join("");
  return `<svg viewBox="0 0 ${MAP_SIZE} ${MAP_SIZE}" xmlns="http://www.w3.org/2000/svg">`
    + (cells ? `<path d="${cells}" fill="#3a4452"/>` : `<text x="512" y="990" text-anchor="middle" font-size="64" fill="#3a4350" font-family="Avenir Next,sans-serif" letter-spacing="8">NO MAP YET</text>`)
    + dots + "</svg>";
}

export function kartHtml(p, k, course) {
  const item = k.item ? k.item.replace(/_/g, " ").toUpperCase() : "—"; // "roulette" while the item box spins
  const head = `<div class="kh"><span class="cond">${esc(p.driver_label)}</span><span class="who2">${esc(p.ai)}</span></div>`;
  if (k.balloons !== null && k.balloons !== undefined) {
    const balloons = [...Array(3)].map((_, i) => `<i${i < k.balloons ? ' class="on"' : ""}></i>`).join("");
    return head + `<div class="kv"><div><div class="v balloons">${balloons}</div><div class="k">balloons</div></div>`
      + `<div><div class="v sm">${esc(item)}</div><div class="k">item</div></div></div>`;
  }
  const lap = k.lap === null || k.lap === undefined ? "—" : `${Math.min(k.lap, course.laps_total || k.lap)}<small>/${esc(course.laps_total ?? "?")}</small>`;
  return head + `<div class="kv"><div><div class="v">${k.finished ? "FIN" : lap}</div><div class="k">lap</div></div>`
    + `<div><div class="v">${esc(ordinal(k.place))}</div><div class="k">place</div></div>`
    + `<div><div class="v">${esc(k.coins ?? "—")}</div><div class="k">coins</div></div></div>`
    + `<div class="item"><span class="k">item</span> <span class="v sm">${esc(item)}</span></div>`;
}

function splitsHtml(course, karts, order) {
  const n = course.laps_total;
  if (!n) return "";
  const best = Math.min(...order.flatMap(p => karts[p.side].splits.filter(s => s !== null)));
  const cell = (k, i) => {
    const s = k.splits[i];
    if (s === undefined) return `<td class="${i === k.splits.length && !k.finished ? "cur" : ""}">${i === k.splits.length && !k.finished ? "now" : ""}</td>`;
    return `<td class="${s === best ? "best" : ""}">${s === null ? "—" : formatRaceTime(s)}</td>`;
  };
  const head = `<caption class="lbl">Lap splits</caption><tr><th>#</th>${order.map(p => `<th style="color:${esc(p.color)}">${esc(p.driver_label)}</th>`).join("")}</tr>`;
  const rows = [...Array(n)].map((_, i) => `<tr><th>${i + 1}</th>${order.map(p => cell(karts[p.side], i)).join("")}</tr>`);
  return `<table>${head}${rows.join("")}</table>`;
}

function showFrame(img, src) {
  if (!src) {
    if (img.hasAttribute("src")) img.removeAttribute("src");
    return Promise.resolve();
  }
  if (img.getAttribute("src") === src) return img.complete ? Promise.resolve() : img.decode().catch(() => {});
  img.src = src;
  return img.decode().catch(() => {}); // a frame that fails to decode leaves the old picture; never throw at the caller
}

export function render(root, state, now_ms) {
  const v = view(root);
  const { header, panels } = state;
  const n = Math.max(panels.left.plan.length, panels.right.plan.length) || DEFAULT_FRAMES;

  for (const side of ["left", "right"]) {
    const p = panels[side], el = v.sides[side];
    setColor(v.plates[side], p.color);
    setColor(v.sideEls[side], p.color);
    put(v.plates[side], plate(p, side));
    put(el.who, whoHtml(p));
    put(el.now, nowHtml(p, state.tape.decision, now_ms));
    put(el.hist, histHtml(p));
    put(el.pad, controllerSvg(p.color, p.holding));
    put(el.hold, esc(holdingText(p.holding)));
    put(el.sparklbl, sparkLabel(p));
    put(el.spark, sparkHtml(p));
    put(el.stats, statsHtml(p.stats));
  }
  const order = [panels.left, panels.right];
  const course = state.course, karts = state.karts;
  put(v.race, formatRaceTime(header.race_time_cs));
  put(v.course, esc(course.name));
  put(v.map, mapHtml(course.points, karts, order));
  for (const side of ["left", "right"]) {
    setColor(v.karts[side], panels[side].color);
    put(v.karts[side], kartHtml(panels[side], karts[panels[side].side], course));
  }
  put(v.splits, splitsHtml(course, karts, order));
  put(v.real, formatReal(header.real_time_s));
  put(v.label, esc(header.label));
  put(v.score, `<span style="color:${esc(panels.left.color)}">${esc(header.score[0])}</span><span class="dash">–</span><span style="color:${esc(panels.right.color)}">${esc(header.score[1])}</span>`);
  put(v.tapeN, String(n));
  put(v.tapeWhere, tapeWhere(state));
  put(v.tapeNames, ["left", "right"].map(s => `<div class="cond" style="color:${esc(panels[s].color)}">${esc(panels[s].ai)}</div>`).join(""));
  put(v.track, trackHtml(panels, state.tape.frame_index, n));
  return showFrame(v.img, state.frame.src);
}
