"use strict";
/* Two full-screen helpers: "Align lights" and "Calibrate colours". Uses the helpers in app.js. */
const Tool = {open: null, step: 0, snap: null, corner: "tl", beat: 0};
const CORNERS = {tl: ["Top left", "Red", "#FF3B30"], tr: ["Top right", "Green", "#22D35E"], br: ["Bottom right", "Blue", "#3B82F6"], bl: ["Bottom left", "Amber", "#FFB020"]};
const box2 = $("#alignView"), ag = box2.getContext("2d");

/* ---------- shared ---------- */
function hold(kind, extra = {}) {                    // keep a pattern on the strip; it stops by itself if this window dies
  Tool.pattern = kind ? {kind, ...extra} : null;
  clearInterval(Tool.beat);
  if (!kind) return send("test");
  send("test", Tool.pattern);
  Tool.beat = setInterval(() => send("test", Tool.pattern), 6000);
}
function openTool(id) {
  if (!S) return;
  $$("dialog[open]").forEach(d => d.close());
  Tool.open = id; Tool.snap = structuredClone({layout: S.layout, align: S.align, tune: S.tune, screen: S.screen});
  $$("body > header, main, footer").forEach(e => e.inert = true);
  const el = $("#" + id); el.hidden = false; loadInfo(); goStep(0); $(".toolbox", el).focus();
  el.requestFullscreen?.().catch(() => {});
}
function closeTool(keep) {
  const el = $("#" + Tool.open);
  if (!keep) set(Tool.snap);
  hold(null); Tool.open = null; el.hidden = true;
  if (document.fullscreenElement) document.exitFullscreen();
  $$("body > header, main, footer").forEach(e => e.inert = false);
  toast(keep ? "Saved" : "Nothing was changed");
}
function goStep(n) {
  const el = $("#" + Tool.open), pages = $$("[data-step]", el); Tool.step = Math.max(0, Math.min(pages.length - 1, n));
  pages.forEach((p, i) => p.hidden = i !== Tool.step);
  $$(".steps button", el).forEach((b, i) => b.setAttribute("aria-current", i === Tool.step));
  $("[data-back]", el).disabled = Tool.step === 0; $("[data-next]", el).hidden = Tool.step === pages.length - 1;
  Tool.open === "align" ? alignStep() : tuneStep();
}
for (const el of $$(".tool")) {
  $$(".steps button", el).forEach((b, i) => b.onclick = () => goStep(i));
  $("[data-back]", el).onclick = () => goStep(Tool.step - 1); $("[data-next]", el).onclick = () => goStep(Tool.step + 1);
  $("[data-done]", el).onclick = () => closeTool(true); $("[data-cancel]", el).onclick = () => closeTool(false);
  $("[data-full]", el).onclick = () => document.fullscreenElement ? document.exitFullscreen() : el.requestFullscreen();
}
$$("[data-open]").forEach(b => b.onclick = () => openTool(b.dataset.open));
document.addEventListener("fullscreenchange", () => $$("[data-full]").forEach(b => b.textContent = document.fullscreenElement ? "Leave full screen" : "Full screen"));

/* ---------- align lights ---------- */
function alignStep() { Tool.step === 2 ? hold("follow") : hold("corners", {focus: Tool.corner}); showAlign(); }
function pickCorner(c) { Tool.corner = c; if (Tool.step < 2) hold("corners", {focus: c}); showAlign(); }
for (const [id, [name, colour, hexa]] of Object.entries(CORNERS)) {
  const b = document.createElement("button"), i = document.createElement("i"); i.style.background = hexa; b.dataset.corner = id;
  b.append(i, name); b.title = `${colour} light`; b.onclick = () => pickCorner(id); $("#cornerPick").append(b);
}
function showAlign() {
  $$("#cornerPick button").forEach(b => b.setAttribute("aria-pressed", b.dataset.corner === Tool.corner));
  const l = S.layout, [name, colour] = CORNERS[Tool.corner];
  $("#cornerNow").textContent = `Watch the ${colour.toLowerCase()} light at the ${name.toLowerCase()}.`;
  $("#sideCounts").textContent = `Top ${l.top}, right ${l.right}, bottom ${l.bottom}, left ${l.left}`;
}
$$("[data-nudge]").forEach(b => b.onclick = () => send("nudge", {corner: Tool.corner, step: +b.dataset.nudge}));
const inset = c => [S.align[c + "_x"] / 1000, S.align[c + "_y"] / 1000];
function cornerAt(c, W, Hh) { const [x, y] = inset(c); return [c[1] === "l" ? x * W : W - x * W, c[0] === "t" ? y * Hh : Hh - y * Hh]; }
function moveCorner(c, x, y) {
  const lim = v => Math.round(Math.max(0, Math.min(.25, v)) * 1000), a = {};
  for (const k of $("#even").checked ? Object.keys(CORNERS) : [c]) { a[k + "_x"] = lim(x); a[k + "_y"] = lim(y); }
  set({align: a});
}
$("#alignReset").onclick = () => set({align: Object.fromEntries(Object.keys(S.align).map(k => [k, 0]))});
let dragging = null;
const pointer = e => { const r = box2.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top, r.width, r.height]; };
box2.onpointerdown = e => {
  const [x, y, W, Hh] = pointer(e);
  if (Tool.step > 1) return;
  const c = Object.keys(CORNERS).sort((p, q) => dist(p) - dist(q))[0];
  function dist(k) { const [a, b] = cornerAt(k, W, Hh); return Math.hypot(a - x, b - y); }
  if (dist(c) > 90) return;
  pickCorner(c);
  if (Tool.step === 1) { dragging = c; box2.setPointerCapture(e.pointerId); }
};
box2.onpointermove = e => {
  if (!dragging) return;
  const [x, y, W, Hh] = pointer(e);
  moveCorner(dragging, dragging[1] === "l" ? x / W : 1 - x / W, dragging[0] === "t" ? y / Hh : 1 - y / Hh);
};
box2.onpointerup = box2.onpointercancel = () => dragging = null;

