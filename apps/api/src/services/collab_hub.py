"""In-process WebSocket room hub with ephemeral presence + TTL cleanup."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from config import get_settings
from fastapi import WebSocket


@dataclass
class PeerConnection:
    room: tuple[str, str, str]
    connection_id: str
    websocket: WebSocket
    user_id: str
    display_name: str
    role: str
    cursor: dict[str, float] | None = None
    typing: bool = False
    focus_node_id: str | None = None
    last_seen: float = field(default_factory=time.monotonic)
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    message_times: deque[float] = field(default_factory=deque)
    presence_times: deque[float] = field(default_factory=deque)

    def payload(self) -> dict[str, Any]:
        return {
            "connectionId": self.connection_id,
            "userId": self.user_id,
            "displayName": self.display_name,
            "role": self.role,
            "cursor": self.cursor,
            "typing": self.typing,
            "focusNodeId": self.focus_node_id,
        }


class RoomFullError(Exception):
    pass


class CollabHub:
    def __init__(self) -> None:
        self._rooms: dict[tuple[str, str, str], dict[str, PeerConnection]] = {}

    def add_connection(
        self,
        room: tuple[str, str, str],
        *,
        websocket: WebSocket,
        user_id: str,
        display_name: str,
        role: str,
    ) -> PeerConnection:
        settings = get_settings()
        connections = self._rooms.setdefault(room, {})
        if len(connections) >= settings.COLLAB_MAX_CONNECTIONS_PER_ROOM:
            raise RoomFullError("Collaboration room is full")
        connection = PeerConnection(
            room=room,
            connection_id=f"cn_{uuid.uuid4().hex[:16]}",
            websocket=websocket,
            user_id=user_id,
            display_name=display_name,
            role=role,
        )
        connections[connection.connection_id] = connection
        return connection

    def get_connection(self, room: tuple[str, str, str], connection_id: str) -> PeerConnection | None:
        return self._rooms.get(room, {}).get(connection_id)

    def peers(self, room: tuple[str, str, str], *, exclude: str | None = None) -> list[PeerConnection]:
        return [
            peer
            for connection_id, peer in self._rooms.get(room, {}).items()
            if connection_id != exclude
        ]

    async def send(self, connection: PeerConnection, payload: dict[str, Any]) -> bool:
        try:
            async with connection.send_lock:
                await connection.websocket.send_json(payload)
            return True
        except Exception:
            return False

    async def broadcast(
        self,
        room: tuple[str, str, str],
        payload: dict[str, Any],
        *,
        exclude: str | None = None,
    ) -> None:
        targets = [peer for peer in self.peers(room, exclude=exclude)]
        if not targets:
            return
        await asyncio.gather(
            *(self.send(peer, payload) for peer in targets),
            return_exceptions=True,
        )

    async def remove_connection(self, connection: PeerConnection) -> None:
        connections = self._rooms.get(connection.room)
        if not connections:
            return
        if connections.pop(connection.connection_id, None) is None:
            return
        if not connections:
            self._rooms.pop(connection.room, None)
        await self.broadcast(
            connection.room,
            {
                "type": "presence",
                "event": "leave",
                "peer": connection.payload(),
            },
        )

    async def sweep(
        self,
        room: tuple[str, str, str],
        *,
        now: float | None = None,
        ttl: float | None = None,
    ) -> list[PeerConnection]:
        current = time.monotonic() if now is None else now
        lifetime = get_settings().COLLAB_PRESENCE_TTL_SECONDS if ttl is None else ttl
        connections = self._rooms.get(room)
        if not connections:
            return []
        expired = [
            peer
            for peer in list(connections.values())
            if current - peer.last_seen > lifetime
        ]
        for peer in expired:
            connections.pop(peer.connection_id, None)
        if not connections:
            self._rooms.pop(room, None)
        for peer in expired:
            await self.broadcast(
                room,
                {"type": "presence", "event": "leave", "peer": peer.payload()},
            )
        return expired

    def room_size(self, room: tuple[str, str, str]) -> int:
        return len(self._rooms.get(room, {}))

    def reset(self) -> None:
        self._rooms.clear()


collab_hub = CollabHub()
