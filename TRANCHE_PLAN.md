# _ScreepsBRAIN Live Client — Tranche Plan

**Branch:** plan/play-model → main  
**Commit:** 97b0c74 (R5 fault isolation + military energy floor)  
**Game state:** Shard 1, W22S24 (capital RCL4) + W22S25 (satellite), 4-6 active remotes  
**Date:** 2026-12-07  

---

## Plan-Level Definition

### Current State
The sidecar is a REST-only Python toolset: synchronous `httpx` client polling Screeps endpoints at rate-limited intervals (500ms minimum, 360/hr cap on segments, 1440/day on memory). The Tkinter GUI (`player_gui.py`, ~91KB) renders captured snapshots and sends commands via `POST /api/user/console`. World model is reconstructed per-request from REST responses. The protege agent (`player_agent.py`) runs local Ollama inference but operates through the same REST bottleneck. No persistent live connection. No tick-synchronized world state.

### Expected Outcome
A live-streaming Python client that maintains a tick-accurate world model via WebSocket, sends batched commands through the console API (with noratelimit bypass for interactive sessions), renders a custom UI replacing the Steam client for daily operations, and provides structured world state to local inference agents for autonomous protege control.

### Stop Conditions
1. Python process receives and parses per-tick world state from the Screeps WebSocket without REST polling
2. In-game telemetry bus emits colony deltas that the Python client reconstructs into a queryable world model
3. Custom UI renders owned rooms with creep positions, structures, and overlays at ≥1 update/tick
4. Commands issued from the UI execute in-game within 1-2 ticks
5. Protege agent receives structured world state directly from the live model (not REST snapshots)
6. The system runs a full interactive session (≥2 hours) without manual intervention

### Scope & Constraints
- **In scope:** WebSocket client, console telemetry bus (in-game JS), world model, command pipeline, UI shell, noratelimit integration, protege agent adapter
- **Out of scope:** Full RTS micro-control, replay system, multi-shard support, public distribution
- **Constraints:** Python stdlib + httpx + websockets + nicegui (minimize deps). Token security model unchanged (env var only, never logged). Existing REST client preserved as fallback. Must not increase in-game CPU above bucket-safe levels.

---

## T0 — WebSocket Foundation

### Current State
`screeps_api.py` is a synchronous REST-only client. No WebSocket capability. World state requires a full REST round-trip per query. Rate limits cap observation frequency to ~1/sec at best.

### Expected Outcome
An async Python WebSocket client connects to `wss://screeps.com/socket/`, authenticates, subscribes to room streams and the user console channel, and delivers parsed messages to registered callbacks. The existing REST client remains operational alongside it.

### Stop Conditions
- [ ] `ScreepsSocket` class connects, authenticates, and receives heartbeat frames
- [ ] Room subscription (`room:shard1/W22S24`) delivers object diffs to a callback
- [ ] Console subscription (`user:{id}/console`) delivers log lines to a callback
- [ ] Connection auto-reconnects after drop within 10 seconds
- [ ] REST client still works independently (no breaking changes)

### Scope
- **Files:** `tools/screeps_socket.py` (new), `tools/requirements.txt` (add `websockets`)
- **Touch nothing:** `screeps_api.py`, `player_gui.py`, game JS

### Transformation

| Step | From | To | Task |
|------|------|----|------|
| T0.1 | No WebSocket code | SockJS framing parser | Implement SockJS frame decoder (`o`, `h`, `a[...]`) over raw `websockets` async connection |
| T0.2 | Raw frames | Authenticated session | Send auth token after open frame, parse `auth ok {userId}` response, store userId |
| T0.3 | Auth session | Room subscriptions | `subscribe("room:shard1/W22S24")` sends subscribe frame, routes incoming diffs to room callback |
| T0.4 | Room subs | Console subscription | `subscribe("user:{id}/console")` routes console lines to console callback |
| T0.5 | Single connection | Resilient connection | Auto-reconnect loop with exponential backoff, re-subscribe all active channels on reconnect |

---

## T1 — Console Telemetry Bus

### Current State (= T0 outcome)
WebSocket client receives room diffs and console lines. But room subscriptions are limited (server throttles concurrent `room:` subs). The in-game code emits no structured telemetry — only human-readable `console.log` messages from sys.hud, sys.epoch, etc.

### Expected Outcome
The in-game main loop emits a compact JSON delta every tick via `console.log("__STATE__:" + JSON.stringify(delta))`. The Python WebSocket client intercepts these on the console subscription, parses them, and feeds a local world model that covers every room the colony has vision in — not just the one room the socket is subscribed to.

### Stop Conditions
- [ ] In-game `sys.telemetry.js` emits `__STATE__:{...}` every tick with <0.5 CPU
- [ ] Delta contains: tick, rooms (owned + remote vision), creep positions/roles/hp, structures (type/hp/energy), hostiles, sources, construction sites
- [ ] Python `WorldModel` class ingests deltas and maintains current state queryable by room/creep/structure
- [ ] Stale data (>5 ticks without update) is flagged, not silently served
- [ ] sys.telemetry.js is wrapped in try/catch (fault-isolated from main loop)

