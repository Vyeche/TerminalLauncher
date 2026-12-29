# tl-mcp: Terminal Launcher for AI agents

[![HOL Blood scan](https://img.shields.io/endpoint?url=https%3A%2F%2Fhol.org%2Fapi%2Fregistry%2Fbadges%2Fblood%2Fawesome-terminal-launcher-mcp)](https://hol.org/registry/blood-lang/awesome-terminal-launcher-mcp/trust)

**Experimental.** A small tool server that lets an AI agent (Claude Code, or any client that speaks
the Model Context Protocol, MCP) see your Terminal Launcher list and open an entry. It's written in
[Blood](https://github.com/anomalyco/blood), which is pre-alpha (made with 0.0.26), so expect it to
change. The app itself doesn't need it and stays Python and GTK.

It only runs the launcher's own command line, without a shell:

| Tool | Arguments | Runs |
| --- | --- | --- |
| `list_entries` | none | `python3 terminal-launcher.py --list --json`: each entry's name, kind, favorite and start-at-login; never whole folders or session IDs (an entry without a name goes by the last part of its folder) |
| `open_entry` | `name` (text), `dry_run` (true or false, optional) | `python3 terminal-launcher.py --open=NAME` (plus `--dry-run`): opens that one entry the way **Open in** is set. With `dry_run` it only says what would start (the command line, so the folder and any session ID show). An unknown name comes back as an error that lists the saved names. Any other argument (such as a misspelled `dryRun`) is refused, so nothing opens by mistake |

## Build

Needs `blood` 0.0.26 and Clang 16 or newer. From this folder:

```bash
blood test                     # the message handling, without the app
blood build -o ~/.local/bin/tl-mcp
```

## Use it from Claude Code

```bash
claude mcp add terminal-launcher -- ~/.local/bin/tl-mcp /path/to/terminal-launcher.py
```

The first argument is the path to `terminal-launcher.py`. Without it, tl-mcp says how to use it and
exits with 2.

## How it talks

MCP over stdio: one JSON-RPC 2.0 message per line on stdin, one reply per line on stdout, and its
own notes on stderr. It answers `initialize` (with the client's protocol version, or `2025-06-18`),
`ping`, `tools/list` and `tools/call`; notifications get no reply. A tool that fails, or an unknown
tool, comes back as a result with `isError: true`; an unknown method is error `-32601`, and a line
that isn't JSON, or is longer than 4 MB, is `-32700`. It stops when stdin ends. A run of the
launcher that takes longer than 60 seconds comes back as a tool error; the run itself isn't stopped.

A good answer from `open_entry` means the terminal was started, not that its window was seen. In kitty,
wait about 10 seconds before opening the same entry again: a second call while the first tab is still
starting can open the session twice.

`scripts/check.sh` builds it and runs a short session against a throwaway list (dry runs only)
whenever `blood` is installed.
