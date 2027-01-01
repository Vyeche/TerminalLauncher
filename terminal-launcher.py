#!/usr/bin/env python3
"""terminal-launcher.py: Terminal Launcher, a small GTK window that opens your saved terminals and
coding agents (Claude Code, omp, opencode, Codex CLI, Antigravity CLI, a plain shell, or any command), each in its own folder.

  Run:        python3 terminal-launcher.py                (or from the app menu: "Terminal Launcher")
  Quick:      python3 terminal-launcher.py --all          (every saved entry as tabs in one window)
              python3 terminal-launcher.py --all-windows  (every saved entry in its own window)
  At login:   python3 terminal-launcher.py --autostart    (only the entries marked "Start when I log in",
                                                           opened the way the launcher is set to open)
              add --dry-run to print what would open without opening anything
  Sounds:     python3 terminal-launcher.py --sounds       (plays each of its little sounds once)
  Install:   bash install.sh                             (adds the app-menu entry)
  Saved list: ~/.config/terminal-launcher/sessions.json
"""
import array
import base64
import hashlib
import json
import math
import os
import plistlib
import random
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
import wave
from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

try:   # drawing Byte needs GTK's cairo bridge (python3-gi-cairo); without it Byte stays hidden
    gi.require_foreign("cairo")
    HAVE_CAIRO = True
except ImportError:
    HAVE_CAIRO = False

APP_ID = "net.vyechi.TerminalLauncher"
IS_MAC = sys.platform == "darwin"   # macOS: Terminal.app or iTerm2, a LaunchAgent, afplay, zsh; no Move to monitor
APP_NAME = "Terminal Launcher"
NARROW = 720      # an app narrower than this has no room for the title next to the buttons' words
APP_WIDTH = 920   # wide enough for the list plus a margin on each side that fits Byte (Cat.SIZE + 8)
_XDG_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
CONFIG = _XDG_CONFIG / "terminal-launcher" / "sessions.json"
OLD_CONFIG = _XDG_CONFIG / "claude-launcher" / "sessions.json"   # before the rename (Claude Launcher)
AUTOSTART = (Path.home() / "Library" / "LaunchAgents" / f"{APP_ID}.plist" if IS_MAC
             else _XDG_CONFIG / "autostart" / f"{APP_ID}.desktop")
LOG = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "terminal-launcher" / "launcher.log"
PROJECTS = Path.home() / ".claude" / "projects"
DRY_RUN = False   # --dry-run: print what would be started instead of starting it

DEFAULTS = []   # a new install starts with an empty list


# ---------- storage ----------
READ_ONLY = False    # --list and dry runs from the command line: read the files, never write any


def _migrate_old_config():
    """First run after the rename: copy the Claude Launcher list and settings over (old ones are kept)."""
    global CONFIG, SETTINGS
    if CONFIG.exists() or not OLD_CONFIG.exists():
        return
    if READ_ONLY:                                   # only looking: read the old files where they are
        CONFIG, SETTINGS = OLD_CONFIG, OLD_CONFIG.with_name("settings.json")
        return
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    for name in ("sessions.json", "settings.json"):
        old = OLD_CONFIG.with_name(name)
        if old.exists() and not CONFIG.with_name(name).exists():   # never over a newer file (a list
            shutil.copy2(old, CONFIG.with_name(name))              # moved away leaves newer settings)


LOAD_PROBLEMS = {}   # file name -> what went wrong reading it (the window says so once)
NO_SAVE = set()      # files that couldn't be read or copied: never written over this run


def _keep_broken(path, why, said="couldn't be read"):
    """A file that isn't valid JSON (a hand edit with a stray comma) is copied to NAME.broken before
    anything is saved over it, so nothing in it is lost. Also (`said`) a list with entries that have
    to be left out."""
    print(f"terminal-launcher: can't read {path}: {why}", file=sys.stderr)
    if READ_ONLY:
        LOAD_PROBLEMS[path.name] = f"{path.name} {said}"
        return
    try:
        shutil.copy2(path, path.with_name(path.name + ".broken"))
        LOAD_PROBLEMS[path.name] = f"{path.name} {said}, so a copy was kept as {path.name}.broken"
    except OSError:   # no copy: then nothing may be saved over it either
        NO_SAVE.add(path.name)
        LOAD_PROBLEMS[path.name] = (f"{path.name} {said} and couldn't be copied, so changes to it aren't "
                                    "saved until it's fixed")


SAVE_FAILED = []     # the window's hook: called (no arguments) when a file couldn't be written


def _write_file(path, text):
    """Write a settings or list file whole or not at all (a full disk can't leave half a file), and
    never raise: the window still opens, the log and a banner say the change wasn't saved."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        real = path.resolve()                     # a settings file that's a link (dotfiles) stays one
        tmp = real.with_name(real.name + ".tmp")
        tmp.write_text(text)
        tmp.replace(real)
        return True
    except OSError as e:
        log(f"couldn't save {path}: {e}")
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        LOAD_PROBLEMS[path.name] = f"{path.name} couldn't be saved ({e.strerror or e}), so your latest change to it isn't saved"
        for hook in SAVE_FAILED:
            hook()
        return False


def _as_text(entry):
    """A hand-edited list may hold a number (or anything) where text belongs: as text, so one odd
    entry can't stop the others from opening. An odd type opens as the default agent."""
    for key in ("name", "folder", "session", "command"):
        if entry.get(key) is not None and not isinstance(entry[key], str):
            entry[key] = str(entry[key])
    if not isinstance(entry.get("kind", ""), str):
        entry["kind"] = "claude"
    if "opens" in entry and type(entry["opens"]) is not int:
        try:
            entry["opens"] = max(0, int(entry["opens"]))
        except (TypeError, ValueError, OverflowError):
            entry["opens"] = 0
    return entry


def load_sessions():
    _migrate_old_config()
    try:
        data = json.loads(CONFIG.read_text())
        if isinstance(data, list):
            good = [_as_text(d) for d in data if isinstance(d, dict) and d.get("folder")
                    and isinstance(d["folder"], (str, int, float))]
            left_out = len(data) - len(good)
            if left_out and not READ_ONLY:    # a typo in a hand edit: the next save would erase them
                _keep_broken(CONFIG, f"{left_out} entries without a folder",
                             f"has {left_out} entr{'y' if left_out == 1 else 'ies'} without a folder (left out)")
            return good
        _keep_broken(CONFIG, "not a list")
    except FileNotFoundError:
        save_sessions(DEFAULTS)
        return [dict(d) for d in DEFAULTS]
    except (OSError, ValueError) as e:
        _keep_broken(CONFIG, e)
    return []


def save_sessions(sessions):
    if READ_ONLY or CONFIG.name in NO_SAVE:   # only looking, or unreadable and not copied (_keep_broken)
        return
    if _write_file(CONFIG, json.dumps(sessions, indent=2) + "\n"):
        sync_autostart(sessions)


def desktop_string(value):
    """A plain string value in a .desktop file (Icon=): a backslash is written as two."""
    return value.replace("\\", "\\\\")


def desktop_quote(arg):
    """One argument for a .desktop file's Exec line: quoted, with the characters the spec reserves
    inside quotes escaped (then the string-value escape doubles each backslash), and % doubled."""
    inner = re.sub(r'(["`$\\])', r"\\\1", arg).replace("\\", "\\\\").replace("%", "%%")
    return f'"{inner}"'


def sync_autostart(sessions):
    """Keep one login entry in ~/.config/autostart (on a Mac, a LaunchAgent in ~/Library/LaunchAgents):
    there while any entry is marked to start at login, gone when none is. It runs this script with
    --autostart. If that folder can't be written, the list is still saved and the log says why."""
    try:
        _sync_autostart(sessions)
    except OSError as e:
        log(f"couldn't update the login entry {AUTOSTART}: {e}")


def _sync_autostart(sessions):
    if not any(s.get("autostart") for s in sessions):
        AUTOSTART.unlink(missing_ok=True)
        return
    script = Path(__file__).resolve()
    if IS_MAC:   # launchd runs it at login, with the Python that runs the launcher now (it has GTK)
        agent = {"Label": APP_ID, "ProgramArguments": [sys.executable, str(script), "--autostart"],
                 "RunAtLoad": True}
        if os.environ.get("XDG_CONFIG_HOME"):   # launchd starts it without your shell's environment
            agent["EnvironmentVariables"] = {"XDG_CONFIG_HOME": os.environ["XDG_CONFIG_HOME"]}
        text = plistlib.dumps(agent).decode()
    else:
        text = (f"[Desktop Entry]\nType=Application\nName={APP_NAME} (start at login)\n"
                f"Comment=Opens the terminals marked \"Start when I log in\" in {APP_NAME}\n"
                f"Exec=python3 {desktop_quote(str(script))} --autostart\nIcon={desktop_string(str(script.parent / 'assets' / 'terminal-launcher.svg'))}\n"
                "Terminal=false\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n")
    try:
        if AUTOSTART.exists() and AUTOSTART.read_text() == text:
            return
    except ValueError:   # not text at all (damaged): written again below
        pass
    AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    AUTOSTART.write_text(text)


# ---------- launching ----------
def shell():
    """The shell sessions run in: bash, or zsh on a Mac (its own shell; macOS's bash is very old)."""
    return "zsh" if IS_MAC else "bash"


def shell_run(inner):
    """argv that runs `inner` in shell(): a login shell, and on a Mac also interactive, because zsh
    reads ~/.zshrc (where PATH for agents is often set) only then."""
    return [shell(), "-lic" if IS_MAC else "-lc", inner]


def _osa(text):
    """text as an AppleScript string."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _osascript(lines):
    return ["osascript"] + [a for line in lines for a in ("-e", line)]


ITERM = next((p for p in (Path("/Applications/iTerm.app"), Path.home() / "Applications" / "iTerm.app")
              if p.exists()), None)


def terminal_argv(folder, inner):
    """argv that opens a terminal in `folder` running bash -lc `inner` (on a Mac: a Terminal.app
    window, which runs your login shell)."""
    if IS_MAC:
        line = f"cd {shlex.quote(folder)} && {inner}"
        return _osascript([f'tell application "Terminal" to do script {_osa(line)}',
                           'tell application "Terminal" to activate'])
    if shutil.which("cosmic-term"):
        return ["cosmic-term", "-w", folder, "--", "bash", "-lc", inner]
    if shutil.which("gnome-terminal"):
        return ["gnome-terminal", f"--working-directory={folder}", "--", "bash", "-lc", inner]
    if shutil.which("konsole"):
        return ["konsole", "--workdir", folder, "-e", "bash", "-lc", inner]
    return ["x-terminal-emulator", "-e", "bash", "-lc", f"cd {shlex.quote(folder)} && {inner}"]


KINDS = [("claude", "Claude Code session"), ("omp", "omp session"), ("opencode", "opencode session"),
         ("codex", "Codex CLI session"),
         ("agy", "Antigravity CLI session"), ("terminal", "Terminal only"), ("command", "Run a command")]
AGENTS = {  # kind: (label, command for a new session, command to resume session <ID>)
    "claude": ("Claude", "claude", "claude --resume {sid}"),
    "omp": ("omp", "omp", "omp --resume {sid}"),
    "opencode": ("opencode", "opencode", "opencode --session {sid}"),
    "codex": ("Codex", "codex", "codex resume -- {sid}"),
    "agy": ("Antigravity", "agy", "agy --conversation={sid}"),
}


def session_tag(entry):
    """A short tag for an entry that resumes a saved agent session (one with a session ID), else None.
    Only those: a second copy of a session fights the first, while two shells in a folder are fine.
    A hash of the agent and the ID, not the ID itself, since kitty shows the tag to anything that asks."""
    kind = entry.get("kind", "claude")
    sid = (entry.get("session") or "").strip()
    if kind in ("terminal", "command") or not sid:
        return None
    agent = kind if kind in AGENTS else "claude"
    return hashlib.sha256(f"{agent}\0{sid}".encode()).hexdigest()[:16]


def _tag_cmd(tag=None):
    """Shell code that sets (or with no tag, clears) the tab's tag: kitty's SetUserVar escape code.
    kitty keeps it as a user variable that `kitty @ ls` reports; other terminals ignore it."""
    value = "=" + base64.b64encode(tag.encode()).decode() if tag else ""
    return f"printf '\\033]1337;SetUserVar={KITTY_TAG}{value}\\007'; "


def _inner(entry, tag=None):
    """The shell command an entry runs. With a tag (kitty tabs), an agent's tab carries it while the
    agent runs, so the launcher can find the tab again (`kitty_attach`)."""
    kind = entry.get("kind", "claude")
    if kind == "terminal":
        return f"exec {shell()}"
    if kind == "command":
        cmd = (entry.get("command") or "").strip() or "true"
        # eval keeps the command apart: a trailing ";" or "&" or a "# comment" can't break what follows
        return f"eval {shlex.quote(cmd)}; echo; echo '[Command finished. This is a normal shell now.]'; exec {shell()}"
    agent = kind if kind in AGENTS else "claude"
    label, new, resume = AGENTS[agent]
    sid = (entry.get("session") or "").strip()
    cmd = resume.format(sid=shlex.quote(sid)) if sid else new
    name = str(entry.get("name") or "").strip()   # (a hand-edited list may hold a number for a name)
    if agent == "claude" and name:
        # The entry's name on the tab and in Claude's prompt box. An older Claude would refuse --name,
        # so the terminal's own shell (its PATH, its claude) asks `claude --help` first.
        cmd = (f"if claude --help 2>/dev/null | grep -qF -e '--name <'; then {cmd} --name {shlex.quote(name)}; "
               f"else {cmd}; fi")
    if tag:   # tagged while the agent runs; the plain shell left afterwards isn't the session any more
        cmd = f"{_tag_cmd(tag)}{cmd}; {_tag_cmd().rstrip('; ')}"
    return f"{cmd}; echo; echo '[{label} exited. This is a normal shell now.]'; exec {shell()}"


def describe(entry):
    kind = entry.get("kind", "claude")
    if kind == "terminal":
        return "Terminal only"
    if kind == "command":
        return "$ " + (entry.get("command") or "")
    return entry.get("session") or f"(new {AGENTS.get(kind, AGENTS['claude'])[0]} session)"


_AGENT_VARS = ("CLAUDECODE", "AI_AGENT", "GIT_EDITOR", "COREPACK_ENABLE_AUTO_PIN")


def _clean_env():
    """Environment without agent internals, in case the launcher was started from a Claude shell
    (inherited CLAUDE_CODE_CHILD_SESSION would turn off transcript saving in every new session)."""
    return {k: v for k, v in os.environ.items()
            if not k.startswith(("CLAUDE_", "IMPECCABLE_")) and k not in _AGENT_VARS}


def _spawn(argv, cwd):
    if DRY_RUN:
        print("would start:", shlex.join(argv), f"  (in {cwd})")
        return
    try:
        subprocess.Popen(argv, cwd=cwd, start_new_session=True, env=_clean_env(),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        return f"Couldn't start {Path(argv[0]).name}: {e.strerror or e}"


def folder_ok(folder):
    """A saved folder that can be opened: a full path (~ allowed) to a folder that's there. A relative
    one would depend on where the launcher was started, so it counts as not found."""
    path = os.path.expanduser(folder)
    return os.path.isabs(path) and os.path.isdir(path)


def launch(entry):
    """Open one session in its own terminal window."""
    folder = os.path.expanduser(entry["folder"])
    if not folder_ok(folder):
        return f"Folder not found: {folder}"
    return _spawn(terminal_argv(folder, _inner(entry)), folder)


def launch_tabs(entries):
    """Open several sessions as tabs of ONE new terminal window (GNOME Terminal, or iTerm2 on a Mac;
    COSMIC Terminal and Terminal.app can't be told to open tabs from outside, so they get separate
    windows). Returns a list of error strings."""
    ok = [e for e in entries if folder_ok(e["folder"])]
    errs = [f"Folder not found: {e['folder']}" for e in entries if e not in ok]
    if not ok:
        return errs or ["Nothing to open"]
    if IS_MAC:
        if not ITERM:
            return errs + [x for x in (launch(e) for e in ok) if x]
        lines = [f"cd {shlex.quote(os.path.expanduser(e['folder']))} && {_inner(e)}" for e in ok]
        script = ['tell application "iTerm"', "activate", "set w to (create window with default profile)",
                  f"tell current session of w to write text {_osa(lines[0])}"]
        for line in lines[1:]:
            script += ["tell w to set t to (create tab with default profile)",
                       f"tell current session of t to write text {_osa(line)}"]
        err = _spawn(_osascript(script + ["end tell"]), os.path.expanduser(ok[0]["folder"]))
        return errs + ([err] if err else [])
    if not shutil.which("gnome-terminal"):
        return errs + [x for x in (launch(e) for e in ok) if x]   # fall back to separate windows
    argv = ["gnome-terminal", "--window"]
    for n, e in enumerate(ok):
        if n:
            argv.append("--tab")
        argv += [f"--working-directory={os.path.expanduser(e['folder'])}",
                 "-e", "bash -lc " + shlex.quote(_inner(e))]
    err = _spawn(argv, os.path.expanduser(ok[0]["folder"]))
    return errs + ([err] if err else [])


# ---------- kitty: add tabs to an already-open window ----------
# The launcher starts its own kitty window with remote control on a private socket, so later
# launches can find that window and add tabs to it. Your normal kitty settings are not changed.
# The socket keeps its old name from before the rename (Claude Launcher), so a kitty window that is
# already open, and scripts that talk to it (kitty-relaunch.sh in NineLives), keep working.
# Tabs get no fixed title, so Claude's live title (with its working spinner) shows on each tab; Claude
# is given the entry's name (--name), so that title is the name from the list.
# macOS has no abstract sockets ("@"), so there it's a file in your private temp folder.
KITTY_SOCK = ("unix:" + os.path.join(os.environ.get("TMPDIR") or "/tmp", "claude-launcher-kitty") if IS_MAC
              else "unix:@claude-launcher-kitty")
# Prefer the official kitty build (newer: drag tabs, auto light/dark) over the older apt one; on a
# Mac, kitty.app isn't on PATH.
_KITTY_APP = next((p for p in (Path.home() / ".local" / "kitty.app" / "bin" / "kitty",
                               Path("/Applications/kitty.app/Contents/MacOS/kitty"),
                               Path.home() / "Applications" / "kitty.app" / "Contents" / "MacOS" / "kitty")
                   if p.exists()), None)
KITTY = str(_KITTY_APP) if _KITTY_APP else (shutil.which("kitty") or "kitty")


KITTY_BUSY = "busy"       # `_kitty_ls`: the window is there, but slow to answer
KITTY_TAG = "tl_entry"   # the kitty user variable a tab's saved session is tagged with (`session_tag`)


def _kitty_ls():
    """What the launcher's kitty window reports (`kitty @ ls`, read-only), None if it isn't open, or
    KITTY_BUSY if it's there but didn't answer in time (never a reason to start a second one)."""
    try:
        r = subprocess.run([KITTY, "@", "--to", KITTY_SOCK, "ls"], capture_output=True, timeout=3)
        return json.loads(r.stdout or b"[]") if r.returncode == 0 else None
    except subprocess.TimeoutExpired:
        return KITTY_BUSY
    except (OSError, ValueError):
        return None


def _kitty_alive():
    return _kitty_ls() is not None


_KITTY_STARTING = {}   # session tag → when its kitty tab was started (kitty_attach)


def _not_starting(entries):
    """Their tabs didn't open after all: a second ▶ should try again, not wait for them."""
    for e in entries:
        _KITTY_STARTING.pop(session_tag(e) or "", None)


def kitty_tagged(data):
    """{tag: kitty window id} for the tabs whose agent session is running (tagged by `_inner`)."""
    found = {}
    for os_win in data if isinstance(data, list) else []:
        for tab in os_win.get("tabs") or []:
            for w in tab.get("windows") or []:
                tag = (w.get("user_vars") or {}).get(KITTY_TAG)
                if tag and w.get("id") is not None:
                    found.setdefault(str(tag), w["id"])
    return found


