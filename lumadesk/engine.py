"""Turns settings into light: one loop that renders, corrects and sends every frame."""
import copy
import threading
import time
import uuid
from collections import deque
from datetime import datetime

import numpy as np

from . import capture, effects, layout, store
from .audio import Audio
from .capture import Screen
from .device import Device

FADE = 0.7
CORNER_COLOURS = {"tl": (1, 0, 0), "tr": (0, 1, 0), "br": (0, .15, 1), "bl": (1, .65, 0)}
TESTS = ("sides", "walk", "wire0", "wire1", "corners", "follow", "flat", "ramp")
SIDE_COLOURS = {"top": (1, 0, 0), "right": (0, 1, 0), "bottom": (0, 0, 1), "left": (1, .75, 0)}
LOOK_KEYS = ("on", "brightness", "mode", *store.MODES)


def in_window(now, start, end):
    """True if HH:MM now is inside start..end, including windows that cross midnight."""
    return start <= now < end if start <= end else now >= start or now < end


def limit_current(pwm, amps):
    """Scale a frame so the estimated draw stays under amps. Returns (frame, amps used)."""
    idle = len(pwm) * 0.001
    draw = float(pwm.sum()) * 0.020
    if amps and idle + draw > amps:
        k = max(0.0, amps - idle) / draw
        return pwm * k, idle + draw * k
    return pwm, idle + draw


