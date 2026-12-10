# CLAUDE.md

Guidance for AI assistants (and humans) working on **Coo**. For the *why* behind
all of this, read `DESIGN.md`.

## Working rules
1. **Answer in points.** Respond to any question in concise bullet points, not
   prose paragraphs.
2. **Proper structure.** Keep every file in a sensible folder/file layout; as the
   project grows, group related modules into packages rather than piling `.py`
   files at the repo root. Don't place files in arbitrary locations.
3. **400-line cap.** No file exceeds 400 lines. If a file approaches the limit,
   split it along a clean responsibility boundary before adding more.
4. **Don't reinvent the wheel.** Before building a feature, check whether existing
   architecture already covers it (the capability registry, `common/plan.py`
   chaining, `edge/sessions.py`, `common/netutil.py`, `edge/history.py`, the
   edge/node split). Only if nothing fits, propose it.
5. **Ask before changing code.** Get explicit confirmation before editing any
   `.py` or `.sh` file, or adding any library — **bug fixes included**, not just
   new features. Describe the change and what it touches, then wait. This is a
   deployed system: a Mac node and a VPS edge run this code, so an edit that
   looks obviously correct can still take the front door down.
   - No sign-off needed for: `.md` files, read-only investigation, running
     diagnostics, or reporting what you found.
   - When something is broken, say so and propose the fix. Don't apply it.

## What this is
`Coo` runs on a Mac, takes a natural-language request, maps it to an ordered
**plan of one or more pre-defined capabilities**, runs the AppleScript/shell for
each, and returns the results over HTTP. Most requests are a single step. The iPhone (and later an SMS gateway) is just a client that POSTs a query;
the Mac is where things actually happen.

## Repo layout
`kernel.py` stays at the root on purpose: both installers bake `$REPO/kernel.py`
into the LaunchAgent plist and the systemd unit, so moving it would force a
re-install on every deployed machine.

