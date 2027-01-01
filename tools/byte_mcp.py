#!/usr/bin/env python3
"""byte_mcp.py: an MCP server (stdio) for testing Byte, Terminal Launcher's buddy, by hand or by an
agent. It runs the real app on a HIDDEN Xvfb display, with a made-up list in a throwaway home,
under tools/app_probe.py (always --dry-run, Move to monitor stubbed out), exactly as
tools/capture_media.py does, and drives it with real pointer and keyboard input. Nothing here
touches your screen, your list or your terminals.

    claude mcp add byte -- python3 tools/byte_mcp.py        register it with Claude Code (once)
    python3 tools/byte_mcp.py --self-test                   run every interaction once, no MCP

Tools (each answers with Byte's state afterward, plus the sounds and moves it started meanwhile):
  byte_start          start the app (or start it afresh); byte_stop ends it
  byte_state          where Byte is and what it's doing (spot, asleep, asking, door, menu_open, ...)
  byte_poke           click Byte (a poke: wobble, giggle, "What can I do for you?")
  byte_answer         press one of the buttons in its bubble ("A joke", "Not now", ...)
  byte_right_click    open its right-click menu; returns the items
  byte_menu           choose an item from that menu ("Take a nap", "Stay here", "Hide Byte", ...)
  byte_drag           pick it up and drop it at a point on the window's stage
  byte_command        one of the cat's own moves: wander, come_back, visit, go, nap, wake
  app_row             click part of a list row (star, play, tick, text) to make Byte react
  app_keys            press a shortcut in the app (e.g. ctrl+shift+Return: open favorites, ta-da)
  app_toggle_byte     ☰ → Byte (show or hide it)
  byte_wait           wait until it stops walking (and its door is done)
  byte_screenshot     a PNG of the window, or a crop around Byte
  byte_test_all       run every interaction above as a test; returns pass/fail per check
Needs what capture_media.py needs: Xvfb, ffmpeg (screenshots only), dbus-run-session, python3-gi
with GTK 4 and libadwaita, python3-gi-cairo."""
import base64
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
PROTOCOL = "2025-06-18"

_PROTO_OUT = sys.stdout                 # the MCP stream; everything else prints to stderr
sys.stdout = sys.stderr
import capture_media as cm  # noqa: E402  (after the redirect: it logs with print)