class Engine(threading.Thread):
    def __init__(self, store_, demo=False):
        super().__init__(daemon=True, name="engine")
        self.store, self.demo, self.lock = store_, demo, threading.RLock()
        self.s = store_.load()
        self.version, self.dirty_at = 1, None if not store_.imported else time.monotonic()
        self.imported = store_.imported
        d = self.s["device"]
        self.device = Device(d["port"], d["baud"], d["virtual"] or demo)
        self.screen, self.audio = Screen(demo), Audio(demo)
        self.undo_stack, self.last_edit = deque(maxlen=40), 0.0
        self.test, self.test_until, self.test_focus, self.test_hex = None, 0.0, None, "#FFFFFF"
        self.sleep_at = self.sleep_len = None
        self.level = 1.0 if self.s["on"] else 0.0
        self.clock, self.amps, self.limited = 0.0, 0.0, False
        self.fade_from, self.fade_at = None, 0.0
        self.bars, self.bars_seen = (0, 0), ((0, 0), 0.0)
        self.minute = None
        self.auto, self.skipped = None, None     # look on top of the user's own, and the window they said no to
        self.away, self.keys_failed, self.scene_at = set(), [], None
        self.view_of, self.view_now = None, None
        self.stop = threading.Event()
        self._relayout()

    # ---- changes from the interface -------------------------------------------------

    def _relayout(self):
        l = self.s["layout"]
        self.leds = layout.build(l["top"], l["right"], l["bottom"], l["left"], l["start"], l["clockwise"], l["shift"])
        self.xy = np.array(layout.points(self.leds))
        n = len(self.leds)
        # Ring position is measured on the screen, so effects flow the same way however the strip is wired.
        ring = {"top": 0, "right": 1, "bottom": 2, "left": 3}
        spots = [(ring[e] + (p if e in ("top", "right") else 1 - p)) / 4 for e, p in self.leds]
        self.ring = np.array(spots)
        self.shown, self.smooth, self.rects_key = np.zeros((n, 3)), np.zeros((n, 3)), None

    def _changed(self):
        self.version += 1
        self.dirty_at = time.monotonic()

    def view(self):
        """The settings in use right now: the user's own, with any automatic look on top. Never saved."""
        if not self.auto:
            return self.s
        if self.view_of is None or self.view_of[0] is not self.s or self.view_of[1] is not self.auto:
            self.view_of, self.view_now = (self.s, self.auto), store.clean(store.merge(self.s, self.auto["look"]))
        return self.view_now

    def _auto_look(self, use):
        """(name, settings patch) for a rule such as 'feel:game', 'scene:1a2b3c4d' or 'off'."""
        kind, _, what = use.partition(":")
        if kind == "off":
            return "Lights off", {"on": False}
        if kind == "feel":
            return f"{what.title()} look", {"mode": "screen", "screen": {"feel": what, **store.FEELS[what]}}
        for scene in self.s["scenes"] if kind == "scene" else ():
            if scene["id"] == what:
                look = {k: copy.deepcopy(v) for k, v in scene["look"].items() if k in LOOK_KEYS and k != "on"}
                if isinstance(look.get("screen"), dict):
                    look["screen"].pop("monitor", None)
                return f"“{scene['name']}”", look
        return None, None

    def _set_auto(self, new):
        if new != self.auto:
            self.auto = new
            self.fade_from, self.fade_at = self.shown.copy(), time.monotonic()
            self.version += 1

    def auto_app(self, hit):
        """Called by the desktop listener with the program that should set the look, or None."""
        with self.lock:
            name, look = self._auto_look(hit["use"]) if hit and hit["hwnd"] != self.skipped else (None, None)
            self._set_auto({"hwnd": hit["hwnd"], "app": hit["exe"][:-4], "name": name, "look": look} if look else None)

    def auto_skip(self):
        """Go back to the user's own look until that program is closed."""
        with self.lock:
            if self.auto:
                self.skipped = self.auto["hwnd"]
                self._set_auto(None)

    def set_away(self, reason, on):
        """Locked, asleep or screens off. Returns True if the lights are going dark because of it."""
        with self.lock:
            self.away = self.away | {reason} if on else self.away - {reason}
            return self.dark()

    def dark(self):
        return bool(self.away) and self.s["auto"]["away"]

    def toggle(self):
        self.apply({"on": not self.view()["on"]})

    def brighten(self, step):
        self.apply({"brightness": self.view()["brightness"] + step})

    def scene_next(self):
        with self.lock:
            ids = [x["id"] for x in self.s["scenes"]]
            if ids:
                self.scene_apply(ids[(ids.index(self.scene_at) + 1) % len(ids) if self.scene_at in ids else 0])

    def apply(self, patch, undo=True):
        with self.lock:
            if undo and self.auto and set(patch) & (set(LOOK_KEYS) - {"on", "brightness"} | set(self.auto["look"])):
                self.auto_skip()                 # the user's own change always wins
            before = self.s
            now = time.monotonic()
            if undo and now - self.last_edit > 1.2 and any(k in LOOK_KEYS for k in patch):
                self.undo_stack.append({k: copy.deepcopy(before[k]) for k in LOOK_KEYS})
            self.last_edit = now
            if "screen" in patch:
                scr = patch["screen"]
                if scr.get("feel") in store.FEELS:
                    patch = store.merge(patch, {"screen": store.FEELS[scr["feel"]]})
                elif any(k in scr for k in ("smooth", "vivid", "depth", "floor")):
                    patch = store.merge(patch, {"screen": {"feel": "custom"}})
            lay = patch.get("layout", {})
            if lay.get("start", before["layout"]["start"]) != before["layout"]["start"] and "shift" not in lay:
                patch = store.merge(patch, {"layout": {"shift": 0}})    # a new starting corner replaces fine moves
            self.s = store.clean(store.merge(before, patch))
            pick = lambda s: (s["mode"], s["effect"]["id"], s["music"]["id"])
            if self.s["layout"] != before["layout"]:
                self._relayout()
                self.fade_from = None
            elif pick(self.s) != pick(before) or "scene" in patch:
                self.fade_from, self.fade_at = self.shown.copy(), now
            if self.s["on"] and not before["on"]:
                self.sleep_at = None
            d = self.s["device"]
            self.device.configure(d["port"], d["baud"], d["virtual"] or self.demo)
            self._changed()

    def nudge(self, corner, step):
        with self.lock:
            self.apply({"layout": layout.nudge(self.s["layout"], corner, 1 if step > 0 else -1)}, undo=False)

    def undo(self):
        with self.lock:
            if self.undo_stack:
                self.fade_from, self.fade_at = self.shown.copy(), time.monotonic()
                self.apply(self.undo_stack.pop(), undo=False)

    def scene_save(self, name):
        with self.lock:
            scene = {"id": uuid.uuid4().hex[:8], "name": (str(name).strip() or "My scene")[:28],
                     "look": store.look_of(self.s)}
            self.apply({"scenes": self.s["scenes"] + [scene]}, undo=False)

    def scene_apply(self, id_):
        with self.lock:
            for scene in self.s["scenes"]:
                if scene["id"] == id_:
                    self.last_edit, self.scene_at = 0, id_
                    self.fade_from, self.fade_at = self.shown.copy(), time.monotonic()
                    look = {k: v for k, v in scene["look"].items() if k in LOOK_KEYS}
                    self.apply({**look, "on": True})

    def scene_delete(self, id_):
        with self.lock:
            self.apply({"scenes": [x for x in self.s["scenes"] if x["id"] != id_]}, undo=False)

    def run_test(self, kind, focus=None, hex_="#FFFFFF", seconds=20):
        with self.lock:
            fresh = (kind, focus, hex_) != (self.test, self.test_focus, self.test_hex)
            self.test_focus, self.test_hex = focus, hex_
            self.test, self.test_until = kind, time.monotonic() + seconds
            self.version += fresh

    def end_test(self):
        self.test = None
        self.version += 1

    def sleep(self, minutes):
        self.sleep_len = max(1, min(240, float(minutes))) * 60 if minutes else None
        self.sleep_at = time.monotonic() + self.sleep_len if minutes else None
        self.version += 1

    # ---- rendering --------------------------------------------------------------------

    def _screen(self, cfg, dt):
        self.screen.monitor = cfg["monitor"]
        img = self.screen.frame
        if img is None:
            return self.smooth
        bars = capture.black_bars(img) if cfg["bars"] else (0, 0)
        now = time.monotonic()
        if bars != self.bars_seen[0]:
            self.bars_seen = (bars, now)
        elif bars != self.bars and now - self.bars_seen[1] > 1:  # wait, so a dark scene isn't taken for bars
            self.bars = bars
        key = (self.bars, cfg["depth"], tuple(self.s["align"].values()))
        if key != self.rects_key:
            self.rects_key = key
            self.rects = layout.rects(self.leds, capture.W, capture.H, cfg["depth"] / 100, self.bars, self.s["align"])
        c = capture.average(img, self.rects)
        grey = c @ np.array([.299, .587, .114])
        c = np.clip(grey[:, None] + (c - grey[:, None]) * cfg["vivid"] / 100, 0, 1)
        floor = cfg["floor"] / 100
        c = c * np.clip((c.max(1) - floor) / (floor + 0.02), 0, 1)[:, None]
        keep = (cfg["smooth"] / 100) ** (dt * 12) if cfg["smooth"] else 0
        self.smooth = self.smooth * keep + c * (1 - keep)
        return self.smooth

    def render(self, s, dt):
        mode, n = s["mode"], len(self.leds)
        active = s["on"] and not self.dark() or self.level > 0
        for source, name in ((self.screen, "screen"), (self.audio, "music")):
            source.wanted.set() if mode == name and active else source.wanted.clear()
        if mode == "screen":
            return self._screen(s["screen"], dt)
        if mode == "color":
            return np.tile(effects.rgb(s["color"]["hex"]), (n, 1))
        if mode == "paint":
            cells = s["paint"]["leds"][:n]
            return np.array([effects.rgb(c) for c in cells + ["#000000"] * (n - len(cells))])
        if mode == "effect":
            e = s["effect"]
            self.clock += dt * (0.15 + (e["speed"] / 50) ** 1.6)
            return effects.effect(e["id"], self.clock, self.ring, self.xy, e["a"], e["b"])
        m = s["music"]
        self.audio.sensitivity = m["sensitivity"]
        return effects.music(m["id"], self.audio.an.levels, self.audio.an.bass, self.audio.waves, self.xy, m["a"], m["b"])

    def _match_frame(self, s, dt):
        """Patterns that go through the user's calibration, so changes to it show at once."""
        if self.test == "follow":
            self.screen.wanted.set()
            return self._screen(s["screen"], dt)
        if self.test == "ramp":
            return np.repeat(self.xy[:, :1], 3, 1)
        return np.tile(effects.rgb(self.test_hex), (len(self.leds), 1))

    def _test_frame(self):
        n = len(self.leds)
        if self.test == "corners":
            out = np.zeros((n, 3))
            for corner, lights in layout.corner_lights(self.leds).items():
                level = 1 if self.test_focus in (None, corner) else 0.22
                out[lights] = np.array(CORNER_COLOURS[corner]) * level
            return out, False
        if self.test == "sides":
            return np.array([SIDE_COLOURS[e] for e, _ in self.leds], float), False
        if self.test in ("wire0", "wire1"):      # one raw channel, before colour order is applied
            out = np.zeros((n, 3))
            out[:, int(self.test[-1])] = 1
            return out, True
        out = np.zeros((n, 3))                   # walk: first LED green, a dot runs along the wiring
        out[0] = (0, 1, 0)
        out[int(time.monotonic() * 30) % n] = (1, 0, 0)
        return out, False

    def _timers(self, s):
        now = datetime.now().strftime("%H:%M")
        sch = s["schedule"]
        if sch["timer"] and self.minute and now != self.minute:
            if now == sch["on_at"]:
                self.apply({"on": True}, undo=False)
            elif now == sch["off_at"]:
                self.apply({"on": False}, undo=False)
        self.minute = now
        k = 1.0
        if sch["night"] and in_window(now, sch["night_from"], sch["night_to"]):
            k = sch["night_level"] / 100
        if self.sleep_at:
            left = self.sleep_at - time.monotonic()
            if left <= 0:
                self.sleep_at = None
                self.level = 0.0
                self.apply({"on": False}, undo=False)
                return 0.0
            k *= min(1, 0.05 + left / min(300, self.sleep_len))   # fade over the last five minutes
        return k

    def tick(self, dt):
        with self.lock:
            dim = self._timers(self.s)
            s = self.view()
            if self.test and time.monotonic() > self.test_until:
                self.end_test()
            target = 1.0 if s["on"] and not self.dark() else 0.0
            self.level += float(np.clip(target - self.level, -dt / 0.5, dt / 0.5))
            raw = False
            gains = np.array([s["tune"][c] for c in ("red", "green", "blue")]) / 100
            correct = lambda c: np.clip(c, 0, 1) ** (s["tune"]["gamma"] / 10) * gains
            if self.test in ("follow", "flat", "ramp"):
                shown = self._match_frame(s, dt)
                pwm = correct(shown * 0.65)
            elif self.test:
                shown, raw = self._test_frame()
                pwm = shown * 0.35
            else:
                colour = self.render(s, dt)
                if self.fade_from is not None:
                    k = (time.monotonic() - self.fade_at) / FADE
                    if k >= 1 or len(self.fade_from) != len(colour):
                        self.fade_from = None
                    else:
                        k = k * k * (3 - 2 * k)
                        colour = self.fade_from * (1 - k) + colour * k
                self.shown = colour
                shown = colour * (s["brightness"] / 100 * dim * self.level)
                pwm = correct(shown)
            budget = s["power"]["amps"] / 10 if s["power"]["limit"] else 0
            want = float(pwm.sum())
            pwm, self.amps = limit_current(pwm, budget)
            self.limited = float(pwm.sum()) < want * 0.995
            if not raw:
                pwm = pwm[:, ["RGB".index(c) for c in s["tune"]["order"]]]
            self.device.show(np.rint(pwm * 255).astype(np.uint8).tobytes())
            self.preview = np.rint(np.clip(shown, 0, 1) * 255).astype(np.uint8).tobytes()
            if self.dirty_at and time.monotonic() - self.dirty_at > 0.8:
                self.dirty_at = None
                try:
                    self.store.save(self.s)
                except OSError as e:
                    print("Could not save settings:", e)

    preview = b""

    def run(self):
        self.device.start(), self.screen.start(), self.audio.start()
        last = time.perf_counter()
        while not self.stop.is_set():
            now = time.perf_counter()
            try:
                self.tick(min(0.2, now - last))
            except Exception:
                import traceback
                traceback.print_exc()
                time.sleep(0.5)
            last = now
            time.sleep(max(0.002, 0.036 - (time.perf_counter() - now)))

    def close(self):
        self.stop.set()
        self.join(2)
        self.device.close()
        if self.dirty_at:
            self.store.save(self.s)

    # ---- status for the interface -----------------------------------------------------

    def thumb(self):
        img = self.screen.frame
        if self.view()["mode"] != "screen" or img is None or self.test:
            return b""
        small = img.reshape(18, 5, 32, 5, 3).mean((1, 3))
        return np.rint(small * 255).astype(np.uint8).tobytes()

    def health(self):
        d, mode, auto = self.device, self.view()["mode"], self.auto
        source = self.screen.error if mode == "screen" else self.audio.error if mode == "music" else None
        return {"state": d.state, "port": d.active, "fps": round(d.fps), "blocker": d.blocker[1] if d.blocker else None,
                "amps": round(self.amps, 1), "limited": self.limited, "source": source,
                "driver": {**{k: d.driver[k] for k in ("state", "text", "chip", "link")}, "job": d.driver_job} if d.driver and d.state == "missing" else None, "test": self.test,
                "sleep": max(0, round(self.sleep_at - time.monotonic())) if self.sleep_at else None,
                "undo": bool(self.undo_stack), "keys": self.keys_failed,
                "auto": {"app": auto["app"], "name": auto["name"]} if auto else None}
