import sys
import tempfile
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1]))
from lumadesk import capture, desktop, drivers, effects, layout, store
from lumadesk.audio import RATE, Analyser
from lumadesk.device import frame_period, header
from lumadesk.engine import Engine, in_window, limit_current


class Layout(unittest.TestCase):
    def test_matches_glowsync_order(self):
        leds = layout.build(37, 21, 36, 21, "bottom-center", True)
        self.assertEqual(len(leds), 115)
        # Expected sides taken from the user's real GlowSync zones 0, 17, 18, 38, 39, 75, 76, 96, 97, 114.
        want = {0: "bottom", 17: "bottom", 18: "left", 38: "left", 39: "top", 75: "top", 76: "right", 96: "right", 97: "bottom", 114: "bottom"}
        self.assertEqual({i: leds[i][0] for i in want}, want)
        self.assertLess(leds[0][1], .5)
        self.assertGreater(leds[114][1], .5)
        self.assertGreater(leds[18][1], leds[38][1])

    def test_reverse_and_starts(self):
        for start in layout.STARTS:
            a, b = (layout.build(5, 3, 4, 3, start, c) for c in (True, False))
            self.assertEqual(a, b[::-1])
        self.assertEqual(layout.build(5, 3, 4, 3, "top-left", False)[0][0], "left")

    def test_nudge_moves_only_that_corner(self):
        for start in layout.STARTS:
            for cw in (True, False):
                lay = {"top": 37, "right": 21, "bottom": 36, "left": 21, "start": start, "clockwise": cw, "shift": 0}
                args = lambda l: [l[k] for k in ("top", "right", "bottom", "left", "start", "clockwise", "shift")]
                for corner in layout.CORNERS:
                    for step in (1, -1):
                        a, new = layout.build(*args(lay)), layout.nudge(lay, corner, step)
                        b = layout.build(*args(new))
                        changed = [i for i in range(115) if a[i][0] != b[i][0]]
                        self.assertEqual(len(changed), 1, (start, cw, corner, step))
                        self.assertIn(changed[0], layout.corner_lights(a)[corner])
                        was, now = layout.corner_lights(a), layout.corner_lights(b)
                        self.assertEqual([c for c in layout.CORNERS if was[c] != now[c]], [corner])
                        self.assertEqual(layout.nudge(new, corner, -step), lay)

    def test_nudge_stops_before_a_side_is_empty(self):
        lay = {"top": 1, "right": 3, "bottom": 3, "left": 3, "start": "top-left", "clockwise": True, "shift": 0}
        self.assertIs(layout.nudge(lay, "tr", -1), lay)

    def test_alignment_moves_the_sampled_area(self):
        leds = layout.build(10, 10, 10, 10, "top-left")
        plain, inset = layout.rects(leds, 160, 90, .1), layout.rects(leds, 160, 90, .1, align={"tl_x": 100, "tl_y": 200})
        self.assertEqual(plain[0][:2], (0, 0))
        self.assertEqual(inset[0][0], 16)
        self.assertGreater(inset[0][1], 14)
        self.assertEqual(inset[15], plain[15])          # the right side does not touch that corner
        far = {f"{c}_{k}": 250 for c in layout.CORNERS for k in "xy"}
        for x0, y0, x1, y1 in layout.rects(leds, 160, 90, .4, (40, 22), far):
            self.assertTrue(0 <= x0 < x1 <= 160 and 0 <= y0 < y1 <= 90)

    def test_rects_inside_picture(self):
        for counts in ((37, 21, 36, 21), (1, 0, 0, 0), (120, 120, 120, 120)):
            for x0, y0, x1, y1 in layout.rects(layout.build(*counts), 160, 90, .4, (0, 11)):
                self.assertTrue(0 <= x0 < x1 <= 160 and 0 <= y0 < y1 <= 90)


class Protocol(unittest.TestCase):
    def test_header(self):
        self.assertEqual(header(115), b"Ada\x00\x72" + bytes([0x72 ^ 0x55]))
        self.assertEqual(header(300), b"Ada\x01\x2b" + bytes([1 ^ 0x2b ^ 0x55]))

    def test_frames_leave_time_for_led_refresh(self):
        wire = (6 + 345) * 10 / 115200
        self.assertGreater(frame_period(115, 115200) - wire, 115 * 30e-6)