```
kernel.py              entry point only; AGENT_ROLE (all | edge | mac) picks a half
common/                shared by both halves
  netutil.py           binding, auth, and JSON transport helpers
  plan.py              plan execution with the executor injected (local or HTTP)
  paths.py             REPO_ROOT, for the few files that live outside the packages
edge/                  the always-on front door — owns no capabilities, no model
  server.py            auth, confirmations, history, dashboard, degraded reply
  macclient.py         the edge's client for the node; owns reachability state
  sessions.py          short-lived pending confirmations for sensitive plans
  history.py           SQLite record of every request, behind the dashboard
  dashboard.html       the only front-end; reads /api/history
node/                  the Mac half — tailnet-only, authenticated with MAC_TOKEN
  server.py            /resolve (annotated plan) and /execute (one step)
  resolver.py          natural language -> ordered plan, with a no-LLM fallback
  capabilities/        the registry plus each injection-safe executor
    __init__.py        the public surface: CAPABILITIES, execute, describe, ...
    registry.py        CAPABILITIES itself and the functions that read it
    runner.py          _osa / _sh — the only two ways to touch the system
    apps.py            open_app, open_url, get_directions, run_shortcut
    media.py           music_control, spotify_control (kept separate on purpose)
    messaging.py       send_imessage — the one sensitive executor, alone
    system.py          clipboard, speak, system_status
tools/
  spotify_sync.py      one-off OAuth helper; never imported by the kernel
docs/                  GitHub Pages, served from this folder on `main`
  index.html           the public project page; self-contained, no build step
```
- `spotify_playlists.example.json` — the shape `tools/spotify_sync.py` writes; the
  real file sits at the repo root and is gitignored (it is the user's library).
- `requirements.txt` — only `anthropic`, and only for natural-language mode.
- `DESIGN.md` — architecture, decisions, diagrams.

## Running
The intent step is provider-pluggable and **defaults to a local model** via any
OpenAI-compatible server. Two different defaults are in play: `resolver.py` falls
back to `http://localhost:8080/v1` (llama.cpp), while both installers write
`OPENAI_BASE_URL=http://localhost:11434/v1` (Ollama), which is what the deployed
Mac node actually talks to.
```bash
export AGENT_TOKEN="a-long-random-secret"
export AGENT_PROVIDER=openai             # default; points at llama.cpp / Ollama / etc.
# export AGENT_PROVIDER=anthropic        # to use Claude instead (needs the SDK + key)
python3 kernel.py                        # listens on 127.0.0.1:8765
```
`AGENT_ROLE=all` (the default) runs both halves here. Split across two hosts, the
Mac runs `AGENT_ROLE=mac` with `MAC_TOKEN` and `MAC_HOST=tailscale`, and the VPS
runs `AGENT_ROLE=edge` with `AGENT_TOKEN`, `MAC_TOKEN` and `MAC_URL` pointing at
the Mac's `100.x` address. See `README.md` for the full llama.cpp / Ollama /
Claude configs and the VPS walkthrough.

## Testing
This code targets macOS (`osascript` / `shortcuts` only exist there), but the
pure-Python paths are testable anywhere:
```bash
python3 -m compileall -q .          # every package, not just the repo root
python3 -c "import node.capabilities as c; print(c.parse_command('open_app app_name=Safari'))"
```
If the configured provider is unreachable, `resolver.resolve()` falls back to the
structured-command syntax, so the executor and registry can be exercised without a
running model.

## Invariants — do not break these
1. **The LLM never writes or runs code.** It only selects capability names and
   fills parameters (now as a list of steps, capped at `resolver.MAX_STEPS`). All
   execution flows through `node.capabilities.CAPABILITIES`. Never add a path that runs
   arbitrary model-generated osascript or shell.
2. **Injection safety.** User/model values go to osascript as `argv` items (scripts
   use `on run argv`) or to `subprocess` as an argv list. Never string-interpolate
   values into a script body and never use `shell=True`.
3. **Auth.** Every `/run` request is checked against `AGENT_TOKEN`. Don't add
   unauthenticated mutating endpoints.
4. **Exposure.** Bind to `127.0.0.1` by default; reach it remotely only over a
   Tailscale tailnet. `AGENT_HOST=tailscale` binds solely to the `100.x` address
   and fails closed if the tailnet is down — prefer it to `0.0.0.0`. Never add or
   document a public internet port-forward.
5. **Split trust.** `edge/` never imports `node.capabilities` or `node.resolver` — it has
   no capability knowledge and gates confirmations purely on the `sensitive` and
   `describe` fields the Mac annotates. `node/server.py` never imports `history`,
   `sessions`, or `plan`. Two separate tokens: `AGENT_TOKEN` (client→edge) and
   `MAC_TOKEN` (edge→node). Note the gate now lives on the edge while the node
   executes on trust, so a compromised edge can bypass confirmation — the
   control for that is a Tailscale ACL scoping the edge to the node's port.

## Adding a capability
1. Write an executor in the fitting module under `node/capabilities/` (`apps.py`,
   `media.py`, `messaging.py`, `system.py` — add a module if none fits) that takes
   explicit args and returns a result string. Use `_osa(...)` from `runner.py` for
   AppleScript (argv-passed) or `_sh(...)` for shell (argv list). Raise
   `CapabilityError` for expected failures.
2. Import it in `registry.py` and register it in `CAPABILITIES` with a clear `description` (the LLM reads this to
   choose it), a `parameters` dict (mark optional params with a trailing `?`), and an
   `execute` lambda mapping the params dict to your function.
3. Export it from `__init__.py` only if something outside the package needs it.
   It automatically becomes both an LLM tool and a structured command — no other
   wiring needed.

For anything already possible in the macOS Shortcuts app, prefer `run_shortcut`
over new Python.

Player capabilities are per-app and must stay that way: `music_control` drives
Apple Music, `spotify_control` drives Spotify. Their descriptions say so
explicitly because the resolver picks by description alone — a vague one sends
"play my Spotify playlist" to Apple Music.

## Multi-step plans
`resolve()` returns a list of steps. A step may consume an earlier step's output
by putting `{{stepN}}` in a parameter (1-based, must refer to an *earlier* step —
`resolver._validated` rejects anything else). The kernel runs steps in order and
keeps going after a failure, except that a step whose referenced result is
missing is **skipped**, never run with a blank value. If any step is sensitive
the whole plan is held for one confirmation code.

## Conventions
- Standard library only in `kernel.py` and `node/capabilities/`; `anthropic` is
  confined to `node/resolver.py`.
- Keep executors small and single-purpose; keep human-facing result strings short
  (they may be delivered over SMS one day, ~160 chars per segment).
- Sensitive or destructive capabilities must be marked `"sensitive": True` in the
  registry, which holds the whole plan for a confirmation code before anything
  runs (see `DESIGN.md` → "Confirmation flow for sensitive actions"). The edge
  gates on the `sensitive` field the node annotates, and fails closed when it
  can't tell — so a new capability that should be gated only needs the flag.

## Status
- **Built:** kernel loop + Mac executor (11 capabilities) + pluggable intent
  provider (a local model over Ollama by default, Claude as fallback). The node
  runs `llama3:8b`. Measured through the deployed edge: ~1.5s warm per request,
  against ~17.6s for `qwen3:4b`, which spends reasoning tokens before every
  tool-pick. `resolve()` calls the model on *every* request, so a thinking model
  is not an upgrade here — it is a 12x latency tax.
- **Built:** iPhone Shortcut → HTTP over Tailscale (tailnet-only binding,
  `?format=text` replies, LaunchAgent autostart).
- **Built:** confirmation flow (`sensitive` flag + `sessions.py`); request
  history + dashboard; multi-step plans with `{{stepN}}` chaining.
- **Built:** the edge/node split, plus deployment for it — a role-aware
  LaunchAgent for the Mac and a systemd unit for the edge on a VPS.
- **Next:** SMS gateway (offline channel).
- **Later:** iPhone-side execution.