def kitty_attach(entries, switched=None):
    """Add entries as tabs to the launcher's open kitty window, starting one if needed. An entry whose
    saved session is already running there isn't opened again: it goes into `switched` (a list, if
    given), and if nothing new opens, kitty switches to its tab. Returns a list of error strings."""
    if not (os.path.exists(KITTY) or shutil.which(KITTY)):
        return ["kitty isn't installed yet: " + ("brew install --cask kitty" if IS_MAC else "sudo apt install kitty")]
    ok = [e for e in entries if folder_ok(e["folder"])]
    errs = [f"Folder not found: {e['folder']}" for e in entries if e not in ok]
    if not ok:
        return errs or ["Nothing to open"]
    data = _kitty_ls()
    if data == KITTY_BUSY:
        return errs + ["kitty is busy and didn't answer; try again in a moment"]
    if data is None:
        _KITTY_STARTING.clear()                   # no kitty window at all: nothing is "still starting"
    running, fresh, found = kitty_tagged(data), [], []
    now = time.monotonic()
    for t in [t for t, when in _KITTY_STARTING.items() if now - when >= 8]:
        del _KITTY_STARTING[t]                    # long enough: its tab has set the tag, or never will
    starting = {t for t in _KITTY_STARTING if t not in running}
    for e in ok:
        tag = session_tag(e)
        if tag and (tag in running or tag in starting):
            found.append((e, running.get(tag)))   # open already (or its tab is still starting)
        elif tag and any(session_tag(f) == tag for f in fresh):
            continue                              # twice in this batch: once is enough
        else:
            fresh.append(e)
    if switched is not None:
        switched.extend(e for e, _ in found)
    for e, _ in found if DRY_RUN else []:
        print("already open in kitty:", e.get("name") or Path(e["folder"]).name)
    if found and not fresh:
        wid = next((w for _, w in found if w is not None), None)
        if DRY_RUN:
            print("would switch to its kitty tab")
        elif wid is not None:
            try:
                subprocess.run([KITTY, "@", "--to", KITTY_SOCK, "focus-window", "--match", f"id:{wid}"],
                               capture_output=True, timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                pass   # it's open either way; switching to it is a nicety
        return errs
    ok = rest = fresh
    if not DRY_RUN:                               # until its shell sets the tag (a moment), it counts
        for e in fresh:                           # as open, so a quick second ▶ doesn't start another
            if session_tag(e):
                _KITTY_STARTING[session_tag(e)] = now
    if data is None:
        first = ok[0]
        folder = os.path.expanduser(first["folder"])
        if IS_MAC and not DRY_RUN:   # a socket file left behind by a kitty that has quit
            Path(KITTY_SOCK[len("unix:"):]).unlink(missing_ok=True)
        err = _spawn([KITTY, "-o", "allow_remote_control=socket-only", "--listen-on", KITTY_SOCK,
                      "--directory", folder, *shell_run(_inner(first, session_tag(first)))], folder)
        if err:
            _not_starting(ok)
            return errs + [err]
        for _ in range(0 if DRY_RUN else 40):
            time.sleep(0.2)
            if _kitty_alive():
                break
        else:
            if not DRY_RUN:
                _not_starting(ok)
                return errs + ["kitty started but isn't answering; try again"]
        if load_monitor():   # only a window we just opened; in the background so the UI stays responsive
            threading.Thread(target=move_when_focused, args=(_kitty_focused, "kitty window")).start()
        rest = ok[1:]
    for e in rest:
        name = e.get("name") or Path(e["folder"]).name
        if DRY_RUN:
            print("would add kitty tab:", name, "->", _inner(e, session_tag(e)))
            continue
        try:
            r = subprocess.run([KITTY, "@", "--to", KITTY_SOCK, "launch", "--type=tab",
                                "--cwd", os.path.expanduser(e["folder"]),
                                *shell_run(_inner(e, session_tag(e)))], capture_output=True, text=True, timeout=5)
            if r.returncode:
                _not_starting([e])
                errs.append(f"{name}: {r.stderr.strip() or 'kitty refused'}")
        except (OSError, subprocess.TimeoutExpired) as ex:
            if isinstance(ex, OSError):   # after a timeout the tab may still open: keep waiting for it
                _not_starting([e])
            errs.append(f"{name}: {ex}")
    return errs


# ---------- settings ----------
SETTINGS = CONFIG.with_name("settings.json")
MODES = {"kitty": ("Add to my open kitty window", "Add {n} to kitty", "Add all to kitty"),
         "tabs": ("New window with tabs", "Open {n} in tabs", "Open all in tabs"),
         "windows": ("Separate windows", "Open {n} in windows", "Open all in windows")}


def load_settings():
    try:
        s = json.loads(SETTINGS.read_text())
        if isinstance(s, dict):
            return s
        _keep_broken(SETTINGS, "not an object")
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        _keep_broken(SETTINGS, e)
    return {}


def save_setting(key, value):
    s = load_settings()
    if SETTINGS.name in NO_SAVE:
        return
    s[key] = value
    _write_file(SETTINGS, json.dumps(s) + "\n")


def load_mode():
    m = load_settings().get("open_mode")
    return m if isinstance(m, str) and m in MODES else "tabs"


def save_mode(mode):
    save_setting("open_mode", mode)


# ---------- moving a new window to another monitor (COSMIC) ----------
# On Wayland an app can't choose its monitor; COSMIC puts new windows on the monitor it considers
# active. If "Move to monitor" is set, the launcher presses COSMIC's own "move window to monitor"
# shortcut (Super+Shift+Alt+arrow) through a short-lived virtual keyboard (/dev/uinput, which the
# logged-in user may write to). It only does this when the window it just opened has focus, so it
# can never move one of your other windows. Already on the far monitor? COSMIC then does nothing.
MONITOR_ROWS = [  # (setting value, choice label)
    ("", "Don't move"),
    ("down", "Monitor below"),
    ("up", "Monitor above"),
    ("left", "Monitor to the left"),
    ("right", "Monitor to the right"),
]
_KEYS = {"meta": 125, "shift": 42, "alt": 56, "up": 103, "down": 108, "left": 105, "right": 106}


def load_monitor():
    if IS_MAC:   # it presses COSMIC's shortcut through /dev/uinput: Linux only
        return ""
    m = load_settings().get("move_to_monitor") or ""
    return m if isinstance(m, str) and m in dict(MONITOR_ROWS) else ""


def press_move_shortcut(direction, still_focused=lambda: True):
    """Press Super+Shift+Alt+<direction> on a temporary virtual keyboard. Returns an error or None.
    `still_focused` is asked again after the keyboard's setup wait, just before the first key: if the
    window lost focus meanwhile, nothing is pressed (so another window is never moved)."""
    import fcntl
    import struct
    if DRY_RUN:
        print("would press Super+Shift+Alt+" + direction.capitalize())
        return None
    try:
        fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
    except OSError as ex:
        return f"can't use /dev/uinput: {ex.strerror}"
    try:
        fcntl.ioctl(fd, 0x40045564, 1)                       # UI_SET_EVBIT EV_KEY
        for code in _KEYS.values():
            fcntl.ioctl(fd, 0x40045565, code)                # UI_SET_KEYBIT
        name = b"Terminal Launcher monitor move"
        os.write(fd, struct.pack("80sHHHHi256i", name, 0x06, 0x1, 0x1, 1, 0, *([0] * 256)))
        fcntl.ioctl(fd, 0x5501)                              # UI_DEV_CREATE
        time.sleep(0.6)                                      # let the desktop pick up the new keyboard
        if not still_focused():
            fcntl.ioctl(fd, 0x5502)                          # UI_DEV_DESTROY
            return "skipped, it lost focus before the shortcut"

        def ev(code, value):
            os.write(fd, struct.pack("qqHHi", 0, 0, 1, code, value))
            os.write(fd, struct.pack("qqHHi", 0, 0, 0, 0, 0))   # SYN_REPORT
            time.sleep(0.02)
        keys = [_KEYS["meta"], _KEYS["shift"], _KEYS["alt"], _KEYS[direction]]
        for k in keys:
            ev(k, 1)
        time.sleep(0.05)
        for k in reversed(keys):
            ev(k, 0)
        time.sleep(0.2)
        fcntl.ioctl(fd, 0x5502)                              # UI_DEV_DESTROY
        return None
    except OSError as ex:
        return f"virtual keyboard failed: {ex.strerror}"
    finally:
        os.close(fd)


def move_when_focused(is_focused, what, wait=5.0):
    """Wait up to `wait` seconds (a real deadline) for the window we opened to have focus, then move it.
    is_focused(timeout) answers within `timeout` seconds. Logs the outcome."""
    direction = load_monitor()
    if not direction:
        return
    if DRY_RUN:
        press_move_shortcut(direction)
        return
    deadline = time.monotonic() + wait
    while (left := deadline - time.monotonic()) > 0:
        if is_focused(left):
            if time.monotonic() > deadline:   # the answer came too late: leave the window be
                break
            err = press_move_shortcut(direction, lambda: is_focused(1.0))
            log(f"move {what} to monitor {direction}: " + (err or "ok"))
            return
        time.sleep(min(0.2, max(0.0, deadline - time.monotonic())))
    log(f"move {what} to monitor {direction}: skipped, it never had focus")


def _kitty_focused(timeout=3.0):
    try:
        r = subprocess.run([KITTY, "@", "--to", KITTY_SOCK, "ls"], capture_output=True,
                           timeout=max(0.1, min(3.0, timeout)))
        return any(w.get("is_focused") for w in json.loads(r.stdout or b"[]"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False


# ---------- reading Claude's own session files (for titles and the "recent" picker) ----------
def _read_head_tail(path, head=256 * 1024, tail=2 * 1024 * 1024):
    size = path.stat().st_size
    with open(path, "rb") as f:
        first = f.read(head)
        if size > head + tail:
            f.seek(size - tail)
        last = f.read()
    return first, last


def session_info(path):
    """(title, cwd) for one Claude session file, reading only its start and end."""
    try:
        first, last = _read_head_tail(path)
    except OSError:
        return None, None
    title = cwd = None
    first_prompt = None
    for chunk in (last, first):
        for line in reversed(chunk.splitlines()):
            if b'"custom-title"' in line or b'"ai-title"' in line:
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(d, dict):
                    continue
                t = d.get("customTitle") or d.get("aiTitle")
                if t and (not title or d.get("type") == "custom-title"):
                    title = t
                    if d.get("type") == "custom-title":
                        break
        if title:
            break
    for line in first.splitlines():
        if b'"cwd"' in line:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            cwd = cwd or (d.get("cwd") if isinstance(d.get("cwd"), str) else None)
            if not first_prompt and d.get("type") == "user":
                m = d.get("message")
                c = m.get("content") if isinstance(m, dict) else None
                if isinstance(c, str) and not c.startswith("<"):
                    first_prompt = c.strip().splitlines()[0][:60] if c.strip() else None
            if cwd and first_prompt:
                break
    return title or first_prompt, cwd


def find_session_file(sid):
    if not sid or not PROJECTS.is_dir():
        return None
    hits = list(PROJECTS.glob(f"*/{sid}.jsonl"))
    return hits[0] if hits else None


def recent_sessions(limit=30):
    if not PROJECTS.is_dir():
        return []
    stamped = []
    for p in PROJECTS.glob("*/*.jsonl"):
        try:
            stamped.append((p.stat().st_mtime, p))
        except OSError:   # deleted since the glob, or a dangling link
            pass
    out = []
    for mtime, p in sorted(stamped, key=lambda t: t[0], reverse=True)[:limit]:
        title, cwd = session_info(p)
        if cwd:
            out.append({"session": p.stem, "folder": cwd, "title": title or p.stem[:8],
                        "when": GLib.DateTime.new_from_unix_local(int(mtime)).format("%b %d %H:%M")})
    return out


# ---------- sounds ----------
# A few tiny, quiet tones, made here (no sound files, no dependencies) the first time they're needed
# and kept in ~/.cache/terminal-launcher/sounds/. They play with whichever of pw-play, paplay, aplay or afplay (macOS)
# is installed. Off with ☰ → Sounds, or with the desktop's own "event sounds" switch.
SOUND_DIR = LOG.parent / "sounds"
SOUND_VERSION = 8   # bump when the notes change, so the cached files are made again
SOUND_PEAK = 0.18   # of full scale (about -15 dBFS): a soft tick, never an alert
SOUNDS = {  # name: notes as (start s, frequency Hz, length s, loudness 0..1[, glide to Hz])
    "star": [(0.0, 784, 0.16, 1.0), (0.07, 1175, 0.24, 0.8)],                       # G5 → D6, up
    "unstar": [(0.0, 659, 0.12, 0.8), (0.06, 494, 0.18, 0.7)],                      # E5 → B4, down
    "open": [(0.0, 523, 0.08, 0.7), (0.035, 784, 0.12, 0.6)],                       # a short pluck
    "drop": [(0.0, 330, 0.12, 0.9)],                                                 # a soft low tock
    "tip": [(0.0, 880, 0.18, 0.5), (0.09, 1109, 0.18, 0.45), (0.18, 1319, 0.3, 0.4)],  # A5 C♯6 E6
    "badge": [(0.0, 1047, 0.12, 0.6), (0.06, 1319, 0.12, 0.55), (0.12, 1568, 0.14, 0.5),
              (0.18, 2093, 0.35, 0.45)],                                             # a C-major sparkle
    "done": [(0.0, 659, 0.12, 0.7), (0.08, 988, 0.26, 0.6)],                       # E5 → B5: it worked
    "oops": [(0.0, 392, 0.14, 0.7), (0.09, 330, 0.24, 0.6)],                       # G4 → E4: it didn't
}


def warm(buf, rate=44100, soft=0.28, room=True):
    """Make a sound rounder and cosier: soften the highs (a gentle low-pass; soft=0.28 is roughly
    2.3 kHz, higher lets more through) and add a tiny room (two quiet echoes), so it doesn't sound dry
    or sharp."""
    out, lp = [], 0.0
    for x in buf:
        lp += soft * (x - lp)
        out.append(lp)
    out += [0.0] * int(0.09 * rate)
    for delay, gain in ((0.031, 0.18), (0.067, 0.09)) if room else ():
        d = int(delay * rate)
        for k in range(len(out) - 1, d - 1, -1):
            out[k] += gain * out[k - d]
    return out


def synth(notes, rate=44100):
    """Soft, warm marimba-like notes: a sine with a gently detuned twin and a quiet octave, a soft 8 ms
    start and a quick fade, then warm(); scaled so the loudest sample is SOUND_PEAK. A note with a
    fifth value glides to that frequency."""
    length = max(n[0] + n[2] for n in notes) + 0.02
    buf = [0.0] * int(length * rate)
    for start, freq, dur, amp, *glide in notes:
        s0 = int(start * rate)
        end = glide[0] if glide else freq
        phase = phase2 = 0.0
        for k in range(int(dur * rate)):
            t = k / rate
            f = freq + (end - freq) * t / dur
            phase += 2 * math.pi * f / rate
            phase2 += 2 * math.pi * f * 1.004 / rate     # a slightly detuned twin: warmth
            env = min(1.0, t / 0.008) * math.exp(-6.0 * t / dur)
            buf[s0 + k] += amp * env * (0.6 * math.sin(phase) + 0.4 * math.sin(phase2) + 0.12 * math.sin(2 * phase))
    buf = warm(buf, rate)
    peak = max(abs(x) for x in buf) or 1.0
    return [x / peak * SOUND_PEAK for x in buf]


BYTE_TONE = (1.0, 0.22, 0.07, 0.02)   # Byte's voice: a soft, round, ocarina-like tone
BYTE_BLIP = (1.0, 0.35, 0.12, 0.04)   # a touch brighter, for its chatter


def _tones(notes, rate=44100, seed=3):
    """Byte's little voice: soft round tones that glide (not a synthetic voice, which sounded stiff).
    notes: dicts with start, dur, pitch [(at 0..1, Hz)] and optional vib (depth), vib_hz, trem (depth
    0..1: giggly bubbles), trem_hz, amp, timbre, att (s), rel (share of the note). Each note swells in
    and fades out smoothly, its vibrato fades in, and the pitch drifts a hair, so nothing sounds
    mechanical."""
    rng = random.Random(seed)
    total = max(n["start"] + n["dur"] for n in notes) + 0.05
    out = [0.0] * int(total * rate)

    def along(points, x):
        for (xa, va), (xb, vb) in zip(points, points[1:]):
            if x <= xb:
                u = (x - xa) / ((xb - xa) or 1)
                u = u * u * (3 - 2 * u)
                return va + (vb - va) * u
        return points[-1][1]

    for n in notes:
        s0, cnt, dur = int(n["start"] * rate), int(n["dur"] * rate), n["dur"]
        vib, vib_hz = n.get("vib", 0.018), n.get("vib_hz", 5.5)
        trem, trem_hz = n.get("trem", 0.0), n.get("trem_hz", 9.0)
        amp, timbre = n.get("amp", 1.0), n.get("timbre", BYTE_TONE)
        att, rel = n.get("att", 0.04), n.get("rel", 0.45)
        phase, drift, drift_to = 0.0, 0.0, 0.0
        for k in range(cnt):
            t, x = k / rate, k / max(1, cnt - 1)
            if k % 2205 == 0:
                drift_to = rng.uniform(-0.006, 0.006)
            drift += (drift_to - drift) * 0.0008
            f = along(n["pitch"], x) * (1 + drift + vib * min(1.0, x * 2.5) * math.sin(2 * math.pi * vib_hz * t))
            phase += 2 * math.pi * f / rate
            a = 0.5 - 0.5 * math.cos(math.pi * min(1.0, t / att))                    # a soft swell in
            r = 0.5 - 0.5 * math.cos(math.pi * min(1.0, (dur - t) / (rel * dur)))     # and a soft fade
            tr = 1 - trem * (0.5 - 0.5 * math.cos(2 * math.pi * trem_hz * t))
            out[s0 + k] += amp * a * r * tr * sum(w * math.sin((h + 1) * phase) for h, w in enumerate(timbre))
    return out


def _note(start, dur, pitch, **kw):
    return dict(start=start, dur=dur, pitch=pitch, **kw)


# Byte's own voice (picked by ear by the owner): soft, cute and a little slow. It plays only when
# you poke or lift it, never on its own.
SOUND_MAKERS = {
    "giggle": lambda: warm(_tones([                       # poked: a bubbly "hoo-hoo"
        _note(0.00, 0.26, [(0, 560), (0.35, 700), (1, 640)], trem=0.45, trem_hz=11),
        _note(0.30, 0.34, [(0, 640), (0.35, 820), (1, 700)], trem=0.45, trem_hz=11, amp=0.9)]), soft=0.35, room=False),
    "curious": lambda: warm(_tones([                      # lifted up: a soft rising "ooo?"
        _note(0.0, 0.48, [(0, 520), (0.5, 560), (1, 780)], vib=0.02)]), soft=0.35, room=False),
    "cuddle": lambda: warm(_tones([                       # poke, poke, poke: a giggle fit
        _note(i * 0.2, 0.18, [(0, f * 0.95), (0.4, f * 1.08), (1, f)], trem=0.35, trem_hz=12, amp=1 - 0.12 * i)
        for i, f in enumerate((900, 860, 820, 760))]), soft=0.35, room=False),
    "chatter": lambda: warm(_tones([                      # while its words type out: soft blips
        _note(i * 0.15, 0.12, [(0, f * 0.96), (0.5, f * 1.05), (1, f)], timbre=BYTE_BLIP, att=0.02, vib=0.0, amp=0.9)
        for i, f in enumerate((660, 784, 700, 880, 740))]), soft=0.35, room=False),
}


def sound_file(name):
    """The WAV file for one of SOUNDS or SOUND_MAKERS, made on first use (peak SOUND_PEAK)."""
    path = SOUND_DIR / f"{name}-v{SOUND_VERSION}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        if name in SOUND_MAKERS:
            raw = SOUND_MAKERS[name]()
            peak = max(abs(x) for x in raw) or 1.0
            data = [x / peak * SOUND_PEAK for x in raw]
        else:
            data = synth(SOUNDS[name])
        samples = array.array("h", (int(x * 32767) for x in data))
        tmp = path.with_suffix(".tmp")
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(44100)
            w.writeframes(samples.tobytes())
        tmp.replace(path)
    return path


def play_sound(name):
    """Play one of SOUNDS in the background. Silent with --dry-run (so trying things never makes a
    noise) and when no player is installed."""
    if DRY_RUN or (name not in SOUNDS and name not in SOUND_MAKERS):
        return
    player = next((p for p in ("pw-play", "paplay", "aplay", "afplay") if shutil.which(p)), None)
    if not player:
        return
    try:
        path = str(sound_file(name))
        argv = [player, "-q", path] if player == "aplay" else [player, path]
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        pass


def favorites_first(sessions):
    """The list with starred entries first, each part keeping its own order."""
    return [s for s in sessions if s.get("star")] + [s for s in sessions if not s.get("star")]


# ---------- Byte, the launcher's buddy ----------
# A small drawn marshmallow buddy that roams the window (the code still calls it "cat", from when it
# was one). You never have to look after it: it blinks, winks, naps late at night, cheers when you do
# things, and says something now and then (the date, a word of the day, a joke, a tip). It also hands
# out badges for little quests. Everything here is made up or checkable in a shell; it never goes online.
CAT_WORDS = [  # (word, plain meaning): one per day
    ("daemon", "a program that quietly runs in the background, waiting for work."),
    ("shell", "the program that reads what you type in a terminal and runs it."),
    ("prompt", "the text before your cursor that says the shell is ready."),
    ("stdout", "where a program writes its normal output."),
    ("stderr", "where a program writes its errors, apart from the normal output."),
    ("pipe", "the | sign: it sends one command's output into the next command."),
    ("PATH", "the list of folders your shell looks in to find commands."),
    ("symlink", "a file that points to another file or folder."),
    ("cron", "a helper that runs commands on a schedule."),
    ("SSH", "a safe way to log in to another computer over the network."),
    ("PID", "the number that names a running program (a process)."),
    ("socket", "a meeting point two programs use to talk to each other."),
    ("glob", "a pattern like *.txt that matches file names."),
    ("exit code", "the number a program ends with: 0 means it went well."),
    ("dotfile", "a settings file whose name starts with a dot, so it's hidden by default."),
    ("kernel", "the core of the system, the part that talks to the hardware."),
    ("Wayland", "the newer way Linux apps put their windows on the screen."),
    ("TTY", "short for teletype; today it means a terminal device."),
    ("alias", "a short name you give to a longer command."),
    ("environment variable", "a named setting, like HOME, that programs can read."),
]
CAT_JOKES = [
    "I tried to catch the cursor. It blinked first.",
    "I napped on the keyboard. Now you have a folder called ffffffffff.",
    "Bash, zsh, fish... I mostly just like saying fish.",
    "I'd help you type, but my hands are mostly round.",
    "My favorite workout? Git push-ups.",
    "Ctrl+Z won't undo my nap. I checked.",
    "I asked htop how it was doing. It told me everything at once.",
    "Your folders have lovely names. I'd sit in every one of them.",
    "A tab walks into a window. The window says: make yourself at ~.",
    "I counted your tabs. Then I needed a nap.",
    "Every session here gets resumed. Nobody gets left behind. Not even me.",
    "I tried to sudo a nap. Turns out I already had permission.",
    "Home is my favorite folder. It's the only one with a ~ on the door.",
    "I'd never run sudo rm -rf /. Where would I nap?",
    "I asked the shell for a hug. It said command not found, so I stayed anyway.",
]
CAT_TIPS = [  # things you can check yourself in a shell or in the launcher
    "In bash, cd - takes you back to the folder you were just in.",
    "Ctrl+R in bash searches the commands you ran before.",
    "Tab finishes a file or command name for you. Press it twice to see the choices.",
    "!! in bash means the last command again. Try sudo !!",
    "Ctrl+L clears the terminal screen; your history stays.",
    "~ is short for your home folder, in every command.",
    "Ctrl+A jumps to the start of the line, Ctrl+E to the end.",
    "Ctrl+O here opens a shell in any folder, without adding it to the list.",
    "Drag a row into Favorites to star it. Drag it out to unstar it.",
    "Ctrl+Shift+Enter opens all your favorites at once.",
    "Tick a few rows, then Ctrl+Enter opens them together.",
    "Ctrl+F here searches your list by name, folder, type or command.",
    "Rows that open at login say \"starts at login\" under their name.",
    "In bash, Alt+. brings back the last word of your previous command.",
    "rm -rf also deletes hidden files and every folder inside. Check the path with ls -A first.",
]
BADGES = [  # (id, emoji, name, how to earn it; None = a secret until earned)
    ("first-star", "⭐", "First star", "Star a terminal."),
    ("collector", "🌟", "Collector", "Have 5 favorites at once."),
    ("tidy-paws", "🧹", "Neat and tidy", "Drag a row to a new place."),
    ("squad", "🚀", "Squad", "Open 3 or more terminals at once."),
    ("regular", "☕", "Regular", "Open 25 terminals."),
    ("marathon", "🏃", "Marathon", "Open 100 terminals."),
    ("early-bird", "🐦", "Early bird", "Open a terminal between 5 and 7 in the morning."),
    ("night-owl", "🦉", "Night owl", "Open a terminal between 11 at night and 5 in the morning."),
    ("explorer", "🧭", "Explorer", "Try all three Open in choices."),
    ("polyglot", "🗣️", "Polyglot", "Keep 3 different kinds of entries in your list."),
    ("wayfinder", "🗺️", "Wayfinder", "Open a Folder… and keep it in the list."),
    ("curious", "💛", "Best buddies", None),   # say hi to Byte 10 times
]
CAT_TOP, CAT_BOTTOM = (1.0, 0.995, 0.985), (0.95, 0.91, 0.885)   # Byte: soft marshmallow, warmer below
CAT_LINE, CAT_EYE = (0.38, 0.30, 0.38), (0.16, 0.12, 0.19)
CAT_PINK, CAT_RED = (0.98, 0.60, 0.67), (0.92, 0.30, 0.40)       # happy cheeks; super happy cheeks
CAT_GOLD = (1.0, 0.80, 0.20)
CAT_SHADE = (0.22, 0.17, 0.28)   # going into its door's dark doorway
# Byte's shape, traced from pencil sketches: a big round head (`head_r`, `head_w` its width against
# its height) sitting right on sloping shoulders, a soft pear of a body (`torso_w` wide at the hips,
# narrower under the arms by `tuck`) and feet that come to a soft point. `line`: how much the outline's
# weight varies, like a pencil's (0 even .. 1 light on top and underneath, heavier down the sides).
# `gaps`: how much the line breaks where strokes meet (0 one closed line .. 1). `rest`: the angle the
# arms rest at, out from the body, and `arm` how long they are then. `eye`: the eyes' size.
BYTE_SHAPE = {"head_y": 20.0, "head_r": 16.5, "head_w": 1.06, "torso_w": 40.0, "tuck": 5.0,
              "line": 1.0, "gaps": 0.0, "rest": 0.6, "arm": 16.0, "eye": 1.0}


def cat_pose(**kw):
    """Byte's pose.
    eyes: open, happy (^ ^), wide, sleepy, closed, love (hearts), star (sparkles), scared (white with a
    dark ring), angry (a frown, arms down); blink_l/blink_r 0..1
    close one eye (a blink, a wink). mouth: w (ω), smile, o, meow. ears: -1 droop .. 1 perk (ear: a
    twitch). tail: -1..1. look, look_y: where the eyes look, -1..1 on screen (left/up .. right/down,
    whichever way it faces). hop, paw: 0..1. blush: 0..1. squash: -1 stretch .. 1 squash. tilt: a
    wobble in radians. step: the walking phase (None when not walking). facing: 1 right, -1 left.
    sleep: asleep (closed eyes, z z z). held: being carried (the legs dangle). t: the clock, in seconds
    (a wave and talking wiggle with it). tada: both arms up. sparkle: sparkles all around (super
    excited). blush 1 (True): strong red cheeks (super happy). Byte has no mouth, ears or tail: those
    keys move its arms. reach 0..1: a big stretch (arms straight up, tall). scratch 0..1: one hand
    rubbing the side of its head. snuggle 0..1: leaning in and swaying, hugging itself. lie 0..1:
    lying down on its side. melt 0..1: resting flat, like a warm marshmallow. sprite: a drawing
    of Byte asleep ("byte-sleep-3", "byte-16"); every other pose picks a drawing too (`art_for`). shade 0..1, alpha 0..1
    and shrink 0..1: stepping into its door's dark doorway (going dark, then fading). sway -1..1: the
    chest pushed out to one side, a proud happy curve (the head and feet stay where they are)."""
    p = {"eyes": "open", "blink_l": 0.0, "blink_r": 0.0, "mouth": "w", "ears": 0.0, "ear": 0.0, "tail": 0.0,
         "hop": 0.0, "paw": 0.0, "look": 0.0, "look_y": 0.0, "blush": 0.35, "squash": 0.0, "tilt": 0.0, "step": None,
         "facing": 1, "sleep": False, "held": False, "t": 0.0, "tada": False,
         "sparkle": False, "reach": 0.0, "scratch": 0.0, "snuggle": 0.0, "lie": 0.0, "melt": 0.0,
         "sprite": "", "kick": 0.0, "sky": 0.0, "nervous": 0.0, "emote": "", "emote_f": 0.0,
         "talking": False, "alpha": 1.0, "shrink": 0.0, "shade": 0.0, "sway": 0.0, "scarf_sway": True}
    p.update(kw)
    return p


BYTE_ART = Path(__file__).resolve().parent / "assets"   # Byte's drawings: byte/byte-1..16.png
SNORE_LOOP = 120.0                                 # (awake, one canvas each) and byte-sleep/byte-sleep-1..8.png
ART_SCALE, ART_FLOOR = 0.457, 270                  # (on its back, snoring); one round of the snoring, in seconds
SLEEP_SCALE = 0.40                                 # awake frames: units a pixel, and where the floor is on their canvas
_art = {}
# Byte's outfits (☰ → Byte's outfit, settings key "outfit"): assets/byte-<outfit>/, drawn
# to swap one for one with the plain drawings. A pose an outfit has no drawing for uses a stand-in from
# the same outfit (`OUTFIT_STANDIN`; asleep always byte-16), so the outfit never comes off.
OUTFITS = {"plain": "Plain, with its red scarf", "bear-scarf": "Red bear hood and scarf",
           "bear-bow": "Red bear hood and bow", "bear-hat": "Red summer bear hat",
           "halloween": "Halloween hood, cape and axe",
           "bear-black": "Black bear suit, green bow", "bear-black-red": "Black bear suit, red bow",
           "leather-jacket": "Leather Jacket Midlife Crisis"}
OUTFIT_STANDIN = {"byte-15": "byte-16", "byte-11": "byte-tada", "byte-angry": "byte-1"}
# Poses an outfit always shows mirrored: Halloween's raised axe goes on the left, clear of `EMOTE_AT`.
OUTFIT_FLIP = {("halloween", "byte-tada"), ("halloween", "byte-9")}
_outfit = ["plain"]


def set_outfit(name):
    """Dress Byte in one of `OUTFITS` (anything else means plain)."""
    _outfit[0] = name if isinstance(name, str) and name in OUTFITS else "plain"


def outfit():
    return _outfit[0]


def outfit_name(name):
    """The drawing that shows `name` in the current outfit: itself, or a stand-in from the same outfit."""
    if outfit() == "plain":
        return name
    if name.startswith("byte-sleep"):
        return "byte-16"
    return OUTFIT_STANDIN.get(name, name)


def art(name, dress=None):
    """One of Byte's drawings ("byte-5", "byte-sleep-3") as a cairo surface, or None if
    the file is missing (then Byte is drawn the old way, `draw_cat`'s archived pencil look). With an
    outfit (`dress`, or the current one), its own drawing, or the plain one if that outfit lacks it."""
    dress = dress or outfit()
    if (dress, name) not in _art:
        import cairo
        folder = "byte-sleep" if name.startswith("byte-sleep") else "byte"
        if dress != "plain" and (BYTE_ART / f"byte-{dress}" / f"{name}.png").exists():
            folder = f"byte-{dress}"
        try:
            _art[dress, name] = cairo.ImageSurface.create_from_png(str(BYTE_ART / folder / f"{name}.png"))
        except Exception:
            _art[dress, name] = None
    return _art[dress, name]


def sleep_frame(n):
    """Frame n (1..8) of the sleeping sprite sheet (on its back), or None if it's missing."""
    return art(f"byte-sleep-{n}")


def art_for(p):
    """Which of Byte's drawings shows pose `p`, and whether to mirror it: (name, mirrored).
    The walk faces right, the stoop faces left; looking aside turns the look-right frame."""
    facing = p.get("facing", 1)
    if p.get("held"):
        return "byte-10", facing < 0                  # carried: arms out, wide eyes (asleep too)
    if p.get("sprite"):
        return p["sprite"], facing < 0
    eyes, step = p["eyes"], p.get("step")
    if p.get("kick"):                                 # kicking a pebble: one foot out, back, out
        return ("byte-6" if int(p["kick"] * 6) % 2 else "byte-1"), facing < 0
    if p.get("sky"):                                  # looking up at the sky
        return "byte-3", facing < 0
    if p.get("nervous"):                              # nervous: quick glances one way and the other
        return "byte-2", int(p["nervous"] * 5) % 2 == 1
    if step is not None:                              # walking: four steps
        return f"byte-{5 + int((step % (2 * math.pi)) / (math.pi / 2)) % 4}", facing < 0
    if p["hop"] > 0.05 or eyes == "star" or p.get("sparkle"):
        return "byte-9", facing < 0                   # a happy jump
    if p.get("tada"):
        return "byte-tada", facing < 0                # ta-da, both arms up
    if p["paw"] > 0 or (p["mouth"] == "meow" and not p.get("talking")):
        return "byte-4", facing < 0                   # waving, or a hand up (not for every word it types)
    if p.get("snuggle", 0) > 0.3:
        return "byte-13", facing < 0                  # sitting, cozy
    if p.get("reach", 0) > 0.3 or eyes in ("happy", "love") or p["blush"] is True:
        return "byte-tada", facing < 0                # happy: arms up
    if eyes == "scared" or p["mouth"] == "o":
        return "byte-10", facing < 0
    if eyes == "angry":
        return "byte-angry", facing < 0               # angry: arms up, frowning, its anger mark drawn in
    if p.get("scratch", 0) > 0.3:
        return "byte-12", facing > 0                  # stooped, puzzled (drawn facing left)
    if eyes == "sleepy":
        return "byte-14", facing < 0                  # sitting, drowsy
    if eyes == "wide":
        return "byte-3", facing < 0
    side = p.get("look_side")
    if side is None:
        look = p.get("look", 0.0)
        side = 0 if abs(look) <= 0.35 else (1 if look > 0 else -1)
    if side:                                          # eyes to the side (the pointer)
        return "byte-2", side < 0
    return "byte-1", facing < 0


EMOTE_AT = (99.0, 20.0)    # its symbols: up and to the right of its head, with a little room
EMOTES = ("!", "?", "heart", "note", "sweat", "dots", "idea", "anger", "music")   # its little balloons


def emote_for(text):
    """The little balloon Byte shows while it says `text`."""
    t = text.strip()
    if t.startswith("Did you know"):
        return "idea"
    if t.endswith("?"):
        return "?"
    if any(w in t for w in ("Hmph", "Hey!", "not a button")):
        return "anger"
    if any(w in t for w in ("Oops", "Uh-oh", "didn't", "couldn't", "failed", "wrong")):
        return "sweat"
    if any(w in t for w in ("badge", "Ta-da", "best", "tickles", "nice")):
        return "heart"
    if t.endswith("!"):
        return "!"
    return "dots"


def _back_out(u):
    """0 → 1 with a little overshoot past 1 at the end: a springy pop."""
    u = min(1.0, max(0.0, u)) - 1
    return 1 + u * u * (2.7 * u + 1.7)


def draw_emote(cr, kind, f, x, y, lift=0.0, length=2.4):
    """A symbol by its head at (x, y) (no balloon), with a thin white edge so it shows on any theme.
    It springs in, moves in its own little way while it shows (a hop for !, a tilt for ?, a beat for
    the heart and the anger mark, a drip for sweat, dots one by one, a bulb that lights up, a note
    that floats), and fades at the end of f 0..1 (`length` seconds in all). Original shapes."""
    if kind not in EMOTES or f <= 0 or f >= 1:
        return
    t = f * length
    pop = _back_out(t / 0.32)
    fade = 1.0 if f < 0.85 else (1 - f) / 0.15
    ink = (0.07, 0.07, 0.07)
    big = 1.75 if kind != "anger" else 2.2
    dx = dy = rot = 0.0
    beat = 1.0
    if kind == "!" and t > 0.3:                       # two quick hops, then still
        dy = -3.2 * abs(math.sin((t - 0.3) * 2 * math.pi / 0.5)) if t < 1.3 else 0.0
    elif kind == "?":                                 # tilts its head side to side
        rot = 0.28 * math.sin(t * 5.5) * min(1.0, t / 0.4)
    elif kind in ("heart", "anger"):                  # a beat (the anger mark throbs faster)
        k = 7.0 if kind == "heart" else 10.0
        beat = 1 + (0.14 if kind == "heart" else 0.2) * max(0.0, math.sin(t * k)) ** 4
    elif kind in ("note", "music"):                   # floats up, swaying
        dy, dx, rot = -3.0 * t, 1.6 * math.sin(t * 4.5), 0.18 * math.sin(t * 4.5)
    elif kind == "sweat":                             # a drip that slides down a little
        dy = 4.0 * min(1.0, max(0.0, t - 0.3) / 1.2)
    y = max(y - lift, 14.0)                           # (stays inside Byte's square on a hop)
    cr.save(); cr.translate(x + dx, y + dy - 3 * (1 - min(1.0, pop))); cr.rotate(rot)
    cr.scale(big * pop * beat, big * pop * beat)
    cr.push_group()
    cr.set_line_cap(1); cr.set_line_join(1)
    if kind == "!":
        cr.move_to(0, -5); cr.line_to(0, 1.5); cr.set_source_rgb(*ink); cr.set_line_width(2.6); cr.stroke()
        cr.arc(0, 5, 1.4, 0, 2 * math.pi); cr.fill()
    elif kind == "?":
        cr.move_to(-3, -2.5); cr.curve_to(-3, -7, 3.5, -7, 3.5, -2.8); cr.curve_to(3.5, 0, 0, 0, 0, 2.2)
        cr.set_source_rgb(*ink); cr.set_line_width(2.2); cr.stroke(); cr.arc(0, 5.4, 1.3, 0, 2 * math.pi); cr.fill()
    elif kind == "heart":
        _heart(cr, 0, 0.6, 5.2); cr.set_source_rgb(*CAT_RED); cr.fill()
    elif kind in ("note", "music"):
        cr.set_source_rgb(*ink); cr.set_line_width(1.6)
        cr.move_to(1.8, 3.5); cr.line_to(1.8, -5.5); cr.curve_to(3.5, -4, 5, -3.5, 4.8, -1.5); cr.stroke()
        cr.save(); cr.translate(-0.4, 3.8); cr.scale(2.4, 1.8); cr.arc(0, 0, 1, 0, 2 * math.pi); cr.restore(); cr.fill()
    elif kind == "sweat":
        cr.save(); cr.scale(1 - 0.08 * math.sin(t * 6) ** 2, 1 + 0.12 * math.sin(t * 6) ** 2)   # a wobble
        cr.move_to(0, -5.5); cr.curve_to(3.5, -1, 4, 1.5, 4, 2.5); cr.arc(0, 2.5, 4, 0, math.pi); cr.curve_to(-4, 1.5, -3.5, -1, 0, -5.5)
        cr.restore()
        cr.set_source_rgb(0.55, 0.78, 0.98); cr.fill_preserve(); cr.set_source_rgb(*ink); cr.set_line_width(1.2); cr.stroke()
    elif kind == "dots":                              # one, two, three, again
        cr.set_source_rgb(*ink)
        shown = 1 + int(max(0.0, t - 0.2) / 0.3) % 4
        for n, ddx in enumerate((-4, 0, 4)):
            if n < shown:
                cr.arc(ddx, 0.5, 1.4, 0, 2 * math.pi); cr.fill()
    elif kind == "idea":                              # the bulb lights up with little rays, twice
        on = t > 0.35 and int((t - 0.35) / 0.35) % 2 == 0 and t < 1.8 or t >= 1.8
        cr.arc(0, -1.2, 3.8, 0, 2 * math.pi)
        cr.set_source_rgb(*(CAT_GOLD if on else (0.93, 0.9, 0.75))); cr.fill_preserve()
        cr.set_source_rgb(*ink); cr.set_line_width(1.2); cr.stroke()
        cr.rectangle(-1.8, 3, 3.6, 2.4); cr.fill()
        if on:
            cr.set_source_rgb(*CAT_GOLD); cr.set_line_width(1.1)
            for a in (-2.6, -2.0, -1.57, -1.14, -0.54):
                cr.move_to(6 * math.cos(a), -1.2 + 6 * math.sin(a)); cr.line_to(8.2 * math.cos(a), -1.2 + 8.2 * math.sin(a))
            cr.stroke()
    elif kind == "anger":
        cr.set_source_rgb(*CAT_RED); cr.set_line_width(1.8)
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            cr.move_to(sx * 1.2, sy * 4.5); cr.curve_to(sx * 1.2, sy * 1.6, sx * 1.6, sy * 1.2, sx * 4.5, sy * 1.2); cr.stroke()
    symbol = cr.pop_group()
    cr.push_group()
    cr.set_source_rgb(1, 1, 1)                        # a thin white edge all round
    for i in range(12):
        a = i * math.pi / 6
        cr.save(); cr.translate(0.7 * math.cos(a), 0.7 * math.sin(a)); cr.mask(symbol); cr.restore()
    cr.set_source(symbol); cr.paint()
    cr.pop_group_to_source(); cr.paint_with_alpha(fade)
    cr.restore()


SCARF_RED, SCARF_FOLD = (0.87, 0.13, 0.16), (0.64, 0.06, 0.11)
# Where Byte's red scarf sits on each awake drawing, measured from Byte's drawings: the head's
# middle (x, y) and radius, in canvas pixels; the turn of the neck in degrees (the scarf's middle swings
# that way, to the right when positive); how wide the neck is (1: its usual width, from one notch
# where the head meets a shoulder to the other); which way Byte faces (the knot sits a little to that
# side); the sides ("L", "R") where an arm is up or out beside its head, so there's no notch there and
# the band's end lies on the arm's root; and the chin: where the head's two bottom lines stop, left
# (x, y) and right (x, y), in head units (radius 50) in the turned frame. The neck shows between
# those two points, so the band's top edge joins them. Asleep it takes the scarf off.
SCARF = {
    "byte-1": (150.2, 114.2, 52.6, 0, 1.0, 0, "", (-12.6, 44.5, 13.2, 44.5)),
    "byte-2": (147.3, 113.5, 52.4, 0, 0.96, 1, "", (-11.8, 44.7, 13.1, 44.7)),
    "byte-3": (141.2, 114.7, 52.8, 4, 0.91, 0, "", (-8.2, 45.5, 16.8, 43.2)),
    "byte-4": (149.0, 114.5, 52.8, 0, 0.95, 0, "R", (-12.4, 44.5, 16.1, 43.2)),
    "byte-5": (153.3, 109.0, 52.3, -1.8, 0.9, 1, "", (-11.3, 45.2, 11.7, 44.7)),
    "byte-6": (148.5, 108.9, 52.4, 0, 0.93, 1, "", (-11.0, 44.5, 12.9, 44.5)),
    "byte-7": (153.3, 109.0, 52.4, -1.8, 0.9, 1, "", (-11.3, 45.2, 11.7, 44.5)),
    "byte-8": (154.4, 109.0, 52.4, -1.8, 0.9, 1, "", (-10.5, 45.2, 11.6, 44.5)),
    "byte-9": (155.5, 97.4, 52.8, 0, 1.0, 0, "LR", (-8.1, 43.7, 18.5, 41.2)),
    "byte-10": (156.3, 125.3, 52.8, 0, 1.0, 0, "LR", (-20.2, 41.2, 8.3, 45.2)),
    "byte-11": (150.5, 111.5, 52.8, 0, 1.0, 0, "LR", (-13.8, 43.5, 14.7, 43.5)),
    "byte-12": (113.0, 131.9, 52.5, 31, 0.88, -1, "", (-10.4, 45.5, 12.7, 45.0)),
    "byte-13": (146.8, 143.9, 52.7, 0, 1.0, 0, "", (-12.2, 43.7, 13.5, 43.7)),
    "byte-14": (147.9, 148.6, 52.4, -3, 0.96, 0, "", (-13.0, 43.2, 13.0, 43.7)),
    "byte-tada": (150.7, 113.2, 51.5, 0, 1.0, 0, "LR", (-13.4, 43.5, 13.9, 43.5)),
    "byte-angry": (150.8, 113.2, 51.4, 0, 1.0, 0, "LR", (-13.5, 43.7, 14.8, 43.7)),
}
SCARF_WRAP = (33, 33, 28.5, 53)  # where a band end stops, behind the head, and how its lower edge bends there
SCARF_LOW = 63                  # the band's lowest point, under the chin (the head's own is 50): snug
# Where Byte's body leans or sits turned to the right, the tails' tips hang that far to the right (the owner's arrows)
SCARF_HANG = {"byte-9": 6, "byte-13": 8, "byte-14": 8}
SCARF_SAG = 1.5                 # how far the band's top edge sags between the chin's two lines


def draw_scarf(cr, name, surface, t=0.0):
    """Byte's red scarf (the owner's idea) on drawing `name`, wrapped round its neck with no neck
    showing: one band whose top edge runs straight from one of the head's bottom lines to the other
    (so it closes the chin and covers the neck between them), whose bottom edge sags a little and, at
    each end, turns up and in round the side of the neck and goes behind the head. The head (its
    circle, above the chin line) is cut out of the band, so the head stays in front. Then two tails
    hanging straight down, swaying a little, and a knot on top of them."""
    spot = SCARF.get(name)
    if not spot:
        return
    import cairo
    hx, hy, R, turn, wide, face, up, (cl, clv, cr_, crv) = spot
    ink, line, low = (0.07, 0.07, 0.07), 3.8, SCARF_LOW
    ang = -math.radians(turn)
    ex, ey, bx, by = SCARF_WRAP
    l, r = (1 if "L" in up else wide), (1 if "R" in up else wide)
    slope, mu, hw = (crv - clv) / (cr_ - cl), (cl + cr_) / 2, (cr_ - cl) / 2

    def chin(c, d):                                   # the chin line as a path from left to right: through
        v = lambda u: clv + slope * (u - cl) + SCARF_SAG * (1 - (u - mu) ** 2 / hw ** 2) + d   # both points,
        dv = lambda u: slope - 2 * SCARF_SAG * (u - mu) / hw ** 2                             # sagging between
        a, b = -24, 24
        c.line_to(a, v(a)); c.curve_to(a + 16, v(a) + 16 * dv(a), b - 16, v(b) - 16 * dv(b), b, v(b))
    cr.save()
    cr.translate(hx, hy); cr.scale(R / 50, R / 50)
    cr.set_line_join(1); cr.set_line_cap(1)
    cr.push_group()                                   # the band
    cr.rotate(ang)
    cr.move_to(-ex * l, ey); chin(cr, 0.5); cr.line_to(ex * r, ey)
    cr.curve_to(bx * r, by, 14 * r, low, 0, low); cr.curve_to(-14 * l, low, -bx * l, by, -ex * l, ey)
    cr.close_path()
    cr.set_source_rgb(*SCARF_RED); cr.fill_preserve(); cr.set_source_rgb(*ink); cr.set_line_width(line); cr.stroke()
    for s in (-1, 1):                                 # a fold on each side
        k = s * (1 if ("L", "R")[s > 0] in up else wide)
        cr.move_to(k * 10, low - 6); cr.curve_to(k * 15, low - 7, k * 19, low - 9, k * 22, low - 13)
        cr.set_source_rgb(*SCARF_FOLD); cr.set_line_width(2); cr.stroke()
    cr.move_to(-60, -60); cr.line_to(-60, 30); chin(cr, -1.4); cr.line_to(60, 30); cr.line_to(60, -60)
    cr.close_path(); cr.clip()                        # the head, above its chin line, stays in front
    cr.arc(0, 0, 49.2, 0, 2 * math.pi); cr.set_operator(cairo.OPERATOR_CLEAR); cr.fill()
    cr.pop_group_to_source(); cr.paint()
    mid = low - 7                                     # the knot's place: the band's middle
    cr.translate(-mid * math.sin(ang) + 5 * face, mid * math.cos(ang) - 59)
    sway, hang = 1.2 * math.sin(t * 3), SCARF_HANG.get(name, 0)
    for s in (-1, 1):                                 # the tails, mirrored, hanging straight down
        cr.move_to(0, 63); cr.curve_to(s * 3 + 0.3 * hang, 73, s * 3 + sway + 0.6 * hang, 83, s * 7 + sway + hang, 96)
        cr.curve_to(s * 16 + sway + 0.8 * hang, 88, s * 17 + 0.4 * hang, 76, s * 6, 62); cr.close_path()
        cr.set_source_rgb(*SCARF_RED); cr.fill_preserve(); cr.set_source_rgb(*ink); cr.set_line_width(line); cr.stroke()
    w, h, rr = 15, 16, 5                              # the knot: a rounded square
    x, y = -w / 2, 59 - h / 2
    cr.new_path(); cr.arc(x + w - rr, y + rr, rr, -math.pi / 2, 0); cr.arc(x + w - rr, y + h - rr, rr, 0, math.pi / 2)
    cr.arc(x + rr, y + h - rr, rr, math.pi / 2, math.pi); cr.arc(x + rr, y + rr, rr, math.pi, 1.5 * math.pi); cr.close_path()
    cr.set_source_rgb(*SCARF_RED); cr.fill_preserve(); cr.set_source_rgb(*ink); cr.set_line_width(line); cr.stroke()
    cr.restore()


def draw_art(cr, size, p):
    """Draw Byte from Byte's drawings (`art_for`) in its size × size square (130 units, the floor
    at 125), with the code's own soft floor shadow, hop, wobble, squash, door fade and sparkles.
    Returns False if a drawing is missing."""
    if (p.get("melt", 0) > 0 or p.get("lie", 0) > 0) and not p.get("held"):
        return False                                  # resting without the sleep drawings: the old look
    name, flip = art_for(p)
    name = outfit_name(name)
    flip = flip or (outfit(), name) in OUTFIT_FLIP
    surface = art(name)
    if not surface:
        return False
    import cairo
    alpha, shade, shrink = p.get("alpha", 1.0), p.get("shade", 0.0), p.get("shrink", 0.0)
    asleep = name.startswith("byte-sleep") or name in ("byte-15", "byte-16")
    lift = 0.0 if asleep else 10.0 * p["hop"]
    cr.save(); cr.scale(size / 130, size / 130)
    if alpha < 1 or shade > 0:
        cr.push_group()
    if not p.get("held") and alpha > 0 and not name.startswith("byte-sleep"):   # (that one has its own)
        k = max(0.0, 1 - 0.04 * lift)
        cr.save(); cr.translate(65, 125.5); cr.scale((34 if asleep else 24) * k, 3.6 * k)
        cr.arc(0, 0, 1, 0, 2 * math.pi); cr.restore()
        cr.set_source_rgba(0, 0, 0, 0.13 * alpha * (1 - shade)); cr.fill()
    cr.save()
    cr.translate(65, 125 - lift)
    cr.rotate(p["tilt"] * 0.6)                        # a wobble, about its feet
    sq = max(-1.0, min(1.0, p["squash"]))
    cr.scale(1 + 0.08 * sq, 1 - 0.08 * sq)
    if shrink:
        cr.scale(1 - 0.35 * shrink, 1 - 0.35 * shrink)
    if name.startswith("byte-sleep"):
        k, ax, ay = SLEEP_SCALE, surface.get_width() / 2, surface.get_height()
    else:
        k, ax, ay = ART_SCALE, surface.get_width() / 2, ART_FLOOR
    cr.scale(-k if flip else k, k)
    cr.translate(-ax, -ay)
    cr.set_source_surface(surface, 0, 0); cr.paint()
    if outfit() == "plain":                           # (the outfits have their own, drawn in)
        draw_scarf(cr, name, surface, p.get("t", 0.0) if p.get("scarf_sway", True) else 0.0)   # still if animations are off
    cr.restore()
    if p.get("kick"):                                 # the pebble it kicked, rolling off and fading
        f = p["kick"]
        if f > 0.5:
            g = (f - 0.5) / 0.5
            d = 1 if not flip else -1
            cr.save(); cr.translate(65 + d * (14 + 26 * g), 123.5 - 5 * math.sin(math.pi * min(1.0, g * 2)) * (1 - g))
            cr.rotate(g * 6); cr.scale(3.0, 2.3); cr.arc(0, 0, 1, 0, 2 * math.pi); cr.restore()
            cr.set_source_rgba(0.55, 0.53, 0.5, 1 - g); cr.fill()
    if p.get("sparkle"):                              # super excited: sparkles all around it
        t = p.get("t", 0.0)
        for i, (x, y, r) in enumerate(((20, 52, 5.5), (110, 46, 6.5), (14, 92, 4.0), (117, 88, 4.8),
                                       (32, 28, 3.6), (99, 24, 4.2))):
            k = 0.65 + 0.35 * math.sin(t * 7 + i * 1.9)
            _sparkle(cr, x, y - lift, r * k); cr.set_source_rgb(*CAT_GOLD); cr.fill_preserve()
            cr.set_source_rgb(0.07, 0.07, 0.07); cr.set_line_width(0.9); cr.stroke()
    if p.get("emote") and not asleep and not (name == "byte-angry" and p["emote"] == "anger"):
        # a symbol by its head while it says something (the angry drawing has its own anger mark)
        draw_emote(cr, p["emote"], p.get("emote_f", 0.0), *EMOTE_AT, lift, p.get("emote_len", 2.4))
    if alpha < 1 or shade > 0:
        if shade > 0:                                 # into the dark doorway: it goes dark like a shadow
            cr.set_operator(cairo.OPERATOR_ATOP); cr.set_source_rgba(*CAT_SHADE, min(1.0, shade))
            cr.paint(); cr.set_operator(cairo.OPERATOR_OVER)
        cr.pop_group_to_source(); cr.paint_with_alpha(max(0.0, alpha))
    cr.restore()
    return True


def snore_frame(s, anim=True):
    """Which frame of the sleeping sprite sheet shows Byte `s` seconds after it flopped onto its back.
    It snores (1 and 2 in turn with each breath, a sleep bubble growing; later 2 and 3, a big
    bubble) until the bubble pops (4): it starts, blinks sleepily (5, 6), drifts off (7) and snores
    again (8 and 1). One round takes SNORE_LOOP seconds; with animations off it just sleeps (1)."""
    if not anim:
        return 1
    s %= SNORE_LOOP
    breath = int(s / 1.8) % 2                         # in, out
    if s < 75.0:
        return 1 + breath
    if s < 96.0:
        return 2 + breath
    for end, frame in ((97.5, 4), (100.0, 5), (102.0, 6), (105.0, 7)):
        if s < end:
            return frame
    return 8 if breath == 0 else 1


def hop_curve(f):
    """(hop, squash) for a hop at 0..1 of its time: a crouch first, a stretch as it springs up, round at
    the top, a stretch coming down, and a little squash as it lands (squash and stretch)."""
    if f < 0.18:                                      # anticipation: it crouches
        return 0.0, 0.5 * math.sin(math.pi / 2 * f / 0.18)
    if f < 0.82:                                      # in the air
        g = (f - 0.18) / 0.64
        return math.sin(math.pi * g), -0.35 * abs(math.cos(math.pi * g))
    k = (f - 0.82) / 0.18                             # landing
    return 0.0, 0.45 * math.sin(math.pi * k)


def tada_sway(f):
    """The chest's sway through a ta-da at 0..1 of its time: it eases out to one side, holds there,
    proud and happy, and eases back."""
    k = min(1.0, 1.6 * math.sin(math.pi * f))
    return k * k * (3 - 2 * k)


def _heart(cr, x, y, s):
    cr.move_to(x, y + s * 0.9)
    cr.curve_to(x - s * 1.6, y - s * 0.2, x - s * 0.6, y - s * 1.3, x, y - s * 0.4)
    cr.curve_to(x + s * 0.6, y - s * 1.3, x + s * 1.6, y - s * 0.2, x, y + s * 0.9)
    cr.close_path()


def _sparkle(cr, x, y, r):
    for i in range(8):
        a = i * math.pi / 4 - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.38
        (cr.move_to if i == 0 else cr.line_to)(x + rr * math.cos(a), y + rr * math.sin(a))
    cr.close_path()


def draw_cat(cr, size, p):
    """Draw Byte into a size × size square with cairo (130 units; Byte stands about 100 tall with its
    feet at 125, leaving room above to hop). A soft marshmallow from a ta-da sketch: a small
    round head, soft arms from round shoulders right under it, a long skinny torso (narrowest under
    the arms), short legs under a round arch, big eyes and no mouth, in a pencil-like line of varying
    weight (`BYTE_SHAPE`). Its eyes, cheeks, arms and legs show how it feels. Every part is drawn twice (a thick
    outline pass, then the fill over all of them), so the pieces melt into one soft shape while the
    arms and legs still move. The cat's old pose keys still steer it: `tail` sways the arms, `ear`
    flicks one, mouth "o" puts the hands up, mouth "meow" gestures (talking)."""
    import cairo                                      # only called when GTK's cairo bridge is there

    if draw_art(cr, size, p):                         # Byte's drawings (the code below is the
        return                                        # archived pencil look, for when they're missing)
    def ellipse(x, y, rx, ry):
        cr.save(); cr.translate(x, y); cr.scale(max(rx, 0.01), max(ry, 0.01)); cr.arc(0, 0, 1, 0, 2 * math.pi)
        cr.restore()

    blush = float(p["blush"]) if not isinstance(p["blush"], bool) else (1.0 if p["blush"] else 0.35)
    step, held, t, eyes = p.get("step"), p.get("held", False), p.get("t", 0.0), p["eyes"]
    reach, scratch, snuggle = p.get("reach", 0.0), p.get("scratch", 0.0), p.get("snuggle", 0.0)
    lie, melt, alpha, shrink = p.get("lie", 0.0), p.get("melt", 0.0), p.get("alpha", 1.0), p.get("shrink", 0.0)
    shade = p.get("shade", 0.0)
    if alpha < 1 or shade > 0:
        cr.push_group()                               # going into its door: drawn, darkened, faded
    lift = p["hop"] + 0.15 * reach
    if not held and alpha > 0:                        # a soft shadow on the floor (smaller when it's up)
        cr.save(); cr.scale(size / 130, size / 130)
        k = max(0.0, 1 - 0.45 * lift)
        ellipse(65 + 6 * lie, 125.5, (23 + 14 * max(lie, melt)) * k, 3.6 * k)
        cr.set_source_rgba(*CAT_LINE, 0.16 * alpha * (1 - shade)); cr.fill()
        cr.restore()
    cr.save()
    cr.scale(size / 130, size / 130)
    if p.get("facing", 1) < 0:
        cr.translate(130, 0); cr.scale(-1, 1)
    # walking: a little bouncing step, down (squashed) as a foot lands, up (stretched) in between
    bob = 3.0 * abs(math.sin(step)) if step is not None else 0.0
    cr.translate(0, 27 - lift * 13 - bob)             # local y 98 is the floor (125 on the square)
    cr.set_line_join(1); cr.set_line_cap(1)
    cr.translate(65, 98)
    if shrink:
        cr.scale(1 - 0.35 * shrink, 1 - 0.35 * shrink)
    if lie:                                           # lying down: over onto its side, head to the back
        cr.translate(33 * lie, -(BYTE_SHAPE["torso_w"] / 2 + 2.5) * lie); cr.rotate(-lie * math.pi / 2)
    tilt = p["tilt"] + snuggle * (0.12 + 0.1 * math.sin(t * 5)) - 0.07 * scratch
    if step is not None:                              # a soft waddle onto each foot
        tilt += 0.075 * math.sin(step)
    cr.translate(0, -abs(math.sin(tilt)) * BYTE_SHAPE["torso_w"] / 2)   # leaning: the low foot stays on the floor
    cr.rotate(tilt)
    sq = max(-1.0, p["squash"] - 0.7 * reach + (0.3 * math.cos(2 * step) if step is not None else 0.0))
    cr.scale(1 + 0.2 * sq + 0.32 * melt, 1 - 0.2 * sq - 0.42 * melt)   # soft: it squishes like a marshmallow
    cr.translate(-65, -98)

    # arms: angle from hanging down, outward positive
    rest = BYTE_SHAPE.get("rest", 0.38)             # how far the arms hang from the sides
    a_l = a_r = rest
    if step is not None:                              # the arms swing a beat behind the legs
        a_l, a_r = rest + 0.22 * math.sin(step - 0.7), rest - 0.22 * math.sin(step - 0.7)   # (small: a mitten
        # that swings in too far slips out of sight inside the body)
    if p["sleep"]:
        a_l = a_r = 0.45
    if p["tail"] and not held:
        a_l, a_r = a_l + 0.35 * p["tail"], a_r - 0.35 * p["tail"]
    if p.get("ear", 0.0):
        a_l += 0.8 * p["ear"]
    if p["hop"] > 0.05 or eyes == "star" or p.get("tada"):   # cheering, ta-da: both arms up
        up = max(p["hop"], 1.0 if (eyes == "star" or p.get("tada")) else 0.0)
        a_l = a_r = rest + (2.1 - rest) * up          # out and up, clear of the head
    if p["mouth"] == "o" or held:                    # surprised, scared or lifted: hands up
        a_l = a_r = 2.1
    if p["mouth"] == "meow":                         # talking: one hand out, gesturing
        a_r = 1.45 + 0.3 * math.sin(t * 9)
    if p["paw"] > 0:                                 # waving
        a_r = rest + (1.8 - rest) * p["paw"] + 0.3 * math.sin(t * 14) * p["paw"]
    if eyes == "angry" and not held:                 # angry: arms down at its sides
        a_l = a_r = 0.42
    arm_len = 1.0
    if reach:                                         # a big stretch: both arms up high, and longer
        a_l = a_r = a_l + (2.4 - a_l) * reach
        arm_len = 1 + 0.6 * reach
    if scratch:                                       # a hand up at the side of its head, rubbing
        a_l = 2.55 + 0.22 * math.sin(t * 18)
    if snuggle:                                       # hugging itself
        a_l = a_r = a_l + (-0.35 - a_l) * snuggle
    if lie or melt:                                   # resting: arms flop
        a_l = a_r = a_l + (0.15 - 0.4 * melt - a_l) * max(lie, melt)   # (melting: tucked in, one blob)
        arm_len *= 1 - 0.4 * melt
    up_l = up_r = 0.0                                 # a foot lifted off the floor
    if step is not None:
        l_l, l_r = 0.2 * math.sin(step), -0.2 * math.sin(step)
        up_l, up_r = 2.4 * max(0.0, math.sin(step)), 2.4 * max(0.0, -math.sin(step))   # (a small lift:
        # the whole leg and foot stay in sight)
    elif held:
        l_l, l_r = 0.04 + 0.18 * p["tail"], 0.04 - 0.18 * p["tail"]
    elif p["hop"] > 0.05:
        l_l = l_r = 0.0                             # (straight: the scoop between them stays round)
    else:
        l_l = l_r = 0.0

    hy, hr = BYTE_SHAPE["head_y"], BYTE_SHAPE["head_r"]
    tw = BYTE_SHAPE["torso_w"] / 2                    # half the torso's width at the bottom
    ta = tw - BYTE_SHAPE.get("tuck", 0.0)             # and under the arms, where it's narrowest
    hrx, hry = hr * BYTE_SHAPE.get("head_w", 1.0), hr * 0.98   # the head: a little wider than tall
    nw, ny = hrx * 0.6, hy + hry * 0.8                # the neck: where it meets the shoulders
    shy = ny + 2.0
    sway = p.get("sway", 0.0)
    # a little life in the head: it tips against a sway, and trails the body's waddle and hop
    nod = (-0.10 * sway + 0.05 * p["hop"] - (0.05 * math.sin(step - 0.9) if step is not None else 0.0)) \
        * (1 - max(lie, melt))

    def bx(y):
        """How far the body is pushed sideways at height y by a sway: most at the chest, nothing at
        the neck and at the legs."""
        f = min(1.0, max(0.0, (y - ny) / (88.0 - ny)))
        return 5.5 * sway * math.sin(math.pi * f ** 0.8)

    def curve(*c):
        cr.curve_to(c[0] + bx(c[1]), c[1], c[2] + bx(c[3]), c[3], c[4] + bx(c[5]), c[5])

    def on_head():
        """Turn what's drawn next with the head (about the neck)."""
        cr.translate(65, ny); cr.rotate(nod); cr.translate(-65, -ny)

    def body():
        """One soft shape, traced from a standing sketch: a big head, nearly round (a
        little wider than tall, a full crown, drawn by hand rather than with a compass) with a soft
        pinched curve where it meets the shoulders, no neck, then a pear of a body: narrow under the
        arms, a round hip low down, tucking in again to the legs, with a round scoop between them."""
        cr.new_sub_path()
        cr.save(); on_head(); cr.translate(65, hy)
        nl = ny - hy
        cr.move_to(-nw, nl)
        cr.curve_to(-nw - 0.14 * hrx, nl - 0.22 * hry, -hrx, 0.47 * hry, -hrx, 0.08 * hry)
        cr.curve_to(-hrx, -0.52 * hry, -0.4 - 0.58 * hrx, -hry, -0.4, -hry)        # the crown, a touch fuller
        cr.curve_to(-0.4 + 0.61 * hrx, -hry, hrx, -0.46 * hry, hrx, 0.12 * hry)     # on one side
        cr.curve_to(hrx, 0.51 * hry, nw + 0.14 * hrx, nl - 0.22 * hry, nw, nl)
        cr.restore()
        curve(65 + nw - 0.4, ny + 1.6, 65 + ta, shy, 65 + ta, shy + 4)           # the shoulder, right under the head
        curve(65 + ta, 61, 65 + tw, 63, 65 + tw, 77.5)                            # the side: a pear, round at the hip
        curve(65 + tw, 82, 65 + tw - 0.2, 85, 65 + tw - 0.6, 87.5)                # tucking in to the leg
        curve(65 + tw - 0.7, 88.6, 65 + tw - 1.5, 88.6, 65 + tw - 3, 88.6)        # (the legs make the sides
        cr.line_to(65 + 3.4, 88.6)                                                # of the scoop between them;
        cr.curve_to(65 + 2, 88.1, 65 - 2, 88.1, 65 - 3.4, 88.6)                   # this is the top of it)
        cr.line_to(65 - tw + 3, 88.6)
        curve(65 - tw + 1.5, 88.6, 65 - tw + 0.7, 88.6, 65 - tw + 0.6, 87.5)
        curve(65 - tw + 0.2, 85, 65 - tw, 82, 65 - tw, 77.5)
        curve(65 - tw, 63, 65 - ta, 61, 65 - ta, shy + 4)
        lx, ly = 65 - nw * math.cos(nod), ny - nw * math.sin(nod)                 # the head's other side
        cr.curve_to(65 - ta + bx(shy), shy, 65 - nw + 0.4, ny + 1.6, lx, ly)
        cr.close_path()

    def foot(x, y, ang, out):
        """A short full leg hanging from (x, y), turned outward by `ang` (`out`: 1 the right leg, -1
        the left). There's no foot as such: its inner side is half of the round scoop cut out of the
        bottom of the body, and where that meets the round outer side it comes to a soft point, turned
        a little inward, as in the sketches."""
        cr.save(); cr.translate(x, y); cr.rotate(-ang); cr.scale(out, 1)
        px = -2.0
        cr.new_sub_path()
        if out > 0:                                   # (the same way round as the body, so they fill as one)
            cr.move_to(6.7, -1.5)
            cr.curve_to(6.7, 5.0, px + 3.6, 10.0, px + 0.8, 12.0)
            cr.curve_to(px + 0.3, 12.35, px - 0.3, 12.35, px - 0.7, 11.9)   # the soft point
            cr.curve_to(px - 0.4, 7.2, -6.2, 2.3, -9.5, 1.55)               # up the scoop, to the middle
            cr.line_to(-9.5, -1.5)
        else:
            cr.move_to(-9.5, -1.5)
            cr.line_to(-9.5, 1.55)
            cr.curve_to(-6.2, 2.3, px - 0.4, 7.2, px - 0.7, 11.9)
            cr.curve_to(px - 0.3, 12.35, px + 0.3, 12.35, px + 0.8, 12.0)
            cr.curve_to(px + 3.6, 10.0, 6.7, 5.0, 6.7, -1.5)
        cr.close_path()
        cr.restore()

    def nub(x, y, ang, length, r1, r2, bend=0.0):
        """A soft limb hanging from (x, y), turned outward by `ang`: round and thick where it joins,
        smaller and still round at the tip. `bend` curves it (a soft elbow), the tip turning toward
        the limb's right for a positive bend. Its outline is one closed curve of short steps."""
        n = 10
        cr.save(); cr.translate(x, y); cr.rotate(-ang)
        mid = []                                       # (x, y, direction, radius) along the middle
        for i in range(n + 1):
            f = i / n
            mid.append((-2 * f * (1 - f) * bend * length + f * f * bend * length * 0.6,
                        f * length * (1 - 0.3 * abs(bend)),
                        math.atan2(1 - 0.3 * abs(bend), -2 * (1 - 2 * f) * bend + 1.2 * f * bend),
                        r1 + (r2 - r1) * f))
        pts = [(mx + r * math.cos(d - math.pi / 2), my + r * math.sin(d - math.pi / 2)) for mx, my, d, r in mid]
        mx, my, d, r = mid[-1]                         # round the tip
        pts += [(mx + r * math.cos(d - math.pi / 2 + math.pi * j / 8), my + r * math.sin(d - math.pi / 2 + math.pi * j / 8))
                for j in range(1, 8)]
        pts += [(mx + r * math.cos(d + math.pi / 2), my + r * math.sin(d + math.pi / 2)) for mx, my, d, r in reversed(mid)]
        mx, my, d, r = mid[0]                          # and the joint
        pts += [(mx + r * math.cos(d + math.pi / 2 + math.pi * j / 8), my + r * math.sin(d + math.pi / 2 + math.pi * j / 8))
                for j in range(1, 8)]
        cr.new_sub_path()
        for i, pt in enumerate(pts):
            (cr.move_to if i == 0 else cr.line_to)(*pt)
        cr.close_path()
        cr.restore()

    def arm(side, a):
        """An arm. At rest it's the sketch's sloping shoulder: it starts right where the head meets
        the body, runs down and out, and ends in a little mitten that juts from the side about a
        third of the way down, with the armpit tucked in under it. Raised, the joint fills out into
        a round shoulder and it reaches out and up, never across the head."""
        u = min(1.0, max(0.0, (a - 0.9) / 0.8)); u = u * u * (3 - 2 * u)   # 0 at rest .. 1 raised
        long = BYTE_SHAPE.get("arm", 16.0)
        ay = ny + 4.5 + 1.0 * u
        nub(65 + side * (nw - 1.2 + (10.4 - nw + 1.2) * u) + bx(ay), ay, side * a,
            (long - 1.0 + (15.0 - long) * u) * arm_len, 4.0 + 2.8 * u, 3.7 + 0.8 * u,
            side * (0.05 + 0.11 * u) * math.cos(a - 0.4))

    shapes = [
        lambda: foot(65 - tw + 7.3 + bx(87), 87 - up_l, -l_l, -1),
        lambda: foot(65 + tw - 7.3 + bx(87), 87 - up_r, l_r, 1),
        lambda: arm(-1, a_l),
        lambda: arm(1, a_r),
        body,
    ]
    fill = cairo.LinearGradient(0, 12, 0, 100)
    fill.add_color_stop_rgb(0, *CAT_TOP); fill.add_color_stop_rgb(1, *CAT_BOTTOM)
    # the outline pass. Its weight varies like the sketch's pencil line: light under the feet and arch,
    # fuller over the top of the head, heaviest down the long sides (most on the right, away from
    # the light). Each shifted copy thickens the line on the side it's shifted to.
    vary = BYTE_SHAPE.get("line", 1.0)
    lw = 2.0 - 0.75 * vary
    gaps = BYTE_SHAPE.get("gaps", 0.0)
    if gaps:
        cr.push_group()
    cr.set_source_rgb(*CAT_LINE); cr.set_line_width(2 * lw)
    for dx, dy in ((0.0, 0.0), (0.0, 0.3), (0.0, -0.8), (-0.9, -0.4), (1.5, -0.6)) if vary else ((0.0, 0.0),):
        cr.save()
        if dx:                                        # only the outer sides: not inside the arch
            cr.rectangle(-100, -100, 400, 180)
            cr.rectangle(65 + (8 if dx > 0 else -208), 80, 200, 120); cr.clip()
        cr.translate(dx * vary, dy * vary)
        for make in shapes:
            cr.new_path(); make(); cr.stroke()
        cr.restore()
    if gaps:                                          # a hand-drawn line: the strokes stop short and start
        spots = [(-nw - 1.6, ny + 1.6, 2.6), (nw + 1.8, ny + 1.9, 2.4),   # again: under the head
                 (2.5, 85.0, 2.0)]                                         # and in the arch
        if not (lie or melt):
            for side, a in ((-1, a_l), (1, a_r)):     # and at the armpit of a raised arm
                if a > 1.5:
                    spots.append((side * (ta + 1.6), shy + 8.3, 2.2))
        cr.set_operator(cairo.OPERATOR_DEST_OUT)
        for gx, gy, gr in spots:
            fade = cairo.RadialGradient(65 + gx, gy, 0, 65 + gx, gy, gr * (0.6 + 0.6 * gaps))
            fade.add_color_stop_rgba(0, 0, 0, 0, 1); fade.add_color_stop_rgba(0.55, 0, 0, 0, min(1.0, 0.5 + gaps))
            fade.add_color_stop_rgba(1, 0, 0, 0, 0)
            cr.set_source(fade); cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.pop_group_to_source(); cr.paint()
    for make in shapes:                               # fill pass: the seams vanish
        cr.new_path(); make(); cr.set_source(fill); cr.fill()
    cr.save()                                         # roundness: light from the top left, a soft
    cr.new_path()                                     # shadow toward the bottom right, over every part
    for make in shapes:
        make()
    cr.clip()
    form = cairo.RadialGradient(58, hy, 6, 63, 46, 56)
    form.add_color_stop_rgba(0, 1, 1, 1, 0.0); form.add_color_stop_rgba(0.62, *CAT_LINE, 0.0)
    form.add_color_stop_rgba(1, *CAT_LINE, 0.16)
    cr.set_source(form); cr.paint()
    cr.restore()
    cr.save(); on_head()
    ellipse(65 - hr * 0.35, hy - hr * 0.66, hr * 0.33, hr * 0.165)               # a soft sheen
    cr.set_source_rgba(1, 1, 1, 0.92); cr.fill()
    ellipse(65 - hr * 0.73, hy - hr * 0.22, hr * 0.09, hr * 0.15); cr.set_source_rgba(1, 1, 1, 0.55); cr.fill()
    cr.restore()

    es = 0.74 * BYTE_SHAPE.get("eye", 1.0) * hr / 18.0   # the eyes: dark upright ovals, as in the
    eye_y, eye_dx = hy - 0.8, 7.4 / (0.74 * hr / 18.0)    # sketch, wide apart, just above the middle
    cr.save(); on_head(); cr.translate(65, eye_y); cr.scale(es, es); cr.translate(-65, -eye_y)
    if blush >= 0.95:                                 # super happy: strong little red ovals
        for x in (65 - eye_dx - 4.0, 65 + eye_dx + 4.0):
            ellipse(x - 0.6 * (1 if x > 65 else -1), eye_y + 7.2, 3.6, 2.3); cr.set_source_rgba(*CAT_RED, 0.85); cr.fill()
    elif blush > 0.45:                                # happy: a soft pink
        for x in (65 - eye_dx - 4.0, 65 + eye_dx + 4.0):
            ellipse(x - 0.6 * (1 if x > 65 else -1), eye_y + 7.2, 3.5, 2.2); cr.set_source_rgba(*CAT_PINK, blush * 0.6); cr.fill()
    look = (p["look"] * p.get("facing", 1) if step is None else 0.6) * 2.6
    cr.translate(0, p.get("look_y", 0.0) * 2.2 if step is None else 0.0)
    for side, x, blink in ((-1, 65 - eye_dx, p["blink_l"]), (1, 65 + eye_dx, p["blink_r"])):
        kind = "closed" if p["sleep"] else ("happy" if blink >= 0.5 and eyes == "open" and blink < 0.85
                                            else "closed" if blink >= 0.5 else eyes)
        ex = x + look
        if kind in ("open", "wide", "sleepy", "angry"):
            rx, ry = (6.0, 8.0) if kind == "wide" else (5.3, 5.9) if kind == "angry" else (5.3, 7.1)
            ry *= 1 - 0.8 * blink
            iris = cairo.LinearGradient(0, eye_y - ry, 0, eye_y + ry)   # deep, a little lighter below
            iris.add_color_stop_rgb(0, *CAT_EYE); iris.add_color_stop_rgb(1, 0.33, 0.24, 0.40)
            ellipse(ex, eye_y, rx, ry); cr.set_source(iris); cr.fill()
            ellipse(ex + 1.9, eye_y - 3.0, 2.5, 2.8 * (1 - blink)); cr.set_source_rgb(1, 1, 1); cr.fill()
            ellipse(ex - 2.0, eye_y + 3.3, 1.2, 1.3 * (1 - blink)); cr.set_source_rgba(1, 1, 1, 0.9); cr.fill()
            if kind == "sleepy":                      # drowsy: soft round lids over the top of the eyes
                lid = eye_y - 0.5
                cr.new_path()
                cr.move_to(ex - rx - 1.5, lid + 1.5)
                cr.curve_to(ex - rx * 0.6, lid - 3.2, ex + rx * 0.6, lid - 3.2, ex + rx + 1.5, lid + 1.5)
                cr.line_to(ex + rx + 1.5, eye_y - ry - 2); cr.line_to(ex - rx - 1.5, eye_y - ry - 2)
                cr.close_path(); cr.set_source(fill); cr.fill()
                cr.move_to(ex - rx - 0.8, lid + 1.2)
                cr.curve_to(ex - rx * 0.6, lid - 3.0, ex + rx * 0.6, lid - 3.0, ex + rx + 0.8, lid + 1.2)
                cr.set_source_rgb(*CAT_EYE); cr.set_line_width(2.1); cr.stroke()
            if kind == "angry":                       # brows down toward the middle: a frown
                cr.move_to(ex + side * 6.0, eye_y - 11.0); cr.line_to(ex - side * 4.2, eye_y - 7.0)
                cr.set_source_rgb(*CAT_EYE); cr.set_line_width(2.5); cr.stroke()
        elif kind == "scared":                        # white eyes with a dark ring
            ellipse(ex, eye_y, 5.3, 7.0); cr.set_source_rgb(1, 1, 1); cr.fill_preserve()
            cr.set_source_rgb(*CAT_EYE); cr.set_line_width(2.4); cr.stroke()
        elif kind == "happy":
            cr.move_to(ex - 4.4, eye_y + 2); cr.curve_to(ex - 2.2, eye_y - 4.4, ex + 2.2, eye_y - 4.4, ex + 4.4, eye_y + 2)
            cr.set_source_rgb(*CAT_EYE); cr.set_line_width(2.6); cr.stroke()
        elif kind == "closed":
            cr.move_to(ex - 4.4, eye_y - 1); cr.curve_to(ex - 2.2, eye_y + 3.6, ex + 2.2, eye_y + 3.6, ex + 4.4, eye_y - 1)
            cr.set_source_rgb(*CAT_EYE); cr.set_line_width(2.4); cr.stroke()
        elif kind == "love":
            _heart(cr, ex, eye_y, 4.1); cr.set_source_rgb(*CAT_PINK); cr.fill_preserve()
            cr.set_source_rgb(*CAT_LINE); cr.set_line_width(1.2); cr.stroke()
        elif kind == "star":
            _sparkle(cr, ex, eye_y, 5.4); cr.set_source_rgb(*CAT_GOLD); cr.fill_preserve()
            cr.set_source_rgb(*CAT_LINE); cr.set_line_width(1.0); cr.stroke()
    cr.restore()
    cr.restore()
    if alpha < 1 or shade > 0:
        if shade > 0:                                 # into the dark doorway: it goes dark like a shadow
            cr.set_operator(cairo.OPERATOR_ATOP); cr.set_source_rgba(*CAT_SHADE, min(1.0, shade))
            cr.paint(); cr.set_operator(cairo.OPERATOR_OVER)
        cr.pop_group_to_source(); cr.paint_with_alpha(max(0.0, alpha))
    cr.save(); cr.scale(size / 130, size / 130)
    if p.get("sparkle"):                              # super excited: sparkles all around it
        for i, (x, y, r) in enumerate(((20, 52, 5.5), (110, 46, 6.5), (14, 92, 4.0), (117, 88, 4.8),
                                       (32, 28, 3.6), (99, 24, 4.2))):
            k = 0.65 + 0.35 * math.sin(t * 7 + i * 1.9)
            _sparkle(cr, x, y - p["hop"] * 12, r * k); cr.set_source_rgb(*CAT_GOLD); cr.fill_preserve()
            cr.set_source_rgb(*CAT_LINE); cr.set_line_width(0.9); cr.stroke()
    if p["sleep"] and alpha > 0:
        cr.select_font_face("Sans", 0, 1)
        for x, y, fs in ((92, 42, 12), (102, 32, 9), (110, 24, 7)):
            cr.new_path(); cr.set_font_size(fs); cr.move_to(x, y); cr.text_path("z")
            cr.set_source_rgb(*CAT_TOP); cr.set_line_width(2.5); cr.stroke_preserve()
            cr.set_source_rgb(*CAT_LINE); cr.fill()
    cr.restore()


BYTE_DOOR = (0.80, 0.74, 0.93)                     # Byte's little door: soft lilac, a gold knob


def door_arch(cr, x=65.0, w=46.0, h=80.0, floor=125.0):
    """The doorway's shape (a path): straight sides and a round top, standing on the floor."""
    r = w / 2
    cr.new_path()
    cr.move_to(x - r, floor)
    cr.line_to(x - r, floor - h + r)
    cr.arc(x, floor - h + r, r, math.pi, 2 * math.pi)
    cr.line_to(x + r, floor)
    cr.close_path()


def draw_door(cr, size, opened=0.0, grow=1.0, inside=None):
    """Byte's little door, in a size × size square (130 units, the floor at 125 like draw_cat):
    grow 0..1 pops it up out of the floor, opened 0..1 swings it open on its left hinge.
    `inside(cr)`, if given, draws what's in the doorway (clipped to it), between the dark inside and
    the door itself: Byte stepping through."""
    if grow <= 0:
        return
    cr.save()
    cr.scale(size / 130, size / 130)
    cr.translate(65, 125); cr.scale(grow, grow); cr.translate(-65, -125)
    cr.set_line_join(1); cr.set_line_cap(1)
    door_arch(cr, w=50, h=84)                         # the frame
    cr.set_source_rgb(*CAT_LINE); cr.fill()
    door_arch(cr)                                     # the dark inside
    import cairo
    dark = cairo.LinearGradient(0, 45, 0, 125)
    dark.add_color_stop_rgb(0, 0.20, 0.15, 0.26); dark.add_color_stop_rgb(1, 0.33, 0.27, 0.40)
    cr.set_source(dark); cr.fill()
    if inside:
        cr.save(); door_arch(cr); cr.clip(); inside(cr); cr.restore()
    # the door: hinged on the left, it narrows as it swings open (and shows its edge)
    k = math.cos(opened * math.pi * 0.47)
    left, w = 42.0, 46.0 * k
    if w > 0.8:
        cr.save()
        cr.translate(left, 0); cr.scale(max(k, 0.02), 1); cr.translate(-left, 0)
        door_arch(cr)
        fill = cairo.LinearGradient(42, 0, 88, 0)
        fill.add_color_stop_rgb(0, *BYTE_DOOR); fill.add_color_stop_rgb(1, *(c * 0.9 for c in BYTE_DOOR))
        cr.set_source(fill); cr.fill_preserve()
        cr.restore()
        cr.set_source_rgb(*CAT_LINE); cr.set_line_width(2.2); cr.stroke()
        cr.save()
        cr.translate(left, 0); cr.scale(max(k, 0.02), 1); cr.translate(-left, 0)
        for y0, y1 in ((62, 90), (96, 118)):          # two soft panels
            cr.new_path()
            cr.rectangle(49, y0, 32, y1 - y0)
            cr.set_source_rgba(*CAT_LINE, 0.35); cr.set_line_width(1.6); cr.stroke()
        cr.restore()
        kx = left + 38 * k                            # the knob
        cr.new_path(); cr.arc(kx, 95, 3.0, 0, 2 * math.pi)
        cr.set_source_rgb(*CAT_GOLD); cr.fill_preserve()
        cr.set_source_rgb(*CAT_LINE); cr.set_line_width(1.2); cr.stroke()
    cr.restore()


def cat_line(kind, now, extra=None):
    """One of Byte's lines. kind: greeting, word, joke or tip; the word and the joke change daily."""
    day = now.date().toordinal()
    if kind == "greeting":
        part = ("Good night" if now.hour < 5 else "Good morning" if now.hour < 12
                else "Good afternoon" if now.hour < 17 else "Good evening" if now.hour < 22 else "Good night")
        return f"{part}! It's {now.strftime('%A, %B')} {now.day}."
    if kind == "word":
        word, meaning = CAT_WORDS[day % len(CAT_WORDS)]
        return f"Word of the day: {word}, {meaning}"
    if kind == "joke":
        return CAT_JOKES[(day * 7) % len(CAT_JOKES)]
    return f"Did you know? {CAT_TIPS[(day * 5 + (extra or 0)) % len(CAT_TIPS)]}"


# ---------- where Byte goes ----------
CAT_SPEED = 160.0   # px per second when walking (slow enough for its little steps)


def cat_step(pos, target, dt, speed=CAT_SPEED):
    """One frame of walking: move pos (x, y) toward target by at most speed × dt.
    Returns (x, y, arrived)."""
    dx, dy = target[0] - pos[0], target[1] - pos[1]
    dist = math.hypot(dx, dy)
    if dist <= max(speed * dt, 0.5):
        return target[0], target[1], True
    k = speed * dt / dist
    return pos[0] + dx * k, pos[1] + dy * k, False


def cat_gaze(cat_at, size, pointer):
    """Where Byte's eyes look, as (x, y) each -1..1 on screen, for the pointer at `pointer` on the stage
    (None: straight ahead): toward it, and less when it's right at its face."""
    if pointer is None:
        return (0.0, 0.0)
    dx, dy = pointer[0] - (cat_at[0] + size * 0.5), pointer[1] - (cat_at[1] + size * 0.5)   # from its eyes
    d = math.hypot(dx, dy)
    if d < 1:
        return (0.0, 0.0)
    k = min(1.0, d / (size * 0.6)) / d
    return (dx * k, dy * k)


def cat_route(pos, target, floor):
    """The way Byte gets somewhere without walking over the list: down to the floor, along the
    floor, then straight up (the margins and the window's edges are empty). Returns the waypoints."""
    (x, y), (tx, ty) = pos, target
    points = []
    if abs(y - floor) > 2 and abs(tx - x) > 2:
        points.append((x, floor))
        y = floor
    if abs(tx - x) > 2:
        points.append((tx, y))
    if abs(ty - y) > 2 or not points:
        points.append((tx, ty))
    return points


def cat_spot(kind, w, h, size, rng, list_box=None, side=None, inset=0, avoid=None):
    """A place for Byte in a w × h window, as (x, y) of its top-left corner, or None if there's no
    room for that kind. The app is drawn `inset` px in from the left and right (a see-through border
    the cat can step out into; 0 = none). kind: "floor" (along the app's bottom), "margin" (in the
    empty space beside the list, when the app is wide enough; list_box = the list's (x, y, width,
    height)), "peek" (half over the app's left or right edge), "beside" (outside the app, next to its
    side, in the see-through border) or "outside" (past the window's edge, gone for a while). side:
    "left" or "right", else chosen at random. avoid: an x (the pointer) a floor spot must stay clear of."""
    floor = max(0.0, h - size - 6)
    if kind == "floor":                          # with a side: only that half of the floor
        lo, hi = inset + 8, max(inset + 8, w - inset - size - 8)
        if side == "left":
            hi = max(lo, w / 2 - size)
        elif side == "right":
            lo = min(hi, w / 2)
        if avoid is not None:                    # keep the whole cat clear of the pointer
            if side == "left":
                hi = max(lo, min(hi, avoid - size - 8))
            elif side == "right":
                lo = min(hi, max(lo, avoid + 8))
        return rng.uniform(lo, hi), floor
    side = side or rng.choice(["left", "right"])
    if kind == "margin":
        if not list_box:
            return None
        lx, ly, lw, lh = list_box
        room = lx - inset if side == "left" else w - inset - (lx + lw)
        if room < size + 8:
            return None
        x = inset + (room - size) / 2 if side == "left" else lx + lw + (room - size) / 2
        top, bottom = max(ly, 8), min(ly + lh, floor) - size
        return (x, rng.uniform(top, bottom)) if bottom > top else (x, floor)
    if kind == "peek":
        return (inset - size * 0.45 if side == "left" else w - inset - size * 0.55), rng.uniform(h * 0.3, max(h * 0.3, floor))
    if kind == "beside":
        if inset < size + 8:
            return None
        return ((inset - size) / 2 if side == "left" else w - inset + (inset - size) / 2), floor
    if kind == "outside":
        return (-size - 24 if side == "left" else w + 24), floor
    raise ValueError(kind)


# ---------- Byte watches the launcher's kitty window ----------
# Every 2 seconds the window asks the launcher's own kitty window (its remote-control socket,
# read-only `kitty @ ls`) what each tab is doing, and Byte comments on what changed: a long build
# finishing, a command failing, a coding agent being done, a git push. It reads only whether the
# shell is at its prompt, the last command line, its exit status, the program in front and the tab
# title (kitty's shell integration reports these). It shows only a command's name and subcommand,
# never its arguments, and keeps nothing. Other terminals can't be asked, so this is kitty only.
AGENT_NAMES = {"claude": "Claude", "omp": "omp", "opencode": "opencode", "codex": "Codex", "agy": "Antigravity"}
WATCH_SUBCOMMANDS = {"git", "npm", "pnpm", "yarn", "bun", "cargo", "go", "make", "docker", "podman", "kubectl",
                     "pip", "uv", "poetry", "dotnet", "mvn", "gradle", "apt", "dnf", "flatpak", "systemctl", "just"}
WATCH_BUSY = ("build", "test", "install", "deploy", "compile", "check", "lint", "push", "pull", "update",
              "upgrade", "sync", "bundle", "release")


def busy_cmd(cmd):
    """A command worth watching: a build, test, install… ('cargo test', 'npm run build:prod', 'pytest'),
    matched on whole words so 'git checkout' isn't 'check'."""
    words = re.split(r"[\s:_-]+", cmd)[1:]
    return any(b in words or cmd.endswith(b) for b in WATCH_BUSY)


_CMD_WRAPPERS = ("sudo", "env", "time", "nice", "command", "exec")
_WRAPPER_VALUE_OPTS = {"sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "-U", "-r", "-t"}, "nice": {"-n"},
                       "env": {"-u", "-C"}, "exec": {"-a"}, "time": {"-o", "-f"}}   # their options that take a value
_SHELL_WORDS = {"if", "then", "else", "elif", "fi", "while", "until", "for", "do", "done", "case", "esac",
                "{", "}", "(", ")", "!"}


def short_cmd(cmdline):
    """'npm run build -- --watch' → 'npm run build'; 'sudo apt upgrade -y' → 'apt upgrade';
    'cd app && make test | tee log' → 'make test' (the last command of a chain, the first of a pipe).
    Only the program and its subcommand words: arguments (paths, values, maybe secrets) are never shown."""
    try:
        lex = shlex.shlex(cmdline or "", posix=True, punctuation_chars=";&|")
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:
        tokens = (cmdline or "").split()
    chain = [[]]
    for t in tokens:
        if t in (";", "&&", "||", "&"):
            chain.append([])
        else:
            chain[-1].append(t)
    words = []
    for part in reversed(chain):                  # the last part that names a program: not a lone
        if "|" in part:                           # `fi` or `done`, nor one that only sets a variable
            part = part[:part.index("|")]
        wrapper = None
        while part:
            w = part[0]
            if w in _CMD_WRAPPERS or (w in _SHELL_WORDS and not wrapper):
                wrapper = w if w in _CMD_WRAPPERS else wrapper
                part = part[1:]
            elif "=" in w and not w.startswith("-"):
                part = part[1:]
            elif wrapper and ((w.startswith("--") and w != "--" and "=" not in w) or (wrapper == "env" and w.startswith("-S"))):
                part = []                         # a long option that may take a value: no guessing,
            elif wrapper and w.startswith("-"):   # or an argument could be shown as the program
                part = part[2:] if w in _WRAPPER_VALUE_OPTS.get(wrapper, ()) else part[1:]
            else:                                 # (the wrapper's own options: sudo -u bob, nice -n 10)
                break
        if part or wrapper:                       # (`sudo -s` names no program: not the command before it)
            words = part
            break
    if not words:
        return ""
    prog = os.path.basename(words[0])[:24]
    out = [prog]
    if prog in WATCH_SUBCOMMANDS:
        for w in words[1:3]:
            if w.startswith("-") or not w.replace("-", "").replace(":", "").isalnum() or len(w) > 20:
                break
            out.append(w)
            if prog not in ("npm", "pnpm", "yarn", "bun") or w != "run":
                break
    return " ".join(out)


def parse_kitty_ls(data, names=None):
    """From `kitty @ ls` JSON keep only what Byte uses, per window id: a name for the tab, whether the
    shell is at its prompt, the short last command, its exit status, and the agent in front (if any).
    The name is the list entry whose folder the window is in (`names`: real folder path → name), else
    a title someone set on purpose, else the folder's name. Never kitty's automatic title: while a
    command runs that is the whole command line."""
    snap = {}
    for os_win in data if isinstance(data, list) else []:
        for tab in os_win.get("tabs", []):
            for w in tab.get("windows", []):
                fg = [os.path.basename(str((p.get("cmdline") or [""])[0])) for p in w.get("foreground_processes") or []]
                agent = next((AGENT_NAMES[n] for n in fg if n in AGENT_NAMES), None)
                cwd = str(w.get("cwd") or "").rstrip("/")
                name = (names or {}).get(os.path.realpath(cwd)) if cwd else None
                if not name and tab.get("title_overridden"):
                    name = str(tab.get("title") or "").strip()
                if not name and cwd:
                    name = "your home folder" if cwd == str(Path.home()) else os.path.basename(cwd)
                snap[w.get("id")] = {"tab": (name or "a tab")[:40], "prompt": bool(w.get("at_prompt")),
                                     "cmd": short_cmd(w.get("last_reported_cmdline") or ""),
                                     # tells one run from the next without keeping the command line
                                     "run": hash((w.get("last_reported_cmdline"), w.get("last_cmd_exit_status"))),
                                     "status": w.get("last_cmd_exit_status"), "agent": agent}
    return snap


def fmt_duration(s):
    s = int(s)
    return f"{s} s" if s < 60 else f"{s // 60} min {s % 60:02d} s" if s < 3600 else f"{s // 3600} h {s % 3600 // 60} min"


def watch_events(prev, cur, now):
    """What changed between two snapshots, as (kind, sound, text, important) for Byte to say. Also
    carries each window's start time ("since") and last failed command ("failed") forward in `cur`."""
    events = []
    for wid, c in cur.items():
        p = prev.get(wid)
        if p is None:
            c["since"] = now
            continue
        c["since"] = p.get("since", now)
        c["failed"] = p.get("failed")
        tab, cmd = c["tab"], c["cmd"] or "that command"
        if p["agent"] and not c["agent"]:
            events.append(("agent", "done", f"{p['agent']} in {tab} is done. It might want you.", True))
            continue
        if p["prompt"] and not c["prompt"]:                        # a command started
            c["since"] = now
            if not c["agent"] and busy_cmd(cmd):
                events.append(("start", None, f"{cmd} is running in {tab}. I'll keep an eye on it.", False))
        elif c["prompt"] and not p["agent"] and (not p["prompt"] or c.get("run") != p.get("run")):
            # a command finished (or a quick one started and finished between two looks)
            took, status = (now - p.get("since", now)) if not p["prompt"] else 0, c["status"]
            if status == 127:
                events.append(("fail", "oops", f"{c['cmd'].split()[0]} isn't a command here. A typo?" if c["cmd"]
                               else "That isn't a command here. A typo?", False))
            elif status not in (0, None):
                c["failed"] = cmd
                if took >= 3 or busy_cmd(cmd):
                    events.append(("fail", "oops", f"✗ {cmd} failed in {tab} (exit {status}). You've got this.", True))
            elif status == 0:
                if p.get("failed") == cmd:
                    c["failed"] = None
                    events.append(("fixed", "done", f"Fixed it! {cmd} works now in {tab}.", True))
                elif cmd.startswith("git push"):
                    events.append(("push", "done", f"Pushed from {tab}. Off it goes!", True))
                elif cmd.startswith("git commit"):
                    events.append(("commit", None, f"Committed in {tab}. Nice and tidy.", False))
                elif took >= 20:
                    events.append(("done", "done", f"✓ {cmd} finished in {tab} ({fmt_duration(took)}).", True))
    return events


# ---------- UI ----------
# The drop line for dragging, the gold star, and the small animations: a star that pops, a row that
# glows softly when it becomes a favorite, and ▶ that gives a little press.
APP_CSS = """
row.drop-above { box-shadow: inset 0 2px @accent_color; }
row.drop-below { box-shadow: inset 0 -2px @accent_color; }
row.dragging { opacity: 0.4; }
.star-btn:checked { color: #e5a50a; background: none; }
@keyframes tl-star-pop { 0% { transform: scale(1); } 40% { transform: scale(1.45) rotate(-14deg); }
                         100% { transform: scale(1); } }
.star-pop { animation: tl-star-pop 420ms ease-out; }
@keyframes tl-glow { from { background-color: alpha(#e5a50a, 0.22); } to { background-color: transparent; } }
row.glow { animation: tl-glow 1300ms ease-out; }
@keyframes tl-press { 0% { transform: scale(1); } 45% { transform: scale(0.82); } 100% { transform: scale(1); } }
.press { animation: tl-press 260ms ease-out; }
.tl-page clamp { margin-bottom: FLOORpx; }
.cat-bubble { background-color: mix(@accent_bg_color, @popover_bg_color, 0.86); color: @popover_fg_color;
              border: 1px solid alpha(@accent_bg_color, 0.6); border-radius: 14px;
              padding: 7px 12px; margin: 4px; box-shadow: 0 2px 8px alpha(black, 0.4);
              font-style: italic; transition: opacity 400ms ease-out; }
.cat-bubble.aside { opacity: 0.15; transition-duration: 150ms; }
.cat-bubble.faded { opacity: 0; }
@keyframes tl-pop { 0% { transform: scale(0.6); opacity: 0; } 60% { transform: scale(1.06); opacity: 1; }
                    100% { transform: scale(1); } }
.cat-bubble.pop { animation: tl-pop 320ms ease-out; }
.cat-bubble button { min-height: 26px; padding: 2px 10px; font-style: normal; }
window.tl-outside, window.tl-outside > dialog-host, window.tl-outside .tl-stage { background: transparent; box-shadow: none; }
window.tl-outside .tl-card { background-color: @window_bg_color; border-radius: 12px;
                             box-shadow: 0 2px 10px alpha(black, 0.35), 0 0 0 1px alpha(black, 0.08); }
"""
KIND_ICONS = {"claude": "chat-symbolic", "omp": "chat-symbolic", "opencode": "chat-symbolic",
              "codex": "chat-symbolic", "agy": "chat-symbolic",
              "terminal": "utilities-terminal-symbolic", "command": "system-run-symbolic"}
KIND_HELP = {
    "claude": "Opens the folder and resumes that Claude Code session (or starts a new one).",
    "omp": "Opens the folder and resumes that omp session (or starts a new one).",
    "opencode": "Opens the folder and resumes that opencode session (or starts a new one).",
    "codex": "Opens the folder and resumes that Codex CLI session (or starts a new one).",
    "agy": "Opens the folder and resumes that Antigravity CLI conversation (or starts a new one).",
    "terminal": "Just a shell in the folder.",
    "command": "Runs your command in the folder, then leaves the shell open.",
}
MODE_ROWS = [  # (mode key, choice label, explanation)
    ("kitty", "My kitty window", "As tabs in the launcher's kitty window (opens one if needed)."),
    ("tabs", "One new window", "One new iTerm2 window, with a tab for each (without iTerm2: Terminal windows)."
     if IS_MAC else "One new GNOME Terminal window, with a tab for each."),
    ("windows", "Separate windows", "Each in its own Terminal window." if IS_MAC
     else "Each in its own COSMIC Terminal window."),
]


NOT_LOCAL = "That folder isn't on this computer. Open it in Files first, then pick it again."


def short_path(p):
    p = os.path.expanduser(p)
    home = str(Path.home())
    return "~" + p[len(home):] if p == home or p.startswith(home + "/") else p


def matches(entry, query):
    """Whether the search box's `query` finds this entry: every word of it is somewhere in the name, the
    folder, the type or the command. Capitals don't matter; an empty query finds everything. The
    home folder counts as ~, so your user name doesn't match every entry, but a word with a / in it is
    looked for in the whole path too."""
    kind = str(entry.get("kind") or "claude")
    hay = "\n".join((entry_name(entry), short_path(str(entry["folder"])), dict(KINDS).get(kind, kind),
                     str(entry.get("command") or "") if kind == "command" else "")).casefold()
    path = os.path.expanduser(str(entry["folder"])).casefold()
    return all(word in hay or ("/" in word and word in path) for word in query.casefold().split())


def row_subtitle(entry):
    kind = entry.get("kind", "claude")
    if kind == "terminal":
        what = "Terminal"
    elif kind == "command":
        what = "Runs: " + (entry.get("command") or "")
    else:
        label = AGENTS.get(kind, AGENTS["claude"])[0]
        sid = (entry.get("session") or "").strip()
        what = f"{label} · session {sid[:8]}" if sid else f"{label} · new session"
    if entry.get("autostart"):
        what += "  ·  starts at login"
    return f"{short_path(entry['folder'])}  ·  {what}"


def quiet_tip(button):
    """A menu button (or a split button's ▾) shows no tooltip while its own menu is open: the pointer
    is still on it then, and the tooltip would cover the menu's first item. Returns the button."""
    inner, todo = None, [button]
    while todo and inner is None:
        w = todo.pop()
        if isinstance(w, Gtk.MenuButton):
            inner = w
        else:
            c = w.get_first_child()
            while c:
                todo.append(c)
                c = c.get_next_sibling()
    if inner is not None:
        def toggled(*_):
            for w in (button, inner):
                w.set_has_tooltip(not inner.get_active() and bool(w.get_tooltip_text()))
        inner.connect("notify::active", toggled)
    return button


EDITED_KEYS = ("name", "folder", "kind", "session", "command", "autostart")   # an entry's keys the dialog owns


class EditDialog(Adw.Window):
    def __init__(self, parent, entry, on_save):
        super().__init__(transient_for=parent, modal=True,
                         title="Edit terminal" if entry else "Add a terminal",
                         default_width=580, default_height=640)
        self.on_save = on_save
        self.recent = []
        self.taken = {entry_name(s) for s in getattr(parent, "sessions", []) if s is not entry}
        entry = entry or {"name": "", "folder": "", "session": "", "kind": "claude"}

        tv = Adw.ToolbarView()
        header = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label="Cancel", tooltip_text="Close without saving")
        cancel.connect("clicked", lambda *_: self.close())
        self.save_btn = Gtk.Button(label="Save", css_classes=["suggested-action"],
                                   tooltip_text="Save to your list")
        self.save_btn.connect("clicked", self._save)
        header.pack_start(cancel)
        header.pack_end(self.save_btn)
        tv.add_top_bar(header)

        page = Adw.PreferencesPage()

        what = Adw.PreferencesGroup(title="What should it open?")
        self.what_group = what
        self.kind = Adw.ComboRow(title="Type", model=Gtk.StringList.new([k[1] for k in KINDS]),
                                 tooltip_text="An agent session, a plain terminal in a folder, or a command to run")
        kinds = [k[0] for k in KINDS]   # an unknown kind opens like _inner runs it: as Claude
        self.kind.set_selected(kinds.index(entry.get("kind") if entry.get("kind") in kinds else "claude"))
        self.kind.connect("notify::selected", lambda *_: self._kind_changed())
        what.add(self.kind)
        page.add(what)

        self.pick_group = Adw.PreferencesGroup(
            title="Start from a recent Claude session",
            description="Picking one fills in the name, folder and session for you.")
        self.recent_row = Adw.ComboRow(title="Recent sessions", subtitle="Loading…",
                                       tooltip_text="Newest first, read from Claude Code's own session history")
        self.recent_row.set_model(Gtk.StringList.new(["Choose…"]))
        self.recent_row.connect("notify::selected", self._picked)
        self.pick_group.add(self.recent_row)
        page.add(self.pick_group)

        details = Adw.PreferencesGroup(title="Details")
        self.name = Adw.EntryRow(title="Name", text=entry.get("name", ""),
                                 tooltip_text="Shown in the list. Left empty, the folder name is used.")
        self.folder = Adw.EntryRow(title="Folder", text=entry.get("folder", ""),
                                   tooltip_text="Where the terminal starts. ~ means your home folder.")
        browse = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER,
                            tooltip_text="Choose a folder", css_classes=["flat"])
        browse.connect("clicked", self._browse)
        self.folder.add_suffix(browse)
        self.sid = Adw.EntryRow(title="Session ID (optional)", text=entry.get("session", ""),
                                tooltip_text="The ID you would pass to resume it (claude --resume, omp --resume, "
                                             "opencode --session, codex resume, agy --conversation). Leave empty to start a new session.")
        self.command = Adw.EntryRow(title="Command", text=entry.get("command", ""),
                                    tooltip_text="e.g. git status, npm run dev, htop")
        for r in (self.name, self.folder, self.sid, self.command):
            details.add(r)
        self.folder_hint = Gtk.Label(xalign=0, wrap=True, css_classes=["caption", "error"],
                                     margin_top=6, visible=False)
        details.add(self.folder_hint)
        self.name_hint = Gtk.Label(xalign=0, wrap=True, css_classes=["caption", "dim-label"], margin_top=6, visible=False,
                                   label="Another entry has this name. You can still save it, but --open "
                                         "can't tell them apart.")
        details.add(self.name_hint)
        page.add(details)

        startup = Adw.PreferencesGroup(title="Startup")
        self.autostart = Adw.SwitchRow(
            title="Start when I log in", active=bool(entry.get("autostart")),
            subtitle="Opens this automatically each time you log in to the PC, the way the launcher "
                     "is set to open (Open in).",
            tooltip_text="Off unless you turn it on. It runs when you log in, not at power-on.")
        startup.add(self.autostart)
        page.add(startup)

        for r in (self.name, self.folder, self.command):
            r.connect("changed", lambda *_: self._validate())
        self._kind_changed()
        tv.set_content(page)
        self.set_content(tv)

        esc = Gtk.ShortcutController()
        esc.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string("Escape"),
                                      action=Gtk.CallbackAction.new(lambda *_: self.close() or True)))
        self.add_controller(esc)
        GLib.idle_add(self._load_recent)

    def _kind_name(self):
        return KINDS[self.kind.get_selected()][0]

    def _kind_changed(self):
        k = self._kind_name()
        self.what_group.set_description(KIND_HELP[k])
        self.sid.set_visible(k in AGENTS)
        self.pick_group.set_visible(k == "claude")   # only Claude Code's history is read
        self.command.set_visible(k == "command")
        self._validate()

    def _name_for(self, folder):
        """The name it's saved under: the one typed, or the folder's ("/" has no last part: then all of it)."""
        return self.name.get_text().strip() or Path(os.path.expanduser(folder)).name or folder

    def _validate(self):
        folder = self.folder.get_text().strip()
        relative = bool(folder) and not os.path.isabs(os.path.expanduser(folder))   # from where?
        missing = bool(folder) and not relative and not os.path.isdir(os.path.expanduser(folder))
        (self.folder.add_css_class if missing or relative else self.folder.remove_css_class)("error")
        self.folder_hint.set_label("Use a full path, starting with / or ~ (your home folder)." if relative else
                                   "That folder doesn't exist yet. You can still save it." if missing else "")
        self.folder_hint.set_visible(missing or relative)
        self.name_hint.set_visible(bool(folder) and entry_name({"name": self._name_for(folder), "folder": folder}) in self.taken)
        ok = bool(folder) and not relative and (self._kind_name() != "command" or bool(self.command.get_text().strip()))
        self.save_btn.set_sensitive(ok)
        self.save_btn.set_tooltip_text("Save to your list" if ok else "Use a full path for the folder" if relative else
                                       "Fill in a folder" + (" and a command" if self._kind_name() == "command" else ""))

    def _load_recent(self):
        self.recent = recent_sessions()
        labels = ["Choose…"] + [f"{r['title']}  ·  {Path(r['folder']).name}  ·  {r['when']}" for r in self.recent]
        self.recent_row.set_model(Gtk.StringList.new(labels))
        self.recent_row.set_subtitle(f"{len(self.recent)} sessions" if self.recent else "None found")
        return False

    def _picked(self, row, _pspec):
        i = row.get_selected()
        if 1 <= i <= len(self.recent):
            r = self.recent[i - 1]
            self.name.set_text(r["title"])
            self.folder.set_text(r["folder"])
            self.sid.set_text(r["session"])

    def _browse(self, _btn):
        dlg = Gtk.FileDialog(title="Choose the folder")
        start = self.folder.get_text().strip()
        if start and os.path.isdir(os.path.expanduser(start)):
            dlg.set_initial_folder(Gio.File.new_for_path(os.path.expanduser(start)))

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
            except GLib.Error:
                return
            if f and not f.get_path():   # a network place that isn't mounted: no path a terminal can open
                self.folder_hint.set_label(NOT_LOCAL)
                self.folder_hint.set_visible(True)
            elif f:
                self.folder.set_text(f.get_path())
                if not self.name.get_text().strip():
                    self.name.set_text(Path(f.get_path()).name)
        dlg.select_folder(self, None, done)

    def _save(self, _btn):
        folder = self.folder.get_text().strip()
        k = self._kind_name()
        if not folder or (k == "command" and not self.command.get_text().strip()):
            self._validate()
            return
        e = {"name": self._name_for(folder),
             "folder": folder, "kind": k}
        if self.autostart.get_active():
            e["autostart"] = True
        if k in AGENTS:
            e["session"] = self.sid.get_text().strip()
        elif k == "command":
            e["command"] = self.command.get_text().strip()
        self.on_save(e)
        self.close()


