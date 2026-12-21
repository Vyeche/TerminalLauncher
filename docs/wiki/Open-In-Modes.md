# Open in

**Open in**, at the top of the window (and in the **▾** next to the button at the top), decides
where terminals open. It's remembered in `settings.json`. A new install starts with
**One new window**.

![Ticking two rows changes the top button to Open 2 in tabs; clicking it opens both together](https://raw.githubusercontent.com/Vyeche/TerminalLauncher/main/docs/images/gifs/tick-and-open.gif)

| Open in | The button at the top | ▶ and Folder… |
| --- | --- | --- |
| **My kitty window** | *Add 3 to kitty*: tabs in the launcher's kitty window | a new tab in that window |
| **One new window** | *Open 3 in tabs*: one new GNOME Terminal window, a tab each | a window of its own |
| **Separate windows** | *Open 3 in windows*: a COSMIC Terminal window each | a window of its own |

With nothing ticked the button opens every row (*Add all to kitty*, *Open all in tabs*,
*Open all in windows*). **Open in** is also what [Start at login](Start-At-Login) uses.
The `--all` and `--all-windows` switches don't follow it; see [Command line](Command-Line).

If some rows' folders are missing, those are skipped, the rest still open, and the message at the
bottom names the first one that couldn't. (A kitty problem is different: see below.)

## My kitty window
The launcher starts **its own kitty window** and keeps adding tabs to it. The first time (or after
you closed that window) it runs:
```bash
kitty -o allow_remote_control=socket-only --listen-on unix:@claude-launcher-kitty --directory <folder> bash -lc '<command>'
```
and every later entry becomes a new tab in that window:
```bash
kitty @ --to unix:@claude-launcher-kitty launch --type=tab --cwd <folder> bash -lc '<command>'
```
- Remote control is turned on only for that one window and only on that private socket. Your
  `kitty.conf` and your other kitty windows aren't touched, and kitty windows you opened yourself
  never get the launcher's tabs.
- The socket is called `claude-launcher-kitty` because the app used to be called Claude Launcher.
  The name stays, so a kitty window the old version opened keeps getting the new tabs, and scripts
  that look for the window by that name keep working.
- **A session that's already open isn't opened twice.** An entry with a session ID marks its tab
  while the agent runs (a kitty user variable, `tl_entry`, holding a hash of the agent and the ID,
  not the ID itself). If that tab is still there, ▶ switches to it instead of opening a second copy,
  and Byte says so. **Add 3 to kitty**, **Add all to kitty** and start at login skip it too. Once
  the agent exits the mark is cleared, so the next ▶ resumes it again. While it's open, its row
  says **● Open in kitty** and its ▶ tooltip says it switches to the tab. The window checks every
  2 seconds while the launcher's kitty window answers (about every 10 seconds while it doesn't, so a
  mark can take a few seconds to show up after kitty starts), with the same read-only `kitty @ ls`
  Byte uses, even with Byte's watching off. Entries without a session ID
  (a new session, *Terminal only*, *Run a command*) always get a new tab. Tabs opened before this
  change aren't marked.
- Tabs get no fixed title, so each agent's own live title shows on its tab. Claude Code is given the
  entry's name (`--name`, if your version knows it), so its tab shows that name, with Claude's
  working spinner.
- After starting a new kitty window the launcher waits up to about 8 seconds for it to answer. If it
  doesn't, you get *kitty started but isn't answering; try again*.
- Which kitty: the official build in `~/.local/kitty.app` if you have it (it's newer than most
  distro packages), otherwise `kitty` on your `PATH`. Without either you get
  *kitty isn't installed yet*. There is no fallback to another terminal in this mode: install kitty
  or pick another **Open in**.

## One new window
The button at the top opens **one new GNOME Terminal window** with a tab for each entry:
```bash
gnome-terminal --window --working-directory=<folder 1> -e "bash -lc '<command 1>'" \
               --tab    --working-directory=<folder 2> -e "bash -lc '<command 2>'"
```
- Without `gnome-terminal`, they open as separate windows instead (as below).
- **▶** and **Folder…** open just one terminal, so they open it in a window of its own, the same way
  **Separate windows** does: in COSMIC Terminal if you have it. (COSMIC Terminal can't be told from
  outside to open tabs, which is why tabs use GNOME Terminal.)

## Separate windows
Each entry gets **its own window**, in the first terminal of these that is installed:

| Terminal | Command |
| --- | --- |
| COSMIC Terminal | `cosmic-term -w <folder> -- bash -lc '<command>'` |
| GNOME Terminal | `gnome-terminal --working-directory=<folder> -- bash -lc '<command>'` |
| Konsole | `konsole --workdir <folder> -e bash -lc '<command>'` |
| your system's default | `x-terminal-emulator -e bash -lc 'cd <folder> && <command>'` |

On a Mac, separate windows are Terminal.app windows and **One new window** is one iTerm2 window with
a tab each (separate Terminal windows without iTerm2); sessions run in zsh. See
[On a Mac](Installing#on-a-mac).

`<command>` is what the entry runs: see [Entry types](Entry-Types#exactly-what-runs).

## Move to monitor (COSMIC, more than one screen)
On Wayland an app can't choose which monitor its windows open on. COSMIC puts a new window on the
monitor it considers active, which may not be the one you're looking at (or the one you share over
remote desktop). **Move to monitor**, under **Open in**, fixes that:

| Choice | What happens |
| --- | --- |
| Don't move | nothing: the desktop places them (the default) |
| Monitor below / above / to the left / to the right | the window is moved one monitor that way |

It moves:
- a **new kitty window** the launcher starts in **My kitty window** mode (tabs added to a kitty
  window that's already open stay where it is), and
- the **launcher's own window** when it starts.

How: the launcher presses COSMIC's own *Move window to monitor* shortcut, **Super+Shift+Alt+arrow**,
on a short-lived virtual keyboard (`/dev/uinput`, which the logged-in user may use; nothing to
install). It presses it **only while the window it just opened has focus**, so it can't move one of
your other windows. If that window doesn't get focus within 5 seconds, it's left where it is.
Already on the far monitor? COSMIC then does nothing. Each move is written to the log
(`~/.cache/terminal-launcher/launcher.log`), and `--dry-run` prints `would press Super+Shift+Alt+…`
instead of pressing anything.

It won't work if you changed that shortcut in COSMIC's settings, and it doesn't move GNOME Terminal
or COSMIC Terminal windows (the other **Open in** choices).