function drawAlign(ms) {
  requestAnimationFrame(drawAlign);
  if (Tool.open !== "align" || !S) return;
  const d = devicePixelRatio, W = innerWidth, Hh = innerHeight;
  if (box2.width !== Math.round(W * d) || box2.height !== Math.round(Hh * d)) { box2.width = Math.round(W * d); box2.height = Math.round(Hh * d); }
  ag.setTransform(d, 0, 0, d, 0, 0);
  if (Tool.step === 2) {                               // a slowly turning picture with a strong colour at every edge
    const g = ag.createConicGradient(ms / 9000 * Math.PI, W / 2, Hh / 2);
    for (let i = 0; i <= 12; i++) g.addColorStop(i / 12, `rgb(${hsv(i * 30 % 360, .95).map(Math.round)})`);
    ag.fillStyle = g; ag.fillRect(0, 0, W, Hh); return;
  }
  ag.fillStyle = "#0f1013"; ag.fillRect(0, 0, W, Hh);
  const at = Object.fromEntries(Object.keys(CORNERS).map(c => [c, cornerAt(c, W, Hh)])), between = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
  if (Tool.step === 1) {
    ag.strokeStyle = "#ffffff40"; ag.setLineDash([6, 8]); ag.beginPath(); ["tl", "tr", "br", "bl"].forEach((c, i) => ag[i ? "lineTo" : "moveTo"](...at[c])); ag.closePath(); ag.stroke(); ag.setLineDash([]);
  }
  XY.forEach(([x, y], i) => {
    const p = y === 0 ? between(at.tl, at.tr, x) : y === 1 ? between(at.bl, at.br, x) : x === 0 ? between(at.tl, at.bl, y) : between(at.tr, at.br, y);
    const c = colourAt(i), lit = Math.max(...c) > 8;
    ag.beginPath(); ag.arc(Math.max(8, Math.min(W - 8, p[0])), Math.max(8, Math.min(Hh - 8, p[1])), lit ? 7 : 3, 0, 7); ag.fillStyle = lit ? `rgb(${c})` : "#6a6e7c"; ag.fill();
  });
  for (const [c, [name, , hexa]] of Object.entries(CORNERS)) {
    const now = c === Tool.corner, [x, y] = at[c], left = c[1] === "l", top = c[0] === "t", arm = now ? 90 : 60, sx = left ? 1 : -1, sy = top ? 1 : -1;
    ag.globalAlpha = now ? 1 : .55; ag.strokeStyle = ag.fillStyle = hexa; ag.lineWidth = now ? 10 : 6;
    if (Tool.step === 0) {
      const cx = left ? 20 : W - 20, cy = top ? 20 : Hh - 20;
      ag.beginPath(); ag.moveTo(cx + arm * sx, cy); ag.lineTo(cx, cy); ag.lineTo(cx, cy + arm * sy); ag.stroke();
    } else {
      const hx = Math.max(24, Math.min(W - 24, x)), hy = Math.max(24, Math.min(Hh - 24, y));
      ag.beginPath(); ag.arc(hx, hy, now ? 20 : 15, 0, 7); ag.fill(); ag.strokeStyle = "#fff"; ag.lineWidth = 3; ag.stroke();
    }
    ag.fillStyle = "#eceae4"; ag.font = '600 16px "Segoe UI"'; ag.textAlign = left ? "left" : "right";
    ag.fillText(name, Math.max(50, Math.min(W - 50, x + 50 * sx)), Math.max(54, Math.min(Hh - 44, y + 54 * sy)));
    ag.globalAlpha = 1;
  }
}
requestAnimationFrame(drawAlign);

