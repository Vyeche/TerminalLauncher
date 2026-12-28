# Command line

```bash
python3 terminal-launcher.py                # the window
python3 terminal-launcher.py --all          # every saved entry as tabs in one GNOME Terminal window
python3 terminal-launcher.py --all-windows  # every saved entry in its own window
python3 terminal-launcher.py --autostart    # the entries marked "Start when I log in"
python3 terminal-launcher.py --open "Docs"  # the one saved entry called Docs
python3 terminal-launcher.py --list         # the saved entries, one per line
```
Add `--dry-run` to any of the switches that open things to print what would open instead of opening it.

These switches do their job and exit without showing the window.

| Switch | Opens | Follows **Open in**? |
| --- | --- | --- |
| *(none)* | the launcher's window (or brings an open one with the same list to the front; another `XDG_CONFIG_HOME` gets a window of its own) | |
| `--all` | every entry, as tabs in one new GNOME Terminal window (separate windows without GNOME Terminal) | no |
| `--all-windows` | every entry, each in its own window: COSMIC Terminal, else GNOME Terminal, else Konsole, else `x-terminal-emulator` | no |
| `--autostart` | only the entries marked **Start when I log in**, after a 5 second wait, and logs the result | yes |
| `--open NAME` (or `--open=NAME`) | the one entry called NAME (capitals, spaces around it and extra spaces inside it don't matter). An entry without a name goes by the last part of its folder, as in the window | yes |
| `--list` | nothing: prints each entry's name and kind (and ★ for a favorite), one per line; with `--json` (which only goes with `--list`), a JSON list with `name`, `kind`, `favorite` and `autostart`. Never whole folders or session IDs | |
| `--dry-run` | nothing: prints a `would start: …` line for each terminal instead | |
| `--sounds` | nothing: plays each of the launcher's little sounds once (with `--dry-run`, only makes the files) | |
| `--help` | nothing: lists these options | |

`--all` and `--all-windows` never use kitty, whatever **Open in** says. `--autostart` does: in kitty
mode it adds tabs to the launcher's kitty window. `--open` does too. If you give more than one, `--list` wins, then
`--open`, then `--autostart`, then `--all-windows`, then `--all`.

## What you'll see
- A line on stderr for each problem, such as `Folder not found: ~/code/old-project`. An entry whose
  folder is missing is skipped and the others still open; a kitty problem (*kitty isn't installed
  yet*, *kitty started but isn't answering*) stops the kitty tabs from opening.
- Exit code **0** when everything was started (it can't see whether a window appeared), **1** when anything went wrong (even if the rest opened).
- `--open` with a name that isn't in the list opens nothing: it says so, lists the saved names, and
  exits with **2**. So does a name two entries share (rename one in the launcher; if they differ
  only in capitals, the exact spelling still opens that one), and `--open` with no name or a blank
  one.
- `--list` exits with **1** and prints no entries when the list can't be read (stderr says why), so
  a broken list never looks like an empty one.
- An option it doesn't know (a typo such as `--dry-rn`) opens nothing: it prints
  `Unknown option: --dry-rn` and the list of options, and exits with **2**.
- Only `--autostart` writes to the log, `~/.cache/terminal-launcher/launcher.log`, and not with
  `--dry-run`. See [Start at login](Start-At-Login#checking-it).
- `--list`, and `--dry-run` with any switch that opens things, only read your files: they never create,
  change or back up anything.
- In kitty, opening the same agent session with `--open` twice within a few seconds can start it twice.

## Examples
See what opens at login, without opening anything:
```bash
python3 terminal-launcher.py --autostart --dry-run
```
```
would start: cosmic-term -w ~/code/web -- bash -lc 'eval '"'"'npm run dev'"'"'; echo; echo '"'"'[Command finished. This is a normal shell now.]'"'"'; exec bash'   (in ~/code/web)
```
(Real output shows full paths.) In kitty mode a dry run still asks the launcher's kitty window
whether it is open (read-only, `kitty @ ls`), so it can tell you whether it would start one or add
tabs.

A keyboard shortcut for "open everything": in your desktop's keyboard settings, add a custom
shortcut that runs
```bash
python3 <your clone>/terminal-launcher.py --all
```

## Trying it on a test list
The launcher follows `XDG_CONFIG_HOME` and `XDG_CACHE_HOME`, so you can try it on a made-up list
without touching your own:
```bash
T=$(mktemp -d)
export XDG_CONFIG_HOME=$T/cfg XDG_CACHE_HOME=$T/cache
mkdir -p $T/cfg/terminal-launcher $T/proj
echo '[{"name":"demo","folder":"'$T/proj'","kind":"omp","autostart":true}]' > $T/cfg/terminal-launcher/sessions.json
python3 terminal-launcher.py --autostart --dry-run    # prints what would open
python3 terminal-launcher.py                          # the window, showing the test list
```
Your own launcher can stay open: a different config folder gets a window of its own.
