# Security policy

## What Terminal Launcher is, and what could go wrong

Terminal Launcher is a small GTK app that runs as you, on your own machine. It keeps a list in
`~/.config/terminal-launcher/` and starts terminals (kitty, GNOME Terminal, COSMIC Terminal) with a
shell, an agent (`claude`, `omp`, `opencode`, `codex`, `agy`) or a command you saved. In kitty mode it starts one
kitty window with remote control on a socket only (`unix:@claude-launcher-kitty`) and adds tabs
to it. At login it can run from one XDG autostart entry, `~/.config/autostart/net.vyechi.TerminalLauncher.desktop`.

When **Byte watches my kitty tabs** is on (in kitty mode), it asks that same kitty window, read-only
(`kitty @ ls`), what each tab is doing, and shows only a command's name and subcommand; it never reads
the windows' environment and keeps nothing.

It makes **no network connections**, has no server, account or telemetry, and needs no sudo.

Realistic problems we want to hear about:
- A crafted **folder name, entry name, session ID or command** (for example in a `sessions.json`
  someone shares) that makes the launcher run something other than what the entry shows.
- The **"recent Claude sessions"** picker running code or misbehaving because of a crafted file in
  Claude Code's history.
- `install.sh` or the login entry **writing or deleting files** outside the launcher's own.
- The kitty remote-control socket being **reachable by another user** on the same machine.

## How the code is checked
- The code is worked on in the maintainer's own repository first. There, every pull request and every
  change to `main` (and the whole tree again each week) is scanned for secrets (gitleaks), security
  bugs (semgrep) and known-vulnerable dependencies (trivy) on a self-hosted runner, before it's
  copied here. That scan's workflow belongs to the self-hosted setup, so it isn't part of this copy.
  The scan reports; it doesn't block.
- The Gauntlet (`scripts/check.sh`, run on every pull request here) also greps the tree for personal
  data: home-folder paths and e-mail addresses always, and the maintainer's list of private words
  where that list is present (it's kept out of the repo, so pull requests here skip that part).
- `check.sh` also stops odd things a pull request could slip in: invisible or right-to-left control
  characters, symlinks, binary files other than pictures, files over 2 MB, scripts that lose (or
  non-scripts that gain) the run permission, imports beyond the standard library and GTK (the app
  never goes online), `sudo` or a download piped into a shell in the scripts, and workflow actions
  not pinned to a commit.
- The Tripwire (`.github/workflows/tripwire.yml`): a pull request from outside the project that
  changes the checks' own files (`.github/`, `scripts/check.sh`, `.coderabbit.yaml`, `AGENTS.md`,
  `.gitattributes`) fails until the maintainer has looked and added the `gauntlet-ok` label. It
  runs from `main`'s copy, so a pull request can't switch it off, and it never runs the pull
  request's code.
- Pull requests here get a review from CodeRabbit.
- On GitHub: CodeQL code scanning, OpenSSF Scorecard (`.github/workflows/scorecard.yml`; its
  findings are under Security → Code scanning), Dependabot security updates, and secret scanning with
  push protection.
- Releases (from the next one on) carry a source tarball with signed build provenance
  (`.github/workflows/release.yml`). Check one with
  `gh attestation verify terminal-launcher-VERSION.tar.gz -R Vyeche/TerminalLauncher`.

## Supported versions

| Version | Supported |
| --- | --- |
| latest `main` | yes |
| anything older | no: update first (`git pull`) |

## Reporting a vulnerability

**Report it privately** through GitHub's private vulnerability reporting:
[Report a vulnerability](https://github.com/Vyeche/TerminalLauncher/security/advisories/new). Only
the maintainer sees it. Please don't open a public issue, pull request or discussion for a
vulnerability.

Please include your distribution and desktop, which **Open in** mode you use, the steps to
reproduce, and the output of `python3 terminal-launcher.py --autostart --dry-run` if it helps
(remove anything private).

## How disclosure works

- We acknowledge your report within 7 days.
- Within 14 days we confirm the problem (or explain why it isn't one) and agree a plan with you.
- We aim to fix it within 90 days: a change to `main`, with a check in `scripts/check.sh`.
- Then we publish a GitHub Security Advisory (with a CVE when one applies), crediting you unless
  you'd rather not be named.
- Until then, it's coordinated disclosure: please keep the details private, and we will too.

## Out of scope

- Bugs in the terminals or agents themselves: report those to kitty, GNOME Terminal, COSMIC
  Terminal, Claude Code, omp, opencode, Codex or Antigravity.
- Attacks that need code already running as your user (it can change your list, your autostart
  folder or anything else you own anyway).
- Commands you saved yourself doing what they say: an entry of type "Run a command" runs that command.