### Scope
- **Files:** `sys.telemetry.js` (new, in game dir), `main.js` (add telemetry call), `tools/world_model.py` (new), `tools/screeps_socket.py` (add telemetry parser)
- **CPU budget:** <0.5 CPU/tick for telemetry serialization (profile before shipping)
- **Delta, not snapshot:** Only emit changed values vs. last tick to minimize console bandwidth

### Transformation

| Step | From | To | Task |
|------|------|----|------|
| T1.1 | No telemetry module | `sys.telemetry.js` stub | Module that iterates owned rooms + rooms with vision, collects positions/hp/energy into a delta object |
| T1.2 | Full snapshot | Diff-based delta | Track previous tick's state in module-scoped cache, emit only changed fields |
| T1.3 | No model | `WorldModel` class | Python dataclass-based model: `rooms[name].creeps`, `.structures`, `.sources`, `.hostiles`, updated from deltas |
| T1.4 | Raw console lines | Telemetry routing | Socket client splits `__STATE__:` lines to WorldModel, passes others to console display |
| T1.5 | Untested | Profiled and tested | Measure in-game CPU cost, verify model accuracy against REST snapshot for 100 ticks |

---

## T2 — Command Pipeline

### Current State (= T1 outcome)
Live world model in Python, updated per-tick. Commands still go through REST `POST /api/user/console` with rate limits. No batching. No noratelimit support.

### Expected Outcome
Commands are batched per-tick and sent as a single console expression. The noratelimit token bypass is supported for interactive sessions (2-hour windows). An in-game command queue receives and executes batched orders. High-level intents (moveTo, harvest, attack) are sent — not raw API calls.

### Stop Conditions
- [ ] Python `CommandQueue` batches orders and flushes once per tick cycle
- [ ] In-game `global.extOrders` queue receives and dispatches batched commands
- [ ] noratelimit token activation is supported (URL generation + status polling)
- [ ] Command round-trip (issue → execution) completes within 2 ticks under noratelimit
- [ ] Rate-limited fallback still works (batched, 1 flush per 10 seconds)

### Scope
- **Files:** `tools/command_queue.py` (new), `main.js` (add extOrders dispatcher), `tools/screeps_api.py` (add noratelimit helpers)
- **Security:** noratelimit requires human reCAPTCHA click — Python generates the URL, human clicks it in browser/iframe

### Transformation

| Step | From | To | Task |
|------|------|----|------|
| T2.1 | Direct REST per command | `CommandQueue` class | Buffer orders with tick timestamps, flush as single `JSON.stringify(batch)` console expression |
| T2.2 | No in-game receiver | `global.extOrders` dispatcher | In main.js: parse `extOrders` array each tick, dispatch `{op, creep, target, args}` to role handlers |
| T2.3 | Always rate-limited | noratelimit support | Generate `noratelimit?token=` URL, poll `/api/auth/query-token` for remaining time, adjust flush rate |
| T2.4 | Raw commands | Intent vocabulary | Define order schema: `moveTo`, `harvest`, `attack`, `build`, `repair`, `transfer`, `pickup`, `drop`, `recycle`, `idle` |

---

## T3 — UI Shell

### Current State (= T2 outcome)
Live world model + command pipeline in Python. No visual rendering. The Tkinter GUI (`player_gui.py`) is a separate REST-based tool that doesn't use the WebSocket infrastructure.

### Expected Outcome
A NiceGUI-based local web UI renders the 50×50 room grid with creeps, structures, and terrain. Multiple rooms visible via tabs or minimap. HUD panels show epoch, economy, intel, TeamNet status from the live world model. Click-to-command sends intents through the command pipeline. The noratelimit reCAPTCHA can be activated from an embedded iframe.

### Stop Conditions
- [ ] Room grid renders terrain + structures + creeps at ≥1 frame/tick
- [ ] Pan/zoom navigation works across the room
- [ ] HUD panels display: epoch, energy, creep counts, storage, threats, TeamNet
- [ ] Click on creep shows detail panel (role, hp, ttl, cargo, assignment)
- [ ] Click-to-command: select creep → click destination → intent sent
- [ ] noratelimit iframe embedded and functional
- [ ] Runs as a desktop window via NiceGUI's native mode

### Scope
- **Files:** `tools/live_ui.py` (new, NiceGUI app), `tools/ui_renderer.py` (new, Canvas/SVG room drawing), `tools/requirements.txt` (add `nicegui`)
- **Migrate incrementally:** `player_gui.py` Tkinter remains functional, new UI runs alongside
- **No feature parity required:** New UI covers observation + basic commands first; full player_gui feature set migrates later

### Transformation

