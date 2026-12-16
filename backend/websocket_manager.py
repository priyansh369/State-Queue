from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket

import models

# Fields that identify a patient or describe their health. Only staff who need
# them get them; everyone else (public waiting screen, patients) gets the event
# without these so they still know when to refresh.
PRIVATE_FIELDS = ("name", "age", "gender", "contact_number", "symptoms")


@dataclass
class Viewer:
    user_id: int | None = None
    role: str | None = None

    def can_see_details(self, data: dict[str, Any]) -> bool:
        if self.role in (models.UserRoleEnum.RECEPTIONIST, models.UserRoleEnum.ADMIN):
            return True
        if self.role == models.UserRoleEnum.DOCTOR and self.user_id is not None:
            return self.user_id in (data.get("doctor_id"), data.get("previous_doctor_id"))
        return False


def _redact(message: dict[str, Any]) -> dict[str, Any]:
    data = message.get("data")
    if not isinstance(data, dict):
        return message
    return {**message, "data": {k: v for k, v in data.items() if k not in PRIVATE_FIELDS}}


class ConnectionManager:
    def __init__(self) -> None:
        self._active: dict[WebSocket, Viewer] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._active[websocket] = Viewer()

    async def identify(self, websocket: WebSocket, *, user_id: int | None, role: str | None) -> None:
        async with self._lock:
            if websocket in self._active:
                self._active[websocket] = Viewer(user_id=user_id, role=role)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._active.pop(websocket, None)

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            sockets = list(self._active.items())

        if not sockets:
            return

        data = message.get("data") if isinstance(message.get("data"), dict) else {}
        redacted = _redact(message)
        dead: list[WebSocket] = []
        for ws, viewer in sockets:
            try:
                await ws.send_json(message if viewer.can_see_details(data) else redacted)
            except Exception:
                dead.append(ws)

        if dead:
            async with self._lock:
                for ws in dead:
                    self._active.pop(ws, None)


manager = ConnectionManager()