def click_rects(card, stage_at, surface_at, cat, size, bubble, grip=0):
    """The parts of the window that take clicks while it has the see-through border, as whole-pixel
    (x, y, w, h) on the window's surface: the app's card (window coordinates), the cat at `cat` and
    its bubble box `bubble` (both on the stage, which starts at `stage_at`; None = leave it out).
    surface_at = where the window starts on its surface (GTK's ring for shadows and resizing, if any).
    grip: a strip that wide on each side of the card to resize the window by (`resize_edge`), and the
    ring above and below the card, where GTK resizes it."""
    sx, sy = surface_at
    out = [(card[0] + sx, card[1] + sy, card[2], card[3])]
    if grip:
        out += [(card[0] + sx - grip, card[1] + sy, grip, card[3]), (card[0] + sx + card[2], card[1] + sy, grip, card[3])]
        if sy > 0:
            out += [(card[0] + sx - grip, card[1], card[2] + 2 * grip, sy),
                    (card[0] + sx - grip, card[1] + sy + card[3], card[2] + 2 * grip, sy)]
    ox, oy = stage_at[0] + sx, stage_at[1] + sy
    if cat:
        out.append((cat[0] + ox, cat[1] + oy, size, size))
    if bubble:
        out.append((bubble[0] + ox, bubble[1] + oy, bubble[2], bubble[3]))
    return [(math.floor(x), math.floor(y), math.ceil(w + x - math.floor(x)), math.ceil(h + y - math.floor(y)))
            for x, y, w, h in out]


