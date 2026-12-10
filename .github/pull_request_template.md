<!-- Title: the outcome in plain words, e.g. "Fix: Byte no longer hides behind the toasts". -->

## In plain words
<!-- One or two sentences anyone could follow, with no code names, file names or acronyms:
     what changes for someone using Terminal Launcher, or what went wrong before. -->

## Type
<!-- Keep one: Bug fix · New feature · Improvement · Docs · Maintenance (dependencies, CI, tooling) · Security -->

## Who notices
<!-- Keep one: People using the app · Contributors · Nobody (internal only) -->

## Why
<!-- The problem or need, in everyday terms. Link the issue if there is one. -->

## What changed
<!-- A short list. -->
-

## How it was checked
<!-- The Gauntlet runs scripts/check.sh on this PR. Say what else you checked by hand. -->

- [ ] `bash scripts/check.sh` passes locally (the Gauntlet runs it too)
- [ ] Tested against a throwaway config (`XDG_CONFIG_HOME`), not my real list (see AGENTS.md → Testing)
- [ ] UI changes: a screenshot below, in the light and the dark theme

## Technical details
<!-- Files, functions, logs, links, issue numbers. Jargon is fine here, and only here. -->

### Keeps the rules (AGENTS.md)
- [ ] Per user only: no sudo, no system files
- [ ] No new dependencies beyond Python 3, GTK 4 and libadwaita
- [ ] Every new control has a tooltip; text is plain and short
- [ ] README (and `docs/wiki/`, with a line in Whats-New) in step with what users see
- [ ] No personal data: paths, session IDs, hostnames, e-mail

### Screenshots
