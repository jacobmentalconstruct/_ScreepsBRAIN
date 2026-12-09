"""One-room Screeps socket feed for the renderer spike."""
from __future__ import annotations

import asyncio
import json
import secrets
import ssl
import string
import threading
from collections.abc import Callable

from websockets.asyncio.client import connect
import truststore
from token_source import load_token


def inner_messages(frame: str) -> list[str]:
    if frame.startswith("a"):
        return json.loads(frame[1:])
    if frame.startswith("m"):
        return [json.loads(frame[1:])]
    return []


class RoomState:
    def __init__(self) -> None:
        self.objects: dict[str, dict] = {}
        self.fields: dict = {}
        self.initial = False

    def apply(self, update: dict) -> dict:
        if not self.initial:
            self.objects.clear()
            self.initial = True
        for key, value in update.get("objects", {}).items():
            if value is None:
                self.objects.pop(key, None)
            else:
                merge(self.objects.setdefault(key, {"_id": key}), value)
        for key, value in update.items():
            if key != "objects":
                self.fields[key] = value
        return {**self.fields, "objects": list(self.objects.values())}


def merge(target: dict, patch: dict) -> None:
    """Merge nested object changes; lists replace as in the renderer demo."""
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            merge(target[key], value)
        else:
            target[key] = value


def terrain_tiles(encoded: str) -> list[dict]:
    if len(encoded) != 2500:
        raise ValueError("Expected 50x50 encoded Screeps terrain")
    return [{"x": i % 50, "y": i // 50,
             "type": "wall" if int(char) & 1 else "swamp"}
            for i, char in enumerate(encoded) if int(char) & 3]


def _socket_url() -> str:
    session = "".join(secrets.choice(string.ascii_lowercase + "012345") for _ in range(8))
    return f"wss://screeps.com/socket/{secrets.randbelow(9000) + 1000}/{session}/websocket"


async def listen(room: str, shard: str, on_state: Callable[[dict], None],
                 stop: threading.Event) -> None:
    channel = f"room:{shard}/{room}"
    while not stop.is_set():
        state = RoomState()
        try:
            async with connect(_socket_url(), ping_interval=20,
                               ssl=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as ws:
                async for frame in ws:
                    if stop.is_set():
                        break
                    for message in inner_messages(frame):
                        if message.startswith("auth ok "):
                            await ws.send(json.dumps([f"subscribe {channel}"]))
                        elif message == "auth failed":
                            raise RuntimeError("Screeps socket authentication failed")
                        elif message.startswith("["):
                            name, update = json.loads(message)
                            if name == channel and isinstance(update, dict):
                                on_state(state.apply(update))
                    if frame == "o":
                        await ws.send(json.dumps(["auth " + load_token()]))
        except Exception as exc:
            # Never include the server's auth response or token in logs.
            on_state({"_connection_error": type(exc).__name__})
            await asyncio.sleep(3)


def start(room: str, shard: str, on_state: Callable[[dict], None]) -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=lambda: asyncio.run(listen(room, shard, on_state, stop)),
                     daemon=True, name="screeps-room-socket").start()
    return stop