RESIZE_GRIP = 8   # px beside the app's card that resize the window while it has the see-through border
RESIZE_EDGES = {"w": Gdk.SurfaceEdge.WEST, "e": Gdk.SurfaceEdge.EAST, "nw": Gdk.SurfaceEdge.NORTH_WEST,
                "ne": Gdk.SurfaceEdge.NORTH_EAST, "sw": Gdk.SurfaceEdge.SOUTH_WEST, "se": Gdk.SurfaceEdge.SOUTH_EAST}


def resize_edge(card, x, y, grip=RESIZE_GRIP):
    """Which way a press at (x, y) on the window resizes it while the app sits on a card inside the
    see-through border: "w"/"e" on the grip strip beside the card's sides, "nw"/"sw"/"ne"/"se" near its
    corners, None anywhere else. (The desktop's own edges are out at the invisible border.)"""
    cx, cy, cw, ch = card
    if not cy <= y < cy + ch:
        return None
    side = "w" if cx - grip <= x < cx else "e" if cx + cw <= x < cx + cw + grip else None
    if side is None:
        return None
    corner = 2 * grip + 8
    return ("n" + side) if y < cy + corner else ("s" + side) if y >= cy + ch - corner else side


def app_css():
    """APP_CSS with the room the list keeps at the bottom for Byte filled in."""
    return APP_CSS.replace("FLOORpx", f"{Cat.SIZE + 24}px")


