#!/usr/bin/env bash
# check.sh: Terminal Launcher's checks, the same ones the Gauntlet runs on every pull request.
# Nothing touches your real list, your terminals or your kitty window: everything runs against a
# throwaway HOME and config, with stub terminals first on PATH, and the window test runs on a hidden
# X display (Xvfb).
#
#   bash scripts/check.sh           syntax, dry-run launches in every Open-in mode, the login entry,
#                                   no personal data, and the window test (skipped without xvfb-run)
#   bash scripts/check.sh --quick   the same without the window test
set -uo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
APP="$REPO/terminal-launcher.py"
QUICK=0; [ "${1:-}" = --quick ] && QUICK=1
fails=0
ok()   { printf '  ok    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fails=$((fails + 1)); }
skip() { printf '  skip  %s\n' "$1"; }
check() { local name="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$name"; else bad "$name"; fi; }

T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
export HOME="$T/home" XDG_CONFIG_HOME="$T/cfg" XDG_CACHE_HOME="$T/cache"
CFG="$XDG_CONFIG_HOME/terminal-launcher"
mkdir -p "$HOME/Projects/web site" "$CFG" "$T/bin"
# Stub terminals: present so every mode picks the same program on any machine, and harmless if run.
# The stub kitty answers "no such window" to `kitty @ ls`, so the real kitty is never asked.
for t in kitty cosmic-term gnome-terminal; do printf '#!/bin/sh\nexit 1\n' > "$T/bin/$t"; chmod +x "$T/bin/$t"; done
# Stub sound players: they write down what they were asked to play instead of making a noise.
for p in pw-play paplay aplay; do printf '#!/bin/sh\necho "%s $*" >> "%s/played.log"\n' "$p" "$T" > "$T/bin/$p"; chmod +x "$T/bin/$p"; done
export PATH="$T/bin:$PATH" TL_PLAYED="$T/played.log"
unset WAYLAND_DISPLAY

echo "Syntax"
check "terminal-launcher.py compiles" python3 -m py_compile "$APP"
for s in "$REPO"/install.sh "$REPO"/scripts/*.sh; do check "bash -n $(basename "$s")" bash -n "$s"; done
if command -v appstreamcli >/dev/null; then
  check "appstreamcli validate --pedantic --no-net the metainfo file" appstreamcli validate --pedantic --no-net "$REPO/assets/net.vyechi.TerminalLauncher.metainfo.xml"
else skip "appstreamcli validate (appstreamcli not installed)"; fi

echo "Dry-run launches"
P="$HOME/Projects/web site"
cat > "$CFG/sessions.json" <<EOF
[{"name": "Agent", "folder": "$P", "kind": "omp", "autostart": true},
 {"name": "Monitor", "folder": "$P", "kind": "command", "command": "htop", "autostart": true},
 {"name": "Resume", "folder": "$P", "kind": "claude", "session": "0a1b2c3d", "autostart": true},
 {"name": "Codex", "folder": "$P", "kind": "codex", "session": "4e5f6a7b", "autostart": true},
 {"name": "Antigravity", "folder": "$P", "kind": "agy", "session": "9c8d7e6f", "autostart": true},
 {"name": "Not at login", "folder": "$P", "kind": "command", "command": "echo NOT-AT-LOGIN"}]
EOF
for mode in kitty tabs windows; do
  echo "{\"open_mode\": \"$mode\"}" > "$CFG/settings.json"
  out="$(python3 "$APP" --autostart --dry-run 2>&1)"; rc=$?
  [ $rc -eq 0 ] && ok "$mode: exits 0" || { bad "$mode: exit $rc"; printf '%s\n' "$out" | sed 's/^/        /'; }
  for want in "omp;" "htop;" "claude --resume 0a1b2c3d --name Resume" "codex resume -- 4e5f6a7b" "agy --conversation=9c8d7e6f"; do
    grep -qF -- "$want" <<< "$out" && ok "$mode: runs $want" || bad "$mode: missing $want"
  done
  grep -q "NOT-AT-LOGIN" <<< "$out" && bad "$mode: opened an entry not marked for login" || ok "$mode: only login entries"
done
grep -q "kitty" <<< "$(echo '{"open_mode": "kitty"}' > "$CFG/settings.json"; python3 "$APP" --autostart --dry-run 2>&1)" \
  && ok "kitty mode names kitty" || bad "kitty mode doesn't name kitty"
check "--all --dry-run exits 0" python3 "$APP" --all --dry-run
# --list and --open NAME: one entry by name (what agents and scripts use), never folders or IDs
echo '{"open_mode": "windows"}' > "$CFG/settings.json"
out="$(python3 "$APP" --list)"
[ "$(head -1 <<< "$out")" = "$(printf 'Agent\tomp')" ] && [ "$(wc -l <<< "$out")" = 6 ] \
  && ! grep -qF -e "$P" -e 0a1b2c3d <<< "$out" && ok "--list: names and kinds, no folders or IDs" || bad "--list: $out"
python3 "$APP" --list --json | python3 -c 'import json,sys; r=json.load(sys.stdin); assert r[2] == {"name": "Resume", "kind": "claude", "favorite": False, "autostart": True}, r' \
  && ok "--list --json" || bad "--list --json"
out="$(python3 "$APP" --open " resume " --dry-run 2>&1)"; rc=$?
[ $rc = 0 ] && grep -qF "claude --resume 0a1b2c3d --name Resume" <<< "$out" && ! grep -q "omp;" <<< "$out" \
  && ok "--open NAME opens just that entry (case and spaces ignored)" || bad "--open NAME (rc=$rc): $out"
out="$(python3 "$APP" --dry-run --open=Monitor 2>&1)"; grep -q "htop;" <<< "$out" && ok "--open=NAME" || bad "--open=NAME: $out"
out="$(python3 "$APP" --open Nobody --dry-run 2>&1)"; rc=$?
[ $rc = 2 ] && grep -q "No entry called 'Nobody'. Saved entries: 'Agent'" <<< "$out" && ok "--open with an unknown name says so (exit 2)" || bad "--open unknown (rc=$rc)"
out="$(python3 "$APP" --open --help --dry-run 2>&1)"; rc=$?
[ $rc = 2 ] && grep -q "No entry called '--help'" <<< "$out" && ok "--open --help: a name, not the help" || bad "--open --help (rc=$rc): $out"
out="$(python3 "$APP" --open 2>&1)"; rc=$?
[ $rc = 2 ] && grep -q "needs the name" <<< "$out" && ok "--open without a name says so (exit 2)" || bad "--open alone (rc=$rc)"
# A hand-edited list (no name, a number or null for a name or kind) and the edges around it, in a
# config folder of their own so the list above stays as it is.
ODD="$T/odd"; mkdir -p "$ODD/terminal-launcher"; echo '{"open_mode": "windows"}' > "$ODD/terminal-launcher/settings.json"
cat > "$ODD/terminal-launcher/sessions.json" <<EOF
[{"folder": "$P", "kind": "command", "command": "htop"},
 {"name": 5, "folder": "$P", "kind": null},
 {"name": "Caf\u00e9 \ud83d\ude00", "folder": "$P", "kind": "terminal", "star": true},
 {"name": "two\tparts\nhere", "folder": "$P", "kind": "command", "command": "echo parts"}]
EOF
odd() { XDG_CONFIG_HOME="$ODD" python3 "$APP" "$@"; }
out="$(odd --list 2>&1)"; rc=$?
[ $rc = 0 ] && [ "$(sed -n 1p <<< "$out")" = "$(printf 'web site\tcommand')" ] && [ "$(sed -n 2p <<< "$out")" = "$(printf '5\tclaude')" ] \
  && [ "$(sed -n 4p <<< "$out")" = "$(printf 'two parts here\tcommand')" ] && [ "$(wc -l <<< "$out")" = 4 ] \
  && ok "--list: an entry without a name goes by its folder's last part; a number, a tab or a line break in a name still gives one line each" || bad "--list, odd list (rc=$rc): $out"
for mode in kitty tabs windows; do
  echo "{\"open_mode\": \"$mode\"}" > "$ODD/terminal-launcher/settings.json"
  out="$(odd --open 5 --dry-run 2>&1)"; rc=$?; out2="$(odd --open "Two  parts here" --dry-run 2>&1)"; rc2=$?
  [ $rc = 0 ] && grep -q "claude" <<< "$out" && ! grep -q Traceback <<< "$out" && [ $rc2 = 0 ] && grep -q "echo parts" <<< "$out2" \
    && ok "$mode: --open opens an entry whose name is a number, and one with a tab and a line break in its name" || bad "$mode: --open, odd names (rc=$rc, $rc2): $out | $out2"
done
out="$(odd --open "WEB SITE" --dry-run 2>&1)"; rc=$?
[ $rc = 0 ] && grep -q "htop;" <<< "$out" && ok "--open finds an entry without a name by its folder's last part" || bad "--open, nameless entry (rc=$rc): $out"
# Two entries whose names differ only in capitals: the exact spelling picks one, another spelling none
TW="$T/twins"; mkdir -p "$TW/terminal-launcher"; echo '{"open_mode": "windows"}' > "$TW/terminal-launcher/settings.json"
cat > "$TW/terminal-launcher/sessions.json" <<EOF
[{"name": "docs", "folder": "$P", "kind": "command", "command": "echo lower"},
 {"name": "Docs", "folder": "$P", "kind": "command", "command": "echo upper"}]
EOF
out="$(XDG_CONFIG_HOME="$TW" python3 "$APP" --open Docs --dry-run 2>&1)"; rc=$?
out2="$(XDG_CONFIG_HOME="$TW" python3 "$APP" --open DOCS --dry-run 2>&1)"; rc2=$?
[ $rc = 0 ] && grep -q "echo upper" <<< "$out" && ! grep -q "echo lower" <<< "$out" && [ $rc2 = 2 ] && grep -q "2 entries are called 'DOCS'" <<< "$out2" \
  && ok "--open: of two names that differ in capitals, the exact one opens; another spelling opens neither (exit 2)" || bad "--open twins (rc=$rc, $rc2): $out | $out2"
for a in "--open=" "--open=  "; do
  out="$(odd "$a" --dry-run 2>&1)"; rc=$?
  [ $rc = 2 ] && grep -q "needs the name" <<< "$out" && ! grep -q "would start" <<< "$out" \
    && ok "'$a' (a blank name) opens nothing (exit 2)" || bad "'$a' (rc=$rc): $out"
done
out="$(odd --json --all --dry-run 2>&1)"; rc=$?
[ $rc = 2 ] && grep -q "goes with --list" <<< "$out" && ! grep -q "would start" <<< "$out" \
  && ok "--json without --list is refused (exit 2)" || bad "--json without --list (rc=$rc): $out"
# Output that isn't UTF-8 (PYTHONIOENCODING stands in for an old locale): escaped, never a crash
out="$(PYTHONIOENCODING=latin-1 python3 "$APP" --help 2>&1)"; rc=$?
[ $rc = 0 ] && grep -q -- "--list" <<< "$out" && ok "--help prints where ★ can't be encoded" || bad "--help, latin-1 (rc=$rc)"
PYTHONIOENCODING=latin-1 odd --list > /dev/null 2>&1 && ok "--list prints where a name can't be encoded" || bad "--list, latin-1"
PYTHONIOENCODING=ascii odd --list --json | python3 -c 'import json,sys; r=json.load(sys.stdin); assert r[2]["name"] == "Caf\u00e9 \U0001f600" and r[2]["favorite"], r' \
  && ok "--list --json stays valid JSON where the output isn't UTF-8" || bad "--list --json, ascii"
# A list that can't be read is an error, not an empty list
BRK="$T/brk"; mkdir -p "$BRK/terminal-launcher"; echo '[{"name": "Agent",' > "$BRK/terminal-launcher/sessions.json"
for a in "--list" "--list --json"; do
  out="$(XDG_CONFIG_HOME="$BRK" python3 "$APP" $a 2> "$T/brk.err")"; rc=$?
  [ $rc = 1 ] && [ -z "$out" ] && grep -q "can't read" "$T/brk.err" && ok "$a: a list that can't be read says so (exit 1), not an empty list" || bad "$a, broken list (rc=$rc): $out"
done
# --list and dry runs only look: no file is made, changed or backed up (fresh, broken or pre-rename setups)
looks() { XDG_CONFIG_HOME="$LK" python3 "$APP" "$@" 2>&1; }
snap() { (cd "$LK" && find . -printf '%p %T@ %s\n' | sort); }
for setup in fresh broken old; do
  LK="$T/look-$setup"; mkdir -p "$LK/autostart"; echo keep > "$LK/autostart/net.vyechi.TerminalLauncher.desktop"
  case $setup in
    broken) mkdir "$LK/terminal-launcher"; echo '[{' | tee "$LK/terminal-launcher/sessions.json" > "$LK/terminal-launcher/settings.json" ;;
    old) mkdir "$LK/claude-launcher"; echo "[{\"name\": \"Old one\", \"folder\": \"$P\", \"kind\": \"omp\"}]" > "$LK/claude-launcher/sessions.json"
         echo '{"open_mode": "windows"}' > "$LK/claude-launcher/settings.json" ;;
  esac
  before="$(snap)"; out="$(looks --list; looks --open "Old one" --dry-run; looks --all-windows --dry-run; looks --autostart --dry-run)"
  [ "$before" = "$(snap)" ] && ok "--list and dry runs write nothing ($setup setup)" || bad "--list or a dry run wrote files ($setup): $(snap)"
done
grep -q "^Old one" <<< "$out" && grep -q "would start.*omp" <<< "$out" && ok "--list and --open read a list from before the rename" || bad "old list: $out"
# An entry without a name goes by its folder, spelled the same by --list and --open
NN="$T/noname"; mkdir -p "$NN/terminal-launcher" "$T/two  parts"
echo "[{\"folder\": \"$T/two  parts\", \"kind\": \"omp\"}, {\"folder\": \"/\", \"kind\": \"terminal\"}]" > "$NN/terminal-launcher/sessions.json"
echo '{"open_mode": "windows"}' > "$NN/terminal-launcher/settings.json"
nn() { XDG_CONFIG_HOME="$NN" python3 "$APP" "$@" 2>&1; }
[ "$(nn --list | cut -f1)" = "$(printf 'two parts\n/')" ] && nn --open "two parts" --dry-run | grep -q "would start" && nn --open / --dry-run | grep -q "would start" \
  && ok "nameless entries: --open takes what --list shows (odd spaces, the root folder)" || bad "nameless entries: $(nn --list)"
# tools/tl-mcp, the MCP tool server written in Blood (experimental): built with a throwaway store,
# then a scripted session against this throwaway list; open_entry only ever with dry_run.
BLOOD_WANT=$(sed -n 's/.*toolchain: *"\([0-9.]*\)".*/\1/p' "$REPO/tools/tl-mcp/package.blood")
if command -v blood >/dev/null && ! blood --version 2>/dev/null | grep -qF "blood $BLOOD_WANT "; then
  skip "tl-mcp, the Blood MCP tool server (needs blood $BLOOD_WANT, this is $(blood --version 2>/dev/null | cut -d' ' -f2))"
elif command -v blood >/dev/null; then
  B="$T/blood"; mkdir -p "$B"
  bl() { (cd "$REPO/tools/tl-mcp" && BLOOD_DB="$B/db" BLOOD_TOOLCHAIN_AUTO=0 blood "$@" </dev/null); }
  check "tl-mcp: blood test" bl test
  if bl build -o "$B/tl-mcp" > "$B/build.log" 2>&1; then
    ok "tl-mcp: builds"
    { printf '%s\n' \
        '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"check","version":"1"}}}' \
        '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
        '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
        '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"list_entries","arguments":{}}}' \
        '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"open_entry","arguments":{"name":" monitor ","dry_run":true}}}' \
        '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"open_entry","arguments":{"name":"Nobody","dry_run":true}}}' \
        '{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"open_entry","arguments":{"name":"--all","dry_run":true}}}' \
        '{"jsonrpc":"2.0","id":"x","method":"no/such/method"}'
      printf '{"jsonrpc": oops\n'; } | "$B/tl-mcp" "$APP" > "$B/out.jsonl" 2> "$B/err.log"; rc=$?
    if python3 - "$B/out.jsonl" "$rc" "$APP" <<'EOF'
import json, subprocess, sys
out, rc, app = sys.argv[1], int(sys.argv[2]), sys.argv[3]
assert rc == 0, f"exit {rc}"
r = [json.loads(line) for line in open(out)]          # every stdout line is one JSON reply
assert [x.get("id") for x in r] == [1, 2, 3, 4, 5, 6, "x", None], [x.get("id") for x in r]   # no reply to the notification
init = r[0]["result"]
assert init["protocolVersion"] == "2025-06-18" and init["capabilities"] == {"tools": {}}, init
assert init["serverInfo"] == {"name": "terminal-launcher", "version": "0.1.0"}, init
tools = {t["name"]: t for t in r[1]["result"]["tools"]}
assert set(tools) == {"list_entries", "open_entry"} and tools["open_entry"]["inputSchema"]["required"] == ["name"], tools
text = lambda x: x["result"]["content"][0]["text"]
listed = json.loads(text(r[2]))                         # the throwaway list, the same as --list --json
assert not r[2]["result"]["isError"] and listed == json.loads(subprocess.check_output(["python3", app, "--list", "--json"])), listed
assert "Not at login" in [e["name"] for e in listed], listed
assert not r[3]["result"]["isError"] and "would start:" in text(r[3]) and "htop;" in text(r[3]) and "omp;" not in text(r[3]), r[3]
assert r[4]["result"]["isError"] and "No entry called 'Nobody'" in text(r[4]), r[4]
assert r[5]["result"]["isError"] and "No entry called '--all'" in text(r[5]), r[5]   # a name is never read as an option
assert r[6]["error"]["code"] == -32601 and r[7]["error"]["code"] == -32700, r[6:]
EOF
    then ok "tl-mcp: a scripted session (initialize, tools/list, list_entries, open_entry dry runs, errors)"
    else bad "tl-mcp: scripted session:"; sed 's/^/        /' "$B/out.jsonl" "$B/err.log" | tail -20; fi
    # Like a real client: stdin stays open, and each reply must come before the next question.
    coproc TL { "$B/tl-mcp" "$APP" 2> /dev/null; }
    a=""; b=""
    echo '{"jsonrpc":"2.0","id":1,"method":"ping"}' >&"${TL[1]}"; read -t 5 -r a <&"${TL[0]}"
    echo '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"list_entries"}}' >&"${TL[1]}"; read -t 10 -r b <&"${TL[0]}"
    pid=$TL_PID; exec {TL[1]}>&-; wait "$pid"; rc=$?
    [ "$a" = '{"jsonrpc":"2.0","id":1,"result":{}}' ] && grep -q '"id":2,.*Not at login' <<< "$b" && [ $rc = 0 ] \
      && ok "tl-mcp: answers each line at once while stdin stays open, and exits 0 when it closes" || bad "tl-mcp live session (rc=$rc): $a | $b"
    "$B/tl-mcp" < /dev/null > /dev/null 2>&1; rc=$?
    [ $rc = 2 ] && ok "tl-mcp: without the app's path, says how to use it (exit 2)" || bad "tl-mcp without arguments (rc=$rc)"
    # One line that's too long (5 MB, with a real message at its end) gets one parse error; the next line is answered.
    { head -c 5000000 /dev/zero | tr '\0' ' '; printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"ping"}' '{"jsonrpc":"2.0","id":2,"method":"ping"}'; } \
      | "$B/tl-mcp" "$APP" 2> /dev/null > "$B/long.jsonl"
    python3 -c 'import json,sys; r=[json.loads(l) for l in open(sys.argv[1])]; assert [x["id"] for x in r] == [None, 2] and r[0]["error"]["code"] == -32700, r' "$B/long.jsonl" \
      && ok "tl-mcp: a line that's too long gets one parse error, and its tail isn't read as a message" || bad "tl-mcp: long line: $(cut -c1-200 "$B/long.jsonl")"
    # The limit is 4 MiB: a line of exactly that is answered, one byte more is refused, even when its newline comes with it.
    python3 -c 'import sys; m=lambda i, n: (b"{\"jsonrpc\":\"2.0\",\"id\":%d,\"method\":\"ping\"}" % i).rjust(n) + b"\n"; sys.stdout.buffer.write(m(1, 4194304) + m(2, 4194305) + m(3, 60))' \
      | "$B/tl-mcp" "$APP" 2> /dev/null > "$B/limit.jsonl"
    python3 -c 'import json,sys; r=[json.loads(l) for l in open(sys.argv[1])]; assert [x["id"] for x in r] == [1, None, 3], r' "$B/limit.jsonl" \
      && ok "tl-mcp: a line at the limit is answered, one byte over is refused" || bad "tl-mcp: line limit: $(cut -c1-200 "$B/limit.jsonl")"
    # A list that can't be read comes back as a tool error, never as an empty list.
    out="$(echo '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_entries"}}' | XDG_CONFIG_HOME="$BRK" "$B/tl-mcp" "$APP" 2> /dev/null)"
    grep -q '"isError":true' <<< "$out" && grep -q "can't read" <<< "$out" \
      && ok "tl-mcp: list_entries on a list that can't be read is an error" || bad "tl-mcp: broken list: $out"
  else bad "tl-mcp: build:"; sed 's/^/        /' "$B/build.log" | tail -10; fi