class Session:
    """One hidden display and one app run, made on first use."""

    def __init__(self):
        self.r = None
        self.work = None
        self.opts = {"mode": "kitty", "dark": False}   # the last start's settings: a restart keeps them
        self.restarted = None      # set when the app had quit and was started again (said in the next report)
        self.seen = {"sounds": 0, "moves": 0}         # how much of each log the reports have shown

    def rig(self):
        if self.r is None:
            self.work = tempfile.mkdtemp(prefix="byte-mcp-")
            self.r = cm.Rig(os.path.join(self.work, "work"))
        return self.r

    def start(self, mode="kitty", dark=False):
        r = self.rig()
        self.opts = {"mode": mode, "dark": dark}
        # Polyglot and First star count as earned, so starring a row shows Byte's snuggle, not a badge
        r.start(cm.SESSIONS[:7], mode=mode, dark=dark, settings={"badges": cm.badges("polyglot", "first-star")})
        self.seen = {"sounds": 0, "moves": 0}          # Rig.start begins both logs afresh
        return self.report("started")

    def need(self):
        """The running app; if it has quit, start it again with the same settings (and say so)."""
        if self.r is None or self.r.app is None or self.r.app.poll() is not None:
            was_running = self.r is not None and self.r.app is not None
            self.start(**self.opts)
            if was_running:
                self.restarted = dict(self.opts)
        return self.r

    def close(self):
        if self.r is not None:
            with contextlib.suppress(BaseException):
                self.r.close()
        self.r = None
        if self.work:                                # its throwaway home goes with it
            shutil.rmtree(self.work, ignore_errors=True)
            self.work = None

    def state(self):
        st = dict(self.need().cat_state())
        for k in ("area", "bubble", "stage"):
            st.pop(k, None)
        return st

    def report(self, what):
        """Byte's state, and the sounds and moves no report has shown yet. Each log has its own
        position, moved on only after it was read, so nothing is shown twice or lost."""
        r = self.r
        out = {"did": what, "byte": self.state()}
        for key, read in (("sounds", lambda: [n for _t, n in r.sounds()]),
                          ("moves", lambda: [m for _t, m in r.cat_moves()])):
            items = read()
            new, self.seen[key] = items[self.seen[key]:], len(items)
            out[key] = [m for m in new if m != "blink"] if key == "moves" else new
        if self.restarted:
            out["restarted"], self.restarted = self.restarted, None
        return out

    # ---------- the interactions ----------
    def poke(self, times=1):
        """Click Byte `times` times in a row (quickly, as a person poking it would)."""
        r = self.need()
        x, y = r.cat()
        for i in range(times):
            r.click(x, y, t=0.3 if i == 0 else 0.05)
            time.sleep(0.35)
        r.glide(*r.park(), t=0.3)
        time.sleep(0.7)
        return self.report(f"poked Byte {times}x" if times > 1 else "poked Byte")

    def answer(self, button):
        r = self.need()
        hit = r.find(type="GtkButton", text=button, pop=False, need=False)
        if hit is None:
            raise ValueError(f"no button {button!r} in Byte's bubble; it shows {self.state().get('choices')}")
        r.click(*r.at(type="GtkButton", text=button, pop=False), t=0.3)
        r.glide(*r.park(), t=0.2)
        time.sleep(0.8)
        return self.report(f"pressed {button!r}")

    def right_click(self):
        r = self.need()
        cm.right_click(r, *r.cat(), t=0.3)
        time.sleep(0.6)
        items = [e["text"] for e in r.layout() if e["pop"] and e.get("type") == "GtkLabel" and e.get("text")]
        out = self.report("right-clicked Byte")
        out["menu"] = items
        return out

    def menu(self, item):
        r = self.need()
        if not self.state().get("menu_open"):
            cm.right_click(r, *r.cat(), t=0.3)
            time.sleep(0.6)
        hit, end = None, time.time() + 2
        while hit is None and time.time() < end:
            hit = r.find(pop=True, type="GtkLabel", text=item, need=False)
            time.sleep(0.03)
        if hit is None:
            r.X.key("Escape")
            raise ValueError(f"no menu item {item!r}")
        x, y, w, h = hit["box"]
        r.click(round(x + w / 2), round(y + h / 2), t=0.3)
        r.glide(*r.park(), t=0.2)
        time.sleep(0.9)
        return self.report(f"chose {item!r}")

    def drag(self, x, y):
        """Drop Byte with its middle at (x, y) on the window's stage (Byte's own coordinates)."""
        r = self.need()
        st = r.cat_state()
        size = st["area"][2]
        ox, oy = st["area"][0] - st["x"], st["area"][1] - st["y"]
        r.drag(r.cat(), (x + ox, y + oy), duration=0.9, settle=0.1)
        r.glide(*r.park(), t=0.2)
        time.sleep(0.6)
        return self.report(f"dragged Byte to {x}, {y} (size {size})")

    def command(self, op, **kw):
        r = self.need()
        r.cat_cmd(op, **kw)
        time.sleep(0.3)
        return self.report(f"{op} {kw or ''}".strip())

    def row(self, name, part="star"):
        r = self.need()
        r.click(*r.row_part(name, part), t=0.3)
        r.glide(*r.park(), t=0.2)
        time.sleep(0.8)
        return self.report(f"clicked the {part} of {name!r}")

    def keys(self, combo):
        r = self.need()
        r.X.key(combo)
        time.sleep(1.0)
        return self.report(f"pressed {combo}")

    def toggle_byte(self):
        r = self.need()
        cm.menu_item(r, r.header("menu"), "Byte", check=False)
        r.glide(*r.park(), t=0.2)
        time.sleep(0.6)
        return self.report("☰ → Byte")

    def outfit(self, label):
        """☰ → Byte's outfit → `label` (one of the outfits' menu labels)."""
        r = self.need()
        cm.menu_item(r, r.header("menu"), "Byte's outfit", check=False)
        time.sleep(0.6)                               # the submenu slides in
        hit, end = None, time.time() + 2              # then the outfit in it
        while hit is None and time.time() < end:
            hit = r.find(win=cm.TITLE, pop=True, type="GtkLabel", text=label, need=False)
            time.sleep(0.05)
        if hit is None:
            return {"error": f"no outfit {label!r} in the menu"}
        x, y, w, h = hit["box"]
        r.click(round(x + w / 2), round(y + h / 2), t=0.3)
        r.glide(*r.park(), t=0.2)
        time.sleep(0.8)
        return self.report(f"☰ → Byte's outfit → {label}")

    def wait(self, timeout=15):
        self.need().wait_cat(timeout=timeout)
        return self.report("waited")

    def screenshot(self, what="byte"):
        r = self.need()
        path = os.path.join(self.work, f"shot-{time.time():.0f}.png")
        box = None
        if what == "byte":
            st = r.cat_state()
            x, y, w, h = st["area"]
            pad = 140
            box = (max(0, int(x - pad)), max(0, int(y - pad)), int(w + 2 * pad), int(h + 2 * pad))
            box = (box[0], box[1], min(box[2], cm.WIN_W - box[0]), min(box[3], cm.WIN_H - box[1]))
        r.still(path, box)
        with open(path, "rb") as f:
            return base64.b64encode(f.read()).decode()

    # ---------- the whole set, as a test ----------
    def test_all(self):
        checks = []

        def check(name, ok, detail=None):
            checks.append({"check": name, "ok": bool(ok), **({"detail": detail} if not ok and detail else {})})

        def until(pred, timeout=4.0):
            end = time.time() + timeout
            while time.time() < end:
                st = self.state()
                if pred(st):
                    return st
                time.sleep(0.15)
            return self.state()

        @contextlib.contextmanager
        def step(title):
            """One group of interactions: if one of them can't be done, that's a failed check and
            the next group still runs (on a fresh app if this one quit)."""
            try:
                yield
            except (Exception, SystemExit) as ex:       # capture_media.py stops with sys.exit
                checks.append({"check": f"{title}: couldn't finish", "ok": False,
                               "detail": f"{type(ex).__name__}: {ex}"})
                with contextlib.suppress(BaseException):
                    self.r.X.key("Escape")           # close a menu or question it left open

        try:
            self.start(**self.opts)
            with step('poke, its buttons, a giggle fit'):
                a = self.poke()
                check("poke: it asks what it can do, with buttons", a["byte"]["asking"] and "What can I do" in a["byte"]["says"], a)
                check("poke: giggle", "giggle" in a["sounds"], a["sounds"])
                check("poke: wobble", "wobble" in a["moves"], a["moves"])
                a = self.answer("A joke")
                check("A joke: it answers and stops asking", not a["byte"]["asking"] and "chatter" in a["sounds"], a)
                time.sleep(6.5)                                  # (the earlier poke no longer counts)
                a = self.poke(3)
                check("three pokes in a row: a giggle fit or a frown",
                      "cuddle" in a["sounds"] or "love" in a["moves"] or "angry" in a["moves"], a)
                time.sleep(1.5)
            with step('the right-click menu, nap and Stay here'):
                a = self.right_click()
                want = ["Tell me a tip", "Tell me a joke", "Badges…", "Take a nap", "Stay here", "Hide Byte"]
                check("right-click: its menu, with every item", all(w in a["menu"] for w in want), a["menu"])
                check("right-click: it stays put while the menu is open", a["byte"]["menu_open"], a["byte"])
                a = self.menu("Tell me a tip")
                check("Tell me a tip: a tip", a["byte"]["says"].startswith("Did you know") or "chatter" in a["sounds"], a)
                a = self.menu("Take a nap")
                st = until(lambda s: s["asleep"])
                check("Take a nap: it sleeps", st["asleep"], st)
                a = self.poke()
                st = until(lambda s: not s["asleep"])
                check("a poke wakes it", not st["asleep"], st)
                check("waking: a big stretch", "stretch" in a["moves"], a["moves"])
                a = self.menu("Stay here")
                check("Stay here: on", a["byte"]["stay"], a["byte"])
                a = self.menu("Stay here")
                check("Stay here: off again", not a["byte"]["stay"], a["byte"])
            with step('picking it up'):
                self.need()                                      # (running again if an earlier step left it closed)
                mx, my = cm.margin_spot(self.r, "right", rise=200)          # its top-left in the right margin
                size = self.r.cat_state()["area"][2]
                a = self.drag(mx + size / 2, my + size / 2)
                check("drag: picked up ('ooo?')", "curious" in a["sounds"], a["sounds"])
                check("drag: it stays where it was dropped (margin or peeking)", a["byte"]["spot"] in ("margin", "peek"), a["byte"])
            with step('its door'):
                self.command("wander", kind="outside", side="right")
                st = until(lambda s: s["door"] == "out", 10)
                check("leaving: its door opens", st["door"] == "out", st)
                st = until(lambda s: s["gone"] and not s["door"], 8)
                check("through the door: gone", st["gone"], st)
                self.command("come_back", side="left")
                st = until(lambda s: s["door"] == "in", 3)
                check("coming back: a door on the other side", st["door"] == "in", st)
                st = until(lambda s: not s["gone"] and not s["door"], 8)
                check("back in, on the floor", not st["gone"] and st["spot"] == "floor", st)
            with step('reactions: star, ta-da, ▶'):
                a = self.row("Docs site", "star")
                check("star a row: the star sound and a snuggle", "star" in a["sounds"] and "snuggle" in a["moves"], a)
                a = self.keys("ctrl+shift+Return")
                check("Open favorites (Ctrl+Shift+Enter): ta-da", "tada" in a["moves"] and "open" in a["sounds"], a)
                a = self.row("Mobile app", "play")
                check("▶ on a row: open sound and a wave", "open" in a["sounds"] and "wave" in a["moves"], a)
            with step('outfits'):
                a = self.outfit("Red bear hood and bow")
                check("☰ → Byte's outfit: the bear hood and bow, and a ta-da", a["byte"]["outfit"] == "bear-bow"
                      and "tada" in a["moves"], a["byte"])
                a = self.outfit("Red summer bear hat")
                check("the summer bear hat, and a ta-da", a["byte"]["outfit"] == "bear-hat"
                      and "tada" in a["moves"], a["byte"])
                for label, key in (("Halloween hood, cape and axe", "halloween"),
                                   ("Black bear suit, green bow", "bear-black"),
                                   ("Black bear suit, red bow", "bear-black-red"),
                                   ("Leather Jacket Midlife Crisis", "leather-jacket")):
                    a = self.outfit(label)
                    check(f"{label}, and a ta-da", a["byte"]["outfit"] == key and "tada" in a["moves"], a["byte"])
                a = self.outfit("Plain, with its red scarf")
                check("back to plain", a["byte"]["outfit"] == "plain", a["byte"])
            with step('hide and show'):
                a = self.menu("Hide Byte")
                check("Hide Byte: hidden", not a["byte"]["visible"], a["byte"])
                a = self.toggle_byte()
                check("☰ → Byte: back", a["byte"]["visible"], a["byte"])
        finally:
            if self.r is not None:
                self.r.stop()
        return {"passed": sum(c["ok"] for c in checks), "failed": sum(not c["ok"] for c in checks), "checks": checks}