class Cat:
    """Byte on the window: the drawn buddy and a speech bubble, floating over everything on a Gtk.Overlay
    (under the toasts). It sits on the floor or in the margins beside the list, walks between them,
    peeks in from the edges and now and then goes outside for a while. Only Byte itself takes
    clicks; the bubble and the space around it let them through. `now` and `rng` can be replaced
    (tests pin them). Its timers run only while it's shown."""
    SIZE = 128

    def __init__(self, overlay, on_pet, now=None, rng=None):
        self.overlay = overlay
        self.now = now or datetime.now
        self.rng = rng or random.Random()
        self.pose = cat_pose()
        self.anims = []            # (start, length, kind)
        self.look_side, self.look_since = 0, 0.0   # the drawing's eyes: 0 ahead, 1 right, -1 left (steady)
        self.emote = "dots"        # the little balloon over its head while it says something (EMOTES)
        self.timers = []
        self.until = 0.0           # the bubble stays up until then
        self.next_talk = time.monotonic() + 45
        self.next_move = time.monotonic() + 8
        self.turn = 0
        self.visible = True
        self.list_box = lambda: None   # the Window gives the list's (x, y, w, h) on the overlay
        self.inset = 0             # the see-through border on each side (Byte can step out into it)
        self.on_moved = None       # the Window updates which parts of it take clicks
        self.on_lift = None        # the Window plays its "ooo?" when you pick it up
        self.bubble_box = None     # where the bubble was last put: (x, y, w, h) on the overlay
        self.x, self.y = 12.0, 0.0
        self.target = None         # (x, y) while walking
        self.path = []             # the waypoints after it
        self.spot = "floor"        # floor, margin, row, peek, away
        self.away_until = 0.0
        self.back_at = 0.0         # leave a "row" or "peek" spot by then
        self.facing = 1
        self.phase = 0.0
        self.last_frame = 0.0
        self.placed = False
        self.area = Gtk.DrawingArea(content_width=self.SIZE, content_height=self.SIZE,
                                    halign=Gtk.Align.START, valign=Gtk.Align.START,
                                    tooltip_text="Byte, the launcher's buddy. Click to say hi.")
        self.area.set_draw_func(lambda _a, cr, w, h: draw_cat(cr, min(w, h), self._pose_now()))
        self.area.update_property([Gtk.AccessibleProperty.LABEL], ["Byte, the launcher's buddy"])
        self.held = False          # being carried by the pointer
        self.on_menu = None        # the Window shows Byte's menu (a right-click, or a long press)
        self.menu_open = False     # while it's open, Byte stays put
        self.stay = False          # "Stay here": no wandering off on its own
        self.nap_until = 0.0       # "Take a nap": asleep until then (monotonic)
        self.awake_until = 0.0     # "Wake up" at night: awake until then
        self.was_asleep = False    # (to stretch when it wakes up)
        self.rest = "melt"         # how it rests while asleep: "melt" (flat) or "lie" (on its side)
        self.queued = []           # (move, text, hold, say by): lines that mustn't be lost, waiting their turn
        self.keep_until = 0.0      # until then, the line that's up isn't replaced by another kept one
        self.slept_at = 0.0
        self.door = None           # leaving or coming back by its little door (see _door_begin)
        self.gone = False          # it went out by the door: not drawn, takes no clicks
        self.door_area = Gtk.DrawingArea(content_width=self.door_size(), content_height=self.door_size(),
                                         halign=Gtk.Align.START, valign=Gtk.Align.START, can_target=False,
                                         visible=False)
        self.door_area.set_draw_func(lambda _a, cr, w, h: draw_door(cr, min(w, h), *self._door_look()))
        self.placed_at = (0, 0)    # where the cat was last put on screen
        self.dragged = False       # the last press turned into a drag (so it isn't a poke)
        self.speed = CAT_SPEED
        click = Gtk.GestureClick()
        click.connect("released", lambda *_: (self._cancel_scoot(), None if self.dragged else on_pet()))
        self.area.add_controller(click)
        menu_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)   # right-click: Byte's menu
        menu_click.connect("pressed", lambda _g, _n, x, y: self._menu(x, y))
        self.area.add_controller(menu_click)
        hold = Gtk.GestureLongPress(touch_only=True)                  # the same on a touch screen
        hold.connect("pressed", lambda _g, x, y: self._menu(x, y))
        self.area.add_controller(hold)
        carry = Gtk.GestureDrag()   # pick it up and put it somewhere else
        carry.connect("drag-begin", lambda *_: (setattr(self, "dragged", False), self._cancel_scoot()))
        carry.connect("drag-update", self._on_drag)
        carry.connect("drag-end", lambda *_: self.drop() if self.held else None)
        self.area.add_controller(carry)
        hover = Gtk.EventControllerMotion()   # rest the pointer on it and it makes room
        hover.connect("enter", lambda _c, x, _y: (self._note_pointer(x), self._arm_scoot()))
        hover.connect("motion", lambda _c, x, _y: self._note_pointer(x))
        hover.connect("leave", lambda *_: self._cancel_scoot())
        self.area.add_controller(hover)
        self.scoot_timer = 0
        self.pointer_x = None      # where the pointer rests on the cat, in window x
        self.area.set_cursor(Gdk.Cursor.new_from_name("pointer"))
        self.pointer_at = None     # where the pointer is on the stage while it's over the window
        self.gaze = (0.0, 0.0)     # where the eyes look now (cat_gaze); they turn toward gaze_target()
        follow = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)   # its eyes
        follow.connect("enter", lambda _c, x, y: self.look_at((x, y)))                      # follow the
        follow.connect("motion", lambda _c, x, y: self.look_at((x, y)))                     # pointer
        follow.connect("leave", lambda *_: self.look_at(None))
        overlay.add_controller(follow)
        self.label = Gtk.Label(wrap=True, max_width_chars=34, lines=4, ellipsize=3, xalign=0, hexpand=True)
        self.text = ""             # the whole line (the label may still be typing it out)
        self.typing = 0
        self.asking = False        # a question with buttons is up
        self.bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, css_classes=["cat-bubble"],
                              halign=Gtk.Align.START, valign=Gtk.Align.START, can_target=False)
        top = Gtk.Box(spacing=6)
        top.append(self.label)
        self.close_btn = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"],
                                    valign=Gtk.Align.START, visible=False, tooltip_text="Never mind")
        self.close_btn.connect("clicked", lambda *_: self.close_question())
        top.append(self.close_btn)
        self.choices = Gtk.Box(spacing=6, visible=False)
        self.bubble.append(top)
        self.bubble.append(self.choices)
        overlay.add_overlay(self.door_area)            # under Byte: it walks in front of the door
        overlay.add_overlay(self.area)
        overlay.add_overlay(self.bubble)
        overlay.connect("get-child-position", self._place)
        self.set_badge_count(0)
        self.say(cat_line("greeting", self.now()), 12)

    # ---------- where it is ----------
    def size(self):
        return max(1, self.overlay.get_width()), max(1, self.overlay.get_height())

    def in_border(self):
        """Is it sitting out in the see-through border (and still on the floor there)?"""
        w, h = self.size()
        mid, g = self.x + self.SIZE / 2, self.inset
        return g >= self.SIZE + 8 and (0 < mid < g or w - g < mid < w) and abs(self.y - (h - self.SIZE - 6)) <= 2

    def _place(self, _overlay, child, rect):
        w, h = self.size()
        if not self.placed and h > self.SIZE * 2:      # first time: sit on the floor, left
            self.x, self.y, self.placed = self.inset + 12.0, h - self.SIZE - 6.0, True
        if child is self.area:
            rect.x, rect.y, rect.width, rect.height = round(self.x), round(self.y), self.SIZE, self.SIZE
            self.placed_at = (rect.x, rect.y)
            return True
        if child is self.door_area:
            d = self.door_size()
            dx, dy = (self.door["x"], self.door["y"]) if self.door else (0, 0)
            rect.x, rect.y, rect.width, rect.height = round(dx), round(dy), d, d
            return True
        if child is self.bubble:
            _min, nat = child.get_preferred_size()
            bw, bh = min(nat.width, max(80, w - 12)), nat.height
            if self.target and self.bubble_box and child.get_visible():   # walking: the bubble stays
                bx = min(max(self.bubble_box[0], 6), max(6, w - bw - 6))  # put, so it can be read; it
                by = min(max(self.bubble_box[1], 6), max(6, h - bh - 6))  # moves to Byte once it stops
                rect.x, rect.y, rect.width, rect.height = round(bx), round(by), bw, bh
                self._set_box((rect.x, rect.y, bw, bh))
                return True
            cx = min(max(self.x, 0), w - self.SIZE)       # a cat outside still talks from the edge
            floor = h - self.SIZE - 6
            if self.y >= floor - 4:
                # on the floor: talk beside it, in the empty strip the list keeps at the bottom, so the
                # bubble (and its buttons) never covers a row
                right = cx + self.SIZE * 0.78          # Byte fills the middle of its square
                bx = right if right + bw <= w - 6 else cx + self.SIZE * 0.22 - bw
                bx = min(max(bx, 6), max(6, w - bw - 6))
                by = h - bh - 8
            else:
                bx = min(max(cx + self.SIZE / 2 - bw / 2, 6), max(6, w - bw - 6))
                by = self.y + self.SIZE * 0.3 - bh - 2     # just above its head (it starts lower in its square)
                if by < 6:
                    by = self.y + self.SIZE + 4
            rect.x, rect.y, rect.width, rect.height = round(bx), round(min(by, h - bh - 6)), bw, bh
            if self._set_box((rect.x, rect.y, bw, bh)) and self.asking and self.on_moved:
                GLib.idle_add(lambda: self.on_moved() and False)   # its buttons must take clicks out there too
            return True
        return False

    def _relayout(self):
        self.overlay.queue_allocate()
        if self.on_moved:
            self.on_moved()

    def go(self, x, y, spot):
        """Walk to (x, y) (or jump there when animations are off) and call it `spot`."""
        self.spot = spot
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self.x, self.y, self.target = x, y, None
            self._relayout()
            return
        _w, h = self.size()
        self.path = cat_route((self.x, self.y), (x, y), h - self.SIZE - 6)
        self._next_leg()
        self._ensure_frames()

    def _next_leg(self):
        self.target = self.path.pop(0) if self.path else None
        if self.target and abs(self.target[0] - self.x) > 1:
            self.facing = 1 if self.target[0] > self.x else -1

    def wander(self, kind=None, side=None, avoid=None):
        """Go somewhere: a kind of spot from cat_spot(), or one picked at random (avoid: see cat_spot)."""
        if self.gone or self.door:                   # out by its door (or at it): it comes back by one,
            return                                   # and only `come_back` may move it from there
        w, h = self.size()
        if kind is None:
            r = self.rng.random()
            if self.inset:   # room outside the app: it sits out there instead of leaving (the window's
                             # real edge is invisible, so walking off it would cut the cat off in mid-air)
                kind = "floor" if r < 0.35 else "margin" if r < 0.6 else "beside" if r < 0.9 else "peek"
            else:
                kind = "floor" if r < 0.45 else "margin" if r < 0.75 else "peek" if r < 0.9 else "outside"
        spot = cat_spot(kind, w, h, self.SIZE, self.rng, self.list_box(), side, self.inset, avoid)
        if kind == "outside":                      # remember the way out: it comes back the other way
            side = side or self.rng.choice(["left", "right"])
            self.exit_side = side
            if self.doors():                       # by its little door: it walks to a spot on the
                g = self.inset                     # floor on that side, and leaves from there
                bx = g + 12 + self.SIZE * 0.95 if side == "left" else w - g - self.SIZE * 1.95 - 12
                bx = min(max(bx, g + 8), max(g + 8, w - g - self.SIZE - 8))
                self.away_until = time.monotonic() + self.rng.uniform(20, 60)
                self.say(self.rng.choice(["Back in a bit.", "Going out for a stretch.", "I'll be right back."]), 4)
                self.go(bx, h - self.SIZE - 6, "leaving")
                return
            spot = cat_spot(kind, w, h, self.SIZE, self.rng, side=side)
        if spot is None:
            kind, spot = "floor", cat_spot("floor", w, h, self.SIZE, self.rng, inset=self.inset)
        if kind == "outside":
            self.away_until = time.monotonic() + self.rng.uniform(20, 60)
            self.say(self.rng.choice(["Back in a bit.", "Going out for a stretch.", "I'll be right back."]), 4)
        if kind == "peek":
            self.back_at = time.monotonic() + self.rng.uniform(8, 16)
        self.go(*spot, "away" if kind == "outside" else kind)

    # ---------- its little door: out and back in without popping up anywhere ----------
    DOOR_PHASES = (("grow", 0.35), ("open", 0.4), ("walk", 0.8), ("close", 0.4), ("sink", 0.35))

    def door_size(self):
        return round(self.SIZE * 1.3)              # a door a bit taller than Byte (draw_door's is 84/130)

    def doors(self):
        return Gtk.Settings.get_default().get_property("gtk-enable-animations")

    def _door_begin(self, way, bx, side):
        """way "out": a door pops up beside Byte (on `side`, -1 left or 1 right), opens, Byte walks in,
        and it closes and sinks away. way "in": the same the other way round, with Byte walking out to
        bx. The door stands on Byte's floor."""
        d = self.door_size()
        dx = bx + self.SIZE / 2 + side * self.SIZE * 0.75 - d / 2
        floor = self.y + self.SIZE * 125 / 130
        self.door = {"way": way, "x": dx, "y": floor - d * 125 / 130, "t": time.monotonic(), "bx": bx,
                     "cx": dx + d / 2 - self.SIZE / 2}
        self.target, self.path = None, []
        self.facing = side if way == "out" else -side
        if way == "in":
            self.x = self.door["cx"]
        elif self.bubble.get_visible() and not self.asking:
            self.until = time.monotonic()            # its goodbye fades as the door comes up
            self._fade_bubble(self.until + 0.01)
        self.door_area.set_visible(self.visible)
        self._relayout()
        self._ensure_frames()

    def _door_phase(self, now=None):
        """(phase, 0..1) of the door now, or (None, 1) when it's done."""
        t = (now or self.door.get("now") or time.monotonic()) - self.door["t"]
        for name, length in self.DOOR_PHASES:
            if t < length:
                return name, t / length
            t -= length
        return None, 1.0

    def _door_look(self):
        if not self.door:
            return 0.0, 0.0
        phase, f = self._door_phase()
        opened = {"open": f, "walk": 1.0, "close": 1 - f}.get(phase, 0.0)
        grow = {"grow": f, "sink": 1 - f, None: 0.0}.get(phase, 1.0)
        return opened, grow

    def _door_step(self, now):
        """One frame of the door: Byte walks through it. Returns False once it's done."""
        self.door["now"] = now                        # what's drawn this frame follows this time
        phase, f = self._door_phase(now)
        d = self.door
        if phase is None:
            self._door_end()
            return False
        before = phase in ("grow", "open")
        if d["way"] == "out":
            self.x = d["bx"] if before else d["cx"] if phase != "walk" else d["bx"] + (d["cx"] - d["bx"]) * f
        else:
            self.x = d["cx"] if before else d["bx"] if phase != "walk" else d["cx"] + (d["bx"] - d["cx"]) * f
        if phase == "walk":
            self.phase += 0.33
        self._relayout()
        self.door_area.queue_draw()
        return True

    def _door_end(self):
        d, self.door = self.door, None
        self.door_area.set_visible(False)
        if d["way"] == "out":
            self.gone, self.spot = True, "away"
            self.area.set_can_target(False)
        else:
            self.x, self.gone, self.spot = d["bx"], False, "floor"
            self.area.set_can_target(True)
        self._relayout()

    def _door_cancel(self):
        """Something to say while it's on its way out: it stays (or pops back in)."""
        if self.door:
            self.door = None
            self.door_area.set_visible(False)
        self.gone = False
        self.area.set_can_target(True)
        self.spot = "floor"
        self._relayout()

    def _stay_in(self, land=False):
        """On its way out (walking to its door, or going through it): it stays after all. land: it's
        about to stand still (a question, its menu), so a fall ends on the floor at once and it's
        never left hanging in mid-air."""
        if self.spot == "leaving" or (self.door and self.door["way"] == "out"):
            self._door_cancel()
            self.target, self.path = None, []
        if land and self.target and self.speed != CAT_SPEED:
            self.x, self.y = self.target
            self.target, self.path, self.speed = None, [], CAT_SPEED
            self._relayout()

    def come_back(self, side=None):
        """From outside: by its door if there's one (it opens on the far side from where it left, and
        Byte walks out); without animations, or when it went off the edge, appear just past the edge
        across from the one it left by, and walk in (with the see-through border: hop in from beside
        the app, so it's never cut off in mid-air)."""
        w, h = self.size()
        if self.gone or self.door:
            if self.door:
                self.door = None
            gone = getattr(self, "exit_side", None)
            side = side or {"left": "right", "right": "left"}.get(gone) or self.rng.choice(["left", "right"])
            self.away_until = 0.0
            self.y = h - self.SIZE - 6
            if not self.doors():
                self.gone = False
                self.area.set_can_target(True)
                self.x = (self.inset + 12) if side == "left" else (w - self.inset - self.SIZE - 12)
                self.spot = "floor"
                self._relayout()
                return
            g = self.inset
            bx = g + 12 + self.SIZE * 0.95 if side == "left" else w - g - self.SIZE * 1.95 - 12
            bx = min(max(bx, g + 8), max(g + 8, w - g - self.SIZE - 8))
            self.spot = "arriving"
            self._door_begin("in", bx, -1 if side == "left" else 1)
            return
        w, h = self.size()
        gone = getattr(self, "exit_side", None)
        side = side or {"left": "right", "right": "left"}.get(gone) or self.rng.choice(["left", "right"])
        spot = cat_spot("beside", w, h, self.SIZE, self.rng, side=side, inset=self.inset)
        self.x, self.y = spot or cat_spot("outside", w, h, self.SIZE, self.rng, side=side)
        if spot:
            self.play("hop", 0.7)
        self.away_until = 0.0
        self._relayout()
        self.go(*cat_spot("floor", w, h, self.SIZE, self.rng, inset=self.inset), "floor")

    def visit(self, widget):
        """Go and sit beside a row (in the margin when there's room, else on the floor below it)."""
        if not self.visible or widget is None or self.stay or self.door:
            return
        if self.asking or self.held or self.menu_open:   # it stays put for its question, its menu, your hand
            return
        ok, b = widget.compute_bounds(self.overlay)
        if not ok:
            return
        w, h = self.size()
        if self.spot == "away":
            self.come_back()
            if self.door:   # it's coming in by its door: that's the move (walking now would leave it behind)
                return
        lx, g = b.get_x(), self.inset
        y = min(max(b.get_y() + b.get_height() / 2 - self.SIZE / 2, 6), h - self.SIZE - 6)
        if lx - g >= self.SIZE + 8:
            self.go(g + (lx - g - self.SIZE) / 2, y, "row")
        else:
            self.go(min(max(lx + 8, g + 8), w - g - self.SIZE - 8), h - self.SIZE - 6, "row")
        self.back_at = time.monotonic() + 15

    def on_scroll(self):
        if self.spot == "row" and not (self.asking or self.held or self.menu_open):
            self.wander("floor")                     # the row moved away under it

    def _on_drag(self, gesture, dx, dy):
        if not self.held:
            if math.hypot(dx, dy) < 6:                # a click, not a drag (yet)
                return
            self.dragged = True
            self.pick_up()
        # GTK measures the offset in the cat's own coordinates, and the cat moves with the pointer: so
        # the pointer is at (where the cat was last placed + offset + where it was grabbed)
        ax, ay = self.placed_at
        self.drag_to(ax + dx, ay + dy)

    def pick_up(self):
        """Lifted by the pointer: it stops what it's doing, dangles and says so."""
        self.close_question()
        if self.door or self.gone:                    # at its door: it stays here instead
            self._door_cancel()
        self.held, self.target, self.path = True, None, []
        self.spot = "held"
        self.say(self.rng.choice(["Wheee!", "Whoa, up we go!", "Hehe, careful!", "Ooh! Where to?"]), 3)
        if self.on_lift:
            self.on_lift()
        self._ensure_frames()

    def drag_to(self, x, y):
        w, h = self.size()                            # it can hang a little over the edges, not vanish
        if self.inset:                                # the window's real edge is invisible: stay whole
            self.x = min(max(x, 0), w - self.SIZE)
        else:
            self.x = min(max(x, -self.SIZE * 0.6), w - self.SIZE * 0.4)
        self.y = min(max(y, -self.SIZE * 0.2), h - self.SIZE - 6)
        self._relayout()

    def drop(self):
        """Let go: in a margin beside the list it sits there, at the app's edge it hangs and peeks
        there, outside the app (in the see-through border) or anywhere else it drops quickly to the
        floor. Then it stays a while before wandering."""
        self.held = False
        w, h = self.size()
        floor = h - self.SIZE - 6
        mid = self.x + self.SIZE / 2
        box = self.list_box()
        now = time.monotonic()
        self.next_move = now + 40
        g = self.inset
        if g and (mid < g or mid > w - g):            # out beside the app: down to the floor out there
            self.speed = CAT_SPEED * 2.6
            self.spot, self.path, self.target = "beside", [], (self.x, floor)
            if self.y < floor - 4:
                self.play("hop", 0.7)
        elif self.x < g - self.SIZE * 0.25 or self.x > w - g - self.SIZE * 0.75:
            self.spot, self.back_at = "peek", now + 40
        elif self.y < floor - 4 and box and (mid < box[0] or mid > box[0] + box[2]):
            self.spot, self.back_at = "margin", now + 40
        elif self.y < floor - 4:
            self.speed = CAT_SPEED * 2.6              # a quick drop to the floor
            self.spot, self.path, self.target = "floor", [], (self.x, floor)
            self.play("hop", 0.7)
        else:
            self.spot = "floor"
        self._ensure_frames()
        self._relayout()

    def passthrough(self, on):
        """While a row is dragged, the cat mustn't catch the drop."""
        self.area.set_can_target(not on and not self.gone)

    def _menu(self, x, y):
        self._cancel_scoot()
        if self.on_menu and not self.held:
            self._stay_in(land=True)
            self.on_menu(x, y)

    def _arm_scoot(self):
        self._cancel_scoot()
        if not (self.asking or self.menu_open):                           # not while it's asking you something
            self.scoot_timer = GLib.timeout_add(1200, self._scoot)

    def _cancel_scoot(self):
        if self.scoot_timer:
            GLib.source_remove(self.scoot_timer)
            self.scoot_timer = 0

    def _set_box(self, box):
        """The bubble is now at `box`: True if that's news. It may have left a pointer that kept still (or
        come under it), so look again, once the layout that's going on is done."""
        if box == self.bubble_box:
            return False
        self.bubble_box = box
        GLib.idle_add(lambda: self._step_aside() and False)
        return True

    def _step_aside(self):
        """Point at its bubble and it goes nearly see-through, so you can read the row under it (clicks go
        through anyway). Not a question's: that one has buttons."""
        x, y, w, h = self.bubble_box or (0, 0, 0, 0)
        over = self.pointer_at and not self.asking and x <= self.pointer_at[0] < x + w and y <= self.pointer_at[1] < y + h
        (self.bubble.add_css_class if over else self.bubble.remove_css_class)("aside")

    def look_at(self, pointer):
        """The pointer moved to `pointer` on the stage (None: it left the window): the eyes turn to it."""
        self.pointer_at = pointer
        self._step_aside()
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            gaze = self.gaze_target()
            if gaze != self.gaze:
                self.gaze = gaze
                self.area.queue_draw()
        elif self._turning():
            self._ensure_frames()

    def gaze_target(self):
        """Where the eyes want to look: at the pointer, else inward while peeking, else ahead."""
        if self.pointer_at is not None:
            return cat_gaze((self.x, self.y), self.SIZE, self.pointer_at)
        if self.spot == "peek" and not self.target:
            return (0.8 if self.x < self.size()[0] / 2 else -0.8, 0.0)
        return (0.0, 0.0)

    def _turning(self):
        t = self.gaze_target()
        return abs(t[0] - self.gaze[0]) + abs(t[1] - self.gaze[1]) > 0.02

    def _note_pointer(self, x):
        self.pointer_x = self.x + x

    def _scoot(self):
        """The pointer rested on it without a click: it makes room, on the far side of the pointer and
        all the way clear of it."""
        self.scoot_timer = 0
        w, _h = self.size()
        px = self.pointer_x if self.pointer_x is not None else self.x + self.SIZE / 2
        self.wander("floor", side="right" if px < w / 2 else "left", avoid=px)
        return False

    # ---------- what it says ----------
    def say(self, text, hold=12, typed=False):
        """Say something now; the bubble pops up, stays for `hold` seconds, then fades out. typed=True
        types it out letter by letter (the bubble keeps its full size: the rest is drawn invisible)."""
        if self.asking:                  # a question is up: don't wipe it (the move still plays)
            return
        self._set_text(text, typed)
        self.area.set_tooltip_text(f"{text}\n\n{self.tip_base}" if hasattr(self, "tip_base") else text)
        self.until = time.monotonic() + hold
        self.emote = emote_for(text)                  # a little balloon over its head as it starts
        self.play("emote", 2.4)
        self._pop()

    def _set_text(self, text, typed):
        """Show `text`; typed=True types it out with the cat's mouth moving (lip sync). The bubble is
        measured for the whole sentence first and keeps that size, so nothing jumps while it types."""
        self.text = text
        if self.typing:
            GLib.source_remove(self.typing)
            self.typing = 0
        self.label.set_size_request(-1, -1)
        self.label.set_label(text)
        self.talk = False
        if not typed or not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            return
        _min, nat = self.label.get_preferred_size()
        self.label.set_size_request(nat.width, nat.height)
        shown, ticks = [0], [0]

        def step():
            shown[0] = min(len(text), shown[0] + 2)
            ticks[0] += 1
            self.label.set_label(text[:shown[0]])
            if ticks[0] % 3 == 0:                     # the mouth opens and closes, about 11 times a second
                self.talk = not self.talk
            self.area.queue_draw()
            if shown[0] < len(text):
                return True
            self.typing = 0
            self.talk = False
            self.area.queue_draw()
            return False
        step()
        self.typing = GLib.timeout_add(30, step)

    def _pop(self):
        """Show the bubble with a little bounce."""
        if not self.bubble.get_visible():             # a fresh bubble: placed by Byte, not where the
            self.bubble_box = None                    # last one was (it may have walked off since)
        self.bubble.remove_css_class("faded")
        self.bubble.set_visible(self.visible)
        self.bubble.remove_css_class("pop")
        if Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self.bubble.add_css_class("pop")
            GLib.timeout_add(400, lambda: self.bubble.remove_css_class("pop") and False)
        self._relayout()

    def ask(self, text, choices, hold=25):
        """A question with buttons: choices = [(label, callback or None)]. While it's up the bubble takes
        clicks, and the cat stays put and keeps quiet. A button, the × or `hold` seconds close it."""
        self.close_question()
        if self.spot == "away":
            self.come_back()
        self._stay_in(land=True)
        self._set_text(text, True)
        for label, cb in choices:
            b = Gtk.Button(label=label, css_classes=["pill", "small"] + (["suggested-action"] if cb and not
                                                                          self.choices.get_first_child() else []),
                           tooltip_text=label)
            b.connect("clicked", lambda _b, cb=cb: (self.close_question(), cb and cb()))
            self.choices.append(b)
        self.asking = True
        self._step_aside()                            # (a question is never see-through)
        self.choices.set_visible(True)
        self.close_btn.set_visible(True)
        self.bubble.set_can_target(True)
        self.target, self.path = None, []           # it stays where it is while you read
        self.until = time.monotonic() + hold
        self._pop()
        self._relayout()

    def close_question(self):
        if not self.asking:
            return
        self.asking = False
        self._step_aside()                            # (the pointer may be on it: it's a plain bubble again)
        child = self.choices.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self.choices.remove(child)
            child = nxt
        self.choices.set_visible(False)
        self.close_btn.set_visible(False)
        self.bubble.set_can_target(False)
        self.until = time.monotonic() + 1.5
        self._relayout()

    def next_line(self):
        kinds = ["word", "joke", "tip", "greeting"]
        kind = kinds[self.turn % len(kinds)]
        self.turn += 1
        self.next_talk = time.monotonic() + 45
        self.say(cat_line(kind, self.now(), self.turn), 10)

    def set_badge_count(self, n):
        self.tip_base = (f"Byte, the launcher's buddy. 🏅 {n}/{len(BADGES)} badges. Click to say hi, "
                         "right-click for more.")
        self.area.set_tooltip_text(self.tip_base)

    # ---------- moving ----------
    def asleep(self):
        """At night (23:00 to 6:00) and during a nap; "Wake up" keeps it up a while."""
        now = time.monotonic()
        if now < self.nap_until:
            return True
        if now < self.awake_until:
            return False
        h = self.now().hour
        return h >= 23 or h < 6

    def _rest_kind(self):
        """How it rests asleep, picked each time: on its back, snoring ("sprite"), or curled up on
        its tummy ("belly"), from Byte's drawings; without them, melted flat or on its side."""
        if outfit() != "plain" and art("byte-16"):  # an outfit: only its tummy drawing
            return "belly"
        if all(sleep_frame(n) for n in range(1, 9)) and art("byte-15") and art("byte-16"):
            return self.rng.choice(["sprite", "belly"])
        return self.rng.choice(["melt", "lie"])

    def nap(self, minutes=20):
        self.close_question()
        self.nap_until, self.awake_until = time.monotonic() + minutes * 60, 0.0   # (after its walk, if any)
        if not self.was_asleep:
            self.rest, self.slept_at, self.was_asleep = self._rest_kind(), time.monotonic(), True
        self.say(self.rng.choice(["A little nap, then. Wake me any time.", "Zzz… Just resting my eyes.",
                                  "Nap time. Right-click me to wake me up."]), 5)
        self.area.queue_draw()

    def wake(self):
        """From a nap, or at night for the next half hour."""
        self.nap_until = 0.0
        h = self.now().hour
        if h >= 23 or h < 6:                          # at night: up for half an hour
            self.awake_until = time.monotonic() + 30 * 60
        self.was_asleep = False                       # (no second stretch from the idle check)
        self.react("stretch", self.rng.choice(["I'm up! What did I miss?", "Morning! Or whatever time it is.",
                                               "Awake and ready."]), 5)

    def play(self, kind, length):
        """Start one of the small moves: blink, wink, hop, wave, tail, ear, look, nod."""
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            return
        self.anims.append((time.monotonic(), length, kind))
        self._ensure_frames()

    def _ensure_frames(self):
        if self.visible and not any(t[0] == "frame" for t in self.timers):
            self.last_frame = time.monotonic()
            self.timers.append(("frame", GLib.timeout_add(33, self._frame)))

    def _ensure_snore(self):
        """A slow redraw while it sleeps on its back, so it snores (stops when it wakes or hides)."""
        if self.visible and not any(t[0] == "snore" for t in self.timers):
            self.timers.append(("snore", GLib.timeout_add(250, self._snore)))

    def _snore(self):
        anim = Gtk.Settings.get_default().get_property("gtk-enable-animations")
        if self.visible and anim and self.rest in ("sprite", "belly") and self.asleep():
            self.area.queue_draw()
            return True
        self.timers = [t for t in self.timers if t[0] != "snore"]
        return False

    def _frame(self):
        now = time.monotonic()
        dt, self.last_frame = min(0.1, now - self.last_frame), now
        self.anims = [a for a in self.anims if now - a[0] < a[1]]
        door = self.door is not None and self._door_step(now)
        if self.target:
            self.x, self.y, arrived = cat_step((self.x, self.y), self.target, dt, self.speed)
            self.phase += dt * 11
            if arrived:
                self._next_leg()
                if not self.target:
                    self.speed = CAT_SPEED
                    if self.spot == "leaving":         # at the spot it leaves from: out by the door
                        side = -1 if getattr(self, "exit_side", "left") == "left" else 1
                        self._door_begin("out", self.x, side)
            self._relayout()
        if self._turning():                            # the eyes turn smoothly, then the timer can stop
            t, k = self.gaze_target(), min(1.0, dt * 12)
            self.gaze = (self.gaze[0] + (t[0] - self.gaze[0]) * k, self.gaze[1] + (t[1] - self.gaze[1]) * k)
            turning = self._turning()
            if not turning:
                self.gaze = t
        else:
            turning = False
        self.area.queue_draw()
        if self.anims or self.target or self.held or turning or door or self.door:
            return True
        self.timers = [t for t in self.timers if t[0] != "frame"]
        return False

    def _pose_now(self):
        p = dict(self.pose)
        p["facing"] = self.facing
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            self.gaze = self.gaze_target()             # no frames to turn them: look there at once
        p["look"], p["look_y"] = self.gaze             # toward the pointer (walking looks ahead instead)
        now_s, look = time.monotonic(), self.gaze[0]  # the drawings' eyes turn only now and then: out past
        want = (1 if look > 0.55 else -1 if look < -0.55 else 0) if not self.look_side \
            else (0 if abs(look) < 0.25 else self.look_side if look * self.look_side > 0 else -self.look_side)
        if want != self.look_side and now_s - self.look_since > 0.9:   # 0.55 to turn, back under 0.25 to
            self.look_side, self.look_since = want, now_s                # look ahead, and never twice a second
        p["look_side"] = self.look_side
        p["talking"] = bool(self.typing)
        p["t"] = time.monotonic()
        p["scarf_sway"] = Gtk.Settings.get_default().get_property("gtk-enable-animations")   # the scarf's tails
        p["sleep"] = self.asleep() and not self.target and (
            not self.anims if self.rest not in ("sprite", "belly")   # (from the drawings it stays down while
            else not any(a[2] == "stretch" for a in self.anims))     # it talks or blinks; only waking gets it up)
        if p["sleep"]:                                # resting: it settles down over a moment
            anim = Gtk.Settings.get_default().get_property("gtk-enable-animations")
            if self.rest in ("sprite", "belly"):      # Byte's drawings: on its back, snoring, or
                s = time.monotonic() - self.slept_at     # on its tummy, breathing (z z z every other breath)
                p["sprite"] = (f"byte-sleep-{snore_frame(s, anim)}" if self.rest == "sprite"
                               else "byte-16" if not anim or int(s / 1.8) % 2 == 0 else "byte-15")
                if anim:
                    self._ensure_snore()
            else:
                p[self.rest] = min(1.0, (time.monotonic() - self.slept_at) / 0.8) if anim else 1.0
                if p[self.rest] < 1:
                    self._ensure_frames()
        p["step"] = self.phase if self.target and self.speed == CAT_SPEED else None   # walking, not falling
        if self.gone:
            p["alpha"] = 0.0
        if self.door:                                 # walking through its door: fading and shrinking
            phase, f = self._door_phase()
            inside = {"walk": f, "close": 1.0, "sink": 1.0, None: 1.0}.get(phase, 0.0)
            if self.door["way"] == "in":
                inside = {"walk": 1 - f, "close": 0.0, "sink": 0.0, None: 0.0}.get(phase, 1.0)
            p["shade"] = inside                        # going dark like a shadow, then gone
            p["alpha"], p["shrink"] = 1 - max(0.0, (inside - 0.55) / 0.45), 0.08 * inside
            if phase == "walk":
                p["step"] = self.phase
        if not p["sleep"] and self.now().hour == 22:   # the hour before its nap: drowsy, content
            p["eyes"], p["blush"] = "sleepy", 0.7
        if self.typing:                                # talking: lip sync with the typing
            p["mouth"] = "meow" if getattr(self, "talk", False) else "w"
        if self.held:                                  # carried: wide eyes, perked ears, a swinging tail
            p.update(eyes="wide", mouth="o", ears=1.0, squash=-0.35, blush=0.8, look=0.0, look_y=0.0, held=True,
                     tail=math.sin(time.monotonic() * 7) * 0.9)
            return p
        if self.spot == "peek" and not self.target:   # peeking in from the edge faces inward (and looks
            w, _h = self.size()                        # that way too, unless the pointer is about)
            p["facing"] = 1 if self.x < w / 2 else -1
        now = time.monotonic()
        for start, length, kind in self.anims:
            f = min(1.0, (now - start) / length)
            bump = math.sin(math.pi * f)               # 0 → 1 → 0
            if kind == "blink":
                p["blink_l"] = p["blink_r"] = bump
            elif kind == "wink":
                p["blink_r"] = min(1.0, bump * 1.6); p["mouth"] = "smile"
            elif kind == "hop":
                p["hop"], p["squash"] = hop_curve(f); p["mouth"] = "smile"; p["blush"] = True
                p["eyes"] = "happy"; p["ears"] = 0.6
            elif kind == "badge":                      # a badge: super excited, with sparkles all around
                p["hop"], p["squash"] = hop_curve(f); p["eyes"] = "star"; p["mouth"] = "smile"
                p["blush"] = 1.0; p["ears"] = 1.0; p["sparkle"] = True
            elif kind == "tada":                       # ta-da: arms up, super happy, a little hop
                p["tada"] = True; p["hop"] = 0.5 * bump; p["squash"] = -0.2 * bump; p["eyes"] = "happy"
                p["sway"] = tada_sway(f)
                p["blush"] = 1.0; p["sparkle"] = f < 0.8
            elif kind == "angry":                      # hmph: a frown, arms down, a little shake
                p["eyes"] = "angry"; p["blush"] = 0.0; p["tilt"] = 0.05 * math.sin(f * 6 * math.pi)
            elif kind == "wave":
                p["paw"] = min(1.0, bump * 1.5); p["tail"] = math.sin(f * 4 * math.pi) * 0.3
                p["mouth"] = "smile"; p["eyes"] = "happy"
            elif kind == "tail":
                p["tail"] = math.sin(f * 2 * math.pi)
            elif kind == "ear":
                p["ear"] = bump
            elif kind == "look":
                p["look"] = math.sin(f * 2 * math.pi)
            elif kind == "nod":
                p["hop"] = -0.25 * bump; p["blink_l"] = p["blink_r"] = 0.5 * bump
            elif kind == "wobble":                     # poked: it wobbles on its feet and settles
                p["tilt"] = 0.28 * math.sin(f * 5 * math.pi) * (1 - f); p["squash"] = 0.4 * bump
                p["eyes"] = "wide"; p["mouth"] = "o"; p["ears"] = 1.0
            elif kind == "meow":                       # meowing: the mouth open while the sound plays
                p["mouth"] = "meow" if f < 0.85 else "w"; p["eyes"] = "happy"; p["ears"] = 0.8
            elif kind == "love":                       # being petted: heart eyes and a happy blush
                p["eyes"] = "love"; p["mouth"] = "smile"; p["blush"] = True; p["tail"] = math.sin(f * 6 * math.pi) * 0.6
            elif kind == "surprise":                   # something went wrong: scared, hands up
                p["mouth"] = "o"; p["eyes"] = "scared"; p["squash"] = 0.15 * bump
            elif kind == "stretch":                    # a big stretch, eyes shut, then a happy look
                p["reach"] = math.sin(math.pi * min(1.0, f / 0.8))
                if f < 0.75:
                    p["blink_l"] = p["blink_r"] = 1.0
                else:
                    p["eyes"] = "happy"; p["blush"] = 0.6
            elif kind == "scratch":                    # a hand rubbing the side of its head
                p["scratch"] = 1.0 if 0.08 < f < 0.92 else 0.0; p["blink_l"] = 1.0; p["blush"] = 0.6
            elif kind == "snuggle":                    # something it likes: leaning in, hugging itself
                p["snuggle"] = bump; p["eyes"] = "happy"; p["blush"] = 0.8
            elif kind == "sky":                        # looking up at the sky a while
                p["sky"] = max(0.01, bump)
            elif kind == "kick":                       # kicking a pebble
                p["kick"] = max(0.01, f)
            elif kind == "nervous":                    # nervous: glancing about, a sweat drop
                p["nervous"] = max(0.01, f); p["emote"], p["emote_f"], p["emote_len"] = "sweat", f, length
            elif kind == "emote":                      # its balloon, while it says something
                if not p.get("emote"):
                    p["emote"], p["emote_f"] = self.emote, f
        if any(a[2] == "look" for a in self.anims):    # a look reaction turns the drawing's eyes too
            p["look_side"] = 0 if abs(p["look"]) <= 0.35 else (1 if p["look"] > 0 else -1)
        return p

    def _idle(self):
        """Once a second: maybe blink or do something small, wander now and then, talk now and then,
        and let the bubble fade when its time is up."""
        now = time.monotonic()
        w, h = self.size()
        if self.held or self.menu_open or self.door:  # carried, its menu open, or at its door: stay put
            self._fade_bubble(now)
            return True
        if self.gone and self.spot != "away":         # out, whatever it was told meanwhile: it comes back
            self.spot = "away"
        asleep = self.asleep()
        if asleep and not self.was_asleep:            # falling asleep: it rests one of two ways
            self.rest, self.slept_at = self._rest_kind(), now
        elif self.was_asleep and not asleep and not self.gone:
            self.play("stretch", 1.8)                 # waking up: a big stretch
        self.was_asleep = asleep
        self.queued = [q for q in self.queued if q[3] is None or now < q[3]]   # (old news isn't said late)
        if self.asking:                               # a question is up: stay put and quiet
            if now > self.until:
                self.close_question()
            else:
                if not self.asleep() and self.rng.random() < 0.22:
                    self.play("blink", 0.18)
                return True
        if self.queued and now >= self.keep_until:    # what it couldn't say during a question (a badge,
            q = self.queued.pop(0)                    # a tip), or a second badge: one at a time
            self.react(*q[:3], keep=True)
            self.next_talk = max(self.next_talk, now + q[2])   # (its own chatter doesn't talk over it)
        if self.spot != "away" and not self.target and (self.x > w - self.SIZE * 0.4 or self.y > h - self.SIZE + 2) \
                and self.spot != "peek":
            self.wander("floor")                      # the window got smaller: back inside
        elif self.spot == "floor" and not self.target and abs(self.y - (h - self.SIZE - 6)) > 2:
            g = self.inset                            # it got bigger
            self.go(min(max(self.x, g + 8), max(g + 8, w - g - self.SIZE - 8)), h - self.SIZE - 6, "floor")
        elif self.spot == "beside" and not self.target and not self.in_border():
            self.wander("beside", "left" if self.x < w / 2 else "right")   # resized, or no border now
        if self.spot == "away":
            if now > self.away_until:
                self.come_back()
                self.say(self.rng.choice(["Back! I saw a bird.", "I'm back. Did I miss anything?",
                                          "Back from my walk. All quiet?"]), 6)
        elif not self.asleep() and not self.target:
            r = self.rng.random()
            if r < 0.22:
                self.play("blink", 0.18)
            elif r < 0.25:
                self.play(self.rng.choice(["tail", "ear", "look", "wink"]), 1.0)
            elif r < 0.256:
                self.play("stretch", 1.8)
            elif r < 0.266:
                self.play("scratch", 1.6)
            elif r < 0.276:
                self.play("sky", 3.0)                 # looks up at the sky a while
            elif r < 0.284:
                self.play("kick", 1.6)                # kicks a pebble
            elif r < 0.29:
                self.play("nervous", 2.0)             # gets a bit nervous
            talking = self.bubble.get_visible()      # until it has faded out completely
            if talking:                               # it waits until it's done talking: walking text
                pass                                  # is hard to read
            elif self.stay:                           # "Stay here": no wandering off on its own
                pass
            elif self.spot in ("row", "peek") and now > self.back_at:
                self.wander("floor")
            elif now > self.next_move:
                self.next_move = now + self.rng.uniform(25, 60)
                self.wander()
        self._fade_bubble(now)
        if now > self.next_talk and self.spot != "away":
            self.next_line()
        self.area.queue_draw()
        return True

    def _fade_bubble(self, now):
        """Once its time is up, the bubble fades out."""
        if now > self.until and self.bubble.get_visible() and not self.bubble.has_css_class("faded"):
            self.bubble.add_css_class("faded")
            GLib.timeout_add(450, lambda: (now > self.until and self.bubble.set_visible(False)) and False)

    def start(self):
        if not any(t[0] == "idle" for t in self.timers):
            self.timers.append(("idle", GLib.timeout_add(1000, self._idle)))
        if self.asleep() and not self.was_asleep:     # shown at night: resting from the first frame (the
            self.rest, self.slept_at, self.was_asleep = self._rest_kind(), time.monotonic(), True   # idle check is a second away)
        if self.target:                               # it was sent somewhere while hidden
            self._ensure_frames()

    def settle(self):
        """The app's edges moved (the see-through border came or went): from a spot that only made
        sense for the old edges, go back to the floor (put it there at once while hidden)."""
        w, h = self.size()
        mid, g = self.x + self.SIZE / 2, self.inset
        if self.gone or self.door:                    # out by its door (or at it): it comes back by one
            return
        if self.held or self.asking or not (self.spot in ("beside", "peek", "away") or mid < g or mid > w - g):
            return
        if self.visible:
            self.wander("floor")
        else:
            self.x, self.y = cat_spot("floor", w, h, self.SIZE, self.rng, inset=g)
            self.spot, self.target, self.path, self.away_until = "floor", None, [], 0.0

    def stop(self):
        if self.door:                                 # hidden mid-door: as if it had finished
            self._door_end()
        for _name, tid in self.timers:
            GLib.source_remove(tid)
        self.timers = []
        self.anims = []
        self.target = None
        self.path = []
        self.queued = []
        self._cancel_scoot()

    def get_visible(self):
        return self.visible

    def set_visible(self, on):
        self.visible = on
        self.area.set_visible(on)
        self.door_area.set_visible(on and self.door is not None)
        self.bubble.set_visible(on and time.monotonic() < self.until)
        if not on:
            self.stop()

    def react(self, move, text, hold=8, keep=False):
        """Say `text` with a little move. From outside it comes back first, so nothing is missed.
        keep=True for a line that's said once ever (a badge, a tip), or a number of seconds for one
        that matters only for that long (an agent is done): while a question is up, or another kept
        line has only just appeared, it waits its turn (`queued`, said from `_idle`) instead of being lost."""
        now = time.monotonic()
        if keep and self.visible and (self.asking or now < self.keep_until):
            self.queued.append((move, text, hold, None if keep is True else now + keep))
            while len(self.queued) > 4:               # too many: the ones that go stale go first, and a
                old = next((q for q in self.queued if q[3] is not None), None)   # line said only once
                if old is None and len(self.queued) <= 12:                       # (a badge) is kept
                    break
                self.queued.remove(old or self.queued[0])
            return
        if keep:
            self.keep_until = now + min(hold, 4)
        if self.spot == "away":
            self.come_back()
        else:
            self._stay_in()                           # on its way out: it stays to say it
        self.say(text, hold)
        self.play(move, {"blink": 0.18, "hop": 0.7, "wave": 1.1, "nod": 0.5, "badge": 1.4, "tada": 1.6,
                         "angry": 1.6, "surprise": 1.2, "stretch": 1.8, "scratch": 1.6,
                         "snuggle": 2.0}.get(move, 0.8))


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME, default_width=APP_WIDTH, default_height=680)
        self.sessions = load_sessions()
        if favorites_first(self.sessions) != self.sessions:   # starred entries live at the top
            self.sessions = favorites_first(self.sessions)
            save_sessions(self.sessions)
        self.mode = load_mode()
        settings = load_settings()
        self.sounds_on = settings.get("sounds", True) is not False
        self.tips_on = settings.get("tips", True) is not False
        self.cat_on = settings.get("cat", True) is not False and HAVE_CAIRO
        self.watch_on = settings.get("watch", True) is not False
        self.outside_on = settings.get("outside", False) is True   # off unless turned on: the desktop
        # draws its focus outline around the whole window, see-through border included
        self._gutter = 0             # the see-through border Byte can step out into (0 = none)
        self._region_set = False     # we gave the window its own input region
        self._grip_cursor = None     # the resize cursor shown over a grip beside the card
        self._region_rects = None    # ... made of these
        self._watch_prev = None      # the last kitty snapshot (None until kitty answers)
        self._watch_busy = False     # a `kitty @ ls` is running in the worker thread
        self._open_tags = set()      # the saved sessions running in the launcher's kitty window
        self._watch_skip = 0         # ticks to skip after kitty didn't answer (back off)
        self._watch_said = 0.0       # when Byte last commented on the terminal
        self._pending_sound = None   # (name, timer) of the one extra sound an action may add
        self.checked = set()
        self.play_btns = []
        self.groups = []
        self._quiet = False      # True while ticks are put back after a rebuild (no tips then)
        self._drag_from = None   # index of the row being dragged
        self._scroll_tick = 0    # timer that scrolls the list while a drag is near its top or bottom
        self._scroll_speed = 0
        self.toasts = Adw.ToastOverlay()

        # Window actions (menus and buttons use these)
        mode_act = Gio.SimpleAction.new_stateful("mode", GLib.VariantType.new("s"), GLib.Variant("s", self.mode))
        mode_act.connect("change-state", self._mode_changed)
        self.add_action(mode_act)
        for name, cb in (("edit", lambda i: self._edit(i)), ("move-up", lambda i: self._move(i, -1)),
                         ("move-down", lambda i: self._move(i, 1)), ("remove", lambda i: self._remove(i)),
                         ("launch", lambda i: self._launch(i)),
                         ("star", lambda i: self._set_star(self.sessions[i]))):
            a = Gio.SimpleAction.new(name, GLib.VariantType.new("i"))
            a.connect("activate", lambda _a, v, cb=cb: cb(v.get_int32()))
            self.add_action(a)
        self.favs_act = Gio.SimpleAction.new("open-favs", None)
        self.favs_act.connect("activate", lambda *_: self._open_many(favorites=True))
        self.add_action(self.favs_act)
        for name, on in (("sounds", self.sounds_on), ("tips", self.tips_on), ("cat", self.cat_on),
                         ("watch", self.watch_on), ("outside", self.outside_on)):
            a = Gio.SimpleAction.new_stateful(name, None, GLib.Variant("b", on))
            a.connect("change-state", self._switch_changed)
            self.add_action(a)
        badges = Gio.SimpleAction.new("badges", None)
        badges.connect("activate", lambda *_: self._show_badges())
        self.add_action(badges)
        for name, cb in (("byte-tip", lambda: self._byte_says("tip")), ("byte-joke", lambda: self._byte_says("joke")),
                         ("byte-nap", lambda: self.cat.nap()), ("byte-wake", lambda: self.cat.wake()),
                         ("byte-hide", self._hide_byte)):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_a, cb=cb: cb())
            self.add_action(a)
        set_outfit(settings.get("outfit", "plain"))
        dress = Gio.SimpleAction.new_stateful("outfit", GLib.VariantType.new("s"), GLib.Variant("s", outfit()))
        dress.connect("change-state", self._outfit_changed)
        self.add_action(dress)
        stay = Gio.SimpleAction.new_stateful("byte-stay", None, GLib.Variant("b", settings.get("cat_stay") is True))
        stay.connect("change-state", self._stay_changed)
        self.add_action(stay)
        again = Gio.SimpleAction.new("tips-again", None)
        again.connect("activate", lambda *_: (save_setting("tips_seen", []),
                                              self._toast("Tips will show again, each once")))
        self.add_action(again)

        tv = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.compact = False   # a narrow window: Add and Folder… show only their icons (`_fit_header`)
        add = Gtk.Button(child=Adw.ButtonContent(icon_name="list-add-symbolic", label="Add"),
                         tooltip_text="Add a terminal to the list: an agent session, a folder, or a command")
        add.connect("clicked", lambda *_: self._edit(None))
        header.pack_start(add)
        quick = Gtk.Button(child=Adw.ButtonContent(icon_name="folder-open-symbolic", label="Folder…"),
                           tooltip_text="Open a terminal in any folder right now, without adding it to the list")
        quick.connect("clicked", self._open_folder)
        header.pack_start(quick)
        self.header_labels = [(add.get_child(), "Add"), (quick.get_child(), "Folder…")]
        self.title = Adw.WindowTitle(title=APP_NAME)
        header.set_title_widget(self.title)

        menu = Gio.Menu()
        section = Gio.Menu()
        for key, label, _help in MODE_ROWS:
            section.append(label, f"win.mode::{key}")
        menu.append_section("Open in", section)
        favs = Gio.Menu()
        favs.append("Open favorites", "win.open-favs")
        menu.append_section(None, favs)
        primary = Gio.Menu()
        primary.append("Sounds", "win.sounds")
        primary.append("Tips", "win.tips")
        primary.append("Show tips again", "win.tips-again")
        cat_menu = Gio.Menu()
        cat_menu.append("Byte", "win.cat")
        cat_menu.append("Byte watches my kitty tabs", "win.watch")
        cat_menu.append("Byte can leave the window", "win.outside")
        dress = Gio.Menu()
        for key, label in OUTFITS.items():
            dress.append(label, f"win.outfit::{key}")
        cat_menu.append_submenu("Byte's outfit", dress)
        cat_menu.append("Badges…", "win.badges")
        primary.append_section(None, cat_menu)
        header.pack_end(quiet_tip(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=primary,
                                                 tooltip_text="Sounds, tips, Byte and your badges")))
        self.open_btn = Adw.SplitButton(menu_model=menu, css_classes=["suggested-action"],
                                        dropdown_tooltip="Choose where terminals open, or open your favorites")
        self.open_btn.connect("clicked", lambda *_: self._open_many())
        quiet_tip(self.open_btn)
        header.pack_end(self.open_btn)
        tv.add_top_bar(header)
        self.banner = Adw.Banner(button_label="Got it", revealed=False, use_markup=False)   # a file that couldn't be read
        self.banner.connect("button-clicked", lambda b: b.set_revealed(False))
        tv.add_top_bar(self.banner)
        # The search box stays above the list while it scrolls. It only hides rows: the list, the ticks
        # and the row numbers stay as they are.
        self.query = ""
        self.search = Gtk.SearchEntry(placeholder_text="Search your terminals", hexpand=True, search_delay=80,
                                      tooltip_text="Find a terminal by name, folder, type or command (Ctrl+F). "
                                                   "Enter opens it when only one is left; Escape clears.")
        self.search.connect("search-changed", lambda *_: self._filter())
        self.search.connect("activate", self._search_enter)
        self.search.connect("stop-search", lambda *_: self._clear_search())
        self.search_bar = Adw.Clamp(child=self.search, maximum_size=576, margin_start=12, margin_end=12,
                                    margin_top=6, margin_bottom=6)
        tv.add_top_bar(self.search_bar)
        # The app is drawn on a card; around it the window can have a see-through border that Byte steps
        # out into (☰ → Byte can leave the window). Clicks on the empty border go to what's behind.
        self.card = Gtk.Box(css_classes=["tl-card"], overflow=Gtk.Overflow.HIDDEN)
        tv.set_hexpand(True)
        self.card.append(tv)
        self.stage = Gtk.Overlay(css_classes=["tl-stage"])   # Byte walks on this, over the app and under the toasts
        self.stage.set_child(self.card)
        self.cat = Cat(self.stage, self._pet)
        self.cat.list_box = self._list_box
        self.cat.on_moved = self._update_input_region
        self.cat.on_lift = lambda: self._sound("curious")
        self.cat.on_menu = self._byte_menu
        self.cat.stay = settings.get("cat_stay") is True
        self.cat.set_badge_count(len(self._badges()))
        self.cat.set_visible(self.cat_on)
        if self.cat_on:
            self.cat.start()
        self._watch_timer = 0 if DRY_RUN else GLib.timeout_add_seconds(2, self._watch_tick)
        self.connect("close-request", lambda *_: (self.cat.stop(), self._watch_timer and
                                                  GLib.source_remove(self._watch_timer)) and False)
        if self.mode not in self._modes_used():       # for the Explorer badge
            self._set_stat("modes", self._modes_used() + [self.mode])

        self.page = Adw.PreferencesPage(css_classes=["tl-page"])
        how = Adw.PreferencesGroup()
        self.mode_row = Adw.ComboRow(title="Open in", model=Gtk.StringList.new([m[1] for m in MODE_ROWS]),
                                     tooltip_text="Where ▶ and the button at the top open terminals. Remembered.")
        self.mode_row.set_selected([m[0] for m in MODE_ROWS].index(self.mode))
        self.mode_row.connect("notify::selected", self._mode_row_changed)
        how.add(self.mode_row)
        self.monitor_row = Adw.ComboRow(
            title="Move to monitor", model=Gtk.StringList.new([m[1] for m in MONITOR_ROWS]),
            subtitle="New kitty windows and this one (COSMIC)",
            tooltip_text="Wayland lets the desktop pick the monitor. If set, the launcher presses COSMIC's "
                         "\"move window to monitor\" shortcut (Super+Shift+Alt+arrow) for a window it just "
                         "opened, only while that window has focus. Remembered.")
        self.monitor_row.set_selected([m[0] for m in MONITOR_ROWS].index(load_monitor()))
        self.monitor_row.connect("notify::selected",
                                 lambda r, _p: save_setting("move_to_monitor", MONITOR_ROWS[r.get_selected()][0]))
        self.monitor_row.set_visible(not IS_MAC)   # COSMIC's shortcut through /dev/uinput: Linux only
        how.add(self.monitor_row)
        self.page.add(how)
        self.group = None
        edge = Gtk.DropControllerMotion()   # dragging a row near the top or bottom scrolls the list
        edge.connect("motion", self._edge_motion)
        edge.connect("leave", lambda *_: self._edge_scroll(0))
        self.page.add_controller(edge)

        self.empty = Adw.StatusPage(icon_name="utilities-terminal-symbolic", title="No terminals yet",
                                    description="Add an agent session (Claude Code, omp, opencode, Codex CLI, Antigravity CLI), a folder to open a shell in, "
                                                "or a command you run often.")
        empty_btn = Gtk.Button(label="Add a terminal", halign=Gtk.Align.CENTER,
                               css_classes=["pill", "suggested-action"])
        empty_btn.connect("clicked", lambda *_: self._edit(None))
        self.empty.set_child(empty_btn)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=180)
        self.stack.add_named(self.page, "list")
        self.stack.add_named(self.empty, "empty")
        self.nomatch = Adw.StatusPage(icon_name="system-search-symbolic", title="No matches",
                                      description="Nothing in your list has all of those words in its name, "
                                                  "folder, type or command.")
        clear_btn = Gtk.Button(label="Clear the search", halign=Gtk.Align.CENTER, css_classes=["pill"],
                               tooltip_text="Show the whole list again (Escape)")
        clear_btn.connect("clicked", lambda *_: self._clear_search())
        self.nomatch.set_child(clear_btn)
        self.stack.add_named(self.nomatch, "nomatch")
        tv.set_content(self.stack)
        self.toasts.set_child(self.stage)
        self.set_content(self.toasts)
        self._apply_outside()
        self.set_default_size(APP_WIDTH + 2 * self._gutter, 680)
        for prop in ("maximized", "fullscreened"):        # full screen or maximized: no border then
            self.connect(f"notify::{prop}", lambda *_: self._apply_outside())
        self.connect("realize", lambda *_: self.get_surface().connect(   # (after the layout, not in it)
            "layout", lambda _s, width, _h: GLib.idle_add(lambda: self._fit_header(width) and False)))
        self.connect("notify::is-active", lambda *_: self._update_input_region(force=True))
        # With the border on, the desktop's resize edges are out at the invisible border: a thin grip
        # beside the card resizes the window instead (GTK's own ring still works above and below it).
        grip = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        grip.connect("pressed", self._grip_pressed)
        self.add_controller(grip)
        grip_hover = Gtk.EventControllerMotion()
        grip_hover.connect("motion", lambda _c, x, y: self._grip_show(self._grip_edge(x, y)))
        grip_hover.connect("leave", lambda *_: self._grip_show(None))
        self.add_controller(grip_hover)

        keys = Gtk.ShortcutController(scope=Gtk.ShortcutScope.GLOBAL)
        for trig, cb in (("<Control>n", lambda *_: self._edit(None) or True),
                         ("<Control>o", lambda *_: self._open_folder(None) or True),
                         ("<Control>f", lambda *_: self._find() or True),
                         ("<Control>Return", lambda *_: self._open_many() or True),
                         ("<Control><Shift>Return", lambda *_: self._open_many(favorites=True) or True)):
            keys.add_shortcut(Gtk.Shortcut(trigger=Gtk.ShortcutTrigger.parse_string(trig),
                                           action=Gtk.CallbackAction.new(cb)))
        self.add_controller(keys)

        css = Gtk.CssProvider()
        css.load_from_string(app_css())
        Gtk.StyleContext.add_provider_for_display(self.get_display(), css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._rebuild()
        broken = self._show_problems()
        hook = lambda: GLib.idle_add(lambda: self._show_problems() and False)   # a save that failed later
        SAVE_FAILED.append(hook)
        self.connect("close-request", lambda *_: SAVE_FAILED.remove(hook) if hook in SAVE_FAILED else None)
        if not self.sessions and CONFIG.name not in broken:   # an empty list: Byte offers to help
            GLib.timeout_add(1500, lambda: self._offer(
                "get-started", "It looks like you're just getting started. Shall I open Add for you?",
                [("Yes, please", lambda: self._edit(None))]) and False)
        adj = self._vadjustment()
        if adj:                                     # the row Byte sat beside scrolls away: it moves
            adj.connect("value-changed", lambda *_: self.cat.on_scroll())

    # ---------- Byte outside the window ----------
    def _gutter_wanted(self):
        """How wide the see-through border on each side should be: room for Byte when it's shown and
        allowed out, none when maximized or full screen (there's nowhere to go then). (Tiling can't be
        told apart: COSMIC reports a floating window as tiled on all four edges.)"""
        if not (self.outside_on and self.cat_on) or self.is_maximized() or self.is_fullscreen():
            return 0
        g = Cat.SIZE + 16
        if not self._gutter and self.get_mapped():    # an open window keeps its width: is there room?
            need = self.card.measure(Gtk.Orientation.HORIZONTAL, -1)[0] + 2 * g
            if self.get_width() < need:
                return 0
        return g

    def _fit_header(self, width):
        """The window is `width` wide now: in a narrow one the title would shrink to "Ter…", so the two
        buttons beside it drop their words (their tooltips still say what they do)."""
        compact = 0 < width - 2 * self._gutter < NARROW
        if compact != self.compact:
            self.compact = compact
            for content, label in self.header_labels:
                content.set_label("" if compact else label)

    def _apply_outside(self):
        """Put the border on or take it off. An open window keeps its size (the desktop decides that on
        Wayland), so the app gets narrower or wider by the border; a new window makes room for it."""
        g = self._gutter_wanted()
        if g == self._gutter:
            return
        self._gutter = g
        self.card.set_margin_start(g)
        self.card.set_margin_end(g)
        (self.add_css_class if g else self.remove_css_class)("tl-outside")
        self.cat.inset = g
        self._grip_show(None)
        self.cat.settle()                             # a spot for the old edges: back to the floor
        self._update_input_region()

    def _grip_edge(self, x, y):
        """Which way a press at (x, y) on the window would resize it (`resize_edge`), or None: no
        border, not on a grip, or Byte, its bubble or a toast is there (the press is theirs)."""
        if not self._gutter:
            return None
        ok, b = self.card.compute_bounds(self)
        edge = resize_edge((b.get_x(), b.get_y(), b.get_width(), b.get_height()), x, y) if ok else None
        if edge is None:
            return None
        w = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not self:
            if w is self.cat.area or w is self.cat.bubble or (w.get_parent() is self.toasts and w is not self.stage):
                return None
            w = w.get_parent()
        return edge

    def _grip_show(self, edge):
        name = f"{edge}-resize" if edge else None
        if name != self._grip_cursor:
            self._grip_cursor = name
            self.set_cursor_from_name(name)

    def _grip_pressed(self, gesture, _n, x, y):
        edge = self._grip_edge(x, y)
        if edge is None:
            return
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        event = gesture.get_current_event()
        sx, sy = self.get_surface_transform()
        self._begin_resize(edge, gesture.get_device(), gesture.get_current_button(), x + sx, y + sy,
                           event.get_time() if event else Gdk.CURRENT_TIME)
        gesture.reset()

    def _begin_resize(self, edge, device, button, x, y, time_):
        """Hand the resize to the desktop (x, y on the window's surface)."""
        surface = self.get_surface()
        if surface is not None and device is not None:
            surface.begin_resize(RESIZE_EDGES[edge], device, button, x, y, time_)

    def _add_toast(self, toast):
        """Show a toast. With the border on, toasts are as wide as the whole window, so they take
        clicks too (their buttons may reach out over the border): the click area follows them."""
        self.toasts.add_toast(toast)
        toast.connect("dismissed", lambda *_: GLib.timeout_add(350, lambda: self._update_input_region(True) and False))
        for ms in (60, 400):                          # once it's laid out, and after it slides in
            GLib.timeout_add(ms, lambda: self._update_input_region(True) and False)

    def _toast_boxes(self):
        """Where the toasts showing are, as (x, y, w, h) on the window."""
        out, child = [], self.toasts.get_first_child()
        while child is not None:
            if child is not self.stage and child.get_mapped():
                ok, b = child.compute_bounds(self)
                if ok and b.get_width() > 0:
                    out.append((b.get_x(), b.get_y(), b.get_width(), b.get_height()))
            child = child.get_next_sibling()
        return out

    def do_size_allocate(self, width, height, baseline):
        Adw.ApplicationWindow.do_size_allocate(self, width, height, baseline)
        self._update_input_region(force=True)       # GTK may have just set its own

    def _update_input_region(self, force=False):
        """With the border on, only the app, the cat (and its bubble while it asks something) take
        clicks; the rest of the border lets them through to whatever is behind the window. Sent only
        when it changes, unless force."""
        surface = self.get_surface()
        if surface is None or not HAVE_CAIRO:
            return
        import cairo
        if not self._gutter:
            if self._region_set:                      # back to the whole window
                self._region_set, self._region_rects = False, None
                surface.set_input_region(cairo.Region(cairo.RectangleInt(-1, -1, 1 << 15, 1 << 15)))
                self.queue_allocate()                 # GTK puts its own back (shadow and resize edges)
            return
        ok, card = self.card.compute_bounds(self)
        ok2, stage = self.stage.compute_bounds(self)
        if not (ok and ok2):
            return
        rects = click_rects((card.get_x(), card.get_y(), card.get_width(), card.get_height()),
                            (stage.get_x(), stage.get_y()), self.get_surface_transform(),
                            (self.cat.x, self.cat.y) if self.cat_on and not self.cat.gone else None, Cat.SIZE,
                            self.cat.bubble_box if self.cat_on and self.cat.asking else None, RESIZE_GRIP)
        sx, sy = self.get_surface_transform()
        rects += [(math.floor(x + sx), math.floor(y + sy), math.ceil(w), math.ceil(h)) for x, y, w, h in self._toast_boxes()]
        if rects == self._region_rects and not force:
            return
        self._region_rects = rects
        region = cairo.Region(cairo.RectangleInt(*rects[0]))
        for r in rects[1:]:
            region.union(cairo.RectangleInt(*r))
        surface.set_input_region(region)
        self._region_set = True

    def _list_box(self):
        """Where the list is on the window, as (x, y, width, height), for Byte's margin spots."""
        boxes = [g.compute_bounds(self.stage) for g in self.groups if g.get_visible()]
        boxes = [b for ok, b in boxes if ok]
        if not boxes:
            return None
        x0, y0 = min(b.get_x() for b in boxes), min(b.get_y() for b in boxes)
        x1 = max(b.get_x() + b.get_width() for b in boxes)
        y1 = max(b.get_y() + b.get_height() for b in boxes)
        return x0, y0, x1 - x0, y1 - y0

    def _visit(self, entry):
        """Byte goes and sits beside this entry's row (after the list is rebuilt)."""
        if not self.cat_on:
            return

        def go():
            i = self._index(entry)              # looked up now: the list may have changed meanwhile
            if i is not None and i < len(self.rows) and self.rows[i].get_visible():
                self.cat.visit(self.rows[i])
            return False
        # wait until GTK has laid the rebuilt list out (an idle callback comes too early after a drag,
        # so the row would be measured where it isn't yet)
        GLib.timeout_add(250, go)

    def _toast(self, msg):
        self._add_toast(Adw.Toast(title=GLib.markup_escape_text(msg), timeout=3))

    def _rebuild(self, flash=None):
        """Build the list again: starred entries in Favorites at the top, the rest under Terminals.
        `flash` is an entry whose row gets the star/glow animation once it's shown."""
        for g in self.groups:
            self.page.remove(g)
        self.groups = []
        self.play_btns = []
        self.star_btns = []
        self.move_menus = []      # each row's Move up / Move down (`_fill_moves`)
        self.rows = []
        self.row_subs = []       # each row's own subtitle (_mark_open puts "● Open in kitty" before it)
        self.checked = set()
        self.ticks = []
        n = len(self.sessions)
        nfav = sum(1 for s in self.sessions if s.get("star"))
        self.favs_act.set_enabled(bool(nfav))
        fav_group = Adw.PreferencesGroup(
            title="★ Favorites",
            description="Starred terminals stay up here. Open them all with Open favorites in the ▾ menu "
                        "at the top (Ctrl+Shift+Enter).")
        self.group = Adw.PreferencesGroup(
            title="Terminals",
            description="▶ opens one now. Tick a few, then use the button at the top to open them together. "
                        "☆ adds one to your favorites." if not nfav else None)
        self.select_btn = Gtk.Button(label="Select all", css_classes=["flat"], valign=Gtk.Align.CENTER,
                                     tooltip_text="Tick every terminal (or clear the ticks)")
        self.select_btn.connect("clicked", self._toggle_all)
        (fav_group if nfav else self.group).set_header_suffix(self.select_btn)
        self._select_in = fav_group if nfav else self.group

        for i, s in enumerate(self.sessions):
            kind = s.get("kind", "claude")
            exists = folder_ok(s["folder"])
            sub = row_subtitle(s) if exists else f"Folder not found: {short_path(s['folder'])}"
            row = Adw.ActionRow(title=GLib.markup_escape_text(s.get("name") or Path(s["folder"]).name or s["folder"]),
                                subtitle=GLib.markup_escape_text(sub), subtitle_lines=1, title_lines=1)
            self.row_subs.append(sub)
            if not exists:
                row.add_css_class("error")
            tick = Gtk.CheckButton(valign=Gtk.Align.CENTER,
                                   tooltip_text="Include in the button at the top (click the row to tick)")
            tick.connect("toggled", lambda b, i=i: self._tick(i, b.get_active()))
            self.ticks.append(tick)
            # chat-symbolic is in the Pop and COSMIC themes; plain Adwaita has chat-message-new-symbolic
            names = [KIND_ICONS.get(kind, "utilities-terminal-symbolic"), "chat-message-new-symbolic",
                     "utilities-terminal-symbolic"]
            icon = Gtk.Image(gicon=Gio.ThemedIcon.new_from_names(names),
                             tooltip_text=dict(KINDS).get(kind), css_classes=["dim-label"])
            row.add_prefix(icon)
            row.add_prefix(tick)
            row.set_activatable_widget(tick)  # clicking the row ticks it; ▶ is the only launch
            if n > 1:
                row.add_prefix(Gtk.Image(icon_name="list-drag-handle-symbolic", css_classes=["dim-label"],
                                         tooltip_text="Drag to move this row up or down the list"))
                self._add_drag(row, i)

            starred = bool(s.get("star"))
            menu = Gio.Menu()
            menu.append("Edit…", f"win.edit({i})")
            menu.append("Remove from favorites" if starred else "Add to favorites", f"win.star({i})")
            moves = Gio.Menu()
            self.move_menus.append(moves)
            menu.append_section(None, moves)
            danger = Gio.Menu()
            danger.append("Remove from list…", f"win.remove({i})")
            menu.append_section(None, danger)
            star = Gtk.ToggleButton(icon_name="starred-symbolic" if starred else "non-starred-symbolic",
                                    active=starred, valign=Gtk.Align.CENTER,
                                    css_classes=["flat", "circular", "star-btn"],
                                    tooltip_text="Remove from favorites" if starred
                                    else "Add to favorites (it moves to the top)")
            # connected after active= is set, so building the row doesn't star it; the rebuild waits for
            # idle so this button isn't destroyed inside its own signal
            star.connect("toggled", lambda _b, s=s: GLib.idle_add(lambda: self._set_star(s) and False))
            self.star_btns.append(star)
            row.add_suffix(star)
            more = Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu, valign=Gtk.Align.CENTER,
                                  css_classes=["flat"],
                                  tooltip_text="Edit, star, move or remove (or drag the row to move it)")
            row.add_suffix(quiet_tip(more))

            play = Gtk.Button(icon_name="media-playback-start-symbolic", valign=Gtk.Align.CENTER,
                              css_classes=["suggested-action", "circular"], sensitive=exists)
            play.connect("clicked", lambda _b, i=i: self._launch(i))
            self.play_btns.append(play)
            row.add_suffix(play)
            (fav_group if starred else self.group).add(row)
            self.rows.append(row)
            if s is flash:
                GLib.idle_add(lambda r=row, b=star: (self._animate(r, "glow", 1300),
                                                     self._animate(b, "star-pop", 420)) and False)

        if nfav:
            self.groups.append(fav_group)
        if nfav < n:
            self.groups.append(self.group)
        for g in self.groups:
            self.page.add(g)
        self.search_bar.set_visible(n > 1)
        if n < 2 and self.search.get_text():
            self.search.set_text("")
        self._filter()
        if len({s.get("kind", "claude") for s in self.sessions}) >= 3:
            GLib.idle_add(lambda: self._award("polyglot") and False)

    # ---------- searching ----------
    def _shown(self):
        """The positions of the entries the search box lets through (all of them when it's empty)."""
        return [i for i, s in enumerate(self.sessions) if matches(s, self.query)]

    def _fill_moves(self):
        """Move up / Move down in each row's ⋮ menu, where they do something: not while searching (the
        rows around it are hidden), and inside Favorites or Terminals only (the star moves between them)."""
        star = [bool(s.get("star")) for s in self.sessions]
        for i, moves in enumerate(self.move_menus):
            moves.remove_all()
            if self.query:
                continue
            if i > 0 and star[i - 1] == star[i]:
                moves.append("Move up", f"win.move-up({i})")
            if i < len(star) - 1 and star[i + 1] == star[i]:
                moves.append("Move down", f"win.move-down({i})")

    def _filter(self):
        """Show only the rows that match the search box, and hide a group with nothing to show."""
        before, self.query = self.query, " ".join(self.search.get_text().split())
        self._fill_moves()
        shown, n = set(self._shown()), len(self.sessions)
        for i, row in enumerate(self.rows):
            row.set_visible(i in shown)
        seen = []
        for g, starred in ((g, g is not self.group) for g in self.groups):
            g.set_visible(any(bool(self.sessions[i].get("star")) == starred for i in shown))
            if g.get_visible():
                seen.append(g)
        if seen and seen[0] is not self._select_in:      # Select all sits on the first group you can see
            self._select_in.set_header_suffix(None)
            seen[0].set_header_suffix(self.select_btn)
            self._select_in = seen[0]
        self.stack.set_visible_child_name("empty" if not n else "list" if shown else "nomatch")
        count = f"{n} terminal{'s' if n != 1 else ''}" if n else ""
        self.title.set_subtitle(f"{len(shown)} of {count}" if self.query else count)
        self._update_open_label()
        if self.query != before:
            self.cat.on_scroll()                          # the row Byte sat beside may be gone: it moves

    def _find(self):
        """Ctrl+F: to the search box, with what's in it selected."""
        if self.search_bar.get_visible():
            self.search.grab_focus()
            self.search.select_region(0, -1)

    def _clear_search(self):
        self.search.set_text("")
        self._filter()                                    # now, not after the box's short typing delay

    def _search_enter(self, _entry):
        """Enter in the search box opens the entry when it's the only one left."""
        self._filter()                                    # Enter may come within the typing delay
        shown = self._shown()
        if self.query and len(shown) == 1 and self.play_btns[shown[0]].get_sensitive():
            self._launch(shown[0])

    def _animate(self, widget, css_class, ms):
        """Play one of the small CSS animations on a widget (skipped when the desktop turns animations off)."""
        if not Gtk.Settings.get_default().get_property("gtk-enable-animations"):
            return
        widget.remove_css_class(css_class)
        widget.add_css_class(css_class)
        GLib.timeout_add(ms + 50, lambda: widget.remove_css_class(css_class) and False)

    def _sound(self, name):
        if self.sounds_on and Gtk.Settings.get_default().get_property("gtk-enable-event-sounds"):
            play_sound(name)

    def _tip(self, key, text, button=None, on_click=None):
        """Show a tip once (ever), at the moment it's useful, with a soft chime. Returns True if shown."""
        if not self.tips_on:
            return False
        seen = load_settings().get("tips_seen", [])
        if not isinstance(seen, list):
            seen = []
        if key in seen:
            return False
        save_setting("tips_seen", seen + [key])
        if self.cat_on and not button:      # the cat says it (one voice); a tip with a button stays a toast
            self.cat.react("wink", f"Psst: {text[0].upper()}{text[1:]}", hold=14, keep=True)
        else:
            t = Adw.Toast(title=GLib.markup_escape_text(f"Tip: {text}"), timeout=8)
            if button:
                t.set_button_label(button)
                t.connect("button-clicked", lambda *_: on_click())
            self._add_toast(t)
        self._later_sound("tip")
        return True

    def _later_sound(self, name):
        """The one extra sound an action may add (a tip chime or a badge sparkle), played 450 ms after
        the action's own sound so they don't clash. A badge's sparkle wins over a tip's chime."""
        if self._pending_sound:
            pending, timer = self._pending_sound
            if pending == "badge":
                return
            GLib.source_remove(timer)

        def fire():
            self._pending_sound = None
            self._sound(name)
            return False
        self._pending_sound = (name, GLib.timeout_add(450, fire))

    def _say(self, move, text, keep=False):
        """A reaction: the cat says it (and moves) when it's shown, otherwise a toast. keep: see `Cat.react`."""
        if self.cat_on:
            self.cat.react(move, text, keep=keep)
        else:
            self._toast(text)

    # ---------- badges ----------
    def _badges(self):
        got = load_settings().get("badges")
        return got if isinstance(got, dict) else {}

    def _stats(self):
        st = load_settings().get("stats")
        return st if isinstance(st, dict) else {}

    def _set_stat(self, key, value):
        st = self._stats()
        st[key] = value
        save_setting("stats", st)

    def _show_problems(self):
        """A hand edit broke a file, or one couldn't be saved: a banner says so until it's closed (a
        toast that stays would hold back the rest). Returns what it said, by file name."""
        broken = dict(LOAD_PROBLEMS)
        LOAD_PROBLEMS.clear()
        if broken:
            self.banner.set_title(". ".join(broken.values()) + ".")
            self.banner.set_revealed(True)
        return broken

    def _modes_used(self):
        """The Open in modes used so far (a hand-edited settings file may hold anything there)."""
        modes = self._stats().get("modes")
        return [m for m in modes if isinstance(m, str)] if isinstance(modes, list) else []

    def _bump(self, key, by=1):
        try:
            n = int(self._stats().get(key, 0)) + by
        except (TypeError, ValueError, OverflowError):   # hand-edited to something that isn't a number
            n = by
        self._set_stat(key, n)
        return n

    def _award(self, bid):
        """Give a badge once. The cat cheers (or a toast says it) and a sparkle plays. True if new."""
        got = self._badges()
        if bid in got or bid not in {b[0] for b in BADGES}:
            return False
        got[bid] = self.cat.now().strftime("%Y-%m-%d")
        save_setting("badges", got)
        emoji, name = next((b[1], b[2]) for b in BADGES if b[0] == bid)
        self.cat.set_badge_count(len(got))
        self._say("badge", f"{emoji} New badge: {name}! That's {len(got)} of {len(BADGES)}.", keep=True)
        self._later_sound("badge")
        return True

    def _show_badges(self):
        got = self._badges()
        win = Adw.Window(transient_for=self, modal=True, title="Badges", default_width=460, default_height=600)
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title=f"{len(got)} of {len(BADGES)} found",
                                     description="Little quests: do things in the launcher and Byte hands "
                                                 "these out. No hurry, and nothing to look after.")
        for bid, emoji, name, how in BADGES:
            earned = bid in got
            if earned:
                when = datetime.strptime(got[bid], "%Y-%m-%d")
                sub = f"{how or 'You said hi to Byte a lot.'} Earned {when.strftime('%B')} {when.day}."
            else:
                sub = how or "A secret. Maybe say hi to Byte?"
            row = Adw.ActionRow(title=name if earned or how else "???", subtitle=sub)
            icon = Gtk.Label(label=emoji if earned else "🔒", css_classes=["title-1"] + ([] if earned else ["dim-label"]))
            row.add_prefix(icon)
            group.add(row)
        page.add(group)
        tv.set_content(page)
        win.set_content(tv)
        win.present()

    # ---------- Byte watches the launcher's kitty window ----------
    def _watch_tick(self):
        """Every 2 s: ask the launcher's kitty window what its tabs are doing (in a worker thread), for
        Byte's comments and, in kitty mode, to mark the rows whose session is open there."""
        if not ((self.cat_on and self.watch_on) or self.mode == "kitty") or self._watch_busy:
            return True
        if self._watch_skip:
            self._watch_skip -= 1
            return True
        self._watch_busy = True
        names = {os.path.realpath(os.path.expanduser(e["folder"])): e.get("name") or Path(e["folder"]).name
                 for e in self.sessions}

        def ask():
            snap = tags = None
            try:
                r = subprocess.run([KITTY, "@", "--to", KITTY_SOCK, "ls"], capture_output=True, timeout=2)
                if r.returncode == 0:
                    data = json.loads(r.stdout or b"[]")
                    snap, tags = parse_kitty_ls(data, names), kitty_tagged(data)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
            GLib.idle_add(self._watch_apply, snap, tags)
        threading.Thread(target=ask, daemon=True).start()
        return True

    def _watch_apply(self, snap, tags=None):
        """Back on the main thread: mark the rows whose session is open (`tags`, from kitty_tagged),
        compare with the last snapshot and let Byte react."""
        self._watch_busy = False
        if set(tags or ()) != self._open_tags:
            self._open_tags = set(tags or ())
            self._mark_open()
        if snap is None:                      # no launcher kitty window: ask less often
            self._watch_prev, self._watch_skip = None, 4
            return False
        if self._watch_prev is not None and self.cat_on and self.watch_on:
            now = time.monotonic()
            for _kind, sound, text, important in watch_events(self._watch_prev, snap, now):
                if not important and now - self._watch_said < 8:
                    continue                  # don't chatter: small things wait their turn
                self._watch_said = now
                ok = sound != "oops"
                self.cat.react("hop" if ok and sound else "surprise" if not ok else "look", text, hold=15,
                               keep=90 if important else False)
                if sound:
                    self._sound(sound)
                break                         # one comment per look
        else:
            watch_events({}, snap, time.monotonic())   # just note when each window was first seen
        self._watch_prev = snap
        return False

    def _pet(self):
        """Poking Byte: it wobbles and giggles, then asks what it can do (a tip, a joke, your badges).
        A few pokes in a row and it has a giggle fit; keep going and it frowns. Ten pokes in all earn a secret badge."""
        now = time.monotonic()
        if self.cat.asleep():                          # a poke wakes it, from a nap or at night
            self.cat.wake()
            return
        self._pokes = [t for t in getattr(self, "_pokes", []) if now - t < 6] + [now]
        if getattr(self, "_talk_timer", 0):            # a quick poke after a poke: no late gesture
            GLib.source_remove(self._talk_timer)       # over the frown or the giggle fit
            self._talk_timer = 0
        self.cat.play("wobble", 0.7)
        if self._bump("pets") >= 10 and self._award("curious"):
            return
        if len(self._pokes) >= 3 and now - getattr(self, "_loved", -99) < 10:   # still poking: hmph
            self._pokes, self._loved = [], -99
            self.cat.close_question()
            self.cat.play("angry", 1.6)
            self.cat.say(self.cat.rng.choice(["Hmph! That's enough poking.", "Hey! I'm not a button.",
                                              "Hmph. I need a minute."]), 4)
            return
        if len(self._pokes) >= 3:                      # poke, poke, poke: a giggle fit
            self._pokes, self._loved = [], now
            self.cat.close_question()
            self._sound("cuddle")
            self.cat.play("love", 2.0)
            self.cat.say(self.cat.rng.choice(["Hehe, that tickles!", "Mmm, that's nice.", "Aww. You're the best."]), 4)
            return
        self._sound("giggle")
        def talk():                                    # after the wobble, in time with the giggle
            self._talk_timer = 0
            self.cat.play("meow", 0.8)
            return False
        self._talk_timer = GLib.timeout_add(250, talk)
        name = self.cat.rng.choice(["Hi!", "Hm?", "Oh, hello!", "Hey there!"])

        def tip():
            self._sound("chatter")
            self.cat.say(cat_line("tip", self.cat.now(), int(now)), 14, typed=True)

        def joke():
            self._sound("chatter")
            self.cat.say(cat_line("joke", self.cat.now(), int(now)) if self.cat.rng.random() < 0.5
                         else self.cat.rng.choice(CAT_JOKES), 12, typed=True)
        self.cat.ask(f"{name} What can I do for you?", [("A tip", tip), ("A joke", joke),
                                                         ("My badges", self._show_badges)])

    def _byte_says(self, kind):
        self._sound("chatter")
        now = int(time.monotonic())
        if kind == "joke" and self.cat.rng.random() < 0.5:
            text = self.cat.rng.choice(CAT_JOKES)
        else:
            text = cat_line(kind, self.cat.now(), now)
        self.cat.close_question()
        self.cat.react("wave", text, 14)

    def _byte_menu(self, x, y):
        """Byte's own menu, on a right-click (or a long press): things to ask it, and how it behaves."""
        menu, talk, how = Gio.Menu(), Gio.Menu(), Gio.Menu()
        talk.append("Tell me a tip", "win.byte-tip")
        talk.append("Tell me a joke", "win.byte-joke")
        talk.append("Badges…", "win.badges")
        how.append(*(("Wake up", "win.byte-wake") if self.cat.asleep() else ("Take a nap", "win.byte-nap")))
        how.append("Stay here", "win.byte-stay")
        how.append("Hide Byte", "win.byte-hide")
        menu.append_section(None, talk)
        menu.append_section(None, how)
        pop = getattr(self, "_byte_pop", None)
        if pop is None:
            pop = self._byte_pop = Gtk.PopoverMenu(has_arrow=True, position=Gtk.PositionType.TOP)   # Byte is
                                                       # mostly low in the window: up over the list
            pop.set_parent(self.cat.area)
            pop.connect("closed", lambda *_: setattr(self.cat, "menu_open", False))
            self.connect("destroy", lambda *_: pop.unparent())
        pop.set_menu_model(menu)
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = int(x), int(y), 1, 1
        pop.set_pointing_to(rect)
        if self.cat.area.get_mapped():                 # (a window built for a test isn't on screen)
            self.cat.menu_open = True                  # it stays put (once it's where it was going)
            self.cat.close_question()
            self.cat.until = 0.0                       # and its bubble makes way for the menu
            self.cat.bubble.set_visible(False)
            pop.popup()

    def _stay_changed(self, act, value):
        act.set_state(value)
        self.cat.stay = value.get_boolean()
        save_setting("cat_stay", self.cat.stay)
        self._say("nod", "Okay, I'll stay right here." if self.cat.stay else "Okay, I'll wander about again.")

    def _hide_byte(self):
        self.lookup_action("cat").change_state(GLib.Variant("b", False))
        self._toast("Byte is hidden. ☰ → Byte brings it back.")

    def _offer(self, key, text, choices):
        """A Clippy-style offer: the cat asks, with buttons, at the moment it's useful. Off with Tips.
        "Not now" holds it back for the rest of this session; "Don't ask again" for good. Without the
        cat it's a toast with the first choice as its button. Returns True if it was shown."""
        if not self.tips_on or key in getattr(self, "_declined", set()):
            return False
        seen = load_settings().get("tips_seen", [])
        seen = seen if isinstance(seen, list) else []
        if key in seen:
            return False
        if not self.cat_on:
            label, cb = choices[0]
            save_setting("tips_seen", seen + [key])
            t = Adw.Toast(title=GLib.markup_escape_text(text), timeout=8, button_label=label)
            t.connect("button-clicked", lambda *_: cb())
            self._add_toast(t)
            self._later_sound("tip")
            return True
        self._declined = getattr(self, "_declined", set())
        self.cat.play("look", 0.8)
        self.cat.ask(text, choices + [("Not now", lambda: self._declined.add(key)),
                                      ("Don't ask again", lambda: self._never_ask(key))])
        self._later_sound("tip")
        return True

    def _switch_changed(self, act, value):
        act.set_state(value)
        on = value.get_boolean()
        name = act.get_name()
        if name == "cat" and on and not HAVE_CAIRO:
            act.set_state(GLib.Variant("b", False))
            self._toast("Byte needs python3-gi-cairo (sudo apt install python3-gi-cairo)")
            return
        save_setting(name, on)
        if name == "sounds":
            self.sounds_on = on
            self._sound("open")   # a sample, so you hear what you turned on
        elif name == "tips":
            self.tips_on = on
        elif name == "watch":
            self.watch_on = on
            self._watch_prev = None
            if on and self.cat_on:
                self.cat.react("look", "I'll keep an eye on the kitty tabs I open for you.")
        elif name == "outside":
            self.outside_on = on
            self._apply_outside()
            if on and self.cat_on and not self._gutter and not (self.is_maximized() or self.is_fullscreen()):
                self._say("look", "There isn't room for me out there. Make the window wider, then try again.")
            def show_off():                           # step out to show the border, unless it's busy
                c = self.cat
                if self._gutter and c.visible and not (c.asking or c.held):
                    c.wander("beside")
                return False
            if on and self.cat_on and self._gutter:
                GLib.timeout_add(400, show_off)
        else:
            self.cat_on = on
            self._apply_outside()                     # first, so a hidden cat isn't sent walking
            self.cat.set_visible(on)
            (self.cat.start if on else self.cat.stop)()

    def _outfit_changed(self, act, value):
        """☰ → Byte's outfit: dress Byte in another of Byte's outfits; it shows it off."""
        name = value.get_string()
        if name not in OUTFITS or name == outfit():
            return
        act.set_state(value)
        set_outfit(name)
        save_setting("outfit", name)
        c = self.cat
        if c.rest == "sprite" and name != "plain":    # an outfit naps only on its tummy
            c.rest = "belly"
        c.area.queue_draw()
        if self.cat_on and c.visible and not c.asleep():
            c.react("tada", "How do I look?")

    def _index(self, entry):
        return next((k for k, s in enumerate(self.sessions) if s is entry), None)

    def _set_star(self, entry, on=None):
        """Star or unstar an entry. Starred ones move to the end of Favorites; unstarred ones to the
        top of Terminals."""
        i = self._index(entry)
        if i is None:
            return
        on = not entry.get("star") if on is None else on
        if bool(entry.get("star")) == on:
            return
        ticked = self._ticked()
        self.sessions.pop(i)
        if on:
            entry["star"] = True
        else:
            entry.pop("star", None)
        self.sessions.insert(sum(1 for s in self.sessions if s.get("star")), entry)
        save_sessions(self.sessions)
        self._rebuild_keeping(ticked, flash=entry if on else None)
        self._sound("star" if on else "unstar")
        if on:
            self._visit(entry)
        name = entry.get("name") or short_path(entry["folder"])
        if not on:
            self._say("ear", f"Removed {name} from favorites. Back with the others.")
            return
        awarded = self._award("first-star")
        if sum(1 for s in self.sessions if s.get("star")) >= 5:
            awarded = self._award("collector") or awarded
        if not awarded and not self._tip("star", "favorites stay at the top. Ctrl+Shift+Enter opens them all."):
            self._say("snuggle", f"★ Ooh, {name} is a favorite now!")

    def _ticked(self):
        """The ticked entries (not positions), taken before the list changes order."""
        return [self.sessions[k] for k in self.checked if k < len(self.sessions)]

    def _rebuild_keeping(self, ticked, flash=None):
        """Rebuild, ticking `ticked` (entries) again and keeping the scroll position."""
        adj = self._vadjustment()
        top = adj.get_value() if adj else None
        self._rebuild(flash=flash)
        self._quiet = True
        for k, s in enumerate(self.sessions):
            if any(s is t for t in ticked):
                self.ticks[k].set_active(True)
        self._quiet = False
        if adj:
            GLib.idle_add(lambda: adj.set_value(top) and False)

    def _add_drag(self, row, i):
        """Let a row be dragged onto another row to move it there."""
        src = Gtk.DragSource(actions=Gdk.DragAction.MOVE)

        def prepare(_src, x, y):
            self._drag_from = i
            self._drag_hot = (x, y)
            return Gdk.ContentProvider.new_for_value(GObject.Value(GObject.TYPE_INT, i))

        def begin(_src, drag):
            self.cat.passthrough(True)
            snap = Gtk.WidgetPaintable(widget=row).get_current_image()
            row.add_css_class("dragging")
            icon = Gtk.DragIcon.get_for_drag(drag)
            pic = Gtk.Picture(paintable=snap, can_shrink=False, css_classes=["card"])
            pic.set_size_request(row.get_width(), row.get_height())
            icon.set_child(pic)
            drag.set_hotspot(int(self._drag_hot[0]), int(self._drag_hot[1]))

        def end(_src, _drag, _deleted):
            self.cat.passthrough(False)
            row.remove_css_class("dragging")
            self._drag_from = None
            self._edge_scroll(0)

        src.connect("prepare", prepare)
        src.connect("drag-begin", begin)
        src.connect("drag-end", end)
        row.add_controller(src)

        dst = Gtk.DropTarget.new(GObject.TYPE_INT, Gdk.DragAction.MOVE)

        def motion(_dst, _x, _y):
            frm = self._drag_from
            row.remove_css_class("drop-above")
            row.remove_css_class("drop-below")
            if frm is None or frm == i:
                return 0
            row.add_css_class("drop-below" if frm < i else "drop-above")
            return Gdk.DragAction.MOVE

        def leave(_dst):
            row.remove_css_class("drop-above")
            row.remove_css_class("drop-below")

        def drop(_dst, value, _x, _y):
            leave(None)
            frm = self._drag_from
            if frm is None or value != frm or frm == i:
                return False
            GLib.idle_add(self._move_to, frm, i)   # rebuild after the drag has finished
            return True

        dst.connect("enter", motion)
        dst.connect("motion", motion)
        dst.connect("leave", leave)
        dst.connect("drop", drop)
        row.add_controller(dst)

    def _move_to(self, i, j):
        """Move entry i to position j (dragged rows land where they were dropped). Dropped on a
        favorite, it becomes one; dropped among the rest, it stops being one. Ticks and the scroll
        position stay as they were."""
        if not (0 <= i < len(self.sessions) and 0 <= j < len(self.sessions) and i != j):
            return False
        moved, target = self.sessions[i], self.sessions[j]
        ticked = self._ticked()
        crossed = bool(moved.get("star")) != bool(target.get("star"))
        if target.get("star"):
            moved["star"] = True
        else:
            moved.pop("star", None)
        self.sessions.insert(j, self.sessions.pop(i))
        self.sessions = favorites_first(self.sessions)
        save_sessions(self.sessions)
        self._rebuild_keeping(ticked, flash=moved if crossed and moved.get("star") else None)
        self._visit(moved)
        awarded = self._award("tidy-paws")
        if not crossed:
            self._sound("drop")
            if not awarded and self.cat_on:
                self.cat.react("nod", self.cat.rng.choice(["Tidy!", "Nice spot for it.", "Neat."]))
            return False
        self._sound("star" if moved.get("star") else "unstar")
        if moved.get("star"):
            awarded = self._award("first-star") or awarded
            if sum(1 for s in self.sessions if s.get("star")) >= 5:
                awarded = self._award("collector") or awarded
        name = moved.get("name") or short_path(moved["folder"])
        if not awarded and not self._tip("drag-star", "drag a row into Favorites to star it, or out to unstar it."):
            self._say("snuggle" if moved.get("star") else "ear", f"★ {name} is a favorite now!" if moved.get("star")
                      else f"Removed {name} from favorites.")
        return False

    def _vadjustment(self):
        """The vertical scroll position of the list (Adw.PreferencesPage keeps its ScrolledWindow inside)."""
        w = self.page.get_first_child()
        while w and not isinstance(w, Gtk.ScrolledWindow):
            w = w.get_first_child()
        return w.get_vadjustment() if w else None

    def _edge_motion(self, ctl, _x, y):
        if self._drag_from is None:
            return
        h, zone = self.page.get_height(), 48
        self._edge_scroll(-(zone - y) if y < zone else (y - (h - zone)) if y > h - zone else 0)

    def _edge_scroll(self, speed):
        """Scroll by `speed` (pixels per step, sign = direction) until told 0."""
        self._scroll_speed = speed / 3
        if speed and not self._scroll_tick:
            def step():
                adj = self._vadjustment()
                if not self._scroll_speed or not adj:
                    self._scroll_tick = 0
                    return False
                adj.set_value(adj.get_value() + self._scroll_speed)
                return True
            self._scroll_tick = GLib.timeout_add(16, step)

    def _tick(self, i, on):
        (self.checked.add if on else self.checked.discard)(i)
        self._update_open_label()
        if on and len(self.checked) == 2 and not self._quiet:
            self._offer("tick", "It looks like you're picking a few. Open them together? (Ctrl+Enter)",
                        [("Open them", self._open_many)])

    def _toggle_all(self, _btn):
        shown = self._shown()                             # while searching, only the rows you can see
        on = not self.checked.issuperset(shown)
        for i in shown:
            self.ticks[i].set_active(on)

    def _mode_row_changed(self, row, _pspec):
        key = MODE_ROWS[row.get_selected()][0]
        if key != self.mode:
            self.lookup_action("mode").change_state(GLib.Variant("s", key))

    def _mode_changed(self, act, value):
        act.set_state(value)
        self.mode = value.get_string()
        save_mode(self.mode)
        self._open_tags, self._watch_skip = set(), 0   # ask kitty afresh before marking rows again
        modes = self._modes_used()
        if self.mode not in modes:
            self._set_stat("modes", modes + [self.mode])
            if len(set(modes + [self.mode])) >= len(MODES):
                self._award("explorer")
        idx = [m[0] for m in MODE_ROWS].index(self.mode)
        if self.mode_row.get_selected() != idx:
            self.mode_row.set_selected(idx)
        self._update_open_label()

    def _update_open_label(self):
        n, shown = len(self.checked), self._shown()
        _l, some, every = MODES[self.mode]           # searching, nothing ticked: the ones shown (maybe none;
        self.open_btn.set_label(some.format(n=n or len(shown)) if n or self.query else every)
        self.open_btn.set_sensitive(bool(self.sessions))   # its ▾ menu still has Open favorites): then only
        self.open_btn.get_first_child().set_sensitive(bool(n or shown))   # the button's main part is off
        help_ = dict((m[0], m[2]) for m in MODE_ROWS)[self.mode]
        self.mode_row.set_subtitle(help_)
        target = f"the {n} ticked" if n else f"the {len(shown)} your search found" if self.query else "every terminal in the list"
        hidden = len(self.checked.difference(shown))
        if hidden:
            target += f" ({hidden} hidden by your search)"
        self.open_btn.set_tooltip_text(f"Open {target}  (Ctrl+Enter)\n{help_}")
        if getattr(self, "select_btn", None):
            self.select_btn.set_label("Clear" if n and self.checked.issuperset(shown) else "Select all")
        self._mark_open()

    def _mark_open(self):
        """In kitty mode, a row whose saved session is running in the launcher's kitty window says so,
        and its ▶ switches to that tab (kitty_attach). Its tooltip says which it does."""
        how = "as a new tab in your kitty window" if self.mode == "kitty" else "in its own new window"
        open_tags = getattr(self, "_open_tags", set()) if self.mode == "kitty" else set()
        for i, b in enumerate(self.play_btns):
            s = self.sessions[i] if i < len(self.sessions) else {}
            is_open = bool(open_tags) and session_tag(s) in open_tags
            b.set_tooltip_text("It's open in your kitty window: switch to its tab" if is_open
                               else f"Open this one now, {how}")
            if i < len(self.rows) and i < len(getattr(self, "row_subs", [])):
                base = self.row_subs[i]
                self.rows[i].set_subtitle(GLib.markup_escape_text(("● Open in kitty · " if is_open else "") + base))

    def _launch(self, i):
        s = self.sessions[i]
        if i < len(self.play_btns):
            self._animate(self.play_btns[i], "press", 260)
        switched = []
        errs = kitty_attach([s], switched) if self.mode == "kitty" else [e for e in [launch(s)] if e]
        name = s.get("name") or short_path(s["folder"])
        if errs:
            self._toast(errs[0])
            return
        if switched:
            self._say("nod", f"{name} is already open in kitty, so I switched to its tab.")
            return
        awarded = self._count_opens([s])
        self._sound("open")
        self._visit(s)
        if s.get("opens", 0) >= 3 and not s.get("star") and not awarded and self._offer(
                "suggest-star", f"You open {name} a lot. Make it a favorite, so it stays at the top?",
                [("Star it", lambda: self._set_star(s, True))]):
            return
        if not awarded:
            self._say("wave", self.cat.rng.choice([f"Opened {name}. Off you go!", f"Opened {name}. Have fun!",
                                                   f"Opened {name}. Good luck in there!"]))

    def _count_opens(self, entries):
        """Count how often each entry is opened from the window (it's how the launcher knows which ones
        you use most), and give the badges that go with opening. Not counted with --dry-run. Saved
        without rebuilding the list. Returns True if a badge was given."""
        if DRY_RUN:
            return False
        for s in entries:
            s["opens"] = (s["opens"] if type(s.get("opens")) is int else 0) + 1
        save_sessions(self.sessions)
        total = self._bump("opened", len(entries))
        hour = self.cat.now().hour
        awarded = False
        for bid, ok in (("regular", total >= 25), ("marathon", total >= 100),
                        ("early-bird", 5 <= hour < 7), ("night-owl", hour >= 23 or hour < 5)):
            if ok:
                awarded = self._award(bid) or awarded
        return awarded

    def _open_folder(self, _btn):
        dlg = Gtk.FileDialog(title="Open a terminal in…")
        dlg.set_initial_folder(Gio.File.new_for_path(str(Path.home() / "Documents")))

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
            except GLib.Error:
                return
            if not f:
                return
            if not f.get_path():   # a network place that isn't mounted: no path a terminal can open
                self._toast(NOT_LOCAL)
                return
            entry = {"name": Path(f.get_path()).name, "folder": f.get_path(), "kind": "terminal"}
            errs = kitty_attach([entry]) if self.mode == "kitty" else [e for e in [launch(entry)] if e]
            if errs:
                self._toast(errs[0])
                return
            t = Adw.Toast(title=GLib.markup_escape_text(f"Opened {short_path(entry['folder'])}"),
                          button_label="Keep in list", timeout=6)
            t.connect("button-clicked", lambda *_: self._save_quick(entry))
            self._add_toast(t)
        dlg.select_folder(self, None, done)

    def _never_ask(self, key):
        seen = load_settings().get("tips_seen", [])
        save_setting("tips_seen", (seen if isinstance(seen, list) else []) + [key])

    def _save_quick(self, entry):
        if any(s.get("kind") == "terminal" and os.path.realpath(os.path.expanduser(s["folder"])) ==
               os.path.realpath(entry["folder"]) for s in self.sessions):
            self._toast(f"{entry['name']} is already in the list")
            return
        ticked = self._ticked()
        self.sessions.append(entry)
        save_sessions(self.sessions)
        if not matches(entry, " ".join(self.search.get_text().split())):
            self.search.set_text("")                      # so what you just kept is in view
        self._rebuild_keeping(ticked)
        if not self._award("wayfinder"):
            self._toast(f"Added {entry['name']} to the list")

    def _open_many(self, favorites=False):
        """Open the ticked entries (nothing ticked: all of them, or while searching the
        ones shown), or with favorites=True the starred ones, whatever the search."""
        if favorites:
            picked = [s for s in self.sessions if s.get("star")]
            if not picked:
                self._toast("No favorites yet: ☆ on a row adds one")
                return
        else:
            self._filter()                                # Ctrl+Enter may come within the search's typing delay
            picked = [self.sessions[i] for i in sorted(self.checked) or self._shown()]
        if not picked:
            if self.query:
                self._toast("Nothing to open: the search found nothing")
            return
        switched = []
        missing = [s for s in picked if not folder_ok(s["folder"])]   # these can't open; the rest still do
        if self.mode == "kitty":
            errs = kitty_attach(picked, switched)
            picked, tags = [s for s in picked if not any(s is x for x in switched + missing)], set()
            for s in list(picked):                        # the same saved session twice: it opened once
                tag = session_tag(s)
                if tag and tag in tags:
                    picked = [p for p in picked if p is not s]
                tags.add(tag)
        elif self.mode == "tabs":
            errs = launch_tabs(picked)
        else:
            errs = [e for e in (launch(s) for s in picked) if e]
        if errs:
            errs.sort(key=lambda e: e.startswith("Folder not found"))   # the reason nothing opened, first
            self._toast(errs[0] if len(errs) == 1 else f"{errs[0]} (and {len(errs) - 1} more)")
            if len(errs) != len(missing):                 # more than the missing folders went wrong (the
                return                                    # terminal itself failed): nothing is counted
            picked = [s for s in picked if not any(s is m for m in missing)]   # the rest did open: they count
            if not picked:
                return
        n = len(picked)
        what = (f"Added {n} tab{'' if n == 1 else 's'} to kitty" + (f" ({len(switched)} already open)" if switched else "")
                if self.mode == "kitty" else f"Opened {n} tab{'' if n == 1 else 's'} in one window" if self.mode == "tabs"
                else f"Opened {n} window{'' if n == 1 else 's'}")
        if not picked:
            self._say("nod", "It's already open in kitty, so I didn't open it again." if len(switched) == 1
                      else f"All {len(switched)} are already open in kitty, so I didn't open them again.")
            return
        awarded = self._count_opens(picked)
        self._sound("open")
        if len(picked) >= 3:
            awarded = self._award("squad") or awarded
        if not awarded:
            big = favorites or len(picked) >= 3            # a few at once: ta-da!
            self._say("tada" if big else "wave", ("Ta-da! " if big else "") + ("★ " if favorites else "") + what
                      + (". A whole squad!" if len(picked) >= 3 else "."))

    def _edit(self, i):
        def on_save(entry):
            if i is None:
                self.sessions.append(entry)
            ticked = self._ticked()
            if i is not None:
                old = self.sessions[i]
                for key in old:                 # what the dialog doesn't show (star, opens, anything
                    if key not in EDITED_KEYS:  # added by hand) stays
                        entry[key] = old[key]
                self.sessions[i] = entry
                ticked = [entry if t is old else t for t in ticked]
            save_sessions(self.sessions)
            if not matches(entry, " ".join(self.search.get_text().split())):
                self.search.set_text("")                  # so what you just saved is in view
            self._rebuild_keeping(ticked)
            self._say("nod", f"Saved {entry['name']}.")   # the cat says it (a toast would cover its line)
        EditDialog(self, None if i is None else self.sessions[i], on_save).present()

    def _move(self, i, d):
        shown, j = self._shown(), i + d
        while 0 <= j < len(self.sessions) and j not in shown:   # while searching, past the hidden rows
            j += d
        if 0 <= j < len(self.sessions) and bool(self.sessions[i].get("star")) == bool(self.sessions[j].get("star")):
            ticked = self._ticked()
            self.sessions.insert(j, self.sessions.pop(i))
            save_sessions(self.sessions)
            self._rebuild_keeping(ticked)

    def _remove(self, i):
        s = self.sessions[i]
        name = s.get("name") or short_path(s["folder"])
        body = "It's only taken off this list."
        if s.get("kind", "claude") in AGENTS:
            body += " The session and its history stay where they are."
        dlg = Adw.MessageDialog(transient_for=self, heading=f"Remove “{name}”?", body=body)
        dlg.add_response("cancel", "Keep")
        dlg.add_response("remove", "Remove")
        dlg.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("cancel")

        def resp(_d, r):
            if r == "remove":
                ticked = [t for t in self._ticked() if t is not s]   # the other rows keep their ticks
                self.sessions[:] = [x for x in self.sessions if x is not s]
                save_sessions(self.sessions)
                self._rebuild_keeping(ticked)
                self._toast(f"Removed {name}")
        dlg.connect("response", resp)
        dlg.present()


