# What's new

Changes you'd notice, newest first. To get them: `git pull` in your clone, then close and reopen the
launcher (see [Installing](Installing#updating)).

## 2027-01-01
- **A round of fixes.** Byte always comes back from its little door, stays put while its question
  or its menu is open, and no longer loses a badge or a tip that turns up while it's asking
  something (it says it afterward).
- **Your ticks stay** when you remove a row or use **Keep in list**, and a row you keep while
  searching is shown right away.
- **One missing folder no longer hides the rest:** the terminals that did open are counted and
  announced, next to the error.
- **A hand-edited list or settings file with odd values** opens as well as it can, keeps a
  `.broken` copy of what it had to leave out, and says so in a banner. A save that fails says so
  too instead of stopping the app.
- **When kitty is busy** and doesn't answer in time, the launcher says so instead of opening a
  second kitty window.
- **In a narrow window** the title stays readable: **Add** and **Folder…** shrink to their icons.
- **Point at Byte's bubble** and it goes nearly see-through, so you can read the row under it.
- **Night owl** now covers 11 at night to 5 in the morning, and **Early bird** 5 to 7 (opening a
  terminal at 1 in the morning used to count as early).
- **A name that's already taken** gets a hint when you add or edit an entry.
- **While you search,** **⋮** no longer offers Move up / Move down, and the open button is off when
  nothing matches (**▾** still has **Open favorites**).
- The **☰**, **▾** and **⋮** buttons no longer show their tooltip over their own open menu.

## 2026-12-31
- **The brown snowstorm bear suit is gone** from **☰ → Byte's outfit**. If Byte was wearing it, it's
  back in its plain red scarf.

## 2026-12-30
- **Four new outfits for Byte:** a Halloween hood with a cape and a little axe, a black bear suit
  with a green bow or a red one, and the Leather Jacket Midlife Crisis, all under
  **☰ → Byte's outfit**.

## 2026-12-28
- **A deep winter outfit for Byte:** a fluffy brown snowstorm bear suit with a red bow, also under
  **☰ → Byte's outfit**.
- **A summer outfit for Byte:** **☰ → Byte's outfit** now has a red summer bear hat, tied under its
  chin, in the same red as the bear hoods.
- **Search your list:** the box above the list filters it by name, folder, type or command as you
  type. **Ctrl+F** jumps there, **Escape** clears it, and **Enter** opens the only one left (see
  [Getting started](Getting-Started#searching-the-list)).
- **Byte's credit is corrected:** Byte is vibe-coded with AI, based on a drawing my girlfriend made. These
  pages said the owner drew it.

## 2026-12-27
- **Open one entry from the command line:** `--open "Docs"` opens the saved entry called Docs, the
  way **Open in** is set, and `--list` prints your entries' names (`--json` for scripts). Handy for
  shortcuts, scripts and AI agents (see [Command line](Command-Line)).
- **Experimental: tools for AI agents.** `tools/tl-mcp` is a small tool server (MCP) that lets an AI
  agent list your entries and open one by name. It's written in Blood, a new language that's still
  pre-alpha, so treat it as a preview; the launcher itself doesn't need it (see its README).
- **Byte can dress up:** **☰ → Byte's outfit** has two new outfits, a red bear
  hood and scarf, and a red bear hood and bow, beside its plain red scarf. The bear outfits stay on
  in every pose, asleep too. If Byte is awake and in view when you pick one, it asks "How do I look?"
- **Byte wears a red scarf:** wrapped round its neck, with a knot in front and two little tails. It
  takes it off to sleep.
- **Byte has a new look** (vibe-coded with AI, based on a drawing my girlfriend made): a round head, big dark eyes, a bold black line and
  flat white, in every pose: standing, looking around, waving, walking, jumping for joy, ta-da,
  sitting, a drowsy sit late in the evening, and asleep on its back or curled up on its tummy.
- **Byte is calmer and livelier:** its eyes no longer flicker as you move the mouse, and it doesn't
  wave at every word it says. Now and then it looks up at the sky, kicks a pebble or gets a little
  nervous. When it says something, a little symbol pops up by its head (! ? a heart, a note, a light
  bulb for tips, a sweat drop). Each one springs in and moves its own way: the ! hops, the ? tilts,
  the heart beats, the bulb lights up. When you poke it too much, Byte throws its arms up and frowns.
- **Byte sleeps on its back:** at night and when it naps, Byte flops onto its back and snores. Its
  belly rises and falls, and a sleep bubble grows until it pops. Then Byte blinks awake for a moment,
  flops an arm out and drifts off again. It's silent, and with animations off
  it just sleeps (see [Byte the cat and badges](Byte-the-Cat)).
- **A poke wakes Byte at night too** (for half an hour, like **Wake up**). Before, a poke at night
  only stood it up for a moment.

## 2026-12-22
- **More from Byte:** two new words (alias, environment variable), three new jokes and two new
  "Did you know" tips, from a community contribution.

## 2026-12-21
- **Konsole for separate windows:** if you have Konsole (KDE) and neither COSMIC Terminal nor GNOME
  Terminal, **Separate windows** (and ▶) now open each entry in its own Konsole window, in the
  entry's folder. Before, it fell back to `x-terminal-emulator` (see [Open in](Open-In-Modes#separate-windows)).

## 2026-12-10
- **Small fixes:**
  - `--help` lists the command-line options. A mistyped option now says so instead of opening the
    window (see [Command line](Command-Line)).
  - If kitty couldn't open a tab, pressing ▶ again tries again right away. Before, it waited 8 seconds.
  - Picking a network folder that isn't mounted says so instead of failing quietly.
  - **Keep in list** doesn't add the same folder twice.
  - Byte no longer counts a quick failed `git checkout` as a long task.
  - If the start-at-login file can't be saved, your list is still saved, and the log says why.

## 2026-12-09
- **Antigravity CLI sessions:** add an **Antigravity CLI session** (Google's `agy`) to the list. It
  opens the folder and runs `agy --conversation=<ID>` (or plain `agy` for a new conversation), the
  same way the other agents work, in every **Open in** mode. In your kitty window Byte also tells you
  when Antigravity is done in a tab. Type the conversation ID yourself (`/resume` in `agy` shows it);
  see [Entry types](Entry-Types).

## 2026-12-08
- **Codex CLI sessions:** add a **Codex CLI session** to the list. It opens the folder and runs
  `codex resume <ID>` (or plain `codex` for a new session), the same way the other agents work, in
  every **Open in** mode. In your kitty window Byte also tells you when Codex is done in a tab. The
  **Recent sessions** picker still reads only Claude Code's history, so type the Codex session ID or
  name yourself (see [Entry types](Entry-Types)).

## 2026-12-01
- **AppStream metadata for software centers:** installing now adds an AppStream
  metadata file (`~/.local/share/metainfo/net.vyechi.TerminalLauncher.metainfo.xml`),
  so app stores can describe Terminal Launcher; removing the launcher takes it
  away again (see [Installing](Installing#removing)).

## 2026-11-29
- **Byte is redrawn from a pencil sketch:** a soft dome of a head on sloping shoulders,
  little mitten arms, a soft pear-shaped body, two short legs under a round scoop, and a line that's
  heavier down the sides. Its head tips a little as it moves, and its chest sways out to the side when
  it says ta-da. It also walks with real little steps (a bounce and a waddle, a bit slower), crouches
  before a hop and squashes when it lands, goes dark like a shadow into its door, and in the hour
  before its nap looks drowsy and content instead of glum.
- **Byte has new moves:** it leaves and comes back by **a little door** instead of walking off the
  edge, **rests** at night and during a nap (melted flat or lying on its side, at random), has a big
  **stretch** when it wakes up (and now and then), **scratches its head** once in a while, and
  **snuggles** when a terminal becomes a favorite.
- **Byte has a right-click menu** (press and hold on a touch screen): a tip, a joke, your badges,
  **Take a nap** / **Wake up**, **Stay here** (it stops wandering off on its own, remembered) and
  **Hide Byte**.
- **No more second copies in kitty.** In **My kitty window** mode, ▶ on an entry whose session is
  already running in the launcher's kitty window switches to its tab instead of opening it again
  (Byte tells you). Opening several at once, and start at login, skip the ones already open, and the
  row of a session that's open there says **● Open in kitty**.
- **A Claude Code tab now shows the entry's name.** The launcher passes the name to Claude
  (`claude --name …`), so a tab says *Real Estate* rather than *Claude Code*. Claude also shows the
  name in its prompt box and `/resume` list. An older Claude Code without `--name` starts as before, with its own title.
- Byte's words are easier to read: it doesn't wander off on its own while its speech bubble is
  showing, and when it does walk (over to a row, or out of the pointer's way), the bubble stays still
  until it gets there.
- Trying the launcher with a throwaway config (`XDG_CONFIG_HOME=…`) now opens a window of its own,
  even while your real launcher is open. Before, it brought your real window, with your real list,
  to the front instead.
- **Move to monitor** fits a narrow window: its first choice is now **Don't move**, and the row's
  note is shorter (the shortcut it presses is in the tooltip), so the choice no longer shrinks to "Lea…".
- **A typo in `sessions.json` no longer loses your list.** If a hand edit leaves it unreadable, the
  launcher keeps it as `sessions.json.broken` and says so in a banner, before the next save writes
  a new list (the same for `settings.json`). If no copy can be made, nothing is saved over it.
- **Run a command** copes with commands that end in `;` or `&`, or have a `# comment`: before, the
  window closed at once (or, with a comment, didn't leave a shell).
- The folder must be a full path (starting with `/` or `~`); a relative one opened in the wrong
  place, depending on where the launcher was started.
- Login and menu entries work from a clone whose folder name has `$`, `%`, quotes or backslashes in it.
- Smaller fixes: a terminal that can't be started is reported instead of failing silently, an entry
  of an unknown type opens in Edit, and the recent-sessions picker no longer gets stuck on
  "Loading…" when a session file disappears.

## 2026-11-28
- **Byte has a new look:** no longer a cat, but a soft marshmallow buddy, polished from a
  "ta-da!" sketch: a round top flowing into a soft, slightly pear-shaped body, little soft arms,
  chubby legs, big eyes and no mouth. It shows how it feels with its eyes, cheeks, arms and legs: **Ta-da!**
  with both arms up when you open your favorites or several at once, strong red cheeks when it's super
  happy, sparkles all around when it's super excited (a badge), white eyes when something goes wrong,
  and a frown with its arms down if you keep poking it. Two badges got new names (Neat and tidy, and
  the secret one), and the cat jokes are gone.
- **Byte's new voice:** no more meows or purring. Soft, round, toy-like notes instead: a bubbly
  giggle when you poke it, a curious "ooo?" when you pick it up, a giggle fit for three pokes, and
  little blips while it talks.
- **Byte's eyes follow your mouse** while the pointer is over the window.
- **Resizing with Byte's border on:** with **☰ → Byte can leave the window** on, drag just outside the
  app's left or right side (or a corner) to resize the window. Before, the side edges didn't
  resize at all, since they're out at the invisible border. Not yet tried on GNOME.
- **macOS, first try:** `bash install.sh` makes a Terminal Launcher app in `~/Applications`; kitty,
  iTerm2 tabs and Terminal.app windows, a LaunchAgent for start at login, zsh and `afplay`. Not yet
  tried on a real Mac. See [On a Mac](Installing#on-a-mac).
- **New screenshots and GIFs** with the bigger Byte.
- **A bigger Byte** (about a third bigger), and its speech bubble stands out more: a light tint of
  your accent color, a border and a stronger shadow. The window opens a little wider so Byte still
  fits beside the list.
- **Cuter cat sounds:** Byte's meow, a quick "mew?", a soft purr and "mew… mew?" sound like a
  little cat now, not a spooky "ooo". `python3 terminal-launcher.py --sounds` plays them.
- Fixed: Byte could stand still after you hid and showed it, and could walk off while asking you
  something when you turned on **Byte can leave the window**. With that border on, toast buttons
  over it work now, and Byte says so if the window is too narrow for the border. When you rest the
  pointer on Byte, it now moves all the way out from under it.

## 2026-11-27
- **Byte can step outside the window:** turn on **☰ → Byte can leave the window** (off by default)
  and the launcher gets a see-through border on each side, where Byte sits beside the app; you can
  carry it out too. Clicks on the empty border go to what's behind. Also fixed: Byte's tooltip
  showed white text with no background. See
  [Outside the window](Byte-the-Cat#outside-the-window).
- **A cuter Byte:** a new face with big shiny eyes that show how it feels (happy, surprised, sleepy,
  heart eyes when petted, sparkles for a badge), rosy cheeks, perky ears, a curly wagging tail, and
  squash and stretch. It's bigger too, and the window opens a little wider to make room.
- **Carry Byte:** drag it to a new spot; it sits in a margin, peeks from an edge, or drops to the floor.
- **Poke Byte:** it wobbles, meows and asks "What can I do for you?" (**A tip**, **A joke**,
  **My badges**). Three pokes in a row and it purrs.
- **Offers with buttons:** "Open them together?", "Make it a favorite?" and, with an empty list,
  "Shall I open Add for you?", each with **Not now** and **Don't ask again**.
- **Warmer sounds**, and Byte's own voice: a meow, a "mrrp?", a purr and a little chatter.
  `python3 terminal-launcher.py --sounds` plays them all.

## 2026-11-25 (evening)
- **Byte walks around:** it no longer sits in a bar at the bottom. It walks along the floor of the
  window, climbs up beside the list, visits the row you just starred or opened, peeks in from the
  edges and now and then goes outside for a while. Its words show in a speech bubble that fades. It
  never walks across your list, and it gets out of the way of the pointer and of drags. It stays
  inside the launcher's window (on Wayland an app can't place itself elsewhere on the screen) and
  peeks over its edges.
  See [Byte the cat and badges](Byte-the-Cat#where-it-goes), or the new
  [50-second tour on YouTube](https://youtube.com/shorts/ncVhvALaJoo).

## 2026-11-25 (later)
- **Byte the cat:** a little ginger cat at the bottom of the window blinks, winks, naps at night,
  reacts to what you do, and says something now and then: the date, a word of the day, a joke, a
  shell tip. Click it for the next one. See [Byte the cat and badges](Byte-the-Cat).
- **Byte watches your kitty tabs:** in **My kitty window** mode it comments when a long build or
  test finishes, a command fails or gets fixed, you mistype one, a `git push` works, or an agent is
  done. Command names only, never their arguments. **☰** turns it off.
- **Badges:** twelve little quests (your first star, 25 opens, an early-bird open, trying every
  **Open in** choice, a secret...). **🏅** next to the cat shows them.
- A new [48-second tour on YouTube](https://youtube.com/shorts/3tdUWFhMW3Y), with sound.
- Needs `python3-gi-cairo` to draw the cat ([Installing](Installing)); without it the cat stays hidden.

## 2026-11-25
- **Favorites:** **☆** on a row stars it, and it moves up into **★ Favorites** at the top. Drag a
  row into Favorites to star it, or out to unstar it. **Open favorites** in the **▾** menu
  (Ctrl+Shift+Enter) opens them all. See [Getting started](Getting-Started#7-star-your-favorites).
- **Sounds, animations and tips:** soft sounds for a star, an open and a drop; a star that pops and a
  row that glows; and short one-time tips at the moment they're useful, like a nudge to star a
  terminal you open a lot. **☰** turns sounds and tips off. Hear the sounds with `--sounds`.
- **Move to monitor (COSMIC):** with more than one screen, the launcher can move a new kitty window
  and its own window to the monitor below, above, left or right. See
  [Open in](Open-In-Modes#move-to-monitor-cosmic-more-than-one-screen).
- **Ticks stay** when you edit a row or use **Move up / Move down** (dragging already kept them).

## 2026-11-24
- **First public release.** Terminal Launcher is on GitHub: a small GTK 4 / libadwaita window that
  keeps a list of your terminals and coding-agent sessions (Claude Code, omp, opencode), a plain
  shell in a folder, or a command you run often, and opens them with one click. Open them as tabs in
  one kitty window, as tabs in one GNOME Terminal window, or in separate COSMIC Terminal windows
  ([Open in](Open-In-Modes)). Mark any of them to open by themselves when you log in
  ([Start at login](Start-At-Login)). It's the renamed Claude Launcher, and moves your list over by
  itself ([Files and settings](Files-and-Settings#coming-from-claude-launcher)).
  A [40-second tour on YouTube](https://youtube.com/shorts/m40501aopTc) shows it in action.
- **Drag to reorder:** with two or more rows, each row has a drag handle. Drag a row onto another
  one and it takes that row's place. A line in your accent color shows where it will land, the list scrolls while you drag
  near its top or bottom edge, and your ticks and scroll position stay as they were. The new order is
  saved at once. **⋮ → Move up / Move down** are still there.

  ![Dragging a row by its handle to a new place: the row fades, a blue line shows where it will land, the ticked rows stay ticked, and Byte says "Tidy!" and walks over to it](https://raw.githubusercontent.com/Vyeche/TerminalLauncher/main/docs/images/gifs/drag.gif)