| Step | From | To | Task |
|------|------|----|------|
| T3.1 | No UI framework | NiceGUI app shell | App window with sidebar (room selector, settings) and main canvas area, connected to WorldModel |
| T3.2 | Empty canvas | Terrain renderer | Draw 50×50 grid from cached terrain data (walls, swamps, plains) using SVG or Canvas element |
| T3.3 | Terrain only | Structure + creep overlay | Render structures (colored by type) and creeps (colored by role) from WorldModel, update per tick |
| T3.4 | Passive view | HUD panels | Sidebar panels: epoch status, energy bars, creep roster, threat alerts, TeamNet partner status |
| T3.5 | View only | Click-to-command | Click handlers: select creep, right-click target → build intent → push to CommandQueue |
| T3.6 | Browser tab | Desktop app | NiceGUI native mode (pywebview), embed noratelimit iframe for token activation |

---

## T4 — Agent Integration

### Current State (= T3 outcome)
Live UI with world model, command pipeline, and visual rendering. Protege agent (`player_agent.py`) still uses REST snapshots and Ollama inference separately.

### Expected Outcome
The protege agent receives structured world state directly from the live WorldModel, reasons over it with local inference, and issues commands through the CommandQueue. The agent's observations and decisions are visible in the UI as an overlay/log panel. Human can override or pause the agent from the UI.

### Stop Conditions
- [ ] `player_agent.py` adapter reads from WorldModel instead of REST
- [ ] Agent issues commands via CommandQueue (same pipeline as UI clicks)
- [ ] Agent activity visible in UI: current goal, last action, reasoning log
- [ ] Human can pause/resume/override agent from UI
- [ ] Agent operates for ≥500 ticks autonomously without crashing or stalling
- [ ] Protege body executes agent commands in-game with observable results

### Scope
- **Files:** `tools/player_agent.py` (modify), `tools/agent_adapter.py` (new, bridges WorldModel → agent context), `tools/live_ui.py` (add agent panel)
- **Inference unchanged:** Still Ollama local models. Structured world state just replaces the REST snapshot as input.

### Transformation

| Step | From | To | Task |
|------|------|----|------|
| T4.1 | REST snapshot input | WorldModel adapter | `AgentAdapter` class extracts agent-relevant context (visible room, nearby entities, cargo, hp) from WorldModel |
| T4.2 | REST command output | CommandQueue output | Agent decisions emit intents to CommandQueue instead of `POST /api/user/console` directly |
| T4.3 | Invisible agent | UI agent panel | NiceGUI panel showing agent state: goal, last observation summary, last action, reasoning excerpt |
| T4.4 | Uncontrolled | Human override | UI buttons: pause agent, resume, force-idle, set waypoint, set priority target |

---

## T5 — Consolidation

### Current State (= T4 outcome)
Full live client: WebSocket world model, console telemetry bus, command pipeline, custom UI, agent integration. Running alongside old REST tools.

### Expected Outcome
System is documented, tested, and stable for daily use. Old REST-only paths are preserved as fallback but no longer primary. The sidecar README reflects the new architecture. Performance is profiled and within budget (in-game CPU, Python memory, network).

### Stop Conditions
- [ ] README updated with new architecture diagram and quickstart
- [ ] In-game telemetry CPU measured at <0.5/tick across 1000 ticks
- [ ] Python memory stable (no unbounded growth) across 2-hour session
- [ ] WebSocket reconnects cleanly after network interruption
- [ ] All existing tests pass; new integration tests cover socket → model → command round-trip
- [ ] One complete 2-hour interactive session documented (noratelimit active, agent running, UI responsive)

### Scope
- **Files:** `README.md` (rewrite), test files (new integration tests), profiling notes
- **No new features:** This tranche is verification, documentation, cleanup

### Transformation

| Step | From | To | Task |
|------|------|----|------|
| T5.1 | Undocumented new code | Architecture docs | Update README with new component diagram, dependency list, launch instructions |
| T5.2 | Untested integration | Integration tests | Test: socket connect → telemetry parse → model update → command issue → in-game execution |
| T5.3 | Unmeasured performance | Profiled baseline | Record CPU/tick, Python RSS, message latency, command round-trip over 1000-tick sample |
| T5.4 | Dual systems | Clean migration path | Document which old tools are superseded, which remain as fallback, deprecation timeline |

---

## Dependency Graph

```
T0 (WebSocket) ──→ T1 (Telemetry Bus) ──→ T2 (Commands) ──→ T3 (UI) ──→ T4 (Agent) ──→ T5 (Consolidation)
                                                                │
                                                                └──→ T4 can start T4.1-T4.2 after T2
```

T0-T2 are the infrastructure spine. T3 and T4 can partially overlap (agent adapter doesn't need UI). T5 is strictly last.

## Estimated Effort

| Tranche | Key Deliverable | Complexity |
|---------|----------------|------------|
| T0 | `screeps_socket.py` | Medium — SockJS framing is underdocumented |
| T1 | `sys.telemetry.js` + `world_model.py` | Medium — delta encoding needs care for CPU |
| T2 | `command_queue.py` + `extOrders` | Low-Medium — mostly plumbing |
| T3 | `live_ui.py` | High — largest surface area, most iteration |
| T4 | Agent adapter | Medium — bridging existing agent to new pipes |
| T5 | Docs + tests + profiling | Low — verification, not creation |