def app_id():
    """One window per list: starting the launcher again raises the window that has the same config
    folder open. A list in another folder (a throwaway XDG_CONFIG_HOME for trying things) gets an
    id, and so a window, of its own, and never raises or shows the real one."""
    folder = _XDG_CONFIG.expanduser().resolve()
    if folder == (Path.home() / ".config").resolve():
        return APP_ID
    return f"{APP_ID}.Config{hashlib.sha256(str(folder).encode()).hexdigest()[:10]}"


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=app_id(), flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        win = self.get_active_window()
        if win is None:
            win = Window(self)
            if load_monitor():   # move the launcher's own window once, if it gets focus within 5 s
                # GTK keeps this flag current on the main thread; the move's worker thread only reads
                # it (it never calls GTK), and checks it again just before pressing the shortcut
                state = {"active": False, "started": False, "until": time.monotonic() + 5.0}

                def focus_changed(w, _pspec):
                    state["active"] = w.is_active()
                    if state["active"] and not state["started"] and time.monotonic() < state["until"]:
                        state["started"] = True
                        threading.Thread(target=move_when_focused, daemon=True,
                                         args=(lambda _t=None: state["active"], "launcher window",
                                               max(0.1, state["until"] - time.monotonic()))).start()
                win.connect("notify::is-active", focus_changed)
        win.present()