TOOLS = [
    ("byte_start", "Start Terminal Launcher on a hidden display with a made-up list (or start it afresh).",
     {"mode": {"type": "string", "enum": ["kitty", "tabs", "windows"]}, "dark": {"type": "boolean"}}),
    ("byte_stop", "Stop the app (the hidden display stays for the next start).", {}),
    ("byte_state", "Byte's state: spot, x, y, walking, asleep, asking (with choices), door, gone, menu_open, "
     "stay, visible, what it says.", {}),
    ("byte_poke", "Click Byte (a poke); times > 1 pokes it quickly in a row (3: a giggle fit, then a frown).",
     {"times": {"type": "integer", "minimum": 1, "maximum": 10}}),
    ("byte_answer", "Press a button in Byte's bubble, e.g. 'A tip', 'A joke', 'My badges', 'Not now'.",
     {"button": {"type": "string"}}),
    ("byte_right_click", "Right-click Byte; returns its menu's items.", {}),
    ("byte_menu", "Choose an item from Byte's right-click menu (opens it if needed).", {"item": {"type": "string"}}),
    ("byte_drag", "Pick Byte up and drop it with its middle at (x, y) on the window's stage.",
     {"x": {"type": "number"}, "y": {"type": "number"}}),
    ("byte_command", "One of the cat's own moves: wander (kind: floor/margin/peek/outside, side), come_back "
     "(side), visit (row), go (x, y, spot), nap, wake.",
     {"op": {"type": "string", "enum": ["wander", "come_back", "visit", "go", "nap", "wake"]},
      "kind": {"type": "string"}, "side": {"type": "string"}, "row": {"type": "string"},
      "x": {"type": "number"}, "y": {"type": "number"}, "spot": {"type": "string"}}),
    ("app_row", "Click part of a list row to make Byte react: star, play, tick, text, more.",
     {"row": {"type": "string"}, "part": {"type": "string", "enum": ["star", "play", "tick", "text", "more"]}}),
    ("app_keys", "Press a shortcut in the app, e.g. 'ctrl+shift+Return' (open favorites: ta-da).",
     {"keys": {"type": "string"}}),
    ("app_toggle_byte", "☰ → Byte: show or hide Byte.", {}),
    ("byte_wait", "Wait until Byte stops walking and its door is done.", {"timeout": {"type": "number"}}),
    ("byte_screenshot", "A PNG of the window ('window') or a crop around Byte ('byte').",
     {"what": {"type": "string", "enum": ["byte", "window"]}}),
    ("byte_test_all", "Run every Byte interaction as a test (about a minute); returns pass/fail per check.", {}),
]
REQUIRED = {"byte_answer": ["button"], "byte_menu": ["item"], "byte_drag": ["x", "y"], "byte_command": ["op"],
            "app_row": ["row"], "app_keys": ["keys"]}


