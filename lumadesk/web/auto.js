"use strict";
/* Settings pages: "Automatic" (looks that follow the program in front) and "Shortcuts". Uses the helpers in app.js. */
const KEYS = [["toggle", "Lights on or off"], ["down", "Dimmer"], ["up", "Brighter"], ["next", "Next scene"], ["show", "Open LumaDesk"]];
const nameOf = exe => exe.replace(/\.exe$/i, "");
let autoKey = "", keysKey = "", recording = null, lastTry = null;

function looks(sel, value) {
  const group = (label, list) => { const g = document.createElement("optgroup"); g.label = label; g.append(...list.map(([v, t]) => new Option(t, v))); return g; };
  sel.replaceChildren(new Option("Leave my lights alone", "none"),
    group("Screen", [["feel:cinema", "Cinema"], ["feel:balanced", "Balanced"], ["feel:game", "Game"]]),
    ...(S.scenes.length ? [group("Scenes", S.scenes.map(s => ["scene:" + s.id, s.name]))] : []), new Option("Lights off", "off"));
  sel.value = value; if (sel.selectedIndex < 0) sel.value = "none";
}
function showAuto() {
  const key = JSON.stringify([S.auto, S.scenes.map(s => [s.id, s.name])]);
  if (key !== autoKey) {
    autoKey = key;
    $$("[data-look]").forEach(el => looks(el, S.auto[el.dataset.look]));
    $("#rules").replaceChildren(...S.auto.rules.map((r, i) => {
      const d = document.createElement("div"), s = document.createElement("select"), x = element("button", "✕"); d.className = "row rule";
      looks(s, r.look); s.ariaLabel = `Look for ${nameOf(r.exe)}`; x.className = "x"; x.ariaLabel = `Remove ${nameOf(r.exe)}`;
      s.onchange = () => { set({auto: {rules: S.auto.rules.map((q, j) => j === i ? {...q, look: s.value} : q)}}); };
      x.onclick = () => { set({auto: {rules: S.auto.rules.filter((_, j) => j !== i)}}); showAuto(); };
      d.append(element("span", nameOf(r.exe)), s, x); return d;
    }));
  }
  $("#autoMore").hidden = !S.auto.apps;
  showKeys();
}
$$("[data-look]").forEach(el => el.onchange = () => set({auto: {[el.dataset.look]: el.value}}));

/* Your own programs */
async function loadApps() {
  const sel = $("#appPick");
  try {
    const list = await (await fetch("/api/apps")).json();
    sel.replaceChildren(...(list.length ? list.map(a => new Option(nameOf(a), a)) : [new Option("No open programs found", "")]));
  } catch { sel.replaceChildren(new Option("Couldn't read the list", "")); }
}
$("#appAdd").onclick = () => {
  const exe = $("#appPick").value; if (!exe) return;
  if (S.auto.rules.some(r => r.exe === exe)) return toast(`${nameOf(exe)} is already in the list`);
  set({auto: {rules: [...S.auto.rules, {exe, look: "feel:balanced"}]}}); showAuto();
};
$("#appRefresh").onclick = loadApps;
$$("#tabs [data-tab=auto]").forEach(b => b.addEventListener("click", loadApps));

/* Shortcuts */
const CODES = {ArrowUp: "Up", ArrowDown: "Down", ArrowLeft: "Left", ArrowRight: "Right", PageUp: "PageUp", PageDown: "PageDown", Home: "Home", End: "End", Insert: "Insert", Space: "Space"};
function keyName(code) {
  const m = /^(?:Key([A-Z])|Digit([0-9])|(F(?:[1-9]|1[013-9]|2[0-4])))$/.exec(code);
  return m ? m[1] || m[2] || m[3] : CODES[code];
}
const keyOf = id => id.startsWith("scene:") ? S.scenes.find(s => s.id === id.slice(6))?.key || "" : S.keys[id];
function saveKey(id, v) {
  if (id.startsWith("scene:")) set({scenes: S.scenes.map(s => s.id === id.slice(6) ? {...s, key: v} : s)});
  else set({keys: {[id]: v}});
}
const allKeys = () => [...KEYS, ...S.scenes.map(s => ["scene:" + s.id, s.name])];
function showKeys() {
  const failed = H.keys || [], key = JSON.stringify([S.keys, S.scenes.map(s => [s.id, s.name, s.key]), failed, recording]);
  if (key === keysKey) return;
  keysKey = key;
  const row = ([id, name]) => {
    const d = document.createElement("div"), b = element("button", recording === id ? "Press the keys…" : keyOf(id) || "Not set"), x = element("button", "✕"), t = element("span", name);
    d.className = "row rule"; b.className = "combo"; b.dataset.key = id; b.ariaLabel = `${name}: ${b.textContent}`; b.setAttribute("aria-pressed", recording === id);
    if (failed.includes(id) && recording !== id) t.append(element("small", "Another program uses this one"));
    b.onclick = () => record(recording === id ? null : id);
    x.className = "x"; x.ariaLabel = `Remove the shortcut for ${name}`; x.disabled = !keyOf(id); x.onclick = () => { saveKey(id, ""); showKeys(); };
    d.append(t, b, x); return d;
  };
  $("#keyList").replaceChildren(...KEYS.map(row)); $("#sceneKeys").replaceChildren(...S.scenes.map(s => row(["scene:" + s.id, s.name])));
  if (recording) $(`[data-key="${recording}"]`)?.focus();
}
let recordEnd = 0;
function record(id) {
  if (!id && !recording) return;
  recording = id; send("keys.pause", {on: !!id}); clearTimeout(recordEnd);
  if (id) recordEnd = setTimeout(() => record(null), 14000);
  showKeys();
}
addEventListener("keydown", e => {
  if (!recording) return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (["Control", "Alt", "Shift", "Meta", "AltGraph"].includes(e.key)) return;
  if (e.key === "Escape") return record(null);
  const k = keyName(e.code), combo = [e.ctrlKey && "Ctrl", e.altKey && "Alt", e.shiftKey && "Shift", e.metaKey && "Win", k].filter(Boolean).join("+");
  if (!k) return toast("That key can't be used. Try a letter, a number or F1 to F11.");
  if (!e.ctrlKey && !e.altKey) return toast("Hold Ctrl or Alt as well, so normal typing doesn't trigger it.");
  const other = allKeys().find(([id]) => id !== recording && keyOf(id) === combo);
  if (other) return toast(`${combo} is already used for “${other[1]}”`);
  saveKey(recording, combo); record(null);
}, true);
$("#settings").addEventListener("close", () => record(null));
$$("#tabs button").forEach(b => b.addEventListener("click", () => record(null)));