class Settings(unittest.TestCase):
    def test_clean_survives_rubbish(self):
        s = store.clean({"brightness": "9999", "mode": "x", "color": {"hex": "red"}, "layout": 4, "scenes": [1],
                         "screen": {"smooth": float("nan")}, "paint": {"leds": ["#abcdef", 3]}, "evil": 1})
        self.assertEqual((s["brightness"], s["mode"], s["color"]["hex"]), (100, "screen", "#FFB46B"))
        self.assertEqual(s["paint"]["leds"], ["#ABCDEF"])
        self.assertNotIn("evil", s)

    def test_glowsync_import(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "profiles").mkdir()
            (Path(d) / "config.toml").write_text('[general]\nprofile_last="Default"\n[general.last_device]\nkind="adalight"\nport="COM11"\nbaud=115200\nleds=115\ncolor_sequence="GRB"\n')
            (Path(d) / "profiles/Default.toml").write_text('[frame]\ntop=37\nbottom=36\nleft=21\nright=21\norientation="BottomCenter"\ndirection="Forward"\n')
            p = store.import_glowsync(d)
        self.assertEqual(p["layout"], {"top": 37, "right": 21, "bottom": 36, "left": 21, "start": "bottom-center", "clockwise": True})
        self.assertEqual((p["device"]["port"], p["tune"]["order"]), ("COM11", "GRB"))
        self.assertIsNone(store.import_glowsync("Z:/nope"))


class Light(unittest.TestCase):
    def test_all_patterns_are_valid(self):
        leds = layout.build(37, 21, 36, 21)
        xy, x = np.array(layout.points(leds)), np.linspace(0, 1, 115, endpoint=False)
        for t in (0, 3.3, 5000):
            for e in store.EFFECTS:
                f = effects.effect(e, t, x, xy, "#19E3B1", "#6B5BFF")
                self.assertEqual(f.shape, (115, 3), e)
                self.assertTrue(np.isfinite(f).all() and f.min() >= -1e-9 and f.max() <= 1 + 1e-9, e)
        for m in store.VISUALS:
            f = effects.music(m, np.ones(24), 1., np.ones(40), xy, "#FFFFFF", "#FFFFFF")
            self.assertTrue(f.shape == (115, 3) and f.max() <= 1 + 1e-9, m)

    def test_average_and_bars(self):
        img = np.zeros((90, 160, 3), np.float32)
        img[11:79, :80] = (1, 0, 0)
        img[11:79, 80:] = (0, 0, 1)
        self.assertEqual(capture.black_bars(img), (0, 11))
        np.testing.assert_allclose(capture.average(img, [(0, 11, 80, 30), (80, 11, 160, 30)]), [[1, 0, 0], [0, 0, 1]], atol=1e-6)
        self.assertEqual(capture.black_bars(np.zeros((90, 160, 3))), (0, 0))

    def test_power_limit(self):
        f, amps = limit_current(np.ones((115, 3)), 3)
        self.assertAlmostEqual(amps, 3)
        self.assertAlmostEqual(limit_current(np.ones((115, 3)), 0)[1], 7.015)

    def test_sound_goes_to_the_right_band(self):
        an, t = Analyser(), np.arange(4096) / RATE
        an.feed(np.sin(2 * np.pi * 60 * t)[:2048])
        self.assertLess(int(an.levels.argmax()), 6)
        quiet = Analyser()
        quiet.feed(np.zeros(1024))
        self.assertEqual(quiet.levels.max(), 0)

    def test_window_over_midnight(self):
        self.assertTrue(in_window("23:30", "22:00", "07:00") and in_window("06:59", "22:00", "07:00"))
        self.assertFalse(in_window("07:00", "22:00", "07:00") or in_window("12:00", "22:00", "07:00"))


class EngineFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.e = Engine(store.Store(self.tmp.name), demo=True)
        self.e.apply({"layout": {"top": 37, "right": 21, "bottom": 36, "left": 21}, "tune": {"order": "GRB", "gamma": 10}, "power": {"limit": False}})

    def tearDown(self):
        self.tmp.cleanup()

    def test_colour_order_reaches_the_wire(self):
        self.e.apply({"mode": "color", "brightness": 100, "color": {"hex": "#FF0000"}})
        self.e.fade_from = None
        self.e.tick(.03)
        self.assertEqual(self.e.device.payload[:3], b"\x00\xff\x00")
        self.assertEqual(self.e.preview[:3], b"\xff\x00\x00")

    def test_off_fades_to_dark(self):
        self.e.apply({"mode": "color", "on": False})
        for _ in range(30):
            self.e.tick(.03)
        self.assertEqual(set(self.e.device.payload), {0})

    def test_scene_undo_and_save(self):
        self.e.apply({"mode": "color", "color": {"hex": "#112233"}})
        self.e.scene_save("Mine")
        self.e.scene_apply(self.e.s["scenes"][0]["id"])
        self.assertEqual(self.e.s["mode"], "screen")
        self.e.undo()
        self.assertEqual((self.e.s["mode"], self.e.s["color"]["hex"]), ("color", "#112233"))
        self.assertEqual(self.e.s["scenes"][-1]["name"], "Mine")
        self.e.store.save(self.e.s)
        self.assertEqual(self.e.store.load(), self.e.s)

    def test_calibration_patterns(self):
        self.e.apply({"tune": {"order": "RGB", "gamma": 10, "blue": 50}})
        self.e.run_test("flat", hex_="#FFFFFF")
        self.e.tick(.03)
        r, g, b = self.e.device.payload[:3]
        self.assertEqual(r, g)
        self.assertAlmostEqual(b / r, .5, delta=.02)
        self.e.run_test("corners", focus="tl")
        self.e.tick(.03)
        lit = {i // 3 for i, v in enumerate(self.e.device.payload) if v}
        self.assertEqual(lit, {i for pair in layout.corner_lights(self.e.leds).values() for i in pair})
        for kind in ("ramp", "follow", "walk", "sides", "wire0"):
            self.e.run_test(kind)
            self.e.tick(.03)
            self.assertEqual(len(self.e.device.payload), 345)

    def test_new_start_clears_fine_moves(self):
        self.e.nudge("br", 1)
        self.e.nudge("br", 1)
        self.assertNotEqual(self.e.s["layout"]["shift"], 0)
        self.e.apply({"layout": {"start": "top-left"}})
        self.assertEqual(self.e.s["layout"]["shift"], 0)

    def test_preview_picture_is_complete(self):
        self.e.apply({"mode": "screen"})
        self.e.screen.frame = np.ones((90, 160, 3), np.float32)
        self.assertEqual(self.e.thumb(), b"\xff" * (32 * 18 * 3))

    def test_sleep_turns_off(self):
        self.e.sleep(1)
        self.e.sleep_at = time.monotonic() - 1
        self.e.tick(.03)
        self.assertFalse(self.e.s["on"])

    def hit(self, use="feel:game", hwnd=7):
        return {"hwnd": hwnd, "exe": "hades.exe", "use": use, "monitor": 0}

    def test_auto_look_is_temporary_and_never_saved(self):
        self.e.apply({"mode": "color", "brightness": 40})
        before = self.e.s
        self.e.auto_app(self.hit())
        self.assertEqual((self.e.view()["mode"], self.e.view()["screen"]["feel"], self.e.view()["brightness"]), ("screen", "game", 40))
        self.assertIs(self.e.s, before)
        self.e.tick(.03)
        self.assertEqual(self.e.health()["auto"], {"app": "hades", "name": "Game look"})
        self.e.auto_app(None)
        self.assertEqual(self.e.view()["mode"], "color")

    def test_own_change_beats_auto_look(self):
        self.e.auto_app(self.hit())
        self.e.apply({"brightness": 30})
        self.assertIsNotNone(self.e.auto)              # brightness works together with a game look
        self.assertEqual(self.e.view()["brightness"], 30)
        self.e.apply({"mode": "effect"})
        self.e.auto_app(self.hit())                    # same window again: still the user's choice
        self.assertIsNone(self.e.auto)
        self.assertEqual(self.e.view()["mode"], "effect")
        self.e.auto_app(self.hit(hwnd=8))
        self.assertIsNotNone(self.e.auto)

    def test_auto_off_scene_and_missing_scene(self):
        self.e.auto_app(self.hit("off"))
        self.assertFalse(self.e.view()["on"])
        self.e.toggle()
        self.assertTrue(self.e.view()["on"] and self.e.s["on"])
        self.e.skipped = None
        scene = self.e.s["scenes"][1]
        self.e.auto_app(self.hit("scene:" + scene["id"]))
        self.assertEqual(self.e.view()["color"], scene["look"]["color"])
        self.e.auto_app(self.hit("scene:gone"))
        self.assertIsNone(self.e.auto)
        self.e.apply({"on": False})
        self.e.auto_app(self.hit())
        self.assertFalse(self.e.view()["on"])          # a game never turns lights on that you turned off

    def test_away_goes_dark_and_comes_back(self):
        self.e.apply({"mode": "color"})
        self.e.fade_from = None
        run = lambda: [self.e.tick(.03) for _ in range(30)]
        self.assertTrue(self.e.set_away("locked", True))
        self.e.set_away("screens off", True)
        run()
        self.assertEqual(set(self.e.device.payload), {0})
        self.e.set_away("screens off", False)
        run()
        self.assertEqual(set(self.e.device.payload), {0})
        self.e.set_away("locked", False)
        run()
        self.assertGreater(max(self.e.device.payload), 0)
        self.assertTrue(self.e.s["on"])
        self.e.apply({"auto": {"away": False}})
        self.assertFalse(self.e.set_away("locked", True))

    def test_next_scene_goes_round(self):
        ids = [x["id"] for x in self.e.s["scenes"]]
        seen = []
        for _ in range(len(ids) + 1):
            self.e.scene_next()
            seen.append(self.e.scene_at)
        self.assertEqual(seen, ids + ids[:1])

    def test_layout_change_is_safe_in_every_mode(self):
        for m in store.MODES:
            self.e.apply({"mode": m})
            self.e.apply({"layout": {"top": 5, "left": 0}})
            self.e.tick(.03)
            self.e.apply({"layout": {"top": 50, "left": 9}})
            self.e.tick(.03)
            self.assertEqual(len(self.e.device.payload), 3 * (50 + 21 + 36 + 9))


class DesktopRules(unittest.TestCase):
    def test_classify(self):
        c = desktop.classify
        steam = r"D:\Steam\steamapps\common\Hades\Hades.exe"
        self.assertEqual(c("Hades.exe", steam, True), "game")
        self.assertIsNone(c("Hades.exe", steam, False))
        self.assertEqual(c("x.exe", r"C:\Odd\x.exe", True, {r"c:\odd\x.exe"}), "game")
        self.assertEqual(c("chrome.exe", r"C:\chrome.exe", True), "video")
        self.assertIsNone(c("explorer.exe", r"C:\Windows\explorer.exe", True))
        self.assertIsNone(c("powerpnt.exe", r"C:\Office\powerpnt.exe", True))
        self.assertEqual(c("CHROME.exe", "", False, (), [{"exe": "chrome.exe", "look": "off"}]), "rule")

    def test_shortcut_text(self):
        self.assertEqual(desktop.parse_keys("Ctrl+Alt+F8"), (3, 0x77))
        self.assertEqual(desktop.parse_keys("Alt+Shift+L"), (5, 0x4C))
        for bad in ("L", "Shift+L", "Ctrl+", "Ctrl+Ctrl+L", "Ctrl+Alt+F12", "", None, "Ctrl+Enter"):
            self.assertIsNone(desktop.parse_keys(bad), bad)

    def test_settings_are_checked(self):
        s = store.clean({"auto": {"game": "evil", "video": "off", "rules": [
            {"exe": "VLC.exe", "look": "off"}, {"exe": "vlc.exe", "look": "feel:cinema"}, {"exe": "a/b.exe", "look": "off"}, {"exe": "x.exe", "look": 3}, 9]},
            "keys": {"toggle": "Q", "up": "", "down": "Ctrl+J"}, "scenes": [{"id": "a", "name": "b", "look": {}, "key": "Q"}]})
        self.assertEqual((s["auto"]["game"], s["auto"]["video"]), ("feel:game", "off"))
        self.assertEqual(s["auto"]["rules"], [{"exe": "vlc.exe", "look": "feel:cinema"}])
        self.assertEqual((s["keys"]["toggle"], s["keys"]["up"], s["keys"]["down"], s["scenes"][0]["key"]), ("Ctrl+Alt+F8", "", "Ctrl+J", ""))


class Drivers(unittest.TestCase):
    def look(self, id_, problem, ports=()):
        return drivers.judge([{"ids": ["USB\\VID_046D&PID_C52B"], "problem": 10}, {"ids": [id_], "problem": problem}], ports)

    def test_each_answer(self):
        nano = "USB\\VID_1A86&PID_7523&REV_0264"
        for code, state in ((28, "driver"), (52, "driver"), (22, "disabled"), (14, "restart"), (10, "fault"), (0, "waiting")):
            self.assertEqual(self.look(nano, code)["state"], state, code)
        found = self.look(nano, 28)
        self.assertEqual((found["chip"], found["ids"]), ("CH340", [nano]))
        self.assertTrue(found["link"].startswith("https://"))
        self.assertEqual(self.look("FTDIBUS\\COMPORT&VID_0403&PID_6001", 28)["chip"], "FTDI")
        self.assertEqual(self.look("USB\\VID_9999&PID_0001", 28)["state"], "none")      # some other gadget
        self.assertEqual(self.look(nano, 28, [{"port": "COM3", "chip": "FTDI"}])["state"], "ok")

    def test_only_real_hardware_ids_reach_the_script(self):
        self.assertEqual(drivers.install(['USB\\VID_1A86&PID_7523" -Command calc', "x"]), 2)
        self.assertEqual(drivers.install([]), 2)

    def test_reads_this_pc(self):
        self.assertTrue(all(d["ids"] and isinstance(d["problem"], int) for d in drivers.devices()))


if __name__ == "__main__":
    unittest.main()
