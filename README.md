# Terminal Launcher

[![release](https://img.shields.io/github/v/release/Vyeche/TerminalLauncher?include_prereleases&sort=semver)](https://github.com/Vyeche/TerminalLauncher/releases)
[![License](https://img.shields.io/github/license/Vyeche/TerminalLauncher)](LICENSE)
[![checks](https://github.com/Vyeche/TerminalLauncher/actions/workflows/gauntlet.yml/badge.svg?branch=main)](https://github.com/Vyeche/TerminalLauncher/actions/workflows/gauntlet.yml)
[![CodeQL](https://github.com/Vyeche/TerminalLauncher/actions/workflows/github-code-scanning/codeql/badge.svg)](https://github.com/Vyeche/TerminalLauncher/actions/workflows/github-code-scanning/codeql)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Vyeche/TerminalLauncher/badge)](https://scorecard.dev/viewer/?uri=github.com/Vyeche/TerminalLauncher)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)
[![Sponsor](https://img.shields.io/github/sponsors/Vyeche?label=Sponsor&logo=GitHub)](https://github.com/sponsors/Vyeche)
[![CodeRabbit Pull Request Reviews](https://img.shields.io/coderabbit/prs/github/Vyeche/TerminalLauncher?utm_source=oss&utm_medium=github&utm_campaign=Vyeche%2FTerminalLauncher&labelColor=171717&color=FF570A&link=https%3A%2F%2Fcoderabbit.ai&label=CodeRabbit+Reviews)](https://coderabbit.ai)
[![security scan: gitleaks · semgrep · trivy](docs/badges/security-scan.svg)](SECURITY.md#how-the-code-is-checked)

A small GTK 4 / libadwaita app for Linux (made on Pop!_OS COSMIC, and new: macOS, not yet tried on a
real Mac) that keeps a list of the terminals
you open every day and opens them with one click: coding-agent sessions (Claude Code, omp, opencode, Codex CLI, Antigravity CLI),
a plain shell in a project folder, or a command you run often. Mark any of them to **start when you
log in**.

<p align="center"><img src="assets/terminal-launcher.svg" width="96" alt="Terminal Launcher icon"></p>

![Terminal Launcher with two starred terminals under "★ Favorites" at the top and six more under "Terminals", each with a drag handle, a tick box, a ☆, a ⋮ menu and a ▶ button; Byte, a soft marshmallow buddy, stands in the right margin with a speech bubble saying good morning](docs/images/window.png)

**[Watch the 50-second tour on YouTube](https://youtube.com/shorts/ncVhvALaJoo)** (sound on;
it still shows Byte as a cat): Byte roaming the window, favorites, badges, ticking and opening, adding an entry and
dragging rows, on a made-up list. The sounds and the music are the launcher's own.

**On the blog:**
[Byte gets a makeover (and a little door)](https://vyechi.com/2026/11/30/byte-gets-a-makeover-and-a-little-door/).

**More:** the [wiki](https://github.com/Vyeche/TerminalLauncher/wiki) has a page for each part
([Getting started](https://github.com/Vyeche/TerminalLauncher/wiki/Getting-Started),
[Troubleshooting](https://github.com/Vyeche/TerminalLauncher/wiki/Troubleshooting)).

## What it opens
| Type | What happens in the folder |
| --- | --- |
| Claude Code session | `claude --resume <ID>`, or `claude` for a new session |
| omp session | `omp --resume <ID>`, or `omp` |
| opencode session | `opencode --session <ID>`, or `opencode` |
| Codex CLI session | `codex resume <ID>`, or `codex` |
| Antigravity CLI session | `agy --conversation=<ID>`, or `agy` |
| Terminal only | a shell |
| Run a command | your command, e.g. `npm run dev` or `htop` |

When the agent or command exits, the terminal stays open as a normal shell. A Claude Code entry's
name goes to Claude too (`--name`, if your version knows it), so its tab shows the name from your list.
For Claude Code, **Start from a recent Claude session** fills in the name, folder and ID from Claude
Code's own history (`~/.claude/projects`).

![Adding an entry: Add, type "Terminal only", name "Server logs" and a folder, then Save; the new row appears at the bottom of the list and Byte says "Saved Server logs."](docs/images/gifs/add.gif)

## Where it opens them (**Open in**, remembered)
- **My kitty window**: as tabs in one kitty window that the launcher starts with remote control on a
  private socket (`unix:@claude-launcher-kitty`). Later launches add tabs to that same window. Your
  normal kitty settings aren't changed. Prefers the official kitty build in `~/.local/kitty.app`.
  A saved session that's already running there isn't opened twice: its row says **● Open in kitty**,
  and ▶ switches to its tab (tabs opened by an older version of the launcher aren't recognized).
- **One new window**: one GNOME Terminal window with a tab for each.
- **Separate windows**: each in its own COSMIC Terminal window (falls back to GNOME Terminal, then
  Konsole, then `x-terminal-emulator`).

On a Mac: kitty (from `/Applications/kitty.app` too) with its socket in your private temp folder,
**One new window** in iTerm2 (separate Terminal windows without it), **Separate windows** in
Terminal.app, sessions in zsh, and no **Move to monitor**. See [On a Mac](#on-a-mac).

### Move to monitor (COSMIC, more than one screen)
On Wayland an app can't choose its monitor: COSMIC opens new windows on the monitor it considers
active, which may not be the one you're looking at (or the one you share over remote desktop). Set
**Move to monitor** to *Monitor below / above / to the left / to the right* and the launcher moves
the windows it opens there:

- a **new kitty window** (in **My kitty window** mode; tabs added to an open window stay where it is),
- the **launcher's own window** when it starts.

It presses COSMIC's own *Move window to monitor* shortcut (**Super+Shift+Alt+arrow**) on a
short-lived virtual keyboard (`/dev/uinput`, which the logged-in user may use; nothing to install).
It presses it only while the window it just opened has focus, so it never moves another window; if
that window doesn't get focus within 5 seconds, it's left where it is. On the far monitor already?
COSMIC then does nothing. Results go to the log. Off by default. It won't work if you've changed that
shortcut in COSMIC's settings, and GNOME Terminal / COSMIC Terminal windows (the other **Open in**
choices) aren't moved.

**▶** on a row opens that one now. Tick a few rows and use the button at the top to open them together
(nothing ticked = all). **Folder…** opens a shell anywhere without adding it to the list.
Drag a row by its handle (or anywhere on it) to change the order; **⋮** also has Move up / Move down.
Shortcuts: `Ctrl+F` search, `Ctrl+N` add, `Ctrl+O` folder, `Ctrl+Enter` open, `Ctrl+Shift+Enter` open favorites.

### Search
Type in the box above the list to filter it by name, folder, type or command. `Ctrl+F` jumps there,
`Escape` clears it, and `Enter` opens the terminal when only one is left. While you search, the
button at the top opens the ones you ticked or, with nothing ticked, only the ones shown.

![Typing "site" in the search box leaves three terminals and the top button says "Add 3 to kitty"; adding "docs" leaves one; Escape brings the whole list back](docs/images/gifs/search.gif)

### Favorites
**☆** on a row makes it a favorite: it moves up into **★ Favorites** at the top of the window
(**⋮** has *Add to favorites* too). Dragging a row into Favorites stars it, and dragging it back
down unstars it. **Open favorites** in the **▾** menu next to the top button (`Ctrl+Shift+Enter`)
opens all of them the way **Open in** says.

![Clicking ☆ on a row: the star pops, the row glows gold and moves up into ★ Favorites, and Byte walks over to sit beside it; then another row is dragged up into Favorites](docs/images/gifs/favorites.gif)

### Sounds, animations and tips
Small things that make it nicer to use and teach it as you go, all quiet and easy to turn off:
- **Sounds**: a soft two-note chime for a star (and a lower one when you take it away), a light
  pluck when something opens, a tock when a dragged row lands, and Byte's own little voice: soft,
  round, toy-like notes for a giggle, a curious "ooo?", a giggle fit and its chatter. They're made by the launcher itself (no
  sound files, nothing to install), soft and warm, and play with `pw-play`, `paplay` or `aplay`
  (`afplay` on a Mac). Hear them all:
  `python3 terminal-launcher.py --sounds`.
- **Animations**: a new favorite's star pops and its row glows gold for a moment; ▶ gives a little
  press. They follow your desktop's animation setting.
- **Tips and offers**: one short tip at the moment it's useful, each shown once (your first favorite,
  the first drag into Favorites), and offers with buttons, the way the old desk helpers did it: tick
  two rows and Byte asks "Open them together?" **[Open them]**; open the same terminal three times and
  it asks "Make it a favorite?" **[Star it]**; with an empty list it offers to open **Add**. Every
  offer has **Not now** (not again this session) and **Don't ask again**.

**☰** at the top right turns **Sounds** and **Tips** on or off, and **Show tips again** brings the
tips back. Sounds also stay off when your desktop's own event sounds are off.

### Byte, the launcher's buddy
Byte is a little buddy (a big round head, big dark eyes, no mouth, a small soft body, drawn in a bold
black line, and a red scarf) who lives in the window. Byte is vibe-coded with AI, based on a drawing my girlfriend made. You never
have to look after it; it just keeps you company:
- It **walks around**: along the bottom of the window, up into the empty space beside the list, over
  to the row you just starred or opened, and it **peeks in** from the window's edges. Now and then it
  **goes out by its little door** ("Going out for a stretch.": a door pops up, it steps in, the door
  sinks away) and comes back by another on the other side. It
  walks along the floor and climbs the edges, so it never walks across your list. Rest the pointer on
  it and it makes room; while you drag a row it lets the drop through.
- It can **step outside the window**: turn on **☰ → Byte can leave the window** and the launcher gets
  a see-through border on each side, where Byte sits beside the app now and then (instead of walking
  off the edge). Clicks on the empty border go to whatever is behind it, except on a thin strip just
  outside the app's left and right sides: drag there to resize the window. It's off by default because the desktop draws its
  focus outline around the whole window, border included.
- It shows how it feels with its eyes, cheeks, arms and legs: **"Ta-da!"** with both arms up when
  you open your favorites, strong red cheeks when it's super happy, sparkles all around when it's
  super excited (a badge), white scared eyes when a command fails, and a frown with its arms down if
  you keep poking it. It also waves, gestures while it talks, kicks its legs when you carry it, and
  squashes and stretches when it hops. It **blinks, winks** and looks around, has a big **stretch**
  or **scratches its head** now and then, its **eyes follow your mouse**, and late at night it
  sleeps, flopped on its back or curled up on its tummy: on its back it snores, and a sleep bubble
  grows until it pops, it blinks awake for a moment and drifts off again. It stretches when it wakes up.
- It can **dress up**: **☰ → Byte's outfit** picks its plain red scarf (the default), a red bear
  hood and scarf, a red bear hood and bow, a red summer bear hat,
  a Halloween hood with a cape and a little axe, a black bear suit with a green
  or a red bow, or the Leather Jacket Midlife Crisis (with glasses). The outfits stay on in
  every pose, asleep too, and Byte asks "How do I look?" when you pick one (if it's awake).
- What it says shows in a **speech bubble** next to it that pops up, types itself out and fades
  after a few seconds. On the floor, the bubble sits beside it, so it never covers your list.
- It **says something** now and then: good morning with today's date, a **word of the day** (a
  computing word, explained plainly), a **joke of the day**, or a "did you know" shell tip.
- **Poke it** (click) and it wobbles, giggles and asks "What can I do for you?" with buttons:
  **[A tip] [A joke] [My badges]** (it chatters as it answers). Poke it three times in a row and it
  has a giggle fit with heart eyes. The × closes the question.
- **Right-click it** for its menu: a tip, a joke, your badges, **Take a nap** (or **Wake up**),
  **Stay here** (no wandering off on its own) and **Hide Byte**.
- **Pick it up**: drag it somewhere else ("Wheee!", with a curious "ooo?"). Let go beside the list and it sits there, at the
  window's edge it hangs and peeks, outside the window it sits beside it, anywhere else it drops to
  the floor. It stays put for a while.
- It **reacts** when you do things: a happy snuggle for a new favorite, a wave when something
  opens, a nod when a dragged row lands. The tips above come from Byte, too.
- **It watches your kitty tabs** (in **My kitty window** mode) and comments: a long build or test
  starting and finishing (with how long it took), a command that failed (and its exit code), a typo
  ("gti isn't a command here"), the same command working after it failed ("Fixed it!"), a `git push`,
  or Claude, omp, opencode, Codex or Antigravity being done in a tab. It asks only the launcher's own kitty window,
  read-only, and shows only a command's name, like `npm test`, never its arguments.
- **Badges:** twelve little quests to find, like your first star, opening 25 terminals, opening one
  between 5 and 7 in the morning or between 11 at night and 5, trying all three **Open in** choices, and one secret.
  Earning one plays a small sparkle and Byte cheers. **☰ → Badges…** shows what you've found and
  hints at the rest (Byte's tooltip shows the count).

![Byte walks along the bottom of the window and climbs into the right margin, gets a click and asks "What can I do for you?" with A tip, A joke and My badges, then says "Back in a bit.", walks to the right, and goes out by a little door that pops up and sinks away; then a door pops up on the left and it walks back in](docs/images/gifs/cat.gif)

![The Badges window: 5 of 12 found, earned badges with their dates, the rest locked with how to earn them](docs/images/badges.png)

**☰ → Byte** hides it (its timers stop too), **☰ → Byte watches my kitty tabs** turns
the watching off, and **☰ → Byte can leave the window** lets it sit outside the app. It never goes online; the words, jokes and tips
are built in. No weather, for that reason.

![Ticking three rows changes the top button from "Add all to kitty" to "Add 3 to kitty"; switching Open in to "One new window" makes it "Open 3 in tabs", and "Separate windows" makes it "Open 3 in windows"](docs/images/gifs/tick-and-open.gif)

![Dragging a row by its handle to a new place: the row fades, a blue line shows where it will land, the ticked rows stay ticked, and Byte says "Tidy!" and walks over to it](docs/images/gifs/drag.gif)

<details><summary>The dark theme and the Edit dialog</summary>

![The same window in the dark theme](docs/images/window-dark.png)

![The Edit dialog for a Claude Code session: name, folder, session ID, and "Start when I log in" switched on](docs/images/edit.png)
</details>

## Start when I log in
In **Add** / **Edit**, turn on **Start when I log in** for each terminal or agent that should open by
itself. Rows that start at login say so in their subtitle.

- While at least one entry is marked, the launcher keeps one login entry at
  `~/.config/autostart/net.vyechi.TerminalLauncher.desktop`, which runs
  `terminal-launcher.py --autostart`. When nothing is marked, that file is removed. (On a Mac it's a
  LaunchAgent: `~/Library/LaunchAgents/net.vyechi.TerminalLauncher.plist`.)
- At login it waits 5 seconds for the desktop to settle, then opens only the marked entries, the
  way **Open in** is set (kitty tabs, one window with tabs, or separate windows).
- This runs when **you log in**, not at power-on: if the PC boots to the login screen, they open
  after you sign in.
- Results are logged to `~/.cache/terminal-launcher/launcher.log`.
- To see what would open without opening anything:
  ```bash
  python3 terminal-launcher.py --autostart --dry-run
  ```

## Install
Needs Python 3 with GTK 4 and libadwaita 1.4+ (`python3-gi`, `gir1.2-adw-1`, and `python3-gi-cairo`
for drawing Byte; already there on Pop!_OS 24.04 COSMIC and recent Ubuntu/Fedora GNOME).

```bash
git clone https://github.com/Vyeche/TerminalLauncher.git
cd TerminalLauncher
bash install.sh            # adds "Terminal Launcher" to the app menu
bash install.sh remove     # removes the menu and login entries (keeps your list)
```
The menu entry runs the script from where you cloned it, so keep the folder in place (run
`install.sh` again if you move it). No sudo needed; everything is per user.

### On a Mac
New and **not yet tried on a real Mac**, so please [open an issue](https://github.com/Vyeche/TerminalLauncher/issues)
if something doesn't work. Install GTK with [Homebrew](https://brew.sh), then the same steps:
```bash
brew install gtk4 libadwaita pygobject3 py3cairo
git clone https://github.com/Vyeche/TerminalLauncher.git
cd TerminalLauncher
bash install.sh            # makes ~/Applications/Terminal Launcher.app
```
- Start at login is a LaunchAgent (`~/Library/LaunchAgents/net.vyechi.TerminalLauncher.plist`).
- The first time it opens Terminal or iTerm2, macOS asks whether Terminal Launcher may control it.
- Sounds play with `afplay`. **Byte can leave the window** may not work there.

## Command line
```bash
python3 terminal-launcher.py                # the window
python3 terminal-launcher.py --all          # every saved entry as tabs in one GNOME Terminal window
python3 terminal-launcher.py --all-windows  # every saved entry in its own window
python3 terminal-launcher.py --autostart    # the entries marked "Start when I log in"
python3 terminal-launcher.py --open "Docs"  # the one saved entry called Docs, the way Open in is set
python3 terminal-launcher.py --list         # the saved entries' names and kinds (--json for scripts)
python3 terminal-launcher.py --sounds       # plays each of the launcher's little sounds once
python3 terminal-launcher.py --help         # lists these options
```
Add `--dry-run` to `--autostart` or `--open` to print the commands instead of running them.

## Files
| Path | What |
| --- | --- |
| `terminal-launcher.py` | the app |
| `install.sh` | app-menu entry (`remove` to undo) |
| `assets/terminal-launcher.svg` | icon |
| `assets/net.vyechi.TerminalLauncher.metainfo.xml` | AppStream metadata for software centers (`install.sh` copies it to `~/.local/share/metainfo/`) |
| `scripts/check.sh` | the checks (see [Contributing](CONTRIBUTING.md)) |
| `docs/images/`, `tools/` | the screenshots and GIFs, and the scripts that make them from a made-up list |
| `tools/tl-mcp/` | experimental: a tool server for AI agents (MCP), written in [Blood](https://github.com/anomalyco/blood), that lists and opens entries ([how](tools/tl-mcp/README.md)) [![HOL Blood scan](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fblood%2Fawesome-terminal-launcher-mcp)](https://hol.org/registry/blood-lang/awesome-terminal-launcher-mcp/trust) |
| `scripts/sync-public.sh`, `scripts/publish-wiki.sh` | for maintainers: publish to GitHub and its wiki |
| `docs/wiki/` | the [wiki](https://github.com/Vyeche/TerminalLauncher/wiki)'s pages |
| `~/.config/terminal-launcher/sessions.json` | your list (with each entry's star and how often you opened it) |
| `~/.config/terminal-launcher/settings.json` | the **Open in** and **Move to monitor** choices, Sounds, Tips, Byte, your badges and their counters |
| `~/.cache/terminal-launcher/sounds/` | the little sounds, made on first use |

## Coming from Claude Launcher
This is the renamed **Claude Launcher**. On first start it copies your list and settings from
`~/.config/claude-launcher/` (the old folder is left as it was), and `install.sh` replaces the old
"Claude Launcher" menu entry. The kitty socket keeps its old name, so a kitty window the old version
opened keeps getting the new tabs.

## Contributing
Bug reports, ideas and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Questions go to
[Discussions](https://github.com/Vyeche/TerminalLauncher/discussions); security problems privately,
as [SECURITY.md](SECURITY.md) explains.

## Authoring
Terminal Launcher was written with AI coding assistance, directed and reviewed by a human who decided
its design and scope. Byte is vibe-coded with AI, based on a drawing my girlfriend made. The app itself contains no AI and makes no network calls: it starts terminals
on your machine and keeps its list in your config folder.

It was built with [HOL Guard](https://hol.org/guard) in the loop: the AI coding sessions that worked
on it ran through a local harness where HOL Guard checked actions (destructive shell commands, secret
access, installs, data movement) before the assistant took them. It guards the development machine,
not the source; Terminal Launcher ships with none of it.

## Support
Terminal Launcher is free and MIT licensed. If it helps you,
**[:heart: Sponsor on GitHub](https://github.com/sponsors/Vyeche)**. That's genuinely optional: a
star, a real bug report or telling a colleague helps just as much.

## Follow along
[Blog](https://vyechi.com) · [YouTube](https://www.youtube.com/@vyechi) · [X](https://x.com/ArtistVye) ·
[Mastodon](https://mastodon.social/@vyechi) · [Instagram](https://www.instagram.com/vyevibes) ·
[TikTok](https://www.tiktok.com/@vyechie)

## Contributors
Thank you to everyone who has helped make Terminal Launcher better, with code, docs, bug reports or ideas.

<!-- ALL-CONTRIBUTORS-LIST:START - Do not remove or modify this section -->
<!-- prettier-ignore-start -->
<!-- markdownlint-disable -->
<table>
  <tbody>
    <tr>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/atharva18-hue"><img src="https://avatars.githubusercontent.com/u/176049654?v=4?s=64" width="64px;" alt="atharva18-hue"/><br /><sub><b>atharva18-hue</b></sub></a><br /><a href="https://github.com/Vyeche/TerminalLauncher/commits?author=atharva18-hue" title="Code">💻</a> <a href="https://github.com/Vyeche/TerminalLauncher/commits?author=atharva18-hue" title="Documentation">📖</a></td>
      <td align="center" valign="top" width="14.28%"><a href="https://github.com/shubhambhar007"><img src="https://avatars.githubusercontent.com/u/32607282?v=4?s=64" width="64px;" alt="shubhambhar007"/><br /><sub><b>shubhambhar007</b></sub></a><br /><a href="https://github.com/Vyeche/TerminalLauncher/commits?author=shubhambhar007" title="Code">💻</a> <a href="https://github.com/Vyeche/TerminalLauncher/commits?author=shubhambhar007" title="Documentation">📖</a> <a href="https://github.com/Vyeche/TerminalLauncher/commits?author=shubhambhar007" title="Tests">⚠️</a> <a href="https://github.com/Vyeche/TerminalLauncher/pull/42" title="Content">🖋</a></td>
    </tr>
  </tbody>
</table>

<!-- markdownlint-restore -->
<!-- prettier-ignore-end -->

<!-- ALL-CONTRIBUTORS-LIST:END -->

## License
[MIT](LICENSE)
