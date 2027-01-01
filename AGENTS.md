# AGENTS.md: Terminal Launcher

Guidance for coding agents (Claude Code, omp, opencode, …) working in this repo.

## What this is
A small GTK 4 / libadwaita app (one Python file) that keeps a list of terminals and coding-agent
sessions and opens them in kitty tabs, one GNOME Terminal window, or separate COSMIC Terminal
windows. Entries can be marked to start at login. Made for Pop!_OS COSMIC (Wayland); should run on
any Linux desktop with GTK 4 and libadwaita 1.4+, and on macOS with Homebrew's GTK (untried, see below). See `README.md` for the user-facing description.

## Layout
| Path | What |
| --- | --- |
| `terminal-launcher.py` | the whole app: storage, launching, start at login, UI, command line |
| `install.sh` | per-user app-menu entry (`remove` to undo); replaces the old Claude Launcher entry |
| `scripts/check.sh` | every check (`--quick` skips the window test); the Gauntlet runs it |
| `scripts/sync-public.sh` | copies the committed files to the public GitHub clone (see Git) |
| `scripts/publish-wiki.sh` | pushes `docs/wiki/` to the GitHub wiki |
| `assets/terminal-launcher.svg` | icon |
| `README.md` | user docs; keep it in step with any change users can see |
| `docs/wiki/` | the GitHub wiki's pages (a line in `Whats-New.md` for user-visible changes) |
| `docs/images/` | README screenshots and GIFs, made from a made-up list (`tools/`) |
| `tools/byte_mcp.py` | an MCP server (stdio, standard library only) that drives Byte in the real app on a hidden display; `--self-test` runs every interaction |
| `tools/tl-mcp/` | an MCP server (stdio) written in Blood, experimental: `list_entries` and `open_entry` run `--list --json` and `--open=NAME`; `check.sh` builds and tries it when `blood` is installed, and `.github/workflows/blood-scan.yml` scans it |
| `.github/` | the Gauntlet (CI), the Tripwire (outside PRs that touch the checks wait for the `gauntlet-ok` label), Scorecard, the Welcome note (first issue or PR), Release Drafter (draft release notes), Release files (a source tarball with signed provenance on each published release), Dependabot, issue forms, PR template, funding, code owners |
| `.coderabbit.yaml` | CodeRabbit's review settings for pull requests on GitHub |
| `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, `LICENSE` (MIT) | community files |

User data (never in the repo): `~/.config/terminal-launcher/` (`sessions.json`, `settings.json`),
the login entry `~/.config/autostart/net.vyechi.TerminalLauncher.desktop`, and the log
`~/.cache/terminal-launcher/launcher.log`.

## Rules
- **This repo is public.** Never commit personal data: home-folder paths, session IDs, IP addresses,
  e-mail addresses, hostnames of private machines, tokens, or screenshots that show someone's
  session list. `DEFAULTS` stays empty. Before committing, grep the tree for these.
- **Per user only.** No sudo, no system files. Everything lives under `~/.config`, `~/.cache`,
  `~/.local/share/applications` and `~/.local/share/metainfo` (the AppStream file); on a Mac also `~/Applications/Terminal Launcher.app` (made by
  `install.sh`), the LaunchAgent `~/Library/LaunchAgents/net.vyechi.TerminalLauncher.plist` (launchd
  reads per-user agents only there) and kitty's socket file under `$TMPDIR`.
- **Don't open terminals against the real list while testing.** `--all`, `--all-windows` and
  `--autostart` resume real agent sessions, which may already be open, as duplicate tabs. Test with
  a throwaway config instead (see Testing).
- **Keep the kitty socket name** `unix:@claude-launcher-kitty`. It's from before the rename; open
  kitty windows and other scripts (e.g. a kitty relaunch script) find the window by it.
- **Keep the migration** from `~/.config/claude-launcher/` and the removal of the old
  `net.vyechi.ClaudeLauncher.desktop` until nobody can still have the old version.
- Start at login stays **off** for every entry unless the user turns it on. It runs at login (XDG
  autostart), not at power-on; say so wherever it's described.
- Saving the list must keep the autostart file in step (`save_sessions` → `sync_autostart`): present
  while some entry is marked, removed when none is.
- **American English** everywhere: UI text, docs, wiki, code comments ("Favorites", "color").
- **Move to monitor presses real keys.** It writes to `/dev/uinput`, which reaches the real desktop
  even from a hidden Xvfb display. Tests and media runs keep `move_to_monitor` unset (or use
  `--dry-run`, which only prints `would press …`).
- **Hand-edited files never stop the app.** `load_sessions` reads odd values as text (`_as_text`),
  keeps a `.broken` copy of anything it has to leave out (`_keep_broken`) and says so in a banner
  (`LOAD_PROBLEMS`, `_show_problems`); files are written whole or not at all (`_write_file`), and a
  save that fails logs it and shows the banner instead of raising. Editing an entry keeps the keys
  the dialog doesn't own (`EDITED_KEYS`).
- **Favorites stay first** in `sessions.json` and on screen (`favorites_first`). Starring moves an
  entry to the end of Favorites; dropping a row on a favorite stars it, among the rest unstars it.
- **The search box only hides rows** (`matches`, `_filter`, `_shown`): the list, the row numbers and the
  ticks stay as they are, and it's never saved. It never looks at session IDs. While searching, nothing
  acts on rows you can't see unless they're ticked: with nothing ticked, the top button opens the ones shown.
  The one exception is Open favorites, which always opens every favorite (`_open_many(favorites=True)`).
- **Narrow windows:** under `NARROW` px (the app, without Byte's border) Add and Folder… show only
  their icons (`_fit_header`, from the surface's `layout` signal), so the title isn't cut off. The
  pointer on Byte's bubble makes it see-through (`_step_aside`), never a question's.
- **Sounds, animations and tips stay subtle.** Sounds are made in code (`SOUNDS`, peak `SOUND_PEAK`),
  short and quiet, never with `--dry-run`, and off with ☰ → Sounds or the desktop's event-sounds
  switch. Animations are CSS in `APP_CSS` and skipped when the desktop turns animations off. A tip
  shows once (`tips_seen`), at the moment it's useful. Offers (`_offer`) ask with buttons and always
  have Not now (this session) and Don't ask again (`tips_seen`); off with ☰ → Tips. Byte's voice
  (`SOUND_MAKERS`: giggle, curious, cuddle, chatter: soft toy-like tones from `_tones`, picked by
  ear by the owner; no cat sounds, no synthetic voice) plays only when you poke or lift it, never
  on its own.
- **Byte roams** on a `Gtk.Overlay` under the toasts (`cat_spot`, `cat_route`, `cat_step`): it walks
  the floor and climbs margins and edges, never across the list; only Byte takes clicks (the bubble
  only while it shows buttons, and then Byte stays put and quiet), it lets drags through, and a reaction brings it back from outside so nothing is missed.
  It stays put for its question, its menu and your hand (`visit`, `on_scroll`, `_stay_in`, which also
  ends a fall on the floor), and a line said only once (a badge, a tip; `react(keep=True)`) or one
  that matters for a while (an agent is done; `keep=` seconds) waits its turn in `queued` instead of
  being lost behind a question or another such line. Out by its door, only `come_back` moves it.
  It leaves and comes back by its little door (`_door_begin`, `draw_door`, `door_area` under Byte;
  `gone` while it's out, so it takes no clicks); with animations off, no door. Asleep it rests
  (`rest`, picked each time: "sprite", on its back and snoring, frame from `snore_frame`; or "belly",
  curled on its tummy, breathing; both from Byte's pictures, redrawn by a slow `snore` timer;
  silent; "melt" or "lie" only if the drawings are missing) and stretches on waking; a poke wakes
  it, at night too; pose keys `reach`, `scratch`, `snuggle`, `lie`, `melt`, `sprite`, `alpha`, `shrink`. New looks go
  to the owner as a sprite sheet first.
  Right-click (or a touch long press) opens its menu (`_byte_menu`: tip, joke, badges, nap/wake up,
  Stay here = `cat_stay`, which stops its own wandering and row visits, Hide Byte); it stays put while that's open.
- **Byte outside the window** (`_apply_outside`, `_update_input_region`, `Cat.inset`, spot "beside"):
  the app is a `tl-card` with a see-through border of `Cat.SIZE + 16` px on each side (☰ → Byte can
  leave the window, setting `outside`, **off by default**: COSMIC's focus outline wraps the whole
  window, and reporting the border as shadow hides Byte, since COSMIC clips to the geometry); the window's input region is the card plus Byte (plus the
  bubble while it asks) plus resize grips, so the rest of the border lets clicks through. The
  desktop's resize edges are out at the invisible border, so an `RESIZE_GRIP`-wide strip beside the
  card resizes the window (`resize_edge`, `_grip_pressed` → `Gdk.Toplevel.begin_resize`); GTK's own
  ring above and below the card stays in the region. Byte, its bubble and toasts win over a grip.
  Untried on GNOME. No border when maximized, full
  screen or with Byte hidden. Don't detect tiling: COSMIC reports floating windows as tiled.
  Clear backgrounds only on `window > dialog-host`, never `window > *` (tooltips hang off the window).
- **Byte's eyes follow the pointer** over the window (`cat_gaze`, `Cat.look_at`, pose keys `look`,
  `look_y` in screen directions); walking, being carried and the `look` move win, and the frame timer
  stops once the eyes settle.
- **Byte** (`Cat`, `draw_cat`, `CAT_*`, `BADGES`; the code still says "cat", and the settings key is
  `cat`, so nothing needs migrating) **is drawn from pictures the owner supplies** (vibe-coded with AI, based on a drawing the owner's
  girlfriend made; never write that the owner drew Byte, and name no one): two sprite sheets cut
  into PNGs, `assets/byte/byte-1..16.png` (awake: stand, look aside, a tilt, wave; four walking steps;
  a jump, arms out, ta-da, a stoop; sitting, sitting drowsy, two lying asleep on its tummy) and
  `assets/byte-sleep/byte-sleep-1..8.png` (asleep on its back, snoring). `art_for` picks the drawing
  for a pose (and mirrors it), `draw_art` draws it with the code's floor shadow, hop, wobble, door fade
  and sparkles; every pose must resolve to a drawing (`check.sh` checks). Calm, not jittery: its eyes
  turn to the pointer only past a threshold and at most about once a second (`look_side`), and it
  doesn't change drawing for each word it types (`talking`). Now and then it looks at the sky
  (`sky`), kicks a pebble (`kick`) or gets a bit nervous (`nervous`, glancing about with a sweat drop).
  While it says something, a symbol pops up by its head (`emote_for`, `draw_emote`, `EMOTES`: ! ? a
  heart, a note, a sweat drop, dots, a light bulb for tips, an anger mark; no balloon, a thin white
  edge); ta-da and angry are drawings of their own, `byte-tada.png` and `byte-angry.png` (arms out and up; angry has small white eyes cut flat by frowning brows and its anger mark drawn in, so the anger symbol isn't drawn again) (no mouth, no rosy cheeks: the owner's call); the symbols sit up and to the right of its head, clear of it (`EMOTE_AT`, the owner's call), and each springs in and moves its own way while it shows (a hop for !, a tilt for ?, a beat for the heart and anger mark, a drip, dots one by one, a bulb lighting up, a floating note; the feel of old game emotes, never their art). Change or add drawings only
  from the owner's sheets. Byte wears a red scarf while awake (the owner's idea; `draw_scarf`,
  `SCARF`: per drawing, the head's middle and radius as measured, the neck's turn, its width, the way
  Byte faces, the sides with an arm up, and where the head's two bottom lines stop): it wraps the neck
  with no neck showing (the owner's notes). The band's top edge joins the head's two bottom lines, so
  it closes the chin and covers the neck between them; its bottom edge sags a little and, at each end,
  turns up and in round the side of the neck and goes behind the head, filling the little notch where
  the head meets the shoulder (or lying on the root of a raised arm), never a flat cap. The head, above
  its chin line, is cut out of the band, so it stays in front. Two tails hang straight down under a
  knot in the middle (a little to the side Byte faces); where its body leans or sits turned, their tips
  hang a little that way (`SCARF_HANG`). Asleep, no scarf (the owner's call). Every awake drawing needs a `SCARF` entry
  (`check.sh` checks). **Outfits** (☰ → Byte's outfit, settings key `outfit`, `OUTFITS`, `set_outfit`,
  `outfit_name`): supplied by the owner, shared with the Mumbles app, in `assets/byte-bear-scarf/`,
  `assets/byte-bear-bow/`, `assets/byte-bear-hat/` (the summer hat, in the hoods' red; its body and arms
  are the plain drawings' own, since the owner wants the arms no longer than those), `assets/byte-halloween/` (a hood, a
  cape and an axe; `OUTFIT_FLIP` mirrors its ta-da and jump so the raised axe stays clear of the symbols),
  `assets/byte-bear-black/`, `assets/byte-bear-black-red/` and `assets/byte-leather-jacket/` (shown as
  "Leather Jacket Midlife Crisis"; never name or hint at a real person or company), each drawn to swap one for one with its plain drawing; plain stays the
  default. (The brown snowstorm suit, `bear-suit`, was taken out at the owner's request; its art is in the
  v1.7.0 tag, and a saved `bear-suit` falls back to plain.) An outfit has no code-drawn scarf, naps only on its tummy (`byte-16`), and a pose it has no
  drawing for uses a stand-in from the same outfit (`OUTFIT_STANDIN`), never the plain one (`check.sh`
  checks, and that the ears fit). Archived (drawn by `draw_cat` only if a PNG is missing): the earlier vector
  look, a soft marshmallow buddy polished from a "ta-da!" sketch
  and traced from a standing sketch (a soft hand-drawn dome of a head, a little wider than
  tall, pinching softly into sloping shoulders that end in little mitten arms; a soft pear of a torso,
  still the longest part; a round scoop cut out of the bottom making two short legs with soft points
  turned inward; one closed line, heavier down the sides (most on the right), lighter over the head and
  along the bottom; the head tips a little as it moves, and in ta-da the chest sways out to the side
  (`sway`, `tada_sway`); big oval eyes a little above the middle of the head; **no mouth**, no clothes
  or crown; `BYTE_SHAPE`; picked by the owner over six rounds of sprite sheets, so change it only with
  their OK);
  its eyes, cheeks, arms and legs carry the expressions (the cat's pose keys `mouth`, `ears` and `tail`
  now move the arms). The owner's moods: ta-da (arms up, happy eyes), super happy (strong red oval
  cheeks, blush 1), super excited (sparkles all around), scared (white eyes with a darker ring),
  angry (brows frowning inward, arms down). No cat words in what it says. It never
  needs looking after, never goes online (so no weather), and stays quiet: one voice per moment
  (Byte says tips and badges; toasts
  are for errors and buttons), at most one extra sound per action (a badge's sparkle beats a tip's
  chime). "Did you know" lines must be things anyone can check in a shell or the app; jokes are
  original. No badge rewards turning on start at login. Its timers stop when it's hidden, and its
  clock (`Cat.now`) is pinned in tests. Every control has a tooltip; Byte has an accessible label.
- **Byte watching kitty** (`parse_kitty_ls`, `watch_events`, `short_cmd`): read-only `kitty @ ls` on the
  launcher's own socket only; keep only prompt state, the short command (program + subcommand, never
  arguments), exit status, the foreground agent and a tab name (list entry or folder, never kitty's
  automatic title, which holds the whole command line). Never read `env`. Off with `--dry-run`.
- **No second copies in kitty** (`session_tag`, `_tag_cmd`, `kitty_tagged`, `kitty_attach(…, switched)`):
  an entry with a session ID tags its kitty tab with the user variable `tl_entry` (a hash of agent and
  ID, never the ID) while the agent runs, set from the tab's own shell (kitty's SetUserVar escape code,
  so old kittys just ignore it). `kitty_attach` reads only that variable from `ls` and doesn't open a
  session that's open (or whose tab started in the last 8 s, `_KITTY_STARTING`) again; those go into
  `switched`, and only when nothing new opens does it focus that tab. The same session twice in one
  batch opens once and isn't counted as switched. Other modes can't see their tabs.
- **macOS** (`IS_MAC`): Terminal.app (`terminal_argv`, AppleScript through `osascript`), iTerm2 for
  tabs (`launch_tabs`, `ITERM`), a LaunchAgent plist for start at login (`sync_autostart`), zsh
  (`shell()`), `afplay`, kitty's socket as a file under `$TMPDIR`, no Move to monitor. Linux behavior
  must not change. Nobody has run it on a real Mac yet; `check.sh` tries the Mac paths by setting
  `tl.IS_MAC = True` (never run `osascript` or `launchctl` from a test).
- New agent types go in `KINDS` and `AGENTS` (label, new-session command, resume command). The
  "recent sessions" picker reads only Claude Code's history; don't guess at other agents' stores.

## Style
- Python 3, standard library plus PyGObject (Gtk 4, Adw 1). No other dependencies.
- UI text is plain, friendly and short; buttons say what happens ("Add 3 to kitty"). Every control
  has a tooltip. Follow the libadwaita patterns already used (PreferencesGroup, ActionRow, toasts).
- Scripts start with a short comment saying what they do and how to run them.

## Testing
`bash scripts/check.sh` runs everything the Gauntlet runs (throwaway HOME, stub terminals, the window
on a hidden Xvfb display); add a check there with every fix. For trying things by hand, use a
throwaway config folder so nothing touches the real list or opens real sessions:
```bash
T=$(mktemp -d)   # or a scratch folder of your session
export XDG_CONFIG_HOME=$T/cfg XDG_CACHE_HOME=$T/cache
mkdir -p $T/cfg/terminal-launcher $T/proj
echo '[{"name":"demo","folder":"'$T/proj'","kind":"omp","autostart":true}]' > $T/cfg/terminal-launcher/sessions.json
python3 terminal-launcher.py --autostart --dry-run          # prints what would open
desktop-file-validate $T/cfg/autostart/net.vyechi.TerminalLauncher.desktop   # after a save
```
- Check each **Open in** mode (`settings.json`: `{"open_mode": "kitty" | "tabs" | "windows"}`) with
  `--dry-run`. In kitty mode the dry-run still asks the live kitty window (`kitty @ ls`, read-only)
  whether it exists.
- **Byte's interactions** (poke, its buttons, the right-click menu, nap and wake, drag, the door, star,
  ta-da, hide and show): `python3 tools/byte_mcp.py --self-test` runs all of them with real pointer and
  keyboard input on a hidden Xvfb display (31 checks, about a minute; needs Xvfb, dbus-run-session and
  ffmpeg, like `tools/capture_media.py`). Registered as an MCP server (`claude mcp add byte -- python3
  tools/byte_mcp.py`), an agent can poke and inspect Byte step by step (`byte_state`, `byte_poke`,
  `byte_menu`, `byte_screenshot`, ...). Add a check there with every new Byte interaction.
- UI changes: build `Window` and `EditDialog` in a script without calling `present()`, or run the
  app with the throwaway `XDG_CONFIG_HOME`. Don't take the mouse while the user is at the PC.
  A throwaway config folder gets an app id, and so a window, of its own (`app_id`), so it never
  raises, or shows, the real launcher that may already be open (`--dry-run` alone doesn't).
- `python3 -m py_compile terminal-launcher.py` and `bash -n install.sh` before committing.

## Git
- Default branch `main`. This repo is the **workshop** (the owner's own Git server, `origin`); all
  work happens here. The public copy is https://github.com/Vyeche/TerminalLauncher, with its own
  history. It only receives synced results and never gets this repo's history: don't add a GitHub
  remote here, and don't use a push mirror.
- **Workshop notes:** in the workshop, `.gitea/AGENTS-workshop.md` has notes about the workshop server
  (such as asking its review bot); like all of `.gitea/`, it isn't in the public copy.
- **Workshop flow:** work on a branch and push it to `origin`; a bot account on the workshop server
  opens the pull request, and it's merged there after the workshop's own check (which runs
  `scripts/check.sh` and stays out of the GitHub copy). Publish to GitHub after that merge.
- To publish: commit here, then `bash scripts/sync-public.sh <public clone> -m "…"`, review, and push
  the public clone. The script copies `HEAD` and stops if a pattern from `.private-words` (one
  `grep -E` pattern per line, git-ignored so the words stay private) shows up in the files or the message.
- GitHub side: the owner's account creates and owns the repo; the public clone commits and pushes as
  the second account (a write collaborator) with its GitHub no-reply address. Public commit
  messages keep `Co-Authored-By:` but not the `Claude-Session:` link; PRs and releases there get no
  "Generated with Claude Code" footer.
- **Issues and pull requests start in plain words.** Every issue or PR body an agent writes (with
  `gh pr create --body`, the API or the web form) follows the templates' order: **In plain words**
  (1–2 sentences anyone could follow: no code names, file names or acronyms), **Type** (Bug fix ·
  New feature · Improvement · Docs · Maintenance · Security), **Who notices** (people using the app,
  contributors, or nobody), **Why**, **What changed** (or what you'd like, or steps to see it), **How
  it was checked**, then **Technical details**, the only place for jargon. Titles say the outcome in
  plain words ("Fix: Byte no longer hides behind the toasts", not "fix(cat): z-order in _overlay").
- Commit or push only when the user asks; describe user-visible changes in `README.md` in the same
  commit.
