# _ScreepsBRAIN

Sidecar app for a Screeps bot — Python control surface, test suite, and tooling. Installs as `.ScreepsBRAIN/` inside the Screeps game scripts folder. The live `.js` game scripts live in the parent game folder; this repo manages everything around them.

## Architecture

```
tools/
  player_gui.py         Tkinter control surface (stdlib + httpx)
  player_cli.py         CLI front-end for player/protege bodies
  player_agent.py       Ollama-driven autonomous protege loop
  screeps_api.py        Rate-limited Screeps REST client
  screeps_capture.py    Room-state capture (requires .mapper venv)
  screeps_entities.py   Entity model for captured room data
  protege_knowledge.py  Knowledge base for the protege body
  room_discovery.py     Room visibility scanner
  token_source.py       API token loader (env var or capture_config.bat)
  capture.bat           Windows launcher for screeps_capture.py

test/
  acceptance.js         Node.js acceptance suite for game logic

archive/                JS snapshots (gitignored) — rolling local backup
data/                   App state: settings, cache, window pos (gitignored)
.mapper/                Capture venv (gitignored)
```

## Quick start

### Live room renderer spike (Windows)

The existing Tkinter player GUI now has a right-hand panel using the official
Screeps renderer. Install `tools/requirements.txt`, then launch
`python tools/player_gui.py W22S24 --shard shard1` (or choose another room and
shard). The GUI reads the existing token source, fetches terrain once, and
subscribes to that room over the Screeps WebSocket. The panel shows the official
sample until live room data arrives. Drag the divider to resize the room view;
the room fits the panel until you pan or zoom it. Drag inside the view to pan
and use the mouse wheel to zoom.
WebView2 is required on Windows. The page has no access to the token.

This is a room-viewing spike; live room interaction remains in the existing
Tkinter controls.

### 1. Install as a sidecar

Clone this repository as `.ScreepsBRAIN` inside your Screeps game scripts folder:

```powershell
cd "$env:LOCALAPPDATA\Screeps\scripts\screeps.com\default"
git clone https://github.com/jacobmentalconstruct/_ScreepsBRAIN .ScreepsBRAIN
```

The live `.js` game scripts stay in the parent game folder. This repo does not contain or deploy them — it manages the tooling that operates on them.

### 2. Launch the control surface

```powershell
python tools/player_gui.py
```

Use `help()` in the Screeps console for the full in-game command reference.

## Tool setup

The player tools (`player_gui.py`, `player_cli.py`, `player_agent.py`) need one dependency (`httpx`). Create a venv in the sidecar root:

```powershell
cd .ScreepsBRAIN
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r tools/requirements.txt
```

`player_gui.py` can also run with any Python that has `httpx` on the path — no activation required if it's already installed.

The capture pipeline (`screeps_capture.py`) has heavier dependencies and uses a separate venv managed by `.mapper\setup_env.bat`. See `.mapper\` for setup instructions.

Copy and edit the credentials template:

```
copy tools\capture_config.bat.example tools\capture_config.bat
```

Edit `capture_config.bat` and set `SCREEPS_TOKEN` to your API token (Account → API Access Tokens in the Screeps settings). This file is gitignored and never committed.

Alternatively, set the environment variable before running any tool:

```powershell
$env:SCREEPS_TOKEN = 'your-token-here'
```

### Running the tests

```powershell
# Node acceptance suite (game logic)
$env:NODE_PATH = "."
node test/acceptance.js

# Python tool tests
python -m pytest tools/test_*.py -v
```

