# Coo

**Text your Mac home.** Say it once; Coo carries it home.

**[See what it does with a sentence →](https://abhinavaditya811.github.io/coo/)**

A tiny kernel that takes a natural-language request, maps it to an ordered plan of
**pre-defined capabilities**, runs the AppleScript/shell for each, and returns the
result over HTTP. The LLM never writes code — it only picks capabilities and fills
their parameters, so there's no script-injection surface.

It runs as two halves:

```
iPhone / curl / SMS webhook ─HTTP─▶ edge/      ─HTTP─▶ node/
                                    ├─ auth (AGENT_TOKEN)     ├─ auth (MAC_TOKEN)
                                    ├─ confirmations          ├─ resolve (model → plan)
                                    ├─ history + dashboard    └─ execute (osascript/shell)
                                    └─ JSON or text reply
```

Both halves run on the Mac by default. The edge can move to a VPS so that a
request still gets an honest answer while the Mac is asleep — see
[Moving the edge to a VPS](#moving-the-edge-to-a-vps).

## Files
- `kernel.py` — entry point. `AGENT_ROLE` (`all` | `edge` | `mac`) picks which half
  starts here; `all` is the default and runs both on one machine.
- `edge/` — the always-on front door: auth, confirmations, history, dashboard,
  and the degraded reply when the Mac is unreachable. Owns no capabilities.
- `node/` — the Mac half: `/resolve` (a plan) and `/execute` (one step), plus
  the resolver and the `capabilities/` package.
- `edge/macclient.py` — the edge's client for the node; owns reachability state.
- `node/capabilities/` — the registry plus each injection-safe executor, split by
  domain (apps, media, messaging, system) behind one import surface.
- `node/resolver.py` — natural language → an ordered plan of (capability, params),
  with a no-LLM structured-command fallback.
- `common/` — plan execution and shared transport helpers; `edge/sessions.py` and
  `edge/history.py` hold pending confirmations and the request log.
- `install_launchagent.sh` / `install_systemd.sh` — keep it running, on the Mac
  and on a Linux VPS respectively.

## Setup

The intent step is provider-agnostic. Pick one:

### A) Local model via llama.cpp (default — no Python deps)
```bash
# Terminal 1: serve your model (llama.cpp exposes an OpenAI-compatible API)
llama-server -m /path/to/qwen2.5-7b-instruct-q4_k_m.gguf -c 8192 --port 8080

# Terminal 2: run the agent (defaults already point at llama.cpp)
export AGENT_TOKEN="pick-a-long-random-secret"
export AGENT_PROVIDER=openai
export OPENAI_BASE_URL=http://localhost:8080/v1   # this is the default
export OPENAI_API_KEY=local                        # llama.cpp ignores the value
export AGENT_MODEL=qwen                             # arbitrary for llama.cpp
python3 kernel.py
```
Reliability comes from JSON-schema structured output, so even a 7B Qwen is
constrained to return a valid `{capability, params}` — nothing to parse-and-pray.

### B) Local model via Ollama
```bash
export AGENT_PROVIDER=openai
export OPENAI_BASE_URL=http://localhost:11434/v1
export OPENAI_API_KEY=ollama
export AGENT_MODEL=qwen3:8b
```

### C) Claude (hosted, native tool-calling)
```bash
pip install -r requirements.txt          # needs the anthropic SDK
export AGENT_PROVIDER=anthropic
export ANTHROPIC_API_KEY="sk-ant-..."
export AGENT_MODEL=claude-haiku-4-5       # optional
```

Then in all cases:
```bash
export AGENT_TOKEN="pick-a-long-random-secret"
python3 kernel.py     # -> listening on http://127.0.0.1:8765
```

If the chosen provider is unreachable, the resolver falls back to the
structured-command syntax (e.g. `open_app app_name=Safari`) so the executor is
never blocked.

## macOS permissions (the #1 gotcha)
The first time a capability drives another app, macOS will prompt for permission.
Grant them under **System Settings → Privacy & Security**:
- **Automation** — allow your terminal (or Python) to control Music, Messages,
  System Events, etc.
- **Accessibility** — needed for some System Events queries.
If a capability silently fails, an ungranted permission is almost always why.
`send_imessage` in particular requires Automation access to Messages, and Messages
scripting varies by macOS version — adjust the AppleScript in `node/capabilities/` if
your version rejects it.

## Try it

Natural language (needs the API key):
```bash
curl -s localhost:8765/run \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -d '{"query":"open safari"}'
```

Structured command (works with no key):
```bash
curl -s localhost:8765/run \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -d '{"query":"system_status"}'

curl -s localhost:8765/run \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -d '{"query":"send_imessage recipient=+15551234567 body=\"on my way\""}'
```

List what it can do:
```bash
curl -s localhost:8765/capabilities
```

## Capabilities included
`open_app`, `open_url`, `get_clipboard`, `set_clipboard`, `send_imessage`,
`speak`, `music_control`, `spotify_control`, `get_directions`, `system_status`,
`run_shortcut`.

Add one by writing an executor in the fitting `node/capabilities/` module and a
registry entry in `node/capabilities/registry.py`.

### Spotify playlists
Spotify's AppleScript dictionary can only play a **URI**, not search by name, so
playlist names are mapped to URIs in `spotify_playlists.json` (override the path
with `SPOTIFY_PLAYLISTS`):

```json
{
  "all": "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M",
  "liked songs": "spotify:collection:tracks"
}
```

Lookup is case-insensitive and accepts an unambiguous partial name, so "workout"
matches "Workout Mix".

`spotify_playlists.json` is git-ignored (it ends up listing your real library);
start from the template with `cp spotify_playlists.example.json spotify_playlists.json`.

**Fill the map automatically** with `tools/spotify_sync.py`, which pulls every playlist
you own or follow from your profile via the Spotify Web API:

```bash
export SPOTIFY_CLIENT_ID=your-client-id
python3 -m tools.spotify_sync
```

One-time setup: create an app at
[developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and add
the redirect URI `http://127.0.0.1:8888/callback` exactly. Spotify permits plain
`http` only for loopback IPs — `localhost` is rejected. The flow uses PKCE, so
there is no client secret to store; the refresh token lands in
`~/.coo/spotify_tokens.json` (mode 0600) and later syncs run without a browser.

The sync keeps hand-added entries and refreshes any name Spotify also returns, so
re-running it is safe. To skip all of this for a one-off playlist, right-click it
in the Spotify app -> Share -> Copy Spotify URI and paste it into the JSON.

Either way, the map is read at request time, so `spotify_control` itself never
touches the network. Then:

```bash
curl -s localhost:8765/run \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -d '{"query":"play my spotify playlist all"}'
```
`run_shortcut` is the escape hatch: anything you can build in the Shortcuts app
becomes callable without new Python.

## Driving it from your iPhone (later)
This is the "use my Mac through my iPhone" path, no companion app required:
### 1. Join both devices to a tailnet
Install [Tailscale](https://tailscale.com) on the Mac and from the App Store on the
iPhone, and sign both into the **same account**. Find the Mac's address:

```bash
tailscale ip -4        # e.g. 100.101.102.103
```

### 2. Run the kernel on the tailnet
```bash
export AGENT_TOKEN=$(openssl rand -hex 32)
export AGENT_HOST=tailscale       # binds ONLY to the Tailscale address
python3 kernel.py
```

`AGENT_HOST=tailscale` resolves this Mac's `100.x` address itself and binds just
that interface. Prefer it to `0.0.0.0`, which would also expose the kernel to every
coffee-shop Wi-Fi you join. If Tailscale isn't connected the kernel refuses to
start rather than falling back to something broader.

Keep it running across reboots:

```bash
AGENT_TOKEN=$AGENT_TOKEN ./install_launchagent.sh
```

That installs a LaunchAgent (`~/Library/LaunchAgents/com.coo.kernel.plist`, mode
600 since it holds your tokens) which starts at login, restarts on crash, and logs
to `~/Library/Logs/coo-kernel.log`. It runs both halves on this Mac; set
`AGENT_ROLE=mac` to run only the node, with the front door on a VPS.

### 3. Build the iPhone Shortcut
In **Shortcuts** → **+** → add these actions in order:

| # | Action | Configuration |
|---|--------|---------------|
| 1 | **Dictate Text** | Language: English. (Or **Ask for Input** to type instead.) |
| 2 | **Get Contents of URL** | URL: `http://100.101.102.103:8765/run?format=text` |
| | | Method: **POST** |
| | | Headers: `Authorization` = `Bearer <your AGENT_TOKEN>` |
| | | Request Body: **JSON**, one field `query` (Text) = the **Dictated Text** variable |
| 3 | **Speak Text** | Input: **Contents of URL** |

Name it something Siri-friendly like **"Ask My Mac"**, then say *"Hey Siri, Ask My
Mac"* and speak your request.

The `?format=text` is what makes this simple: the kernel replies with the bare
result string instead of JSON, so step 3 speaks it directly with no parsing. Drop
the parameter and you get the full JSON (`status`, `capability`, `params`,
`result`) if you'd rather branch on it. `Accept: text/plain` or `"format":"text"`
in the body do the same thing.

### Checks
```bash
# from the Mac
curl -s "http://$(tailscale ip -4):8765/run?format=text" \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -d '{"query":"what is playing on spotify"}'
```
From the iPhone, open `http://<mac-tailscale-ip>:8765/health` in Safari — it should
show `{"ok": true}`. If it doesn't, the tailnet is the problem, not the kernel.

The same endpoint is what the SMS gateway webhook will POST to when you add the
offline channel.

## Moving the edge to a VPS

The Mac sleeps; a VPS doesn’t. Running the edge on an always-on host means a
request from your phone always lands somewhere that can answer it — either by
reaching the Mac over the tailnet, or by saying plainly that the Mac is away and
**nothing was run**. Over SMS that distinction is the whole point: you have no
other way to tell whether the action happened.

Nothing here faces the internet. Your phone reaches the VPS over the tailnet, and
the VPS reaches the Mac over the tailnet.

### What goes where
| | edge (VPS) | node (Mac) |
|---|---|---|
| Role | `AGENT_ROLE=edge` | `AGENT_ROLE=mac` |
| Holds | auth, confirmations, history, dashboard | the capabilities and the model |
| Listens on | `AGENT_HOST`:`AGENT_PORT` (8765) | `MAC_HOST`:`MAC_PORT` (8766) |
| Token it checks | `AGENT_TOKEN`, from your phone | `MAC_TOKEN`, from the edge |

Two separate secrets on purpose: a compromised edge should not also hand over the
credential to this Mac’s apps.

### 1. Re-install the Mac as a node
```bash
export MAC_TOKEN=$(openssl rand -hex 32)    # keep it — the VPS needs the same value
AGENT_ROLE=mac MAC_TOKEN=$MAC_TOKEN ./install_launchagent.sh
```
That drops the front door from the Mac’s LaunchAgent and binds the node to the
tailnet only.

### 2. Install the edge on the VPS
Join the VPS to the same tailnet, clone the repo there, then:
```bash
export AGENT_TOKEN=...                        # the token your Shortcut already sends
export MAC_TOKEN=...                          # the value from step 1
export MAC_URL=http://100.101.102.103:8766    # the Mac’s `tailscale ip -4`
sudo -E ./install_systemd.sh
```
Python 3 and Tailscale are the only requirements — the edge has no Python
dependencies, since only the node ever talks to a model. The script installs a
`coo-edge` systemd unit, keeps the tokens in a root-owned `0600 /etc/coo/edge.env`
rather than in the world-readable unit file, and puts the history DB in
`/var/lib/coo`.

### 3. Point the phone at the VPS
Change the Shortcut’s URL from the Mac’s `100.x` address to the VPS’s. Nothing
else about it changes.

### Checks
```bash
curl -s "http://<vps-tailnet-ip>:8765/health?token=$AGENT_TOKEN"
# {"ok": true, "mac": {"reachable": true, "last_seen": 1757...}}
```
`"reachable": false` while the Mac is awake means the edge can’t get to port 8766
— that’s the tailnet or `MAC_TOKEN`, not Coo. Then close the Mac’s lid and ask
for something: you should get *“Your Mac isn’t reachable right now … Nothing was
run.”* rather than a timeout.

### The caveat worth knowing
The confirmation gate lives on the edge while the node executes on trust, so a
compromised VPS could skip a confirmation. The control is a Tailscale ACL that
lets the edge reach **only** port 8766 on the Mac, and lets nothing else reach the
node at all.

## Security notes
- Binds to `127.0.0.1` by default. Only expose it via Tailscale, never a
  port-forward to the public internet. `AGENT_HOST=tailscale` (and `MAC_HOST`)
  bind to the `100.x` address alone and fail closed if the tailnet is down.
- Always set `AGENT_TOKEN` before exposing it beyond localhost, and a *separate*
  `MAC_TOKEN` once the node is reachable from anywhere but its own loopback.
- The LLM cannot execute arbitrary code — only the capabilities in the registry.
- Sensitive capabilities are held for a confirmation code before they run. With
  the edge on a VPS, scope it to the node’s port with a Tailscale ACL: that is
  what keeps a compromised edge from running a plan unconfirmed.