/* ---------- calibrate colours ---------- */
const PATCHES = [["Red", "#FF0000"], ["Orange", "#FF8000"], ["Yellow", "#FFE000"], ["Green", "#00FF00"], ["Cyan", "#00E5FF"], ["Blue", "#0000FF"], ["Purple", "#9000FF"], ["Pink", "#FF40A0"], ["Skin tone", "#E0A080"]];
let patch = PATCHES[0][1];
const back = $("#calibrate");
function tuneStep() {
  if (Tool.step === 0) { back.style.background = "#17181d"; resetOrder(); hold("flat", {hex: "#FFFFFF"}); }
  if (Tool.step === 1) { back.style.background = "#fff"; hold("flat", {hex: "#FFFFFF"}); }
  if (Tool.step === 2) { back.style.background = "linear-gradient(90deg,#000,#fff)"; hold("ramp"); }
  if (Tool.step === 3) showPatch(patch);
  showTune();
}
function showPatch(h) { patch = h; back.style.background = h; hold("flat", {hex: h}); $$("#patches button").forEach(b => b.setAttribute("aria-pressed", b.title === h)); }
PATCHES.forEach(([name, h]) => { const b = document.createElement("button"); b.style.background = h; b.title = h; b.ariaLabel = name; b.onclick = () => showPatch(h); $("#patches").append(b); });

/* The pad turns two easy choices (warm or cool, green or pink) into red, green and blue strengths. */
const pad = $("#whitePad"), T = 40, M = 20;
const toGains = (t, m) => { const raw = [m - t, -m, m + t], top = Math.max(...raw); return raw.map(v => Math.round(Math.max(20, 100 + v - top))); };
const fromGains = ({red, green, blue}) => [(blue - red) / 2, ((red + blue) / 2 - green) / 2];
{
  const c = pad.getContext("2d"), im = c.createImageData(300, 180);
  for (let y = 0; y < 180; y++) for (let x = 0; x < 300; x++) im.data.set([...toGains((x / 150 - 1) * T, (y / 90 - 1) * M).map(v => v * 2.55), 255], (y * 300 + x) * 4);
  c.putImageData(im, 0, 0);
}
const clamp = (v, a) => Math.max(-a, Math.min(a, v));
function setWhite(t, m) { const [red, green, blue] = toGains(clamp(t, T), clamp(m, M)); set({tune: {red, green, blue}}); showTune(); }
pad.onpointerdown = e => { pad.setPointerCapture(e.pointerId); pad.onpointermove(e); };
pad.onpointermove = e => { if (!e.buttons) return; const r = pad.getBoundingClientRect(); setWhite(((e.clientX - r.left) / r.width * 2 - 1) * T, ((e.clientY - r.top) / r.height * 2 - 1) * M); };
pad.onkeydown = e => {
  const d = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[e.key]; if (!d) return;
  e.preventDefault(); e.stopPropagation(); const [t, m] = fromGains(S.tune); setWhite(t + d[0], m + d[1]);
};
$("#whiteReset").onclick = () => setWhite(0, 0);
function showTune() {
  const [t, m] = fromGains(S.tune), k = $("#whiteKnob"); k.style.left = (clamp(t, T) / T + 1) * 50 + "%"; k.style.top = (clamp(m, M) / M + 1) * 50 + "%";
  $("#whiteNow").textContent = `Red ${S.tune.red}%, green ${S.tune.green}%, blue ${S.tune.blue}%`;
}
/* Hold to see how it looked before. */
const compare = $("#compare"); let after = null;
const before = on => {
  if (on && !after) { after = structuredClone(S.tune); set({tune: Tool.snap.tune}); compare.textContent = "Showing before…"; }
  else if (!on && after) { set({tune: after}); after = null; compare.textContent = "Hold to compare with before"; }
  showValues(); showTune();
};
compare.onpointerdown = e => { compare.setPointerCapture(e.pointerId); before(true); };
compare.onpointerup = compare.onpointercancel = compare.onblur = () => before(false);
compare.onkeydown = e => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); before(true); } };
compare.onkeyup = () => before(false);

/* ---------- keyboard ---------- */
addEventListener("keydown", e => {
  if (!Tool.open) return;
  if (e.key === "Escape" && !document.fullscreenElement) return closeTool(false);
  if (Tool.open !== "align" || e.target.matches("select,input") || Tool.step > 1) return;
  const d = {ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1]}[e.key]; if (!d) return;
  e.preventDefault();
  if (Tool.step === 0) send("nudge", {corner: Tool.corner, step: d[0] || d[1]});
  else { const c = Tool.corner, [x, y] = inset(c); moveCorner(c, x + d[0] * .002 * (c[1] === "l" ? 1 : -1), y + d[1] * .002 * (c[0] === "t" ? 1 : -1)); }
});
