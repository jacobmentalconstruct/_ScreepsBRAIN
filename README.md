# _ScreepsBRAIN

Autonomous Screeps bot for Shard 1. Modular architecture with append-only epoch progression, ally life-support, multi-room remote mining, and a browser-side Web Audio synth. Includes a Python control surface for direct body operation from outside the game.

## Architecture

```
main.js                 Game loop: housekeeping → epoch → spawn → tower → intel → roles → audio
  sys.memory.js         Purge stale creep memory
  sys.epoch.js          Progression ladder (E1–E4) + emergency overlays (O0 wipe, O1 siege)
  sys.spawner.js        Reads epoch roles, spawns in priority order with fallback bodies
  sys.tower.js          Tower defense (CLAIM > healers > closest), ally healing, Safe Mode
  sys.intel.js          Per-tick state snapshot to Memory.intel + rolling history
  sys.hud.js            In-game visual HUD overlay
  sys.roads.js          Automatic road construction along traffic paths
  sys.teamnet.js        Ally inter-room communication (Memory segments)
  sys.audio.js          Web Audio synth driver (logUnsafe injection)
  audio.bank.js         Declarative sound patch table

config.js               Ally whitelist, independent role set, bootstrap body
lib.logistics.js        Shared: working-state toggle, energy acquisition, spawn-safe withdrawals
lib.playerBody.js       Body templates and spawn helpers for the player primitive

role.miner.js           Stationary drop-miner, one per source
role.hauler.js          Collects from containers/drops, fills spawn/extensions/towers/controller
role.builder.js         Builds by epoch priority, falls back to upgrading
role.repairer.js        Repairs decay (core > containers/roads > ramparts), falls back to building
role.upgrader.js        Controller upgrader
role.helper.js          Ally room support: harvest, fill spawn, repair, ranged attack, heal
role.harvester.js       Pioneer role for total wipe recovery
role.player.js          Individually controlled creep body — driven from console or tools/
role.protege.js         Second independent body — driven from tools/player_cli.py --target protege
role.raider.js          Auto-respawning attack body for Memory.raidTarget
role.claimer.js         Controller claimer
role.settler.js         Colony bootstrap: builds and fills spawn in target room
role.rminer.js          Remote stationary miner
role.rhauler.js         Remote hauler (target room → home)
role.rmaintain.js       Cheap upgrader keeping a remote controller from downgrading
```

## Quick start

### 1. Install as a sidecar

Clone this repository as `.ScreepsBRAIN` inside your Screeps game scripts folder:

```powershell
cd "$env:LOCALAPPDATA\Screeps\scripts\screeps.com\default"
git clone https://github.com/jacobmentalconstruct/_ScreepsBRAIN .ScreepsBRAIN
```

Then copy the bot's `.js` files to the game folder (the parent):

```powershell
Copy-Item .ScreepsBRAIN\*.js .
```

The Screeps desktop client syncs that folder to the server automatically. After copying, open the client and push. Re-run the `Copy-Item` line after each `git pull` to update the live scripts.

> A one-click Deploy button (via the Python GUI) is planned but not yet shipped. For now the copy step above is the deploy.

### 2. Set your home room (optional)

The bot resolves its home room from the first owned spawn. To pin it explicitly, run once in the Screeps console:

```javascript
Memory.homeRoom = 'W12S34'   // your room name
```

### 3. Set allies

Ally names are stored in `Memory.allies` (not in code, so they never reach GitHub):

```javascript
Memory.allies = ['AllyOne', 'AllyTwo']
```

Tower heals and helper roles respect this list automatically.

## Epoch system

The bot advances through ordered epochs based on RCL and energy capacity. Each epoch defines role quotas, body compositions, and policy flags.

| Epoch | Trigger | Key policy |
|---|---|---|
| E1_RCL2_BOOTSTRAP | Always (default) | Direct harvest allowed, build extensions first |
| E2_RCL2_SCALED | RCL 2 + 550 cap | Bigger bodies, rampart target 50 k |
| E3_RCL3_FORTIFY | RCL 3 | Tower first in build priority, rampart 150 k |
| E4_RCL3_ACTIVE | RCL 3 + tower built | Full defense, rampart 300 k |

**Overlays:**
- **O0_WIPE_RECOVERY** — Triggers on total wipe (0 creeps). Minimal roster: 1 miner + 1 hauler.
- **O1_SIEGE_ALERT** — Armed hostiles detected. Disables helper, boosts rampart target.
- **Downgrade critical** — `ticksToDowngrade < 4000`: bumps upgrader target by 1.

## Console commands

```
help()                        Full command reference
intel()                       Current game state snapshot
epochStatus()                 Current epoch + policy
sfx()                         Toggle audio on/off
vol(0.05)                     Set master volume (0–0.2)

raid("W11S22")                Start raiding — auto-respawns raiders
raid("W11S22", 3)             Custom quota
raid()                        Stop raiding

claim("W11S22")               Start claiming
claim()                       Stop claiming

remote("W11S21")              Add remote room (1 miner, 2 haulers)
remote("W11S21", 2, 4)        Custom counts
remote("W11S21", 0)           Remove that remote room
remote()                      Stop all remote mining

maintain("W11S22")            Maintain a claimed room (prevent downgrade)
maintain()                    Stop

settle("W11S22")              Bootstrap a new colony
settle("W11S22", 2)           Custom settler quota
settle()                      Stop

opsStatus()                   Show all active ops
```

## Player and protege bodies

`role.player` and `role.protege` are individually controlled creeps. Drive them from the console (`pGoto`, `pSurvey`, etc.) or from Python:

```bash
python tools/player_cli.py --help
python tools/player_gui.py          # Tkinter GUI
```

## Python tools

| File | Purpose |
|---|---|
| `screeps_api.py` | Rate-limited Screeps REST client |
| `screeps_capture.py` | Room-state capture (requires `.mapper` venv) |
| `screeps_entities.py` | Entity model for captured room data |
| `player_agent.py` | Programmatic player body control |
| `player_cli.py` | CLI front-end for player/protege |
| `player_gui.py` | Tkinter GUI front-end (stdlib only) |
| `protege_knowledge.py` | Knowledge base for the protege body |
| `room_discovery.py` | Room visibility scanner |
| `token_source.py` | API token loader (env var or capture_config.bat) |
| `capture.bat` | Windows launcher for screeps_capture.py |

### Tool setup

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

## Intel system

`sys.intel.js` writes a snapshot to `Memory.intel` every tick and samples to `Memory.intelLog` every 10 ticks (rolling buffer of 50). Any agent reading a Memory dump gets full game state context.

Fields: tick, RCL, progress, ticksToDowngrade, safeMode, epoch, energy, creep counts by role, threat info, ally room visibility and status, combat events.

## Audio

Browser-side Web Audio synth injected via `console.logUnsafe`. Gentle ambient retro palette:

- **harvest** — sine glide, A3 to D4  
- **build** — sine double-tap, E4-G4 resolve to B4-C5  
- **upgrade** — sine arpeggio, A4-C5-E5-G5 bloom  
- **spawn** — sine fanfare, C4-G4-C5  
- **alert** — sawtooth brass, F3-B2 tritone drop  

Config is cached per-tick to avoid redundant `logUnsafe` bandwidth.