def autostart_main(argv):
    """--autostart: open the entries marked to start at login, the way the launcher is set to open."""
    picked = [s for s in load_sessions() if s.get("autostart")]
    if not picked:
        return []
    if not DRY_RUN:
        time.sleep(5)   # give the desktop a moment to finish starting
    return open_entries(picked)


def open_entries(picked):
    """Open `picked` the way the launcher is set to open (Open in). Returns the errors."""
    mode = load_mode()
    if mode == "kitty":
        return kitty_attach(picked)
    if mode == "tabs":
        return launch_tabs(picked)
    return [e for e in (launch(s) for s in picked) if e]


def entry_name(s):
    """The name an entry goes by for --list and --open: its name, or (as in the window) the last part
    of its folder. Always one line of text, whatever a hand-edited list holds (a number, a tab or a
    line break in a name): runs of spaces count as one space."""
    folder = str(s["folder"])
    return " ".join(str(s.get("name") or "").split()) or " ".join(Path(folder).name.split()) or folder


def list_entries(sessions=None):
    """--list: the saved entries, for people and scripts (names, kinds, stars; no folders or IDs)."""
    return [{"name": entry_name(s), "kind": str(s.get("kind") or "claude"), "favorite": bool(s.get("star")),
             "autostart": bool(s.get("autostart"))} for s in (load_sessions() if sessions is None else sessions)]


