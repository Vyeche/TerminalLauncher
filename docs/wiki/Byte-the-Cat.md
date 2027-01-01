# Byte and badges

Byte is a little buddy: a big round head, big dark eyes and no mouth, a small
soft body with short arms and legs, in a bold black line and flat white, with a red scarf wrapped
round its neck (off when it sleeps). Byte is vibe-coded with AI, based on a drawing my girlfriend made.
Every pose is a picture of its own (until December 2026 it was a soft marshmallow drawn in code from a pencil sketch). It lives in the launcher's window. You never have to play with it or look after it: it's just there,
and it does little things. (Until November 2026 Byte was a ginger cat.)

![Byte walks along the bottom of the window and climbs into the right margin, gets a click and asks "What can I do for you?" with A tip, A joke and My badges, then says "Back in a bit.", walks to the right, and goes out by a little door that pops up and sinks away; then a door pops up on the left and it walks back in](https://raw.githubusercontent.com/Vyeche/TerminalLauncher/main/docs/images/gifs/cat.gif)

## Where it goes
Byte floats over the window and moves around on its own, every half a minute or so:
- **the floor**: along the bottom of the window (the list keeps a little room there for it);
- **beside the list**: up in the empty margins when the window is wide enough;
- **next to a row** you just starred, opened or dragged, for a few seconds;
- **peeking in** from the left or right edge, half outside the window;
- **beside the window**: out in the see-through border on the left or right, if you turn it on
  (see below);
- **outside, by its little door**: it walks to one side of the floor ("Going out for a stretch."),
  a small lilac door pops up beside it and opens, Byte steps in (fading as it goes), and the door
  closes and sinks away. 20 to 60 seconds later a door pops up on the other side and Byte walks out
  ("Back! I saw a bird."). If it has something to tell you meanwhile, it comes straight back (and
  if it's only on its way out, it stays). With your desktop's animations off there's no door: it
  steps off one edge and is back at the other.

It walks along the floor and climbs straight up the margins and edges, so it never walks across your
list. Only Byte itself catches clicks: the space around it and its speech bubble let them
through. Rest the pointer on it for a second and it walks out of the way; while you drag a row it
lets the drop through.

### Outside the window
On a Wayland desktop an app can't put a little window of its own anywhere on the screen, so the
launcher can make room instead (**☰ → Byte can leave the window**, off by default): its window is a bit wider than what you see, with a **see-through
border** on the left and right (about Byte's width), and Byte can walk out there and sit beside
the app. Clicks on the empty border go through to whatever is behind it; only the app, Byte (and
its bubble while it asks something) take them, plus a thin strip along each side of the app for
resizing. The border goes away by itself when the window is maximized or full screen, or when Byte is
hidden. An open window keeps its size when you flip the switch (the app just gets wider or narrower);
the next time it opens, it makes the room itself. Out there Byte sits and walks along the bottom; it
doesn't walk off past the border (the window's real edge is invisible, so it would look cut off).

A few things come with it, because the desktop still sees one bigger window:
- the desktop's focus outline and window snapping use the whole window, border included, so the
  border shows as a frame around empty space (that's why it's off by default). On COSMIC the outline
  can't be moved in: COSMIC shows only what's inside it, so Byte would vanish out there;
- the desktop's own resize edges are out at the invisible edge, so the launcher has its own: drag
  the app's left or right side (the pointer turns into a resize arrow just outside it), or a corner.
  The top and bottom edges work as usual. This should work on GNOME too, but hasn't been tried
  there yet;
- with tiling turned on, the border shows as an empty strip inside the tile. Turn the switch off
  if you'd rather not have it.

## What it does
- **Moves on its own:** it blinks every few seconds, and now and then winks, swings its arms, gives a
  little wave or looks around, and once in a while it has a big **stretch** or **scratches its head**.
  From 11 at night to 6 in the morning (and when you ask it to nap) it **flops onto its back** and
  snores (*z z z*) between reactions: its belly rises and falls with each breath and a sleep bubble
  grows until, every couple of minutes, it pops. Byte starts awake, blinks sleepily, flops an arm out
  and drifts off again. It's silent, and with animations off it just sleeps. When it wakes up it
  stretches.
- **Says something:** when the window opens it says good morning (or afternoon, or evening) with
  today's date. After that, every 45 seconds or so, the next of these:
  - a **word of the day**: a computing word explained plainly, like *daemon* or *pipe*;
  - a **joke of the day**: short and silly, and the same one all day;
  - a **"did you know"**: a shell or launcher tip you can try right away, like `cd -` or Ctrl+R;
  - the greeting again.
- **Poke it** (click): it wobbles on its feet, giggles and asks "What can I do for you?" with buttons
  **A tip**, **A joke** and **My badges**; its answer types out with a little chatter while it
  gestures. Poke it three times in a row and it has a giggle fit, with heart eyes. **×** closes the question.
- **Right-click it** (or press and hold on a touch screen) for its menu: **Tell me a tip**,
  **Tell me a joke**, **Badges…**, **Take a nap** (it sleeps for 20 minutes, or until you poke it;
  at night the same item says **Wake up**, and a poke does the same: it stays up for half an hour), **Stay here** (it stops
  wandering off on its own and visiting rows, until you untick it; it still makes room when the
  pointer rests on it) and **Hide Byte** (**☰ → Byte** brings it back).
- **Pick it up and move it:** drag Byte with the mouse ("Wheee!", and a curious "ooo?"; it dangles with wide eyes, arms up and legs kicking). Let
  go in the empty space beside the list and it sits there; at the window's edge it hangs and peeks;
  out in the see-through border it drops to the bottom and sits beside the app; over the list or in mid-air it drops quickly to the floor. Then it stays put for about 40 seconds
  before wandering again. A plain click is still a poke.
- **Offers help** with buttons at the moment it's useful, the way the old desk helpers did: tick two
  rows and it asks "Open them together?" (**Open them**); open the same terminal with ▶ three times
  and it asks "Make it a favorite?" (**Star it**); with an empty list it offers to open **Add**. Each
  offer has **Not now** (not again until you reopen the launcher) and **Don't ask again** (for good;
  **☰ → Show tips again** brings them back). **☰ → Tips** turns offers off too.
- **Its eyes follow your mouse** while the pointer is over the window, and look ahead again when it
  leaves.
- **It shows how it feels with its eyes, cheeks, arms and legs** (it has no mouth):
  - **Ta-da!**: both arms up and happy ^ ^ eyes, when you open your favorites or three or more at once;
  - **super happy**: strong little red cheeks (a new favorite, saying hi a few times);
  - **super excited**: star eyes and sparkles all around it (a new badge);
  - **scared**: white eyes with a dark ring and its hands up, when something goes wrong (a failed
    command in a kitty tab);
  - **angry**: a frown and its arms stiff at its sides, if you keep poking it ("Hmph!");
  - and wide, sleepy (the hour before its nap) or heart eyes; arms that wave and gesture while it
    talks; legs that walk, tuck in for a hop and kick when it's carried; squash and stretch when it
    hops. While it asks something, it sits still and
  keeps quiet until you answer or close it.
- **Reacts** to what you do: a happy snuggle (it leans in and hugs itself) when a terminal becomes a favorite, a wave when
  something opens, a nod when a dragged row lands, a little arm flick when you unstar one. The one-time
  tips come from Byte too (they start with *Psst*).

## Watching your kitty tabs
In **My kitty window** mode, Byte keeps an eye on the kitty window the launcher opened and says what
happened:

| What happens | Byte says (for example) |
| --- | --- |
| A build, test or install starts | *npm run build is running in API server. I'll keep an eye on it.* |
| It finishes after 20 seconds or more | *✓ npm run build finished in API server (2 min 05 s).* (and a soft "done") |
| A command fails | *✗ cargo test failed in API server (exit 101). You've got this.* (and a soft "oops") |
| You mistype a command | *gti isn't a command here. A typo?* |
| The command that failed works next time | *Fixed it! cargo test works now in API server.* |
| A `git push` works | *Pushed from API server. Off it goes!* |
| Claude, omp, opencode, Codex or Antigravity exits | *Claude in Website redesign is done. It might want you.* |

Quick everyday commands (`ls`, `cd`...) don't get a comment, and small things wait if Byte spoke a
moment ago.

How: every 2 seconds the launcher asks its own kitty window (the remote-control socket it opened it
with, read-only `kitty @ ls`) whether each tab's shell is at its prompt, the last command line and
how it ended, and which program is in front. kitty knows these through its shell integration, which
is on by default for bash, zsh and fish. Byte names a tab after the list entry whose folder it's in,
else after the folder. It shows only a command's name and subcommand (`npm test`, `git push`), never
the rest of the line, keeps nothing, and never sends anything anywhere. Other kitty windows, GNOME
Terminal and COSMIC Terminal aren't watched (they can't be asked). **☰ → Byte watches my kitty tabs**
turns Byte's comments off; `--dry-run` never watches. In **My kitty window** mode the launcher keeps
asking anyway, only to mark the rows whose session is open there
([Open in](Open-In-Modes#my-kitty-window)).

The words, jokes and tips are built into the launcher: it never goes online. That's also why it
doesn't show the weather.

## Badges
Twelve little quests. Earning one plays a small sparkle and Byte cheers. **☰ → Badges…** lists
them: the ones you've found with the date, and a hint for the rest. Byte's tooltip shows how many you
have.

![The Badges window: 5 of 12 found, earned badges with their dates, the rest locked with how to earn them](https://raw.githubusercontent.com/Vyeche/TerminalLauncher/main/docs/images/badges.png)

| Badge | How |
| --- | --- |
| ⭐ First star | Star a terminal |
| 🌟 Collector | Have 5 favorites at once |
| 🧹 Neat and tidy | Drag a row to a new place |
| 🚀 Squad | Open 3 or more terminals at once |
| ☕ Regular | Open 25 terminals |
| 🏃 Marathon | Open 100 terminals |
| 🐦 Early bird | Open a terminal between 5 and 7 in the morning |
| 🦉 Night owl | Open a terminal between 11 at night and 5 in the morning |
| 🧭 Explorer | Try all three **Open in** choices |
| 🗣️ Polyglot | Keep 3 different kinds of entries in your list |
| 🗺️ Wayfinder | Open a **Folder…** and keep it in the list |
| 💛 ??? | A secret (the badges window gives a hint) |

Opening only counts for real opens, not with `--dry-run`. Badges and their counters are kept in
`settings.json` ([Files and settings](Files-and-Settings#settingsjson)).

## Outfits
**☰ → Byte's outfit** dresses Byte in one of eight looks: **Plain, with its
red scarf** (the default), **Red bear hood and scarf**, **Red bear hood and bow**, **Red summer bear hat**,
**Halloween hood, cape and axe**, **Black bear suit, green bow**, **Black bear suit, red bow**, or
**Leather Jacket Midlife Crisis** (glasses and a gray swoop of hair). The
outfits stay on in every pose, asleep too (the plain scarf comes off to sleep). When you pick one
while Byte is awake and in view, it throws its arms up and asks "How do I look?" In an outfit it naps curled up on its tummy, and when it's grumpy it shows an anger mark
instead of frowning. Your choice is kept in `settings.json`.

![Byte in its red summer bear hat: standing, looking aside, waving, ta-da, walking, jumping, carried, sitting and asleep](https://raw.githubusercontent.com/Vyeche/TerminalLauncher/main/docs/images/byte-summer-hat.png)

![Byte in its Halloween hood and cape with a little axe, its black bear suit with a green bow, the same with a red bow, and its leather jacket and glasses: standing, waving, ta-da, walking, jumping, sitting and asleep](https://raw.githubusercontent.com/Vyeche/TerminalLauncher/main/docs/images/byte-new-outfits.png)

## Turning it off
**☰ → Byte** (or **Hide Byte** in its right-click menu) hides it, and its timers stop. **☰ → Byte can leave the window** (off by default)
lets it sit outside the app. Sounds have their own switch (**☰ → Sounds**),
and Byte follows your desktop's animation setting: with animations off it sits still and only
talks.

Drawing Byte needs GTK's cairo bridge (`python3-gi-cairo` on Debian, Ubuntu and Pop!_OS). Without
it the launcher works as usual and Byte stays hidden ([Installing](Installing)).
