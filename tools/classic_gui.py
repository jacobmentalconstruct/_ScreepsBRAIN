"""Classic Screeps World shell around the one-room renderer."""
from __future__ import annotations

import json
import queue
import threading
import tkinter as tk
from pathlib import Path

from tkwry import WebView

import live_room
import player_cli


class ClassicGUI:
    def __init__(self, root: tk.Tk, room: str, shard: str):
        self.root = root
        self.room = room
        self.shard = shard
        self.inbox: queue.Queue = queue.Queue()
        self.terrain: list[dict] | None = None
        self.latest: dict | None = None
        self.sent_terrain = False
        self.stop = None

        root.title(f"Screeps: World — {shard} / {room}")
        root.geometry("1440x900")
        root.minsize(850, 560)
        root.configure(bg="#111418")
        host = tk.Frame(root, bg="#111418")
        host.pack(fill="both", expand=True)
        self.web = WebView(
            host, app=Path(__file__).parent / "room_renderer" / "classic.html",
            user_data_dir=Path(__file__).parent.parent / "data" / "classic_profile",
            csp=False, on_ipc=self._on_ipc,
        )
        self.web.when_failed(lambda exc: self._notice("Renderer embed failed"))
        root.protocol("WM_DELETE_WINDOW", self.close)
        if room:
            self._connect(room)
        root.after(150, self._poll)

    def _on_ipc(self, text: str) -> None:
        try:
            message = json.loads(text)
        except json.JSONDecodeError:
            return
        if message.get("type") == "room":
            name = message.get("name", "")
            if isinstance(name, str) and name and name != self.room:
                self.room = name
                self.root.title(f"Screeps: World — {self.shard} / {name}")
                self._connect(name)

    def _connect(self, room: str) -> None:
        if self.stop:
            self.stop.set()
        self.latest = None
        self.terrain = None
        self.sent_terrain = False
        self.stop = live_room.start(room, self.shard,
                                    lambda state, name=room: self.inbox.put((name, state)))
        threading.Thread(target=self._fetch_terrain, args=(room,), daemon=True).start()

    def _fetch_terrain(self, room: str) -> None:
        try:
            client = player_cli.make_client(self.shard)
            encoded = player_cli.terrain(room, client=client)
            tiles = live_room.terrain_tiles(encoded)
            self.inbox.put((room, {"_terrain": tiles}))
        except Exception as exc:
            self.inbox.put((room, {"_connection_error": type(exc).__name__}))

    def _notice(self, message: str) -> None:
        if self.web.ready:
            self.web.eval_js(f"window.classicNotice?.({json.dumps(message)})")

    def _poll(self) -> None:
        try:
            while True:
                name, message = self.inbox.get_nowait()
                if name != self.room:
                    continue
                if "_terrain" in message:
                    self.terrain = message["_terrain"]
                elif "_connection_error" in message:
                    self._notice("Room connection: " + message["_connection_error"])
                else:
                    self.latest = message
        except queue.Empty:
            pass
        if self.web.ready and self.latest and self.terrain is not None:
            terrain = None if self.sent_terrain else self.terrain
            payload = json.dumps([self.room, self.shard, terrain, self.latest], separators=(",", ":"))
            self.web.eval_js(f"window.applyClassicRoom?.(...{payload})")
            self.sent_terrain = True
            self.latest = None
        self.root.after(150, self._poll)

    def close(self) -> None:
        if self.stop:
            self.stop.set()
        self.root.destroy()