def call(s, name, a):
    if name == "byte_start":
        return s.start(a.get("mode", "kitty"), a.get("dark", False))
    if name == "byte_stop":
        if s.r:
            s.r.stop()
        return {"did": "stopped"}
    if name == "byte_state":
        return {"byte": s.state()}
    if name == "byte_poke":
        return s.poke(int(a.get("times", 1)))
    if name == "byte_answer":
        return s.answer(a["button"])
    if name == "byte_right_click":
        return s.right_click()
    if name == "byte_menu":
        return s.menu(a["item"])
    if name == "byte_drag":
        return s.drag(a["x"], a["y"])
    if name == "byte_command":
        op = a["op"]
        kw = {k: v for k, v in a.items() if k != "op"}
        return s.command(op, **kw)
    if name == "app_row":
        return s.row(a["row"], a.get("part", "star"))
    if name == "app_keys":
        return s.keys(a["keys"])
    if name == "app_toggle_byte":
        return s.toggle_byte()
    if name == "byte_wait":
        return s.wait(a.get("timeout", 15))
    if name == "byte_test_all":
        return s.test_all()
    raise ValueError(f"unknown tool {name!r}")


def send(msg):
    _PROTO_OUT.write(json.dumps(msg) + "\n")
    _PROTO_OUT.flush()