def find_entry(name):
    """--open NAME: the one saved entry called `name` (case and outer spaces ignored), or an error.
    When names differ only in capitals ("docs" and "Docs"), the one spelled exactly as asked wins."""
    sessions = load_sessions()
    asked = " ".join(name.split())
    hits = [s for s in sessions if entry_name(s).casefold() == asked.casefold()]
    exact = [s for s in hits if entry_name(s) == asked]
    if len(exact) == 1:
        hits = exact
    if len(hits) == 1:
        return hits[0], None
    names = ", ".join(repr(e["name"]) for e in list_entries(sessions))
    if not hits:
        return None, f"No entry called {name!r}. Saved entries: {names or 'none'}"
    return None, f"{len(hits)} entries are called {name!r}; rename one in the launcher so they differ"


def log(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


USAGE = f"""Usage: terminal-launcher.py [option]
With no option, the {APP_NAME} window opens.
  --all          open every entry in the list as tabs of one terminal window
  --all-windows  open every entry in a window of its own
  --autostart    open the entries marked "Start when I log in" (what the login entry runs)
  --open NAME    open the saved entry called NAME, the way the launcher is set to open
  --list         print the saved entries: name, kind, ★ for favorites (--json: as JSON)
  --dry-run      with any of these: only print what would open
  --sounds       make and play the launcher's sounds, one after another
  --help         show this help"""


if __name__ == "__main__":
    args = sys.argv[1:]
    if hasattr(sys.stdout, "reconfigure"):          # a ★ or a name the terminal's encoding lacks
        sys.stdout.reconfigure(errors="backslashreplace")   # is printed escaped instead of crashing
    open_name = None
    for i, a in enumerate(list(args)):               # --open NAME or --open=NAME
        if a.startswith("--open="):
            open_name, args = a[7:], args[:i] + args[i + 1:]
            break
        if a == "--open":
            if i + 1 >= len(args):
                print(f"--open needs the name of an entry\n\n{USAGE}", file=sys.stderr)
                sys.exit(2)
            open_name, args = args[i + 1], args[:i] + args[i + 2:]
            break
    if open_name is not None and not open_name.strip():
        print(f"--open needs the name of an entry\n\n{USAGE}", file=sys.stderr)
        sys.exit(2)
    if "--help" in args or "-h" in args:            # (after --open, so an entry may be called --help)
        print(USAGE)
        sys.exit(0)
    unknown = [a for a in args if a not in ("--all", "--all-windows", "--autostart", "--dry-run", "--sounds",
                                            "--list", "--json")]
    if unknown:
        print(f"Unknown option: {unknown[0]}\n\n{USAGE}", file=sys.stderr)
        sys.exit(2)
    if "--json" in args and "--list" not in args:
        print(f"--json goes with --list\n\n{USAGE}", file=sys.stderr)
        sys.exit(2)
    DRY_RUN = "--dry-run" in args
    READ_ONLY = "--list" in args or (DRY_RUN and (open_name is not None or bool(
        {"--autostart", "--all", "--all-windows"} & set(args))))
    if "--sounds" in args:   # hear the launcher's sounds, one after another
        for name in list(SOUNDS) + list(SOUND_MAKERS):
            print(f"{name}: {sound_file(name)}")
            play_sound(name)
            time.sleep(0.8)
        sys.exit(0)
    if "--list" in args:
        rows = list_entries()
        if CONFIG.name in LOAD_PROBLEMS:            # unreadable (stderr says why): not an empty list
            sys.exit(1)
        if "--json" in args:                        # plain ASCII unless the output is UTF-8
            utf8 = (sys.stdout.encoding or "").lower().replace("-", "") == "utf8"
            print(json.dumps(rows, ensure_ascii=not utf8))
        else:
            for r in rows:
                print("\t".join([r["name"], r["kind"]] + (["★"] if r["favorite"] else [])))
        sys.exit(0)
    if open_name is not None:
        entry, err = find_entry(open_name)
        errs = [err] if err else open_entries([entry])
        for e in errs:
            print(e, file=sys.stderr)
        sys.exit(2 if err else 1 if errs else 0)
    if "--autostart" in args:
        errs = autostart_main(args)
        if not DRY_RUN:
            log("login start: " + ("; ".join(errs) if errs else "ok"))
        for e in errs:
            print(e, file=sys.stderr)
        sys.exit(1 if errs else 0)
    if "--all" in args or "--all-windows" in args:  # quick launch, no launcher window
        sessions = load_sessions()
        if not sessions:                            # an empty list isn't a failure (as with --autostart);
            bad = LOAD_PROBLEMS.get(CONFIG.name)    # one that can't be read is
            print(f"Nothing to open: {bad}" if bad else "Nothing to open: the list is empty", file=sys.stderr)
            sys.exit(1 if bad else 0)
        if "--all-windows" in args:
            errs = [e for e in (launch(s) for s in sessions) if e]
        else:
            errs = launch_tabs(sessions)
        for e in errs:
            print(e, file=sys.stderr)
        sys.exit(1 if errs else 0)
    sys.exit(App().run([sys.argv[0]]))