else skip "tl-mcp, the Blood MCP tool server (blood not installed)"; fi
if command -v blood-scanner >/dev/null; then
  check "tl-mcp: blood-scanner scan (no high or critical findings)" blood-scanner scan --fail-on-severity high "$REPO/tools/tl-mcp"
else skip "tl-mcp: blood-scanner scan (blood-scanner not installed)"; fi
# --dry-run only prints: the list, the settings and the login entry stay exactly as they were
check "--dry-run writes nothing (--autostart, --all, --all-windows, --sounds; tabs and kitty)" python3 - "$APP" "$CFG" "$XDG_CONFIG_HOME" "$P" <<'EOF'
import json, os, sys
APP, CFG, XDG_CONFIG_HOME, P = sys.argv[1:5]
S, T = CFG + "/sessions.json", CFG + "/settings.json"
A = XDG_CONFIG_HOME + "/autostart/net.vyechi.TerminalLauncher.desktop"
def read(p): return open(p, "rb").read() if os.path.exists(p) else None
def write(p, b):
    if b is None:
        if os.path.exists(p): os.remove(p)
    else: open(p, "wb").write(b)
orig = [read(p) for p in (S, T, A)]
json.dump([{"name": "Agent", "folder": P, "kind": "terminal", "autostart": True}], open(S, "w"))
ok = True
for mode in ("tabs", "kitty"):
    json.dump({"open_mode": mode}, open(T, "w"))
    before = [read(p) for p in (S, T, A)]
    for a in ("--autostart", "--all", "--all-windows", "--sounds"):
        if os.system(f'"{sys.executable}" "{APP}" {a} --dry-run >/dev/null 2>&1'): ok = False
    if [read(p) for p in (S, T, A)] != before: ok = False
for p, b in zip((S, T, A), orig): write(p, b)
sys.exit(0 if ok else 1)
EOF
# Move to monitor: with --dry-run it only prints the shortcut (it never touches /dev/uinput here)
out="$(printf '{"open_mode": "kitty", "move_to_monitor": "down"}' > "$CFG/settings.json"; python3 "$APP" --autostart --dry-run 2>&1)"
grep -q "would press Super+Shift+Alt+Down" <<< "$out" && ok "Move to monitor: a new kitty window is moved (dry-run)" \
  || { bad "Move to monitor didn't press the shortcut"; printf '%s\n' "$out" | sed 's/^/        /'; }
python3 - "$APP" <<'EOF' && ok "one window per list: another config folder gets an id (and a window) of its own" || bad "app id"
import importlib.util, sys
from pathlib import Path
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
from gi.repository import Gio
tl._XDG_CONFIG = Path.home() / ".config"
assert tl.app_id() == tl.APP_ID, "the real list raises the open window"
tl._XDG_CONFIG = Path("/nonexistent/throwaway")
other = tl.app_id()
assert other != tl.APP_ID and Gio.Application.id_is_valid(other), other
tl._XDG_CONFIG = Path("/nonexistent/throwaway/")
assert tl.app_id() == other, "the same folder, the same window"
EOF
python3 - "$APP" <<'EOF' && ok "Move to monitor: a real 5 s deadline, and no press once focus is gone" || bad "Move to monitor timing"
# The real press_move_shortcut is replaced: nothing here touches /dev/uinput.
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
pressed = []
def fake_press(direction, still_focused=lambda: True):
    if not still_focused():
        return "skipped, it lost focus before the shortcut"
    pressed.append(direction)
tl.press_move_shortcut = fake_press
t0 = time.monotonic()                                   # a slow focus query can't stretch the wait
tl.move_when_focused(lambda timeout: time.sleep(min(timeout, 3.0)) or False, "test", wait=1.0)
assert time.monotonic() - t0 < 1.6 and not pressed, time.monotonic() - t0
tl.move_when_focused(lambda timeout: time.sleep(timeout + 0.2) or True, "test", wait=0.5)
assert not pressed, "moved on a focus answer that came after the deadline"
answers = iter([True, False])                          # focused at first, gone just before the press
tl.move_when_focused(lambda timeout: next(answers, False), "test", wait=1.0)
assert not pressed, "pressed although focus moved away"
tl.move_when_focused(lambda timeout: True, "test", wait=1.0)
assert pressed == ["down"], pressed
log = tl.LOG.read_text()
assert "skipped, it never had focus" in log and "lost focus" in log, log
EOF
echo '{"open_mode": "kitty"}' > "$CFG/settings.json"
check "--all-windows --dry-run exits 0" python3 "$APP" --all-windows --dry-run
[ "$(python3 "$APP" --sounds --dry-run | grep -c '\.wav$')" -ge 5 ] && [ ! -s "$T/played.log" ] \
  && ok "--sounds --dry-run makes the sound files and plays nothing" || bad "--sounds --dry-run"

echo "Byte watching kitty (from made-up kitty @ ls data; no kitty is asked)"
python3 - "$APP" <<'EOF' && ok "command names only, env never read; finished, failed, typo, fixed, push, agent done" || bad "watching kitty"
import importlib.util, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
sc = tl.short_cmd
assert sc("npm run build -- --watch") == "npm run build", sc("npm run build -- --watch")
assert sc("sudo apt upgrade -y") == "apt upgrade" and sc("FOO=bar git push origin main") == "git push"
assert sc("curl -H 'X-Note: hello' https://example.org") == "curl" and sc("/usr/bin/make test") == "make test"
assert sc("cargo build --release") == "cargo build" and sc("") == "" and sc("echo 'unclosed") == "echo"
assert sc("sleep 4; make test") == "make test" and sc("cd app && npm test | tee log") == "npm test", sc("sleep 4; make test")
B = tl.busy_cmd
assert B("cargo test") and B("npm run build:prod") and B("pytest") and B("make check") and B("npm install")
assert not B("git checkout") and not B("git status") and not B("ls"), "busy words matched inside other words"
class Boom(dict):
    def __getitem__(self, k): raise AssertionError("read env")
    def get(self, *a): raise AssertionError("read env")
def ls(prompt, cmd, status, fg="bash", title="API server"):
    return [{"tabs": [{"title": title, "title_overridden": True, "windows": [{"id": 7, "at_prompt": prompt, "last_reported_cmdline": cmd,
             "last_cmd_exit_status": status, "env": Boom(), "foreground_processes": [{"cmdline": [fg, "x"]}]}]}]}]
P = tl.parse_kitty_ls
def run(*steps):
    """steps: (seconds, kitty ls data); returns every event text, in order"""
    out, prev = [], None
    for t, data in steps:
        snap = P(data)
        if prev is not None:
            out += [e[2] for e in tl.watch_events(prev, snap, t)]
        else:
            tl.watch_events({}, snap, t)
        prev = snap
    return out
idle = ls(True, "ls", 0)
ev = run((0, idle), (2, ls(False, "npm run build", 0)), (40, ls(True, "npm run build", 0)))
assert ev[0].startswith("npm run build is running in API server") and ev[1] == "✓ npm run build finished in API server (38 s).", ev
ev = run((0, idle), (2, ls(False, "cargo test", 0)), (9, ls(True, "cargo test", 101)),
         (12, ls(False, "cargo test", 0)), (30, ls(True, "cargo test", 0)))
assert any("✗ cargo test failed in API server (exit 101)" in e for e in ev) and ev[-1] == "Fixed it! cargo test works now in API server.", ev
assert run((0, idle), (2, ls(False, "gti status", 0)), (3, ls(True, "gti status", 127))) == ["gti isn't a command here. A typo?"]
assert run((0, idle), (2, ls(False, "git push origin main", 0)), (5, ls(True, "git push origin main", 0)))[-1] == "Pushed from API server. Off it goes!"
assert run((0, idle), (2, ls(False, "ls -la", 0)), (3, ls(True, "ls -la", 0))) == [], "quick commands stay quiet"
assert run((0, idle), (2, ls(False, "git checkout x", 0)), (3, ls(True, "git checkout x", 1))) == [], \
    "a quick failed git checkout counted as a long task (check)"
assert run((0, idle), (2, ls(True, "gti status", 127))) == ["gti isn't a command here. A typo?"], "missed a quick typo"
assert run((0, idle), (2, ls(True, "git push", 0)))[-1] == "Pushed from API server. Off it goes!"
assert run((0, ls(True, "make", 0)), (2, ls(True, "make", 0))) == [], "nothing new, nothing said"
ev = run((0, ls(False, "claude --resume x", None, fg="claude")), (60, ls(True, "claude --resume x", 0)))
assert ev == ["Claude in API server is done. It might want you."], ev
ev = run((0, ls(False, "codex resume x", None, fg="codex")), (60, ls(True, "codex resume x", 0)))
assert ev == ["Codex in API server is done. It might want you."], ev
ev = run((0, ls(False, "agy --conversation=x", None, fg="agy")), (60, ls(True, "agy --conversation=x", 0)))
assert ev == ["Antigravity in API server is done. It might want you."], ev
assert P("not json") == {} and P([{"tabs": [{"windows": [{}]}]}])[None]["tab"] == "a tab"
win = lambda title, over, cwd: [{"tabs": [{"title": title, "title_overridden": over, "windows": [{"id": 1, "cwd": cwd}]}]}]
assert P(win("make test SECRET=1", False, "/srv/web-site"))[1]["tab"] == "web-site", "used kitty's automatic title"
assert P(win("x", False, "/srv/web-site"), {"/srv/web-site": "Website redesign"})[1]["tab"] == "Website redesign"
assert P(win("Docs site", True, "/srv/docs"))[1]["tab"] == "Docs site"
EOF

echo "Byte roaming (where it can go, how it walks)"
python3 - "$APP" <<'EOF' && ok "walks at its speed and arrives; floor, margins only when there's room, peeks, beside the app, outside" || bad "roaming"
import importlib.util, random, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
x, y, arrived = tl.cat_step((0, 0), (300, 0), 1.0)
assert (round(x), y, arrived) == (round(tl.CAT_SPEED), 0, False), (x, y)
assert tl.cat_step((0, 0), (3, 4), 1.0) == (3, 4, True)
assert tl.cat_route((10, 800), (680, 300), 800) == [(680, 800), (680, 300)], "floor first, then up the margin"
assert tl.cat_route((680, 300), (10, 800), 800) == [(680, 800), (10, 800)], "down first, then along the floor"
assert tl.cat_route((10, 800), (400, 800), 800) == [(400, 800)] and tl.cat_route((5, 5), (5, 5), 800) == [(5, 5)]
r, S, W, H = random.Random(1), 64, 760, 900
fx, fy = tl.cat_spot("floor", W, H, S, r)
assert 8 <= fx <= W - S - 8 and fy == H - S - 6, (fx, fy)
assert tl.cat_spot("margin", W, H, S, r, (100, 200, 560, 500), "left")[0] == (100 - S) / 2
assert tl.cat_spot("margin", W, H, S, r, (40, 200, 680, 500), "left") is None, "no room, no margin spot"
assert tl.cat_spot("margin", W, H, S, r, None) is None
px, _ = tl.cat_spot("peek", W, H, S, r, side="left"); assert -S < px < 0, px
px, _ = tl.cat_spot("peek", W, H, S, r, side="right"); assert W - S < px < W, px
assert tl.cat_spot("outside", W, H, S, r, side="right")[0] > W and tl.cat_spot("outside", W, H, S, r, side="left")[0] < -S
assert all(tl.cat_spot("floor", W, H, S, r, side="right")[0] >= W / 2 for _ in range(50)), "scoot right stays right"
assert all(tl.cat_spot("floor", W, H, S, r, side="left")[0] <= W / 2 - S for _ in range(50)), "scoot left clears the middle"
for ptr in (W / 2 - 4, W / 2 + 30, 40, W - 40):   # a scoot never ends under the pointer (CodeRabbit, PR #6)
    sd = "right" if ptr < W / 2 else "left"
    for _ in range(50):
        sx, _ = tl.cat_spot("floor", W, H, S, r, side=sd, avoid=ptr)
        assert not (sx <= ptr <= sx + S), (ptr, sx)
# With a see-through border (inset) around the app: the floor and peeks keep to the app, "beside" is out
# in the border, and margins are measured from the app's edge
G = S + 16
assert all(G + 8 <= tl.cat_spot("floor", W, H, S, r, inset=G)[0] <= W - G - S - 8 for _ in range(50)), "floor left the app"
bx, by = tl.cat_spot("beside", W, H, S, r, side="left", inset=G); assert 0 <= bx and bx + S <= G and by == H - S - 6, bx
bx, _ = tl.cat_spot("beside", W, H, S, r, side="right", inset=G); assert W - G <= bx and bx + S <= W, bx
assert tl.cat_spot("beside", W, H, S, r, side="left", inset=0) is None, "no border, nowhere beside"
px, _ = tl.cat_spot("peek", W, H, S, r, side="left", inset=G); assert G - S < px < G, px
px, _ = tl.cat_spot("peek", W, H, S, r, side="right", inset=G); assert W - G - S < px < W - G, px
assert tl.cat_spot("margin", W, H, S, r, (G + 100, 200, 400, 500), "left", inset=G)[0] == G + (100 - S) / 2
assert tl.cat_spot("margin", W, H, S, r, (100, 200, 560, 500), "left", inset=G) is None, "the border isn't margin"
# What takes clicks with the border: the card, Byte (whole pixels, covering it) and the bubble only when given
rs = tl.click_rects((G, 0, 800, 680), (0, 0), (0, 0), (8.6, 578.2), S, None)
assert rs == [(G, 0, 800, 680), (8, 578, S + 1, S + 1)], rs
rs = tl.click_rects((G, 0, 800, 680), (0, 0), (5, 7), (900, 578), S, (700, 600, 200, 60))
assert rs == [(G + 5, 7, 800, 680), (905, 585, S, S), (705, 607, 200, 60)], rs
assert len(tl.click_rects((G, 0, 800, 680), (0, 0), (0, 0), None, S, None)) == 1, "a hidden Byte takes no clicks"
# ... plus resize grips beside the card, and GTK's ring (here 12 px) above and below it
rs = tl.click_rects((G, 0, 800, 680), (0, 0), (12, 12), None, S, None, 8)
assert rs == [(G + 12, 12, 800, 680), (G + 4, 12, 8, 680), (G + 812, 12, 8, 680), (G + 4, 0, 816, 12),
              (G + 4, 692, 816, 12)], rs