def serve():
    s = Session()
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            try:                                     # a line that isn't a request gets an error back,
                req = json.loads(line)               # and the server keeps going
            except ValueError:
                send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                continue
            if not isinstance(req, dict) or not isinstance(req.get("params") or {}, dict):
                send({"jsonrpc": "2.0", "id": req.get("id") if isinstance(req, dict) else None,
                      "error": {"code": -32600, "message": "Invalid Request"}})
                continue
            mid, method, params = req.get("id"), req.get("method"), req.get("params") or {}
            if mid is None:                          # a notification: nothing to answer
                continue
            if method == "initialize":
                send({"jsonrpc": "2.0", "id": mid, "result": {
                    "protocolVersion": params.get("protocolVersion", PROTOCOL),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "byte", "version": "1.0"},
                    "instructions": "Drives Terminal Launcher's buddy Byte on a hidden display (never the real "
                                    "screen). Start with byte_test_all, or byte_start then the single tools."}})
            elif method == "ping":
                send({"jsonrpc": "2.0", "id": mid, "result": {}})
            elif method == "tools/list":
                send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [
                    {"name": n, "description": d,
                     "inputSchema": {"type": "object", "properties": p, **({"required": REQUIRED[n]} if n in REQUIRED else {})}}
                    for n, d, p in TOOLS]}})
            elif method == "tools/call":
                name, args = params.get("name"), params.get("arguments") or {}
                try:
                    if name == "byte_screenshot":
                        content = [{"type": "image", "data": s.screenshot(args.get("what", "byte")), "mimeType": "image/png"}]
                    else:
                        content = [{"type": "text", "text": json.dumps(call(s, name, args), ensure_ascii=False, indent=1)}]
                    send({"jsonrpc": "2.0", "id": mid, "result": {"content": content}})
                except (Exception, SystemExit) as ex:      # capture_media.py stops with sys.exit
                    send({"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [
                        {"type": "text", "text": f"{type(ex).__name__}: {ex}"}]}})
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}})
    finally:
        s.close()


def self_test():
    s = Session()
    try:
        out = s.test_all()
    finally:
        s.close()
    for c in out["checks"]:
        print(("  ok    " if c["ok"] else "  FAIL  ") + c["check"] + ("" if c["ok"] else f"\n        {c.get('detail')}"))
    print(f"{out['passed']} passed, {out['failed']} failed")
    return 0 if not out["failed"] else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    serve()
