"""In-process event broker for live agent status (server-sent events).

Every event is produced by the runner at the moment the corresponding backend step changes state, so what the
UI displays is the real execution. Events are kept in memory per run (replayable), and the durable state lives
in the agent_runs / agent_steps tables.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Any


class _Channel:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.done = False
        self.cond = asyncio.Condition()
        self.created = time.time()


class EventBroker:
    def __init__(self, keep: int = 200) -> None:
        self._channels: dict[str, _Channel] = {}
        self._keep = keep

    def open(self, run_id: str) -> None:
        self._channels[run_id] = _Channel()
        if len(self._channels) > self._keep:
            for old in sorted(self._channels, key=lambda k: self._channels[k].created)[: len(self._channels) - self._keep]:
                if self._channels[old].done:
                    del self._channels[old]

    def has(self, run_id: str) -> bool:
        return run_id in self._channels

    async def publish(self, run_id: str, event: dict[str, Any], *, final: bool = False) -> None:
        channel = self._channels.get(run_id)
        if channel is None:
            return
        event = {**event, "ts": time.time(), "seq": len(channel.events)}
        async with channel.cond:
            channel.events.append(event)
            if final:
                channel.done = True
            channel.cond.notify_all()

    async def stream(self, run_id: str, heartbeat_s: float = 15.0) -> AsyncIterator[str]:
        channel = self._channels.get(run_id)
        if channel is None:
            return
        index = 0
        while True:
            async with channel.cond:
                if index >= len(channel.events) and not channel.done:
                    try:
                        await asyncio.wait_for(channel.cond.wait(), timeout=heartbeat_s)
                    except asyncio.TimeoutError:
                        pass
                pending = channel.events[index:]
                done = channel.done
            if not pending:
                yield ": keep-alive\n\n"
            for event in pending:
                yield f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
            index += len(pending)
            if done and index >= len(channel.events):
                return


broker = EventBroker()