assert len(tl.click_rects((G, 0, 800, 680), (0, 0), (0, 0), None, S, None, 8)) == 3, "no ring, no bands"
# Which way the grips resize: the sides, the corners, and nothing on the card or out in the border
card = (G, 0, 800, 680)
for (x, y), want in (((G - 3, 300), "w"), ((G + 803, 300), "e"), ((G - 1, 5), "nw"), ((G + 800, 675), "se"),
                     ((G - 8, 679), "sw"), ((G + 807, 0), "ne"), ((G + 5, 300), None), ((G - 9, 300), None),
                     ((G + 808, 300), None), ((G - 3, 680), None), ((10, 300), None)):
    assert tl.resize_edge(card, x, y) == want, ((x, y), tl.resize_edge(card, x, y), want)
assert set(tl.RESIZE_EDGES) == {"w", "e", "nw", "ne", "sw", "se"}
# The eyes: toward the pointer (screen directions), less right at its face, ahead with no pointer
gx, gy = tl.cat_gaze((100, 100), S, (100 + S / 2 + 500, 100 + S * 0.5)); assert gx > 0.99 and abs(gy) < 0.01
gx, gy = tl.cat_gaze((100, 100), S, (100 + S / 2, 0)); assert abs(gx) < 0.01 and gy < -0.99
gx, gy = tl.cat_gaze((100, 100), S, (100 + S / 2 - 10, 100 + S * 0.5)); assert -0.5 < gx < 0, gx
assert tl.cat_gaze((100, 100), S, None) == (0.0, 0.0)
EOF

echo "Login entry (save_sessions keeps the autostart file in step)"
python3 - "$APP" <<'EOF' && ok "created while marked, removed when none is" || bad "autostart file out of step"
import importlib.util, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
s = tl.load_sessions()
tl.save_sessions(s)
assert tl.AUTOSTART.exists(), "missing while entries are marked"
text = tl.AUTOSTART.read_text()
assert "--autostart" in text and "Exec=" in text, text
for e in s: e["autostart"] = False
tl.save_sessions(s)
assert not tl.AUTOSTART.exists(), "still there with nothing marked"
for e in s[:1]: e["autostart"] = True
tl.save_sessions(s)
EOF
python3 - "$APP" "$T" <<'EOF' && ok "a login folder that can't be written: the list is still saved, and the log says why" || bad "unwritable autostart folder"
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
blocker = os.path.join(sys.argv[2], "not-a-folder"); open(blocker, "w").close()
tl.AUTOSTART = tl.Path(blocker) / "autostart" / "x.desktop"   # its "folder" is a file: every write fails
tl.LOG = tl.Path(sys.argv[2]) / "unwritable.log"
s = tl.load_sessions(); s[0]["autostart"] = True
tl.save_sessions(s)
assert tl.load_sessions()[0]["autostart"] is True, "the list wasn't saved"
assert "couldn't update the login entry" in tl.LOG.read_text()
EOF
out="$(python3 "$APP" --help)" && grep -q "^Usage:" <<< "$out" && grep -q -- "--all-windows" <<< "$out" \
  && ok "--help lists the options and opens nothing" || bad "--help"
out="$(python3 "$APP" --dry-rn 2>&1)"; rc=$?
[ "$rc" = 2 ] && grep -q "Unknown option: --dry-rn" <<< "$out" && grep -q "^Usage:" <<< "$out" \
  && ok "a mistyped option says so (exit 2) instead of opening the window" || bad "unknown option (rc=$rc)"
if command -v desktop-file-validate >/dev/null; then
  check "desktop-file-validate the login entry" desktop-file-validate "$XDG_CONFIG_HOME/autostart/net.vyechi.TerminalLauncher.desktop"
else skip "desktop-file-validate (not installed)"; fi

echo "Odd input (hand-edited files, odd folder names, odd commands)"
python3 - "$APP" 2>/dev/null <<'EOF' && ok "odd values in a hand-edited list open as text; a busy kitty isn't a closed one; Byte names the right command" || bad "odd values, busy kitty, short_cmd"
import importlib.util, json, os, subprocess, sys, tempfile
T = tempfile.mkdtemp()
os.environ.update(HOME=T, XDG_CONFIG_HOME=T + "/cfg", XDG_CACHE_HOME=T + "/cache")
os.makedirs(T + "/cfg/terminal-launcher"); os.makedirs(T + "/p")
APP = sys.argv[1]
spec = importlib.util.spec_from_file_location("tl", APP); tl = importlib.util.module_from_spec(spec); spec.loader.exec_module(tl)
for a, b in [("sudo -u bob apt upgrade", "apt upgrade"), ("nice -n 10 make", "make"), ("if true; then make test; fi", "make test"),
             ("for f in *; do cargo build; done", "cargo build"), ("make && FOO=1", "make"), ("FOO=1", ""), ("npm run build -- --watch", "npm run build"),
             ("sudo apt upgrade -y", "apt upgrade"), ("cd app && make test | tee log", "make test"), ("env -i A=1 git push", "git push"), ("", ""),
             ("sudo -n rm notes/client.txt", "rm"), ("sudo -n apt upgrade", "apt upgrade"), ("time -p make test", "make test"),
             ("sudo --user bob apt upgrade", ""), ("exec -a nm prog x", "prog"), ("cd app && sudo -s", ""),
             ('env -S "printf %s" PRIVATEVALUE', "")]:   # never an argument
    assert tl.short_cmd(a) == b, (a, tl.short_cmd(a))
json.dump([{"name": 7, "folder": T + "/p", "kind": "codex", "session": 123, "autostart": True},
           {"name": "c", "folder": T + "/p", "kind": "command", "command": 5, "autostart": True},
           {"name": "k", "folder": T + "/p", "kind": ["x"], "autostart": True},
           {"name": "f", "folder": 123, "kind": "terminal", "autostart": True},
           {"name": "l", "folder": ["a"], "kind": "terminal", "autostart": True},
           {"name": "good", "folder": T + "/p", "kind": "terminal", "autostart": True}], open(T + "/cfg/terminal-launcher/sessions.json", "w"))
for mode in ("kitty", "tabs", "windows"):
    json.dump({"open_mode": mode}, open(T + "/cfg/terminal-launcher/settings.json", "w"))
    for opt in ("--autostart", "--all", "--all-windows"):
        r = subprocess.run([sys.executable, APP, opt, "--dry-run"], capture_output=True, text=True)
        assert "Traceback" not in r.stderr and "would" in r.stdout and "codex resume -- 123" in r.stdout, (mode, opt, r.stdout[-300:], r.stderr[-600:])
json.dump([], open(T + "/cfg/terminal-launcher/sessions.json", "w"))
for opt in ("--autostart", "--all", "--all-windows"):
    r = subprocess.run([sys.executable, APP, opt, "--dry-run"], capture_output=True, text=True); assert r.returncode == 0, (opt, r)
# kitty: busy is not "gone"; gone clears the starting marks
tl.DRY_RUN = False; tl.KITTY = "/bin/true"; spawned = []
tl._spawn = lambda argv, cwd: spawned.append(argv) and None
e = {"name": "a", "folder": T + "/p", "kind": "claude", "session": "s1"}
tl._kitty_ls = lambda: tl.KITTY_BUSY
errs = tl.kitty_attach([e]); assert errs and "busy" in errs[0] and not spawned, (errs, spawned)
tl._KITTY_STARTING[tl.session_tag(e)] = tl.time.monotonic()
state = {"n": 0}
def ls():
    state["n"] += 1; return None if state["n"] == 1 else []
tl._kitty_ls = ls; sw = []
errs = tl.kitty_attach([e], sw); assert not errs and not sw and len(spawned) == 1, (errs, sw, spawned)
EOF
python3 - "$APP" 2>/dev/null <<'EOF' && ok "left-out entries keep a copy; settings are written whole or not at all; a save that fails never stops the app" || bad "storage: left-out entries, whole writes, failed saves"
import importlib.util, json, os, resource, stat, sys, tempfile
from pathlib import Path
T = tempfile.mkdtemp()
os.environ.update(HOME=T, XDG_CONFIG_HOME=T + "/cfg", XDG_CACHE_HOME=T + "/cache")
d = Path(T, "cfg/terminal-launcher"); d.mkdir(parents=True)
APP = sys.argv[1]
spec = importlib.util.spec_from_file_location("tl", APP); tl = importlib.util.module_from_spec(spec); spec.loader.exec_module(tl)
# 1: left-out entries keep a copy
txt = json.dumps([{"name": "typo", "foldr": "/tmp/x"}, {"name": "n", "folder": "/tmp", "opens": "x"}, {"name": "l", "folder": ["a"]}])
(d / "sessions.json").write_text(txt)
got = tl.load_sessions(); assert [e["name"] for e in got] == ["n"] and got[0]["opens"] == 0, got
assert (d / "sessions.json.broken").read_text() == txt and "2 entries without a folder" in tl.LOAD_PROBLEMS["sessions.json"], tl.LOAD_PROBLEMS
tl.LOAD_PROBLEMS.clear()
# 2: a cut-off settings write leaves the old file whole
big = {"badges": {f"b{i}": "2026-01-01" for i in range(40)}, "open_mode": "kitty"}
(d / "settings.json").write_text(json.dumps(big))
soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
import signal; signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (200, hard))
called = []; tl.SAVE_FAILED.append(lambda: called.append(1))
tl.save_setting("tips", False)
resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
assert json.loads((d / "settings.json").read_text()) == big and called and "settings.json" in tl.LOAD_PROBLEMS and not (d / "settings.json.tmp").exists()
tl.LOAD_PROBLEMS.clear()
# 5: odd types in settings
for odd in ({"open_mode": ["kitty"]}, {"open_mode": {"a": 1}}, {"move_to_monitor": ["left"]}):
    (d / "settings.json").write_text(json.dumps(odd)); assert tl.load_mode() == "tabs" and tl.load_monitor() == ""
# 7: a damaged login entry is rewritten
tl.AUTOSTART.parent.mkdir(parents=True, exist_ok=True); tl.AUTOSTART.write_bytes(b"\xff\xfe junk")
tl.save_sessions([{"name": "a", "folder": "/tmp", "autostart": True}]); assert "[Desktop Entry]" in tl.AUTOSTART.read_text()
# 3: a folder that can't be written: no exception
(d / "sessions.json").unlink(); os.chmod(d, 0o500)
try:                                                 # (root writes anywhere, so nothing fails for it)
    assert tl.load_sessions() == [] and (os.geteuid() == 0 or "sessions.json" in tl.LOAD_PROBLEMS), tl.LOAD_PROBLEMS
finally:
    os.chmod(d, 0o700)
# a settings file that's a link (kept with someone's dotfiles) stays a link after a save
real = Path(T, "dots.json"); real.write_text("{}"); (d / "settings.json").unlink(missing_ok=True); (d / "settings.json").symlink_to(real)
tl.save_setting("sounds", False); assert (d / "settings.json").is_symlink() and json.loads(real.read_text())["sounds"] is False
(d / "settings.json").unlink()
# 8: migration never overwrites newer settings
old = Path(T, "cfg/claude-launcher"); old.mkdir()
(old / "sessions.json").write_text('[{"name": "old", "folder": "/tmp"}]'); (old / "settings.json").write_text('{"open_mode": "tabs"}')
for f in d.glob("sessions.json*"): f.unlink()
(d / "settings.json").write_text('{"open_mode": "kitty", "tips_seen": ["a"]}')
assert tl.OLD_CONFIG == old / "sessions.json", tl.OLD_CONFIG
assert [e["name"] for e in tl.load_sessions()] == ["old"] and json.loads((d / "settings.json").read_text())["tips_seen"] == ["a"]
EOF
python3 - "$APP" <<'EOF' && ok "a broken sessions.json or settings.json is kept as .broken before anything is saved over it" || bad "broken files"
import importlib.util, sys, tempfile
from pathlib import Path
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
import io; sys.stderr = io.StringIO()   # the warnings it prints are expected here
d = Path(tempfile.mkdtemp())
tl.CONFIG, tl.SETTINGS, tl.AUTOSTART = d / "sessions.json", d / "settings.json", d / "autostart.desktop"
bad = '[{"name": "a", "folder": "/tmp", "autostart": true},]'
tl.CONFIG.write_text(bad)
assert tl.load_sessions() == [] and "sessions.json" in tl.LOAD_PROBLEMS, tl.LOAD_PROBLEMS
tl.save_sessions([{"name": "new", "folder": "/tmp"}])
assert (d / "sessions.json.broken").read_text() == bad, "the hand-edited list is gone"
tl.SETTINGS.write_text('{"open_mode": "kitty",}')
assert tl.load_settings() == {} and "settings.json" in tl.LOAD_PROBLEMS
tl.save_setting("tips", False)
assert (d / "settings.json.broken").read_text() == '{"open_mode": "kitty",}'
# no copy possible (here: it's a folder, so it can't be read or copied): nothing is saved over it
tl.LOAD_PROBLEMS.clear(); tl.CONFIG = d / "list-dir"; tl.CONFIG.mkdir()
assert tl.load_sessions() == [] and "sessions.json" not in tl.NO_SAVE and "list-dir" in tl.NO_SAVE, tl.NO_SAVE
tl.save_sessions([{"name": "new", "folder": "/tmp"}])
assert tl.CONFIG.is_dir(), "saved over a file it couldn't keep a copy of"
EOF
python3 - "$APP" "$T" <<'EOF' && ok "Codex CLI: a new session runs codex, resume runs codex resume <ID> (quoted), no --name; every type is in every table" || bad "Codex CLI entry type"
import importlib.util, os, subprocess, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.shell = lambda: "true"
fake = os.path.join(sys.argv[2], "fake-codex"); os.makedirs(fake, exist_ok=True)
with open(os.path.join(fake, "codex"), "w") as f:   # a codex that prints the arguments it was given
    f.write('#!/bin/sh\nprintf "[%s]" "$@"; echo\n')
os.chmod(os.path.join(fake, "codex"), 0o755)
os.environ["PATH"] = fake + os.pathsep + os.environ["PATH"]
def run(entry):
    return subprocess.run(["bash", "-c", tl._inner(entry)], capture_output=True, text=True, timeout=10).stdout
out = run({"kind": "codex", "session": "0a1b2c3d-0000-4000-8000-000000000000"})
assert "[resume][--][0a1b2c3d-0000-4000-8000-000000000000]" in out and "[Codex exited." in out, out
out = run({"kind": "codex"})
assert "[resume]" not in out and "[Codex exited." in out, out   # a new session: plain codex
out = run({"kind": "codex", "session": "my session; echo pwned"})
assert "[resume][--][my session; echo pwned]" in out and "pwned" not in out.replace("echo pwned", ""), out   # quoted, not run as shell code
assert "[resume][--][--last]" in run({"kind": "codex", "session": "--last"})   # a name that looks like an option stays a name
assert "--name" not in tl._inner({"kind": "codex", "name": "x"}) + tl._inner({"kind": "codex", "name": "x", "session": "abc"})
assert tl.describe({"kind": "codex"}) == "(new Codex session)"
A = {"name": "A", "folder": "/x", "kind": "claude", "session": "sess-1"}
assert tl.session_tag(dict(A, kind="codex")) not in (None, tl.session_tag(A))   # the same ID in another agent is another session
kinds = [k for k, _ in tl.KINDS]
assert "codex" in kinds and set(tl.AGENTS) <= set(kinds)
for k in kinds:   # a type can't be added to one table and forgotten in the others
    assert k in tl.KIND_HELP and k in tl.KIND_ICONS, k
assert set(tl.AGENTS) == set(tl.AGENT_NAMES), set(tl.AGENTS) ^ set(tl.AGENT_NAMES)
EOF
python3 - "$APP" "$T" <<'EOF' && ok "Antigravity CLI: a new conversation runs agy, resume runs agy --conversation=<ID> (quoted), no --name" || bad "Antigravity CLI entry type"
import importlib.util, os, subprocess, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.shell = lambda: "true"
fake = os.path.join(sys.argv[2], "fake-agy"); os.makedirs(fake, exist_ok=True)
with open(os.path.join(fake, "agy"), "w") as f:   # an agy that prints the arguments it was given
    f.write('#!/bin/sh\nprintf "[%s]" "$@"; echo\n')
os.chmod(os.path.join(fake, "agy"), 0o755)
os.environ["PATH"] = fake + os.pathsep + os.environ["PATH"]
def run(entry):
    return subprocess.run(["bash", "-c", tl._inner(entry)], capture_output=True, text=True, timeout=10).stdout
out = run({"kind": "agy", "session": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"})
assert "[--conversation=a1b2c3d4-e5f6-7890-abcd-ef1234567890]" in out and "[Antigravity exited." in out, out
out = run({"kind": "agy"})
assert "--conversation" not in out and "[Antigravity exited." in out, out   # a new conversation: plain agy
out = run({"kind": "agy", "session": "x; echo pwned"})
assert "[--conversation=x; echo pwned]" in out and "pwned" not in out.replace("echo pwned", ""), out   # quoted, not run as shell code
assert "[--conversation=--help]" in run({"kind": "agy", "session": "--help"})   # an ID that looks like an option stays the flag's value
assert "--name" not in tl._inner({"kind": "agy", "name": "x"}) + tl._inner({"kind": "agy", "name": "x", "session": "abc"})
assert tl.describe({"kind": "agy"}) == "(new Antigravity session)"
assert "agy" in [k for k, _ in tl.KINDS] and tl.AGENT_NAMES["agy"] == "Antigravity"
EOF
python3 - "$APP" <<'EOF' && ok "a command ending in ; or &, or with a # comment, still runs and leaves a shell" || bad "odd commands"
import importlib.util, subprocess, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.shell = lambda: "true"   # the shell it leaves you in, here one that quits at once
for cmd in ("echo hi;", "echo hi &", "echo hi # say hi", "echo 'x \"y\"' && echo hi"):
    out = subprocess.run(["bash", "-c", tl._inner({"kind": "command", "command": cmd})],
                         capture_output=True, text=True, timeout=10)
    assert "hi" in out.stdout and "[Command finished" in out.stdout, (cmd, out.stdout, out.stderr)
EOF
python3 - "$APP" "$T" <<'EOF' && ok "Claude gets the entry's name (--name), quoted, only when its claude knows the flag" || bad "Claude --name"
import importlib.util, os, subprocess, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.shell = lambda: "true"
fake = os.path.join(sys.argv[2], "fake-claude"); os.makedirs(fake, exist_ok=True)
def claude(help_text):   # a claude that prints its help, or else the arguments it was given
    with open(os.path.join(fake, "claude"), "w") as f:
        f.write(f'#!/bin/sh\nif [ "$1" = --help ]; then echo "{help_text}"; else printf "[%s]" "$@"; echo; fi\n')
    os.chmod(os.path.join(fake, "claude"), 0o755)
os.environ["PATH"] = fake + os.pathsep + os.environ["PATH"]
def run(entry):
    return subprocess.run(["bash", "-c", tl._inner(entry)], capture_output=True, text=True, timeout=10).stdout
claude("  -n, --name <name>  Set a display name")
assert "[--name][Real Estate]" in run({"kind": "claude", "name": " Real Estate "})
assert "[--resume][abc][--name][It's \"odd\" $HOME]" in run({"kind": "claude", "name": "It's \"odd\" $HOME", "session": "abc"})
assert "--name" not in tl._inner({"kind": "claude", "name": ""}) + tl._inner({"kind": "claude"})
assert "--name" not in tl._inner({"kind": "omp", "name": "x"}) + tl._inner({"kind": "opencode", "name": "x"})
assert "[--name]" in run({"kind": "aider", "name": "x"})
claude("  -r, --resume")   # an older Claude without --name: left out, so it doesn't refuse to start
out = run({"kind": "claude", "name": "x", "session": "abc"})
assert "[--resume][abc]" in out and "--name" not in out, out
assert "--name" not in run({"kind": "claude", "name": "x"})
EOF
python3 - "$APP" "$T" <<'EOF' && ok "kitty: an open session is switched to, not opened twice; only while its agent runs" || bad "kitty switch"
import importlib.util, json, os, shlex, subprocess, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
t = sys.argv[2]; d = os.path.join(t, "home"); lsf, logf = os.path.join(t, "kitty-ls.json"), os.path.join(t, "kitty.log")
tl.KITTY = os.path.join(t, "kitty-stub")   # answers `ls` from a file and writes down everything else
with open(tl.KITTY, "w") as f:
    f.write(f'#!/bin/sh\nfor a; do [ "$a" = ls ] && exec cat {shlex.quote(lsf)}; done\necho "$*" >> {shlex.quote(logf)}\n')
os.chmod(tl.KITTY, 0o755)
A = {"name": "A", "folder": d, "kind": "claude", "session": "sess-1"}
A2 = {"name": "A again", "folder": d, "kind": "claude", "session": " sess-1 "}
B = {"name": "B", "folder": d, "kind": "terminal"}
tag = tl.session_tag(A)
assert tag and "sess-1" not in tag and tl.session_tag(A2) == tag and tl.session_tag(dict(A, kind="omp")) != tag
assert tl.session_tag(B) is None and tl.session_tag({"kind": "claude", "folder": d}) is None
assert tl.session_tag({"kind": "command", "command": "x", "session": "sess-1"}) is None
assert tl.kitty_tagged(None) == {} and tl.kitty_tagged([{"tabs": [{"windows": [{"id": 3}]}]}]) == {}
def attach(entries, open_tags):
    with open(lsf, "w") as f:
        json.dump([{"tabs": [{"windows": [{"id": 7, "user_vars": {tl.KITTY_TAG: x}} for x in open_tags]}]}], f)
    open(logf, "w").close(); sw = []
    errs = tl.kitty_attach(entries, sw)
    return errs, [e["name"] for e in sw], open(logf).read()
errs, sw, log = attach([A], [tag])                      # open: switch to it, open nothing
assert not errs and sw == ["A"] and "focus-window --match id:7" in log and "--type=tab" not in log, (errs, sw, log)
errs, sw, log = attach([A, B, B], [tag])                # with others: those open, no switching
assert not errs and sw == ["A"] and log.count("--type=tab") == 2 and "focus-window" not in log, (errs, sw, log)
errs, sw, log = attach([A, A2], [])                     # not open: once, even if listed twice
assert not errs and sw == [] and log.count("--type=tab") == 1 and tl.KITTY_TAG in log, (errs, sw, log)
errs, sw, log = attach([A], [])                         # a second ▶ while its tab is still starting
assert not errs and sw == ["A"] and "--type=tab" not in log, ("opened it twice", errs, sw, log)
assert tl.kitty_attach([B]) == []                        # callers that don't ask for `switched`
C = {"name": "C", "folder": d, "kind": "omp", "session": "sess-2"}
with open(tl.KITTY, "w") as f:                          # kitty refuses to add the tab
    f.write(f'#!/bin/sh\nfor a; do [ "$a" = ls ] && exec cat {shlex.quote(lsf)}; done\necho "$*" >> {shlex.quote(logf)}\nexit 1\n')
errs, sw, log = attach([C], [])
assert errs and sw == [] and "--type=tab" in log, (errs, sw, log)
errs, sw, log = attach([C], [])                         # ▶ again: it tries again, not "still starting"
assert errs and sw == [] and "--type=tab" in log, ("a failed tab blocked the retry", errs, sw, log)
tl._KITTY_STARTING["old"] = tl.time.monotonic() - 9; attach([B], [])
assert "old" not in tl._KITTY_STARTING, "markers from long ago are kept forever"
# the tag is there while the agent runs, and gone once it exits (the shell left over isn't the session)
fake = os.path.join(t, "fake-agent"); os.makedirs(fake, exist_ok=True)
with open(os.path.join(fake, "claude"), "w") as f:
    f.write('#!/bin/sh\n[ "$1" = --help ] || echo AGENT-RAN\n')
os.chmod(os.path.join(fake, "claude"), 0o755)
os.environ["PATH"] = fake + os.pathsep + os.environ["PATH"]; tl.shell = lambda: "true"
out = subprocess.run(["bash", "-c", tl._inner(A, tag)], capture_output=True, text=True, timeout=10).stdout
import base64
on, off = f"\x1b]1337;SetUserVar={tl.KITTY_TAG}={base64.b64encode(tag.encode()).decode()}\x07", f"\x1b]1337;SetUserVar={tl.KITTY_TAG}\x07"
assert out.index(on) < out.index("AGENT-RAN") < out.index(off), repr(out)
assert "1337" not in tl._inner(A) + tl._inner(B, None)   # other terminals and modes: no tag
EOF
python3 - "$APP" <<'EOF' && ok "relative folders aren't opened; an unstartable terminal is an error, not a crash" || bad "folders and spawn errors"
import importlib.util, os, sys, tempfile
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
d = tempfile.mkdtemp(); os.chdir(d); os.mkdir("rel")
assert os.path.isdir("rel") and not tl.folder_ok("rel") and tl.folder_ok(d) and tl.folder_ok("~")
assert tl.launch({"folder": "rel", "kind": "terminal"}).startswith("Folder not found")
err = tl._spawn(["/nonexistent/terminal"], d)
assert err and err.startswith("Couldn't start terminal"), err
EOF
python3 - "$APP" <<'EOF' && ok "the login entry's Exec works from a folder with spaces, \$, %, quotes or backslashes" || bad "Exec escaping"
import importlib.util, os, subprocess, sys, tempfile, shutil
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
from gi.repository import GLib
f = os.path.join(tempfile.mkdtemp(), "t.desktop")
for path in ["/a b/tl.py", "/100%/tl.py", "/$HOME/tl.py", '/a"b`c\\d/tl.py']:
    open(f, "w").write(f"[Desktop Entry]\nType=Application\nName=T\nExec=python3 {tl.desktop_quote(path)} --autostart\n"
                       f"Icon={tl.desktop_string(path)}\n")
    if shutil.which("desktop-file-validate"):
        r = subprocess.run(["desktop-file-validate", f], capture_output=True, text=True)
        assert r.returncode == 0 and not r.stdout.strip(), (path, r.stdout)
    kf = GLib.KeyFile(); kf.load_from_file(f, 0)    # the string escape, then the quoting rules
    argv = GLib.shell_parse_argv(kf.get_string("Desktop Entry", "Exec").replace("%%", "%"))[1]
    assert argv[1] == path and kf.get_string("Desktop Entry", "Icon") == path, (path, argv)
EOF
python3 - "$APP" <<'EOF' && ok "recent sessions skip a vanished file and odd lines" || bad "recent sessions"
import importlib.util, os, sys, tempfile
from pathlib import Path
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
d = Path(tempfile.mkdtemp()); (d / "proj").mkdir(); tl.PROJECTS = d
os.symlink(d / "gone.jsonl", d / "proj" / "dangling.jsonl")
(d / "proj" / "odd.jsonl").write_text('[1, 2]\n{"cwd": "/tmp", "type": "user", "message": null}\n"x"\n')
r = tl.recent_sessions()
assert [x["session"] for x in r] == ["odd"] and r[0]["folder"] == "/tmp", r
EOF

echo "Separate windows: which terminal, and its command"
python3 - "$APP" <<'EOF' && ok "separate windows: COSMIC, GNOME Terminal, Konsole, then x-terminal-emulator; Konsole gets the folder and command as separate arguments" || bad "terminal choice"
import importlib.util, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.IS_MAC = False
folder, inner = "/srv/my site/it's", "claude --resume 'a b'; echo done; exec bash"
def argv(*installed):
    tl.shutil.which = lambda name: f"/usr/bin/{name}" if name in installed else None
    return tl.terminal_argv(folder, inner)
assert argv("konsole") == ["konsole", "--workdir", folder, "-e", "bash", "-lc", inner], argv("konsole")
assert argv("konsole", "gnome-terminal")[0] == "gnome-terminal"
assert argv("konsole", "gnome-terminal", "cosmic-term")[0] == "cosmic-term"
assert argv()[0] == "x-terminal-emulator"
EOF

echo "macOS (tried here by switching the app into Mac mode; nothing runs osascript or launchd)"
python3 - "$APP" <<'EOF' && ok "Terminal.app, iTerm2 tabs, a LaunchAgent, zsh, no Move to monitor" || bad "macOS paths"
import contextlib, importlib.util, io, plistlib, sys, tempfile
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
tl.IS_MAC, tl.DRY_RUN = True, True
d = tempfile.mkdtemp()
# Terminal.app: one osascript line that cds there and runs the session in your own shell (zsh)
argv = tl.terminal_argv(d, tl._inner({"kind": "terminal", "folder": d}))
assert argv[0] == "osascript" and 'tell application "Terminal" to do script "cd ' in argv[2], argv
assert argv[2].endswith('exec zsh"'), argv
assert tl._osa('say "hi" \\ bye') == '"say \\"hi\\" \\\\ bye"', tl._osa('say "hi" \\ bye')
# tabs: iTerm2 if it's there (one window, a tab each); without it, a Terminal window each
e1 = {"name": "a", "folder": d, "kind": "claude"}
e2 = {"name": "b", "folder": d, "kind": "command", "command": "echo 'x \"y\"'"}
for iterm, want in ((d, "create tab with default profile"), (None, 'tell application "Terminal" to do script')):
    tl.ITERM, out = iterm, io.StringIO()
    with contextlib.redirect_stdout(out):
        assert tl.launch_tabs([e1, e2]) == []
    assert want in out.getvalue(), out.getvalue()
    assert ('tell application "iTerm"' in out.getvalue()) == bool(iterm), out.getvalue()
# start at login: a LaunchAgent with this Python, the script and --autostart; gone when nothing is marked
tl.AUTOSTART = tl.Path(d) / "LaunchAgents" / "net.vyechi.TerminalLauncher.plist"
tl.sync_autostart([{"folder": d, "autostart": True}])
plist = plistlib.loads(tl.AUTOSTART.read_bytes())
assert plist["Label"] == tl.APP_ID and plist["RunAtLoad"] is True, plist
assert plist["ProgramArguments"][0] == sys.executable and plist["ProgramArguments"][-1] == "--autostart", plist
tl.sync_autostart([{"folder": d}])
assert not tl.AUTOSTART.exists()
import os
os.environ["XDG_CONFIG_HOME"] = d + "/cfg"                  # a custom config folder reaches the login run
tl.sync_autostart([{"folder": d, "autostart": True}])
assert plistlib.loads(tl.AUTOSTART.read_bytes())["EnvironmentVariables"] == {"XDG_CONFIG_HOME": d + "/cfg"}
assert tl.shell_run("x") == ["zsh", "-lic", "x"]            # interactive, so ~/.zshrc's PATH is there
tl.IS_MAC = False; assert tl.shell_run("x") == ["bash", "-lc", "x"]; tl.IS_MAC = True
# loaded on a Mac: the LaunchAgent path, kitty's socket as a file, the Open in texts
import gi
real = sys.platform; sys.platform = "darwin"
try:
    spec2 = importlib.util.spec_from_file_location("tl_mac", sys.argv[1]); mac = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(mac)
finally:
    sys.platform = real
assert mac.IS_MAC and mac.AUTOSTART == mac.Path.home() / "Library" / "LaunchAgents" / "net.vyechi.TerminalLauncher.plist", mac.AUTOSTART
assert mac.KITTY_SOCK.startswith("unix:/") and "@" not in mac.KITTY_SOCK, mac.KITTY_SOCK
assert "iTerm2" in dict((m[0], m[2]) for m in mac.MODE_ROWS)["tabs"], mac.MODE_ROWS
# kitty sessions run in zsh too; Move to monitor is Linux only (its row is hidden)
assert tl.shell() == "zsh" and tl._inner({"kind": "claude", "folder": d}).endswith("exec zsh")
tl.save_setting("move_to_monitor", "down")
assert tl.load_monitor() == "", "Move to monitor on a Mac"
tl.save_setting("move_to_monitor", "")
EOF

echo "The helper scripts and the Byte tool server"
# sync-public.sh in a made-up pair of repos: a private word, a pattern grep can't read, and a words
# file with only comments. It must stop for the first two and go on for the third.
if command -v git >/dev/null; then
  SP="$T/syncpub"; mkdir -p "$SP/src/scripts" "$SP/dst"; cp "$REPO/scripts/sync-public.sh" "$SP/src/scripts/"
  ( cd "$SP/src" && git init -q && echo "hunter2name here" > a.txt && echo .private-words > .gitignore && git add -A \
    && git -c user.name=t -c user.email=t@localhost commit -qm x && cd "$SP/dst" && git init -q ) >/dev/null 2>&1
  sp() { printf "$1" > "$SP/src/.private-words"; shift; bash "$SP/src/scripts/sync-public.sh" "$SP/dst" "$@" >/dev/null 2>&1; }
  sp 'hunter2name\n'; a=$?; sp 'hunter2name\nfoo(bar\n'; b=$?; sp 'foo(bar\n'; c=$?; sp 'zzzz\n' -m "has zzzz"; d=$?
  [ $a = 1 ] && [ $b = 1 ] && [ $c = 1 ] && [ $d = 1 ] && [ ! -e "$SP/dst/a.txt" ] \
    && ok "sync-public.sh stops for a private word, in the message too, and for a pattern it can't read" \
    || bad "sync-public.sh copied when it had to stop ($a $b $c $d)"
  sp '# only a note\n'; a=$?; sp 'zzzz\n'; b=$?
  [ $a = 0 ] && [ $b = 0 ] && [ -e "$SP/dst/a.txt" ] && ok "sync-public.sh copies when nothing private is found (a words file with only comments too)" \
    || bad "sync-public.sh didn't copy a clean tree ($a $b)"
else skip "sync-public.sh (git not installed)"; fi
out="$(printf '%s\n' '{oops' '[1]' '{"id":1,"method":"tools/call","params":"x"}' '{"jsonrpc":"2.0","id":9,"method":"ping"}' \
       | TMPDIR="$T" timeout 30 python3 "$REPO/tools/byte_mcp.py" 2>/dev/null)"
[ "$(wc -l <<< "$out")" = 4 ] && grep -q -- '-32700' <<< "$out" && [ "$(tail -1 <<< "$out")" = '{"jsonrpc": "2.0", "id": 9, "result": {}}' ] \
  && ok "byte_mcp.py answers a line that isn't a request with an error, and keeps going" || bad "byte_mcp.py stopped at a bad line: $out"

echo "Privacy (this repo is public)"
cd "$REPO"
if ! git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  skip "personal data (not a git checkout, so there's no list of tracked files to look through)"
else
hits="$(git grep -n -I -E '/home/[a-z][a-z0-9_-]*/|/Users/[A-Za-z]' -- . ':!scripts/check.sh' 2>/dev/null)"
[ -z "$hits" ] && ok "no home-folder paths" || { bad "home-folder paths:"; printf '%s\n' "$hits" | sed 's/^/        /'; }
hits="$(git grep -n -I -E '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' -- . ':!CODE_OF_CONDUCT.md' ':!LICENSE' 2>/dev/null \
        | grep -v -E 'noreply@anthropic\.com|users\.noreply\.github\.com|git@github\.com|@coderabbitai|actions/[a-z-]+@|/[a-z-]+\.yml@')"
[ -z "$hits" ] && ok "no e-mail addresses" || { bad "e-mail addresses:"; printf '%s\n' "$hits" | sed 's/^/        /'; }
if [ -s "$REPO/.private-words" ]; then
  pats="$(grep -v '^[[:space:]]*#' "$REPO/.private-words" | grep -v '^[[:space:]]*$' | paste -sd'|' -)"
  if [ -n "$pats" ]; then   # (only comments: nothing to look for; an empty pattern would match every file)
    hits="$(git grep -l -I -i -E -- "$pats" 2>/dev/null)"; rc=$?   # 0 found, 1 none, else a bad pattern
    if [ $rc -gt 1 ]; then bad "a pattern in .private-words isn't a valid grep -E pattern, so nothing was looked for"
    elif [ -z "$hits" ]; then ok "no private words"
    else bad "private words in:"; printf '%s\n' "$hits" | sed 's/^/        /'; fi
  fi
fi
fi
grep -q '^DEFAULTS = \[\]' "$APP" && ok "DEFAULTS is empty" || bad "DEFAULTS isn't empty"

echo "Odd things (a pull request shouldn't slip these in)"
if git -C "$REPO" rev-parse --git-dir >/dev/null 2>&1; then
  python3 - "$REPO" <<'PY'
# Each check prints "  ok    …" or "  FAIL  …" with the files and the fix; the exit code is the number of failures.
import ast, re, shlex, subprocess, sys
from pathlib import Path
repo = Path(sys.argv[1])
# What git has staged (-z keeps odd names like "my tool.sh" unquoted), read from the staged blobs,
# so a working copy that differs can't hide anything.
files, blob = [], {}   # [(mode, path)], path -> staged sha
for entry in subprocess.run(["git", "-C", str(repo), "ls-files", "-s", "-z"], capture_output=True).stdout.split(b"\0"):
    if entry:
        meta, path = entry.decode("utf-8", "surrogateescape").split("\t", 1)
        mode, sha = meta.split()[:2]
        files.append((mode, path))
        blob[path] = sha
fails = 0
def report(name, hits, fix):
    global fails
    if not hits:
        print(f"  ok    {name}")
        return
    fails += 1
    print(f"  FAIL  {name} ({fix}):")
    for h in hits[:20]:
        print(f"          {h}")
_cache = {}
def data(path):
    if path not in _cache:
        r = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", blob.get(path, "")], capture_output=True)
        _cache[path] = r.stdout if r.returncode == 0 else b""
    return _cache[path]
def is_binary(b):
    return b"\0" in b[:8192]

# Invisible and right-to-left control characters can make code read differently than it runs.
hidden = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
hits = []
for mode, f in files:
    b = data(f)
    if mode == "120000" or is_binary(b):
        continue
    for n, line in enumerate(b.decode("utf-8", "replace").splitlines(), 1):
        m = hidden.search(line)
        if m:
            hits.append(f"{f}:{n}: U+{ord(m.group()):04X}")
report("no invisible or right-to-left control characters", hits, "delete them; type the text plainly")
report("no symlinks", [f for mode, f in files if mode == "120000"], "commit the real file instead")

# Pictures are the only binary files, nothing is huge, and only scripts are executable.
pictures = re.compile(r"^(docs/images|assets)/.+\.(png|gif|jpe?g|webp)$")
report("binary files are only pictures in docs/images or assets",
       [f for mode, f in files if mode != "120000" and is_binary(data(f)) and not pictures.match(f)],
       "keep binaries out of the repo")
report("no file over 2 MB", [f"{f} ({len(data(f)) // 1024} KB)" for mode, f in files
                            if mode != "120000" and len(data(f)) > 2 * 1024 * 1024],
       "shrink it or leave it out")
noexec = [f for mode, f in files if mode == "100644" and data(f).startswith(b"#!")]
report("scripts (#!) keep their run permission", noexec,
       "git update-index --chmod=+x " + " ".join(shlex.quote(f) for f in noexec))
exec_other = [f for mode, f in files if mode == "100755" and not data(f).startswith(b"#!")]
report("only scripts (#!) are executable", exec_other,
       "git update-index --chmod=-x " + " ".join(shlex.quote(f) for f in exec_other))

# The app is the standard library plus GTK, and it never goes online (AGENTS.md).
online = {"urllib", "http", "socket", "socketserver", "ssl", "ftplib", "smtplib", "poplib", "imaplib",
          "nntplib", "telnetlib", "xmlrpc", "webbrowser", "asyncio", "requests", "httpx", "aiohttp", "urllib3"}
allowed = (set(sys.stdlib_module_names) | {"gi", "cairo"}) - online
hits = []
tree = ast.parse(data("terminal-launcher.py").decode())
for node in ast.walk(tree):
    names = ([a.name for a in node.names] if isinstance(node, ast.Import)
             else [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else [])
    hits += [f"line {node.lineno}: import {n}" for n in names if n.split(".")[0] not in allowed]
    if isinstance(node, ast.Call) and getattr(node.func, "id", getattr(node.func, "attr", "")) in ("__import__", "import_module"):
        hits.append(f"line {node.lineno}: a dynamic import")
report("terminal-launcher.py imports only the standard library and GTK, nothing that goes online", hits,
       "no new dependencies; the app never goes online")

# Scripts stay per user: no sudo, nothing piped from the internet into a shell, no system folders.
bad = [(re.compile(r"(^\s*|[;&|(`]\s*|\$\(\s*)sudo\s"), "sudo"),
       (re.compile(r"\b(curl|wget)\b[^#\n]*\|\s*(sudo\s+)?(ba|z|da)?sh\b"), "a download piped into a shell"),
       (re.compile(r"(>>?\s*|\b(cp|mv|install|tee|ln|rm|mkdir|touch|chmod|chown)\b[^#\n]*\s+)[\"']?/(etc|usr|opt|var|boot)/"), "a system folder")]
hits = []
for mode, f in files:
    if f.endswith(".sh") and f != "scripts/check.sh":
        for n, line in enumerate(data(f).decode("utf-8", "replace").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            hits += [f"{f}:{n}: {what}" for rx, what in bad if rx.search(line)]
report("scripts stay per user (no sudo, no download piped into a shell, no system folders)", hits,
       "everything lives under ~/.config, ~/.cache and ~/.local/share")

# Workflows: every action pinned to a full commit, and pull_request_target only in the tripwire and
# the welcome note, which never check out a pull request's code.
hits = []
for mode, f in files:
    if re.match(r"^\.(github|gitea)/workflows/.+\.ya?ml$", f):
        text = data(f).decode("utf-8", "replace")
        for n, line in enumerate(text.splitlines(), 1):
            m = re.match(r"^\s*(?:-\s+)?['\"]?uses['\"]?\s*:\s*['\"]?([^'\"\s#]+)", line)
            if m and not m.group(1).startswith("./") and not re.search(r"@[0-9a-f]{40}$", m.group(1)):
                hits.append(f"{f}:{n}: {m.group(1)} isn't pinned to a full commit SHA")
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        if "pull_request_target" in code and (f not in (".github/workflows/tripwire.yml", ".github/workflows/welcome.yml")
                                              or "actions/checkout" in code):
            hits.append(f"{f}: pull_request_target (only tripwire.yml and welcome.yml may use it, without a checkout)")
report("workflows pin every action and keep pull request code away from secrets", hits,
       "pin actions to a commit SHA; use pull_request")
sys.exit(fails)
PY
  fails=$((fails + $?))
else skip "odd things (not a git checkout)"; fi

echo "Window (hidden display)"
if [ $QUICK -eq 1 ]; then skip "window test (--quick)"
elif ! command -v xvfb-run >/dev/null; then skip "window test (xvfb-run not installed)"
else
  # The window test counts rows, so it gets the plain four-entry list, without the Codex entry the dry-run checks add
  cat > "$CFG/sessions.json" <<EOF
[{"name": "Agent", "folder": "$P", "kind": "omp", "autostart": true},
 {"name": "Monitor", "folder": "$P", "kind": "command", "command": "htop", "autostart": true},
 {"name": "Resume", "folder": "$P", "kind": "claude", "session": "0a1b2c3d", "autostart": true},
 {"name": "Not at login", "folder": "$P", "kind": "terminal"}]
EOF
  # LC_ALL=C.UTF-8: the date lines are checked in English whatever the machine's language is
  if xvfb-run -a env GDK_BACKEND=x11 LC_ALL=C.UTF-8 LANG=C.UTF-8 python3 - "$APP" > "$T/ui.log" 2>&1 <<'EOF'
import importlib.util, sys
spec = importlib.util.spec_from_file_location("tl", sys.argv[1]); tl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tl)
from gi.repository import Adw, Gio, GLib
result = {}
def act(app):
    try:
        import os, wave, array
        from gi.repository import Gtk
        css = Gtk.CssProvider(); errors = []
        css.connect("parsing-error", lambda _p, _s, e: errors.append(e.message))
        css.load_from_string(tl.app_css())
        assert not errors, f"CSS: {errors}"
        w = tl.Window(app)            # built, never shown
        from datetime import datetime as DT
        w.cat.stop()                                     # no random idle moves or lines during the test
        w.cat.now = lambda: DT(2026, 11, 25, 12, 0)      # a pinned clock: noon, so no time-of-day badges
        names = lambda: [s["name"] for s in w.sessions]
        saved = lambda: [(s["name"], bool(s.get("star"))) for s in tl.load_sessions()]
        played = lambda: open(os.environ["TL_PLAYED"]).read() if os.path.exists(os.environ["TL_PLAYED"]) else ""
        def heard(name):                                 # players run in the background: give them 2 s
            import time
            for _ in range(40):                          # run GTK's loop meanwhile: the tip chime waits on it
                if f"{name}-v{tl.SOUND_VERSION}.wav" in played(): return True
                GLib.MainContext.default().iteration(False); time.sleep(0.05)
            return False
        def spin(seconds=0.3):                           # let GTK run what it has queued (idle work, timers)
            import time
            end = time.time() + seconds
            while time.time() < end:
                GLib.MainContext.default().iteration(False); time.sleep(0.01)
        assert len(w.ticks) == 4 and len(w.play_btns) == 4 and len(w.star_btns) == 4
        assert [g.get_title() for g in w.groups] == ["Terminals"], "no Favorites group without favorites"
        rows = []
        def walk(x):
            if isinstance(x, Adw.ActionRow): rows.append(x)
            c = x.get_first_child()
            while c: walk(c); c = c.get_next_sibling()
        for g in w.groups: walk(g)
        kinds = {type(r.observe_controllers().get_item(k)).__name__
                 for r in rows for k in range(r.observe_controllers().get_n_items())}
        assert {"DragSource", "DropTarget"} <= kinds, kinds
        w.ticks[0].set_active(True)                     # tick "Agent", then drag it to the end
        assert "1" in w.open_btn.get_label(), w.open_btn.get_label()
        before = names()
        w._move_to(0, 3)
        assert names() == before[1:] + before[:1], names()
        assert [s["name"] for s in tl.load_sessions()] == names(), "order not saved"
        assert sorted(w.checked) == [3] and w.ticks[3].get_active(), "tick lost"
        assert heard("drop"), "no drop sound"
        w._move(3, -1)
        assert names()[2] == before[0] and w.ticks[2].get_active(), (names(), "Move up lost the tick")

        # Favorites: ☆ moves an entry to the top, in its own group, keeping ticks
        agent = w.sessions[2]                            # "Agent", ticked
        w._set_star(agent)
        assert w.sessions[0] is agent and agent.get("star"), names()
        assert [g.get_title() for g in w.groups] == ["★ Favorites", "Terminals"]
        assert w.star_btns[0].get_active() and w.ticks[0].get_active() and sorted(w.checked) == [0]
        assert saved()[0] == ("Agent", True), saved()
        assert heard("star") and heard("badge"), "no star sound or badge sparkle"
        assert "first-star" in w._badges(), w._badges()
        w.cat.keep_until = 0                             # (a moment later: the badge's line has had its turn)
        w._set_star(w.sessions[2])                       # the next one goes to the end of Favorites
        second = names()[1]
        assert [s.get("star", False) for s in w.sessions] == [True, True, False, False], names()
        assert w.cat.label.get_label().startswith("Psst"), w.cat.label.get_label()   # the tip, said by the cat
        w._set_star(agent)                               # unstarred: top of Terminals
        assert names()[:2] == [second, "Agent"] and not agent.get("star"), names()
        assert heard("unstar"), "no unstar sound"
        w._move_to(3, 0)                                 # dragged onto a favorite: starred
        assert w.sessions[0].get("star") and sum(1 for s in w.sessions if s.get("star")) == 2, saved()
        w._move_to(0, 3)                                 # dragged down among the rest: unstarred
        assert sum(1 for s in w.sessions if s.get("star")) == 1 and not w.sessions[-1].get("star"), saved()
        top = names()
        w._move(1, -1)                                   # Move up doesn't cross into Favorites
        assert names() == top, names()
        seen = tl.load_settings().get("tips_seen", [])
        assert {"star", "drag-star"} <= set(seen), seen
        assert w._tip("star", "again") is False, "a tip showed twice"
        spin()
        assert {"first-star", "tidy-paws", "polyglot"} <= set(w._badges()), w._badges()
        assert w._award("first-star") is False, "a badge was given twice"

        # The Edit dialog keeps the star and the open count
        cap = {}
        class FakeDialog:
            def __init__(self, _parent, _entry, on_save): cap["save"] = on_save
            def present(self): pass
        real, tl.EditDialog = tl.EditDialog, FakeDialog
        w.sessions[0]["opens"] = 7
        w._edit(0); cap["save"]({"name": "Renamed", "folder": w.sessions[0]["folder"], "kind": "terminal"})
        tl.EditDialog = real
        assert w.sessions[0]["name"] == "Renamed" and w.sessions[0].get("star") and w.sessions[0]["opens"] == 7

        # Opening counts; the third ▶ on one that isn't starred suggests starring it, once
        w.mode = "windows"                               # stub cosmic-term: nothing really opens
        last = len(w.sessions) - 1
        for _ in range(3):
            w._launch(last)
        assert w.sessions[last].get("opens") == 3, w.sessions[last]
        def choose(label):                               # press one of Byte's buttons
            b = w.cat.choices.get_first_child()
            while b and b.get_label() != label:
                b = b.get_next_sibling()
            assert b, (label, w.cat.text)
            b.emit("clicked")
        assert w.cat.asking and "a favorite" in w.cat.text, w.cat.text      # the offer, with buttons
        assert w.cat.bubble.get_can_target(), "a question's buttons can't be clicked"
        choose("Don't ask again")
        assert not w.cat.asking and not w.cat.bubble.get_can_target()
        assert "suggest-star" in tl.load_settings()["tips_seen"]
        assert heard("open"), "no open sound"
        assert not {"early-bird", "night-owl"} & set(w._badges()), w._badges()
        award, got = w._award, []; w._award = lambda bid: got.append(bid)   # which hours count for which badge
        for hour in (0, 4, 5, 6, 7, 22, 23):
            w.cat.now = lambda: DT(2026, 11, 25, hour, 30); got.clear(); w._count_opens([])
            want = ["night-owl"] if hour in (0, 4, 23) else ["early-bird"] if hour in (5, 6) else []
            assert [b for b in got if b in ("early-bird", "night-owl")] == want, (hour, got)
        w._award = award
        w.cat.now = lambda: DT(2026, 11, 25, 6, 30)      # between 5 and 7 in the morning
        w._launch(last)
        assert "early-bird" in w._badges() and "night-owl" not in w._badges(), w._badges()
        w.cat.now = lambda: DT(2026, 11, 25, 12, 0)
        assert heard("badge"); spin(0.6)                 # the badge's sparkle plays; a separate action follows
        w.ticks[1].set_active(True); w.ticks[2].set_active(True)
        assert w.cat.asking and "Open them together" in w.cat.text, "no offer for ticking two"
        choose("Not now")
        assert "tick" in w._declined and "tick" not in tl.load_settings().get("tips_seen", [])
        w.ticks[1].set_active(False); w.ticks[1].set_active(True)
        assert not w.cat.asking, "asked again after Not now"
        import time
        assert heard("tip"), "no tip chime"
        ctx = GLib.MainContext.default()                 # let the delayed tip chime (450 ms) play first
        end = time.time() + 1.2
        while time.time() < end:
            ctx.iteration(False); time.sleep(0.02)
        time.sleep(0.3); n = len(played().splitlines())
        w.lookup_action("sounds").change_state(GLib.Variant("b", False))
        w._open_many(favorites=True)
        end = time.time() + 1.2
        while time.time() < end:
            ctx.iteration(False); time.sleep(0.02)
        assert len(played().splitlines()) == n, "sound played while Sounds is off"
        assert tl.load_settings()["sounds"] is False
        seen0 = tl.load_settings().get("tips_seen", []); tl.save_setting("tips_seen", "tick")   # hand-edited
        w._never_ask("x"); assert tl.load_settings()["tips_seen"] == ["x"], tl.load_settings()["tips_seen"]
        tl.save_setting("tips_seen", seen0)
        import tempfile
        n, q = len(w.sessions), {"name": "quick", "folder": tempfile.mkdtemp(), "kind": "terminal"}
        w._save_quick(dict(q)); w._save_quick(dict(q))   # Keep in list twice for the same folder
        assert len(w.sessions) == n + 1, "the same folder was kept twice"
        del w.sessions[-1]; tl.save_sessions(w.sessions); w._rebuild()

        # The search box: hides rows only, and the button at the top never opens what you can't see
        keep, w.mode = w.sessions, "windows"
        opened, real_launch = [], tl.launch
        tl.launch = lambda s: opened.append(s["name"])   # returns None: no error
        home = tempfile.mkdtemp()
        w.sessions = [{"name": "Docs", "folder": home, "kind": "claude", "session": "deadbeef", "star": True},
                      {"name": "API", "folder": home, "kind": "terminal"},
                      {"name": "Logs (old) C++", "folder": home, "kind": "command", "command": "tail -f x.log"},
                      {"name": "Docs site", "folder": home, "kind": "terminal"}]
        w._rebuild()
        def find(text): w.search.set_text(text); w._filter()
        vis = lambda: [w.sessions[i]["name"] for i, r in enumerate(w.rows) if r.get_visible()]
        def pressed(): opened.clear(); w._open_many(); return list(opened)
        everything = [s["name"] for s in w.sessions]
        assert w.search_bar.get_visible() and vis() == everything, vis()
        find("DOCS"); assert vis() == ["Docs", "Docs site"], vis()
        assert w.title.get_subtitle() == "2 of 4 terminals", w.title.get_subtitle()
        assert "2" in w.open_btn.get_label() and pressed() == ["Docs", "Docs site"], opened
        find("site docs"); assert vis() == ["Docs site"], vis()          # every word, in any order
        assert not w.groups[0].get_visible() and w._select_in is w.group, "an empty group showed"
        opened.clear(); w._search_enter(None); assert opened == ["Docs site"], opened
        find("docs"); opened.clear(); w._search_enter(None); assert not opened, "Enter opened with two left"
        find("claude code"); assert vis() == ["Docs"], vis()             # the type
        find("tail"); assert vis() == ["Logs (old) C++"], vis()          # the command
        find("c++ (old)"); assert vis() == ["Logs (old) C++"], vis()     # nothing in it is special
        find("deadbeef"); assert vis() == [], "a session ID was searched"
        assert w.stack.get_visible_child_name() == "nomatch"
        assert "0" in w.open_btn.get_label() and w.open_btn.get_sensitive(), "Open favorites is out of reach"
        assert not w.open_btn.get_first_child().get_sensitive(), "nothing to open, but the button can be pressed"
        opened.clear(); w._open_many(favorites=True); assert opened == ["Docs"], opened
        assert pressed() == [], f"nothing shown, but it opened {opened}"
        find(home); assert vis() == everything, vis()                    # a whole path
        me = {"name": "x", "folder": os.path.join(os.path.expanduser("~"), "Work", "docs"), "kind": "terminal"}
        assert tl.matches(me, me["folder"].upper()) and tl.matches(me, "~/work"), "a full or short path"
        assert not tl.matches(me, os.path.basename(os.path.expanduser("~"))), "the home folder's name matched"
        find("   "); assert vis() == everything and w.title.get_subtitle() == "4 terminals", vis()
        find("api"); w._toggle_all(None); assert sorted(w.checked) == [1], w.checked
        find("tail"); assert w.select_btn.get_label() == "Select all"
        w._toggle_all(None); assert sorted(w.checked) == [1, 2], w.checked       # ticks add up over searches
        assert "1 hidden" in w.open_btn.get_tooltip_text(), w.open_btn.get_tooltip_text()
        assert pressed() == ["API", "Logs (old) C++"], opened
        w._toggle_all(None); assert sorted(w.checked) == [1], w.checked          # Clear: only what's shown
        w.search.set_text("docs"); w.ticks[1].set_active(False)                  # typed, delay not over yet
        assert pressed() == ["Docs", "Docs site"], opened
        opened.clear(); w._open_many(favorites=True); assert opened == ["Docs"], opened
        w._set_star(w.sessions[0]); w._clear_search()
        find("docs"); w._move(3, -1); w._clear_search()                          # past the hidden rows
        assert [s["name"] for s in w.sessions] == ["Docs site", "Docs", "API", "Logs (old) C++"], w.sessions
        find("api"); w._rebuild(); assert vis() == ["API"], "a rebuild lost the search"
        real, tl.EditDialog = tl.EditDialog, FakeDialog
        w._edit(None); cap["save"]({"name": "New", "folder": home, "kind": "terminal"}); tl.EditDialog = real
        assert vis()[-1] == "New" and len(vis()) == 5, vis()                     # it cleared the search
        # Ticks survive Remove and Keep in list, and Keep in list clears a search that would hide the new
        # row; with one folder missing, the ones that did open still count; "/" gets a name; Move up and
        # down aren't offered while searching
        w._clear_search(); w.ticks[0].set_active(True); w.ticks[1].set_active(True)
        real_md, got = tl.Adw.MessageDialog, {}
        class FakeMD:
            def __init__(self, **k): pass
            def add_response(self, *a): pass
            def set_response_appearance(self, *a): pass
            def set_default_response(self, *a): pass
            def connect(self, sig, cb): got["cb"] = cb
            def present(self): pass
        tl.Adw.MessageDialog = FakeMD; w._remove(len(w.sessions) - 1); got["cb"](None, "remove"); tl.Adw.MessageDialog = real_md
        assert len(w.sessions) == 4 and sorted(w.checked) == [0, 1], ("Remove cleared the other rows' ticks", w.checked)
        real_award, w._award = w._award, lambda bid: False       # (no badges from these made-up rows)
        find("api"); w._save_quick({"name": "kept", "folder": tempfile.mkdtemp(), "kind": "terminal"})
        assert sorted(w.checked) == [0, 1] and "kept" in vis(), ("Keep in list lost the ticks or hid the new row", w.checked, vis())
        for t in w.ticks: t.set_active(False)
        gone = {"name": "Gone", "folder": home + "/nope", "kind": "terminal"}; w.sessions.append(gone); w._rebuild()
        tl.launch = lambda s: opened.append(s["name"]) if tl.folder_ok(s["folder"]) else "Folder not found: " + s["folder"]
        for s in w.sessions: s.pop("opens", None)
        opened.clear(); w._open_many()
        assert len(opened) == 5 and all(s.get("opens") == 1 for s in w.sessions[:-1]) and not gone.get("opens"), \
            ("one folder was missing, so the ones that opened weren't counted", opened, w.sessions)
        for s in w.sessions: s.pop("opens", None)       # kitty: a missing folder's twin session still counts
        twin = dict(gone, kind="claude", session="same"); gone.update(kind="claude", session="same"); twin["folder"] = home
        w.sessions.append(twin); w._rebuild(); real_ka, w.mode = tl.kitty_attach, "kitty"
        tl.kitty_attach = lambda entries, switched=None: ["Folder not found: " + gone["folder"]]
        w._open_many(); assert twin.get("opens") == 1 and not gone.get("opens"), (twin, gone)
        tl.kitty_attach = lambda entries, switched=None: ["Folder not found: x: kitty said no"]   # not a missing folder
        w.sessions.remove(gone); w._rebuild(); w._open_many(); assert twin.get("opens") == 1, "a launch that failed was counted"
        tl.kitty_attach, w.mode = real_ka, "windows"; w.sessions.remove(twin); w.sessions.append(gone); w._rebuild()
        w._award = real_award; tl.launch = lambda s: opened.append(s["name"])
        w.sessions.remove(gone); w._rebuild()
        slash = []; d = tl.EditDialog(w, {"name": "", "folder": "/", "kind": "terminal"}, slash.append); d._save(None)
        assert slash and slash[0]["name"] == "/", ("the folder / saved an entry with no name", slash)
        def moves(): return [[m.get_item_attribute_value(k, "label").get_string() for k in range(m.get_n_items())] for m in w.move_menus]
        w._clear_search(); assert moves()[1] == ["Move up", "Move down"] and moves()[-1] == ["Move up"], moves()
        find("api"); assert not any(moves()), ("Move up or down offered while searching", moves())
        w._clear_search(); assert moves()[1] == ["Move up", "Move down"], moves()
        # A name that's taken gets a hint in the dialog, and can still be saved; an entry's own name doesn't
        d = tl.EditDialog(w, None, lambda e: None); d.folder.set_text(home); d.name.set_text("API")
        assert d.name_hint.get_visible() and d.save_btn.get_sensitive(), "no hint for a name that's taken"
        d.name.set_text("Another"); assert not d.name_hint.get_visible()
        d.taken = {os.path.basename(os.path.expanduser("~"))}; d.name.set_text(""); d.folder.set_text("~")
        assert d.name_hint.get_visible(), "no hint for ~, saved under the home folder's name"; d.destroy()
        api = next(s for s in w.sessions if s["name"] == "API")
        d = tl.EditDialog(w, api, lambda e: None); assert not d.name_hint.get_visible(), "its own name counts as taken"; d.destroy()
        # A narrow window: Add and Folder… drop their words so the title fits, and get them back
        words = lambda: [c.get_label() for c, _l in w.header_labels]
        w._fit_header(600 + 2 * w._gutter); assert words() == ["", ""], words()
        w._fit_header(920 + 2 * w._gutter); assert words() == ["Add", "Folder…"], words()
        # Pointing at Byte's bubble makes it see-through, but never a question's
        c = w.cat; c.bubble_box = (10, 10, 50, 20); c.asking = False
        c.look_at((20, 20)); assert c.bubble.has_css_class("aside"), "the bubble still covers the row"
        c.look_at((200, 200)); assert not c.bubble.has_css_class("aside")
        c.asking = True; c.look_at((20, 20)); assert not c.bubble.has_css_class("aside"), "a question went see-through"
        c.close_question(); assert c.bubble.has_css_class("aside"), "a closed question stays solid under the pointer"
        # ... and it clears by itself when the bubble moves away from a pointer that keeps still
        c.bubble_box, c.pointer_at = (-500, -500, 50, 20), (-490, -490); c._step_aside()
        assert c.bubble.has_css_class("aside")
        c._place(c.overlay, c.bubble, tl.Gdk.Rectangle())
        for _ in range(50): GLib.MainContext.default().iteration(False)
        assert not c.bubble.has_css_class("aside"), "the bubble moved off but stayed see-through"
        c.look_at(None); assert not c.bubble.has_css_class("aside")
        w.sessions = w.sessions[:1]; w._rebuild(); assert not w.search_bar.get_visible()
        tl.launch, w.sessions = real_launch, keep; tl.save_sessions(keep); w._rebuild()

        # kitty: a session that's already open there is switched to, not opened (or counted) again
        real_attach, w.mode = tl.kitty_attach, "kitty"
        tl.kitty_attach = lambda entries, switched=None: (switched.extend(entries), [])[1]
        opens = w.sessions[last].get("opens", 0)
        w._launch(last)
        assert "already open in kitty" in w.cat.text and w.sessions[last].get("opens", 0) == opens, w.cat.text
        w._open_many()
        assert "already open in kitty" in w.cat.text and w.sessions[last].get("opens", 0) == opens, w.cat.text
        tl.kitty_attach, w.mode = real_attach, "windows"
        # kitty mode: a row whose session is open there says so, and its ▶ says it switches to it
        keep = dict(w.sessions[0]); w.sessions[0].update(kind="claude", session="abc")
        tag = tl.session_tag(w.sessions[0])
        marked = lambda k: w.rows[k].get_subtitle().startswith("● Open in kitty")
        w._watch_apply(None, {tag: 5})                   # (not in kitty mode: not marked)
        assert not marked(0), w.rows[0].get_subtitle()
        w.mode = "kitty"; w._update_open_label()
        assert marked(0) and "switch to its tab" in w.play_btns[0].get_tooltip_text(), w.rows[0].get_subtitle()
        assert not any(marked(k) for k in range(1, len(w.rows))), "marked a row that isn't open"
        w._watch_apply(None, None)                       # kitty window closed: no marks
        assert not marked(0) and "Open this one now" in w.play_btns[0].get_tooltip_text()
        w.sessions[0].clear(); w.sessions[0].update(keep); w.mode = "windows"; w._update_open_label()

        # The sounds themselves: short, valid and quiet
        for name in list(tl.SOUNDS) + list(tl.SOUND_MAKERS):
            with wave.open(str(tl.sound_file(name))) as f:
                assert f.getnchannels() == 1 and f.getframerate() == 44100
                frames = f.readframes(f.getnframes())
                cap = {"cuddle": 1.2, "chatter": 1.1, "giggle": 1.0, "curious": 0.8}.get(name, 0.7)   # Byte talks longer
                assert f.getnframes() / 44100 < cap, name
            peak = max(abs(x) for x in array.array("h", frames)) / 32767
            assert 0.05 < peak <= tl.SOUND_PEAK + 0.001, (name, peak)

        # Byte: lines, drawing, petting, hiding
        assert tl.cat_line("greeting", DT(2026, 11, 25, 9)) == "Good morning! It's Wednesday, November 25."
        assert tl.cat_line("word", DT(2026, 11, 25)) == tl.cat_line("word", DT(2026, 11, 25, 23)), "word changed within a day"
        assert tl.cat_line("joke", DT(2026, 11, 25)) != tl.cat_line("joke", DT(2026, 11, 26))
        import cairo
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 64, 64)
        for kw in ({}, {"blink_l": 1, "blink_r": 1}, {"hop": 1, "blush": True, "mouth": "smile"},
                   {"paw": 1}, {"mouth": "o", "ear": 1}, {"tail": -1, "look": 1}, {"sleep": True},
                   {"held": True, "tail": 0.7}, {"eyes": "star", "hop": 1}, {"mouth": "meow", "t": 1.0},
                   {"eyes": "scared", "mouth": "o"}, {"eyes": "angry"}, {"tada": True, "sparkle": True, "blush": True},
                   {"facing": -1, "step": 2.0}, {"sleep": True, "sprite": "byte-sleep-4"}, {"sprite": "byte-16", "facing": -1},
                   {"eyes": "sleepy"}, {"snuggle": 1}, {"reach": 1}, {"scratch": 1}, {"eyes": "wide"},
                   {"look": -1}, {"shade": 0.6, "alpha": 0.5, "shrink": 0.1}):
            tl.draw_cat(cairo.Context(surf), 64, tl.cat_pose(**kw))
            name, _flip = tl.art_for(tl.cat_pose(**kw))     # every pose is one of Byte's drawings
            assert tl.art(name), ("no drawing for", kw, name)
        assert all(tl.art(f"byte-{n}") for n in range(1, 17)), "an awake drawing is missing"
        assert tl.art("byte-tada") and tl.art("byte-angry"), "the ta-da or angry drawing is missing"
        awake = [f"byte-{n}" for n in range(1, 15)] + ["byte-tada", "byte-angry"]   # asleep: no scarf
        assert set(tl.SCARF) == set(awake), "an awake drawing has no scarf: " + str(set(awake) ^ set(tl.SCARF))
        for name in awake:                            # the scarf is there, under the head, and its band
            art = tl.art(name)                        # never shows red past Byte's outline
            aw, ah = art.get_width(), art.get_height()
            only = cairo.ImageSurface(cairo.FORMAT_ARGB32, aw, ah); tl.draw_scarf(cairo.Context(only), name, art)
            px, row = bytes(only.get_data()), only.get_stride()
            red = [(x, y) for y in range(2, ah - 2) for x in range(2, aw - 2)
                   if px[y * row + x * 4 + 3] > 200 and px[y * row + x * 4 + 2] > 150 and px[y * row + x * 4 + 1] < 90]
            assert len(red) > 400, ("no scarf on", name)
            orig = bytes(art.get_data())              # red only over Byte's own drawing, never past it
            bare = [(x, y) for x, y in red if orig[y * row + x * 4 + 3] < 128]
            assert not bare, ("the scarf sticks out past the outline on", name, bare[:3])
            hx, hy, hr = tl.SCARF[name][:3]             # and the head stays in front of it
            assert not [1 for x, y in red if tl.math.hypot(x - hx, y - hy) < hr - 9], ("scarf over the head on", name)
            turn, (cl, clv, cr_, crv) = -tl.math.radians(tl.SCARF[name][3]), tl.SCARF[name][7]
            for f in range(1, 10):                      # no neck showing: right under the chin line, from one
                u = cl + (cr_ - cl) * f / 10            # of the head's bottom lines to the other, it's all scarf
                v = clv + (crv - clv) * f / 10 + 5
                x = int(hx + hr / 50 * (u * tl.math.cos(turn) - v * tl.math.sin(turn)))
                y = int(hy + hr / 50 * (u * tl.math.sin(turn) + v * tl.math.cos(turn)))
                assert px[y * row + x * 4 + 3] > 200, ("the neck shows above the scarf on", name, (x, y))
        def scarf_px(t, sway):                        # the tails sway, but stay still with animations off
            img = cairo.ImageSurface(cairo.FORMAT_ARGB32, 128, 128)
            tl.draw_cat(cairo.Context(img), 128, tl.cat_pose(t=t, scarf_sway=sway)); return bytes(img.get_data())
        assert scarf_px(0.5, True) != scarf_px(1.5, True), "the scarf's tails don't sway"
        assert scarf_px(0.5, False) == scarf_px(1.5, False), "the scarf sways with animations off"
        assert [tl.art_for(tl.cat_pose(step=s))[0] for s in (0.1, 1.7, 3.3, 4.9)] == ["byte-5", "byte-6", "byte-7", "byte-8"]
        assert tl.art_for(tl.cat_pose(look=-1)) == ("byte-2", True) and tl.art_for(tl.cat_pose()) == ("byte-1", False)
        for kw in ({"sky": 1}, {"kick": 0.2}, {"kick": 0.8}, {"nervous": 0.3, "emote": "sweat", "emote_f": 0.4}):
            tl.draw_cat(cairo.Context(surf), 64, tl.cat_pose(**kw))
        for e in tl.EMOTES:                              # its little balloons all draw
            tl.draw_cat(cairo.Context(surf), 64, tl.cat_pose(emote=e, emote_f=0.5))
        assert [tl.emote_for(t) for t in ("Did you know? ls -a", "What can I do for you?", "Hmph!", "Back!", "Hello.")] \
            == ["idea", "?", "anger", "!", "dots"]
        assert tl.art_for(tl.cat_pose(mouth="meow", talking=True))[0] == "byte-1", "it waves at every word it types"
        assert tl.art_for(tl.cat_pose(eyes="angry"))[0] == "byte-angry", "angry: not the angry drawing"
        assert tl.art_for(tl.cat_pose(paw=1.0, eyes="happy"))[0] == "byte-4", "a wave shows ta-da"
        assert tl.art_for(tl.cat_pose(snuggle=1.0, eyes="happy"))[0] == "byte-13", "a snuggle shows ta-da"
        assert tl.art_for(tl.cat_pose(held=True, sprite="byte-sleep-1"))[0] == "byte-10", "carried asleep: still lying"
        assert tl.draw_art(cairo.Context(surf), 64, tl.cat_pose(melt=1.0)) is False, "melted: no fallback to the old look"
        # Byte's outfits: every pose shows a drawing of that outfit (never the plain one), the code's
        # scarf isn't drawn over it, its ears fit in Byte's square even mid-hop, and ☰ → Byte's outfit saves it
        names = [f"byte-{n}" for n in range(1, 17)] + ["byte-tada", "byte-angry"] + [f"byte-sleep-{n}" for n in range(1, 9)]
        real_scarf, drawn = tl.draw_scarf, []
        tl.draw_scarf = lambda *a, **k: drawn.append(a)
        for dress in tl.OUTFITS:
            if dress == "plain":
                continue
            tl.set_outfit(dress)
            for n in names:
                o = tl.outfit_name(n)
                assert (tl.BYTE_ART / f"byte-{dress}" / f"{o}.png").exists(), ("no outfit drawing", dress, n, o)
                a = tl.art(o); st, data = a.get_stride(), a.get_data()
                top = next(y for y in range(a.get_height()) if any(data[y * st + x * 4 + 3] for x in range(a.get_width())))
                assert 125 - 10 - (tl.ART_FLOOR - top) * tl.ART_SCALE > 0, ("cut off at the top", dress, o)
            for kw in ({}, {"eyes": "angry"}, {"sprite": "byte-sleep-3", "sleep": True}, {"step": 1.0}, {"held": True}):
                assert tl.draw_art(cairo.Context(surf), 64, tl.cat_pose(**kw)), (dress, kw)
        def square(dress, **kw):                          # Byte's square with 20 units of room all round
            img = cairo.ImageSurface(cairo.FORMAT_ARGB32, 170, 170); cr = cairo.Context(img); cr.translate(20, 20)
            tl.set_outfit(dress); tl.draw_cat(cr, 130, tl.cat_pose(**kw)); return bytes(img.get_data())
        solid = lambda px: {(i % 170, i // 170) for i in range(170 * 170) if px[i * 4 + 3] > 60}
        for dress in [o for o in tl.OUTFITS if o != "plain"]:   # nothing (ears, hair, an axe) leaves the square, whichever
            for f in (0.2, 0.3, 0.4, 0.5):               # way it faces, all through a hop
                hop, squash = tl.hop_curve(f)
                for face in (1, -1):
                    out = [p for p in solid(square(dress, hop=hop, squash=squash, facing=face)) if not (20 <= p[0] < 150 and 20 <= p[1] < 150)]
                    assert not out, ("cut off mid-hop", dress, f, face, out[:3])
        for kw in ({"tada": True}, {"hop": 0.5}):        # Halloween's raised axe stays clear of the symbols
            for face in (1, -1):
                assert not [p for p in solid(square("halloween", facing=face, **kw)) if p[0] > 20 + 108 and p[1] < 20 + 36], \
                    ("the axe is under the symbols", kw, face)
        tl.draw_scarf = real_scarf
        assert not drawn, "the code's scarf was drawn over an outfit"
        for odd in ([], {}, None, 5):                    # a hand-edited setting never stops the window
            tl.set_outfit(odd); assert tl.outfit() == "plain", odd
        tl.set_outfit("bear-bow"); tl.set_outfit("bear-suit")   # an outfit that was taken out (still saved by some): plain
        assert tl.outfit() == "plain" and "bear-suit" not in tl.OUTFITS, "the removed suit is still worn"
        tl.set_outfit("no-such-outfit"); assert tl.outfit() == "plain" and tl.outfit_name("byte-15") == "byte-15"
        # asleep on its back: all 8 frames of the sleeping sprite sheet are there, and the snore loop
        # goes 1, 2 (breathing), 2, 3 (a big bubble), 4 (pop), 5, 6, 7, then 8 and 1; animations off: 1
        assert all(tl.sleep_frame(n) for n in range(1, 9)), "a sleeping frame is missing"
        assert [tl.snore_frame(s) for s in (0, 2, 80, 82, 97, 99, 101, 103, 106, 110)] == [1, 2, 2, 3, 4, 5, 6, 7, 8, 1]
        assert tl.snore_frame(97, anim=False) == 1 and tl.snore_frame(tl.SNORE_LOOP) == 1
        w.lookup_action("outfit").change_state(GLib.Variant("s", "bear-bow"))
        assert tl.outfit() == "bear-bow" and tl.load_settings().get("outfit") == "bear-bow", "the outfit wasn't saved"
        w.cat.rest = "sprite"; w.lookup_action("outfit").change_state(GLib.Variant("s", "bear-scarf"))
        assert w.cat.rest == "belly" and w.cat._rest_kind() == "belly", "an outfit naps on its back (no drawing)"
        w.lookup_action("outfit").change_state(GLib.Variant("s", "plain")); assert tl.outfit() == "plain"
        w.lookup_action("sounds").change_state(GLib.Variant("b", True))   # turned off further up
        w._pet()                                         # a poke: wobble, giggle, and "What can I do?"
        assert w.cat.asking and "What can I do for you?" in w.cat.text, w.cat.text
        choose("A joke")
        assert not w.cat.asking and w.cat.text in tl.CAT_JOKES and heard("chatter"), w.cat.text
        assert heard("giggle"), "no giggle"
        w._pet(); w._pet()                               # three pokes in a row: a giggle fit
        assert heard("cuddle") and w.cat.text in ("Hehe, that tickles!", "Mmm, that's nice.", "Aww. You're the best.") \
            and not w.cat.asking, w.cat.text
        w._pet(); w._pet(); w._pet()                     # still poking soon after: hmph (a frown, arms down)
        assert w.cat.text.startswith(("Hmph", "Hey!")) and any(a[2] == "angry" for a in w.cat.anims), w.cat.text
        spin(0.4)                                        # a late gesture from the quick pokes mustn't undo it
        assert w.cat._pose_now()["eyes"] == "angry", "no frown (CodeRabbit, PR #12)"
        for _ in range(4):                               # 10 pokes in all: the secret badge
            w._pet()
        assert "curious" in w._badges() and tl.load_settings()["stats"]["pets"] == 10
        assert f"🏅 {len(w._badges())}/{len(tl.BADGES)} badges" in w.cat.tip_base, w.cat.tip_base
        # Right-click: Byte's menu (things to ask it, a nap, stay here, hide)
        def byte_menu():
            w._byte_menu(20, 20)
            m = w._byte_pop.get_menu_model()
            return [m.get_item_link(i, "section").get_item_attribute_value(j, "label", None).get_string()
                    for i in range(m.get_n_items()) for j in range(m.get_item_link(i, "section").get_n_items())]
        assert byte_menu() == ["Tell me a tip", "Tell me a joke", "Badges…", "Take a nap", "Stay here", "Hide Byte"]
        w.cat.text = ""; w.activate_action("win.byte-joke", None)
        assert heard("chatter") and w.cat.text and not w.cat.asking, w.cat.text
        w.cat.text = ""; w.activate_action("win.byte-tip", None); assert w.cat.text, "no tip"
        w.activate_action("win.byte-nap", None)
        assert w.cat.asleep() and "Wake up" in byte_menu(), "no nap"
        w._pet(); assert not w.cat.asleep() and not w.cat.asking, "a poke didn't end the nap"
        w.activate_action("win.byte-nap", None); w.activate_action("win.byte-wake", None)
        assert not w.cat.asleep(), "Wake up didn't wake it"
        w.cat.now = lambda: DT(2026, 11, 25, 23, 30)      # at night it sleeps; Wake up keeps it up a while
        assert w.cat.asleep(); w.activate_action("win.byte-wake", None); assert not w.cat.asleep()
        w.cat.nap(); w.cat.wake(); assert not w.cat.asleep(), "woken from a nap at night, it fell asleep again"
        w.cat.awake_until = 0.0; assert w.cat.asleep(), "not asleep at night"
        w._pet(); assert not w.cat.asleep() and not w.cat.asking, "a poke at night didn't wake it"
        w.cat.now, w.cat.awake_until = (lambda: DT(2026, 11, 25, 12, 0)), 0.0
        w.activate_action("win.byte-stay", None)
        assert w.cat.stay and tl.load_settings()["cat_stay"] is True
        spot = w.cat.spot; w.cat.visit(w.rows[0]); assert w.cat.spot == spot, "it went off to a row while staying"
        w.activate_action("win.byte-stay", None); assert not w.cat.stay and tl.load_settings()["cat_stay"] is False
        w.activate_action("win.byte-hide", None)
        assert not w.cat.get_visible() and tl.load_settings()["cat"] is False, "Hide Byte didn't hide it"
        w.lookup_action("cat").change_state(GLib.Variant("b", True)); assert w.cat.get_visible()
        # Roaming: outside and back, a reaction brings it back, a row visit, drags pass through
        import random
        w.cat.rng = random.Random(7)
        gs = Gtk.Settings.get_default(); anim = gs.get_property("gtk-enable-animations")
        gs.set_property("gtk-enable-animations", False)  # no animations: off the edge and back, no door
        w.cat.wander("outside", side="right")
        assert w.cat.spot == "away" and w.cat.away_until > time.monotonic() and not w.cat.door, w.cat.spot
        w.cat.react("hop", "hello")
        assert w.cat.spot == "floor" and w.cat.label.get_label() == "hello", (w.cat.spot, w.cat.label.get_label())
        gs.set_property("gtk-enable-animations", True)   # with them: out by its little door, back by another
        w.cat.wander("outside", side="right")
        assert w.cat.spot == "leaving" and w.cat.target, w.cat.spot
        w.cat.react("hop", "wait"); assert w.cat.spot == "floor" and not w.cat.door, "it left while talking"
        w.cat.wander("outside", side="right")
        w.cat.x, w.cat.y = w.cat.path[-1] if w.cat.path else w.cat.target   # (it got there)
        w.cat.target, w.cat.path = None, []; w.cat._door_begin("out", w.cat.x, 1)
        d = w.cat.door
        assert d["way"] == "out" and d["x"] > w.cat.x and w.cat.door_area.get_visible(), d
        w.cat._door_step(d["t"] + 0.5); assert w.cat._door_look()[1] == 1.0, "the door didn't pop up"
        w.cat._door_step(d["t"] + 1.15); p = w.cat._pose_now()
        assert 0 < p["shade"] < 1 and p["alpha"] == 1 and w.cat.x > d["bx"], ("not going dark into it", p["shade"], w.cat.x)
        assert p["step"] is not None, "it doesn't walk into its door, it slides"
        w.cat._door_step(d["t"] + 1.5); assert w.cat._pose_now()["alpha"] < 1, "it doesn't fade once it's in the dark"
        w.cat._door_step(d["t"] + 9)
        assert w.cat.spot == "away" and w.cat.gone and not w.cat.door and not w.cat.door_area.get_visible()
        assert w.cat._pose_now()["alpha"] == 0 and not w.cat.area.get_can_target(), "an invisible Byte took clicks"
        w.cat.passthrough(True); w.cat.passthrough(False)   # a row drag ends while it's out
        assert not w.cat.area.get_can_target(), "an invisible Byte took clicks after a row drag"
        w.cat.react("hop", "hello")                      # back in by a door on the other side
        d = w.cat.door
        assert d and d["way"] == "in" and w.cat.spot == "arriving" and w.cat.x < w.cat.size()[0] / 2, \
            ("left on the right, so it comes back on the left", d)
        w.cat._door_step(d["t"] + 9)
        assert w.cat.spot == "floor" and not w.cat.gone and w.cat.area.get_can_target() and w.cat.x == d["bx"]
        assert w.cat.label.get_label() == "hello"
        w.cat.spot, w.cat.gone, w.cat.exit_side = "away", True, "right"   # sent to a row while it's out:
        w.cat.visit(w.rows[0]); d = w.cat.door                            # it comes in by its door, and
        assert d and d["way"] == "in" and w.cat.spot == "arriving" and not w.cat.target and not w.cat.path, \
            ("it set off for the row in the middle of its door", w.cat.spot, w.cat.target)   # walks no further
        w.cat._door_step(d["t"] + 9); assert w.cat.spot == "floor" and w.cat.x == d["bx"]
        # resting and waking: it flops on its back (the sleeping sprite sheet) when asleep, snores,
        # and stretches when it wakes up; without those drawings it melts or lies down
        w.cat.nap(); assert w.cat.rest in ("sprite", "belly") and w.cat.was_asleep
        w.cat.anims = []; w.cat.slept_at = time.monotonic() - 5
        w.cat.rest = "sprite"; assert w.cat._pose_now()["sprite"] == f"byte-sleep-{tl.snore_frame(5)}", "not on its back"
        w.cat.rest = "belly"; assert w.cat._pose_now()["sprite"] in ("byte-15", "byte-16"), "not on its tummy"
        assert not gs.get_property("gtk-enable-animations") or any(t[0] == "snore" for t in w.cat.timers), "no snoring"
        saved = tl._art.copy(); tl._art.clear(); tl._art["plain", "byte-sleep-1"] = None
        w.cat.wake(); w.cat.anims = []; w.cat.nap(); assert w.cat.rest in ("melt", "lie"), w.cat.rest
        w.cat.anims = []; w.cat.slept_at = time.monotonic() - 5
        assert w.cat._pose_now()[w.cat.rest] == 1.0, "not resting"
        tl._art.clear(); tl._art.update(saved)
        w.cat.wake(); assert any(a[2] == "stretch" for a in w.cat.anims), "no stretch on waking"
        # It stays put for its question, its menu and your hand, and a line that's said only once (a
        # badge, a tip) waits its turn instead of being lost; out by its door, it always comes back
        c = w.cat; c.queued, c.keep_until, c.next_talk, c.next_move = [], 0, time.monotonic() + 999, time.monotonic() + 999
        c.target, c.path = None, []; c.spot = "leaving"; c._door_begin("out", c.x, 1)
        c.ask("Stay?", [("Yes", None)])
        assert c.asking and not c.door and not c.gone and c.spot == "floor", "it left by its door with its question up"
        c.visit(w.rows[0]); assert c.target is None and c.spot == "floor", "it walked away from its own question"
        c.react("badge", "first", keep=True); assert c.text == "Stay?" and c.queued, "a badge's line was lost behind a question"
        c.close_question(); c._idle(); assert c.text == "first" and not c.queued, c.text
        c.react("badge", "second", keep=True); assert c.text == "first" and len(c.queued) == 1, "a second badge wiped the first"
        c.keep_until = 0; c._idle(); assert c.text == "second", c.text
        c.ask("Busy?", [("Yes", None)]); c.next_talk = 0          # its own chatter never talks over a kept line,
        for k in range(6): c.react("badge", f"badge {k}", keep=True)   # and badges aren't dropped when many wait
        c.react("hop", "news", keep=60); assert len(c.queued) == 6 and all(q[3] is None for q in c.queued), c.queued
        c.close_question(); c.keep_until = 0; c._idle(); assert c.text == "badge 0", ("chatter talked over a badge", c.text)
        c.queued, c.keep_until, c.next_talk = [], 0, time.monotonic() + 999
        had = {k: c.__dict__[k] for k in ("size", "list_box") if k in c.__dict__}
        c.size, c.list_box = (lambda: (900, 600)), (lambda: None)   # (the window isn't on screen here: a made-up size)
        c.keep_until = 0; c.held = True; c.x, c.y = 450, 100; c.drop()
        assert c.target and c.speed != tl.CAT_SPEED, ("it doesn't fall when let go in mid-air", c.spot, c.target)
        c.react("hop", "whee"); assert c.target and c.speed != tl.CAT_SPEED, "saying something cut its fall short"
        c.ask("Still there?", [("Yes", None)])
        assert c.target is None and abs(c.y - (600 - c.SIZE - 6)) < 1, "poked mid-fall, it hangs in mid-air"
        c.react("hop", "old news", keep=0.01); assert c.queued; time.sleep(0.02)
        c.until = time.monotonic() + 99; c._idle(); assert not c.queued and c.text == "Still there?", "old news waited and was said late"
        c.close_question(); del c.size, c.list_box; c.__dict__.update(had)
        c.x, c.y = tl.cat_spot("floor", *c.size(), c.SIZE, c.rng, inset=c.inset); c.spot = "floor"
        real_menu, c.on_menu = c.on_menu, lambda x, y: None
        c.spot = "leaving"; c._door_begin("out", c.x, 1); c._menu(5, 5); c.on_menu = real_menu
        assert not c.door and not c.gone and c.spot == "floor", "it left by its door with its menu open"
        c._door_begin("out", c.x, 1); c._door_step(c.door["t"] + 9); assert c.gone
        c.wander("beside"); assert c.spot == "away" and c.target is None, "sent walking while it's out by its door"
        c.spot = "beside"; c.away_until = 0; c._idle()       # (whatever it was told meanwhile)
        assert c.door and c.door["way"] == "in", "out by its door and told to go elsewhere, it never comes back"
        c._door_step(c.door["t"] + 9); assert not c.gone and c.area.get_can_target() and c.spot == "floor"
        clock, c.now = c.now, lambda: DT(2026, 11, 25, 23, 30)                            # shown at night: it
        c.awake_until = c.nap_until = 0; c.set_visible(False); c.was_asleep, c.rest = False, "melt"   # rests from the
        c.set_visible(True); c.start()                                                     # first frame
        assert c.rest in ("sprite", "belly"), ("shown at night, it's the archived look at first", c.rest, c.asleep())
        c.anims = []; assert c._pose_now().get("sprite", "").startswith(("byte-sleep-", "byte-15", "byte-16")), c._pose_now()
        c.wake(); c.now = clock; c.awake_until = 0; c.anims = []; c.queued, c.keep_until = [], 0; c.next_talk = c.next_move = time.monotonic() + 40
        gs.set_property("gtk-enable-animations", anim)
        w.cat.visit(w.rows[0])
        assert w.cat.spot == "row", w.cat.spot
        w.cat.on_scroll(); assert w.cat.spot == "floor", "a scroll left it beside a row"
        w.cat.passthrough(True); assert not w.cat.area.get_can_target()
        w.cat.passthrough(False); assert w.cat.area.get_can_target()
        # Carrying it: picked up it stops, held it follows, let go it sits, peeks or drops to the floor
        size, box, inset = w.cat.size, w.cat.list_box, w.cat.inset
        w.cat.size, w.cat.list_box, w.cat.inset = (lambda: (800, 680)), (lambda: (120, 200, 560, 300)), 0
        floor = 680 - w.cat.SIZE - 6
        w.lookup_action("sounds").change_state(GLib.Variant("b", True))
        w.cat.pick_up(); assert w.cat.held and w.cat.spot == "held" and not w.cat.target
        assert heard("curious"), "no ooo? when picked up"
        w.cat.drag_to(10, 250); w.cat.drop()                  # left margin: it sits there
        assert w.cat.spot == "margin" and (w.cat.x, w.cat.y) == (10, 250) and not w.cat.target, w.cat.spot
        w.cat.pick_up(); w.cat.drag_to(-50, 300); w.cat.drop()  # over the edge: it hangs and peeks
        assert w.cat.spot == "peek" and w.cat.x < 0, (w.cat.spot, w.cat.x)
        w.cat.pick_up(); w.cat.drag_to(350, 250); w.cat.drop()  # over the list: down to the floor, fast
        assert w.cat.spot == "floor" and w.cat.target == (350, floor) and w.cat.speed > tl.CAT_SPEED
        w.cat.drag_to(-9999, -9999); assert w.cat.x >= -w.cat.SIZE * 0.6 and w.cat.y >= -w.cat.SIZE * 0.2, "lost off the window"
        w.cat.drop()
        for px in (395, 430, 60, 760):    # the pointer rests on it: it moves all the way clear (CodeRabbit, PR #6)
            w.cat.x, w.cat.y, w.cat.target, w.cat.spot = px - 40, floor, None, "floor"
            w.cat.pointer_x = px; w.cat._scoot()
            tx = w.cat.target[0] if w.cat.target else w.cat.x
            assert not (tx <= px <= tx + w.cat.SIZE), ("still under the pointer", px, tx)
        # The eyes follow the pointer, turn smoothly, look inward again when it leaves, and then the
        # frame timer stops (a pointer resting on the window doesn't keep it busy)
        def frames(n=40):
            for _ in range(n):
                w.cat.last_frame -= 0.05; more = w.cat._frame()
            return more
        w.cat.x, w.cat.y, w.cat.target, w.cat.path, w.cat.spot, w.cat.anims = 300, floor, None, [], "floor", []
        w.cat.look_at((w.cat.x + 600, w.cat.y + 64)); frames()
        p = w.cat._pose_now(); assert p["look"] > 0.9 and abs(p["look_y"]) < 0.1, p
        w.cat.look_at((w.cat.x + 64, w.cat.y - 400)); assert frames() is False, "the frame timer kept going"
        p = w.cat._pose_now(); assert p["look_y"] < -0.9 and abs(p["look"]) < 0.1, p
        w.cat.facing = -1; assert w.cat._pose_now()["look_y"] < -0.9, "facing left lost the gaze"
        w.cat.held = True; p = w.cat._pose_now(); w.cat.held = False
        assert p["look"] == p["look_y"] == 0.0, ("carried, it kept looking away", p)
        gs = Gtk.Settings.get_default(); gs.set_property("gtk-enable-animations", False)   # no frames: at once
        w.cat.pointer_at, w.cat.facing = (w.cat.x - 600, w.cat.y + 64), 1
        p = w.cat._pose_now(); gs.set_property("gtk-enable-animations", True)
        assert p["look"] < -0.9, ("with animations off the eyes didn't look", p)
        w.cat.look_at(None); frames(); assert w.cat.gaze == (0.0, 0.0) and not w.cat._turning(), w.cat.gaze
        w.cat.spot, w.cat.x = "peek", 800 - 40; frames()   # peeking at the right edge: faces and looks inward
        p = w.cat._pose_now(); assert p["facing"] == -1 and p["look"] < -0.7, p
        w.cat.look_at((10, floor)); frames(); assert w.cat._pose_now()["look"] < -0.9, "peeking ignored the pointer"
        w.cat.anims = [(time.monotonic(), 1.0, "look")]; w.cat.anims[0] = (time.monotonic() - 0.25, 1.0, "look")
        assert w.cat._pose_now()["look"] > 0.9, "the look move didn't win over the gaze"
        w.cat.look_at(None); w.cat.anims, w.cat.spot, w.cat.facing = [], "floor", 1; frames()
        # Talking: it doesn't wander off until the bubble is gone, and while it has to walk (a row visit),
        # the bubble stays where it is, so the words don't slide around
        w.cat.x, w.cat.y, w.cat.target, w.cat.path, w.cat.spot = 300, floor, None, [], "floor"
        w.cat.say("hello there", 10); w.cat.next_move, w.cat.back_at = 0, 0
        w.cat._idle(); assert not w.cat.target, "wandered off mid-sentence"
        from gi.repository import Gdk
        rect = Gdk.Rectangle(); w.cat._place(w.stage, w.cat.bubble, rect); before = (rect.x, rect.y)
        w.cat.target, w.cat.x = (100, floor), 200
        rect = Gdk.Rectangle(); w.cat._place(w.stage, w.cat.bubble, rect)
        assert (rect.x, rect.y) == before, ("the bubble slid along while it walked", before, (rect.x, rect.y))
        w.cat.target = None
        rect = Gdk.Rectangle(); w.cat._place(w.stage, w.cat.bubble, rect)
        assert (rect.x, rect.y) != before, "the bubble didn't follow once it stopped"
        w.cat.until = 0; w.cat.bubble.add_css_class("faded")   # fading out: still no walking (CodeRabbit, PR #13)
        w.cat.next_move = 0; w.cat._idle(); assert not w.cat.target, "walked off during the fade"
        w.cat.bubble.set_visible(False); w.cat.bubble_box = (5, 5, 50, 20)
        w.cat.say("back!", 5); assert w.cat.bubble_box != (5, 5, 50, 20), "a new bubble at the old spot"
        w.cat.until, w.cat.next_move = 0, time.monotonic() + 99
        tl.IS_MAC = True; mw = tl.Window(app); tl.IS_MAC = False   # on a Mac: no Move to monitor row
        assert not mw.monitor_row.get_visible(), "Move to monitor shown on a Mac"
        mw.cat.stop(); mw.destroy()
        tl.save_setting("outside", True); bw = tl.Window(app); tl.save_setting("outside", False)   # opens with the border
        bw.cat.stop(); bw.destroy()
        # ... and with the see-through border: let go out there, it drops to the floor beside the app
        g = w.cat.SIZE + 16
        w.cat.size, w.cat.list_box, w.cat.inset = (lambda: (800 + 2 * g, 680)), (lambda: (g + 120, 200, 560, 300)), g
        w.cat.pick_up(); w.cat.drag_to(8, 250); w.cat.drop()
        assert w.cat.spot == "beside" and w.cat.target == (8, floor), (w.cat.spot, w.cat.target)
        w.cat.x, w.cat.y, w.cat.target = 8, floor, None; assert w.cat.in_border()
        w.cat.pick_up(); w.cat.drag_to(g - w.cat.SIZE * 0.4, 300); w.cat.drop()   # over the app's edge: it peeks there
        assert w.cat.spot == "peek", w.cat.spot
        w.cat.pick_up(); w.cat.drag_to(g + 10, 250); w.cat.drop()     # in the app's left margin: it sits
        assert w.cat.spot == "margin", w.cat.spot
        w.cat.pick_up(); w.cat.drag_to(-9999, 300); assert w.cat.x == 0, "cut off at the invisible edge"
        w.cat.drag_to(9999, 300); assert w.cat.x == 800 + 2 * g - w.cat.SIZE; w.cat.drop()
        kinds = set()
        for _ in range(200):                      # with a border it never walks off the invisible edge
            w.cat.wander(); kinds.add(w.cat.spot)
        assert "away" not in kinds and "beside" in kinds, kinds
        w.cat.spot = "away"; w.cat.come_back("left")
        assert 0 <= w.cat.x <= g - w.cat.SIZE, ("came back from mid-air", w.cat.x)
        w.cat.size, w.cat.list_box, w.cat.inset = size, box, inset
        # The edges move under it: a peek for the old edges goes back to the floor (at once while hidden)
        w.cat.visible, w.cat.spot, w.cat.x, w.cat.inset = False, "peek", -50, g
        w.cat.size = lambda: (800 + 2 * g, 680)
        w.cat.settle(); assert w.cat.spot == "floor" and w.cat.x >= g and not w.cat.target, (w.cat.spot, w.cat.x)
        w.cat.size, w.cat.inset, w.cat.visible = size, inset, True
        w.cat.asking, w.cat.spot = True, "peek"; w.cat.settle(); assert w.cat.spot == "peek", "moved while asking"
        w.cat.asking = False
        # Sent walking while hidden, it walks again once shown (no freeze)
        w.cat.stop(); w.cat.visible = False; w.cat.go(300, 200, "floor"); w.cat.visible = True; w.cat.start()
        assert any(t[0] == "frame" for t in w.cat.timers), ("froze after being shown", w.cat.timers)
        w.cat.stop()
        w.cat.stop()
        w.cat.stop()
        w.cat.start(); assert w.cat.timers, "the cat's timer didn't start"
        # The see-through border: off by default, on with its switch, off again when Byte hides
        g = tl.Cat.SIZE + 16
        assert w._gutter == 0 == w.cat.inset and not w.has_css_class("tl-outside"), "the border is on by default"
        w.lookup_action("outside").change_state(GLib.Variant("b", True))
        assert w._gutter == g == w.cat.inset and w.card.get_margin_start() == g and w.has_css_class("tl-outside")
        w.lookup_action("outside").change_state(GLib.Variant("b", False))
        assert w._gutter == 0 == w.cat.inset and w.card.get_margin_end() == 0 and not w.has_css_class("tl-outside")
        assert tl.load_settings()["outside"] is False
        w.lookup_action("outside").change_state(GLib.Variant("b", True)); assert w._gutter == g
        # The resize grips beside the card (the desktop's edges are out at the invisible border): a press
        # there hands the resize to the desktop, unless Byte, its bubble or a toast is there
        from gi.repository import Graphene
        w.card.compute_bounds = lambda _o: (True, Graphene.Rect().init(g, 0, 800, 680))
        resized = []
        w._begin_resize = lambda *a: resized.append(a)
        class Press:
            claimed = False
            def set_state(self, st): Press.claimed = st == Gtk.EventSequenceState.CLAIMED
            def get_current_event(self): return None
            def get_device(self): return "pointer"
            def get_current_button(self): return 1
            def reset(self): pass
        w._grip_pressed(Press(), 1, g - 3, 300)
        assert Press.claimed and resized and resized[0][0] == "w" and resized[0][3:5] == tuple(
            v + o for v, o in zip((g - 3, 300), w.get_surface_transform())), resized
        Press.claimed = False; w._grip_pressed(Press(), 1, g + 40, 300)
        assert not Press.claimed and len(resized) == 1, "a press on the app started a resize"
        pick = w.pick
        w.pick = lambda *_a: w.cat.area; assert w._grip_edge(g - 3, 300) is None, "a resize stole Byte's click"
        w.pick = lambda *_a: w.cat.close_btn; assert w._grip_edge(g - 3, 300) is None, "a resize stole the bubble's click"
        w.pick = pick
        w._grip_show("e"); assert w._grip_cursor == "e-resize"
        w.lookup_action("outside").change_state(GLib.Variant("b", False))
        assert w._grip_cursor is None and w._grip_edge(g - 3, 300) is None, "grips without the border"
        w.lookup_action("outside").change_state(GLib.Variant("b", True))
        del w.card.compute_bounds
        w.lookup_action("cat").change_state(GLib.Variant("b", False))
        assert not w.cat.get_visible() and not w.cat.timers, "hiding the cat left it running"
        assert w._gutter == 0, "no Byte, no border"
        w._tip("drag-star", "x"); w._set_star(w.sessions[-1])   # with Byte hidden: toasts, no errors
        assert tl.load_settings()["cat"] is False
        assert "window.tl-outside > *" not in tl.APP_CSS, "that also clears tooltips (they hang off the window): white text"
        w._show_badges()
        # Watching kitty: snapshots handed to the window make Byte comment (and play done/oops)
        w.lookup_action("cat").change_state(GLib.Variant("b", True)); w.cat.stop()
        w.lookup_action("sounds").change_state(GLib.Variant("b", True))   # turned off further up
        assert w._watch_timer == 0 or w.watch_on
        snap = lambda prompt, status: {7: {"tab": "API server", "prompt": prompt, "cmd": "make test",
                                           "status": status, "agent": None}}
        w._watch_apply(snap(True, 0)); w._watch_apply(snap(False, 0))
        w._watch_said = 0; w._watch_prev[7]["since"] = time.monotonic() - 30
        w._watch_apply(snap(True, 2))
        assert w.cat.label.get_label() == "✗ make test failed in API server (exit 2). You've got this.", w.cat.label.get_label()
        assert heard("oops"), "no oops sound"
        w._watch_apply(None)
        assert w._watch_prev is None and w._watch_skip == 4, "no back-off when kitty isn't there"
        w.lookup_action("watch").change_state(GLib.Variant("b", False))
        assert tl.load_settings()["watch"] is False and w._watch_tick() is True and not w._watch_busy

        # Collector: the fifth favorite counts when it's dragged in, too
        assert "collector" not in w._badges()
        while len(w.sessions) < 6:
            w.sessions.append({"name": f"extra {len(w.sessions)}", "folder": w.sessions[0]["folder"], "kind": "terminal"})
        w._rebuild()
        for s in [s for s in w.sessions if not s.get("star")][:4 - sum(1 for s in w.sessions if s.get("star"))]:
            w._set_star(s)
        assert sum(1 for s in w.sessions if s.get("star")) == 4, [s.get("star") for s in w.sessions]
        w._move_to(len(w.sessions) - 1, 0)
        assert sum(1 for s in w.sessions if s.get("star")) == 5 and "collector" in w._badges(), w._badges()

        EditDialog = tl.EditDialog(w, None, lambda e: None)
        tips, todo = set(), [EditDialog]                 # the Type row and the login switch say what they do
        while todo:
            x = todo.pop(); tips.add(x.get_tooltip_text() or ""); k = x.get_first_child()
            while k: todo.append(k); k = k.get_next_sibling()
        assert any(t.startswith("An agent session") for t in tips) and any("not at power-on" in t for t in tips), tips
        EditDialog.destroy()
        class MB(Gtk.MenuButton):                        # (a stand-in: a real menu can't open off screen)
            on = False
            def get_active(self): return self.on
        mb = tl.quiet_tip(MB(tooltip_text="Menu"))       # no tooltip over its own open menu
        mb.on = True; mb.notify("active"); assert not mb.get_has_tooltip(), "a menu button's tooltip covers its open menu"
        mb.on = False; mb.notify("active"); assert mb.get_has_tooltip() and mb.get_tooltip_text() == "Menu"
        odd = tl.EditDialog(w, {"name": "x", "folder": "some/dir", "kind": "aider"}, lambda e: None)
        assert odd.kind.get_selected() == 0, "an unknown kind opens as the first one"
        assert not odd.save_btn.get_sensitive(), "a relative folder can't be saved"
        odd.destroy()

        # A hand-edited sessions.json that isn't JSON: a banner, kept as .broken, no offer
        import contextlib, io, tempfile, time
        from pathlib import Path
        real_config, notes, offers = tl.CONFIG, [], []
        tl.CONFIG = Path(tempfile.mkdtemp()) / "sessions.json"
        tl.CONFIG.write_text('[{"name": "a", "folder": "/tmp"},]')
        offer = tl.Window._offer
        tl.Window._offer = lambda self, *a, **k: offers.append(a)
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                w2 = tl.Window(app)
            end = time.monotonic() + 1.8               # the get-started offer would come after 1.5 s
            while time.monotonic() < end:
                GLib.MainContext.default().iteration(False)
            title = w2.banner.get_title()               # plain text: no "&apos;" showing
            assert w2.banner.get_revealed() and "sessions.json.broken" in title and "&" not in title, title
            assert not offers and not tl.LOAD_PROBLEMS, (offers, tl.LOAD_PROBLEMS)
            assert tl.CONFIG.with_name("sessions.json.broken").exists()
            w2.destroy()
        finally:
            tl.CONFIG, tl.Window._offer = real_config, offer
        result["ok"] = True
    except Exception as e:
        import traceback; traceback.print_exc(); result["ok"] = False
    app.quit()
a = Adw.Application(application_id="net.example.TLCheck", flags=Gio.ApplicationFlags.NON_UNIQUE)
a.connect("activate", act); a.run([])
sys.exit(0 if result.get("ok") else 1)
EOF
  then ok "window: drag and Move up/down keep ticks; favorites (☆, drag in/out, Edit keeps it);"
       ok "        opens counted; tips once; sounds valid, quiet and off when Sounds is off; CSS loads;"
       ok "        Byte: lines, drawing, badges once (pinned clock), petting, hiding stops it"
  else bad "window test:"; sed 's/^/        /' "$T/ui.log" | tail -20; fi
fi

echo
if [ $fails -eq 0 ]; then echo "All checks passed."; else echo "$fails check(s) failed."; exit 1; fi
