"""Queue messages, and the Service Bus sender."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

from .scope import Scope


@dataclass(frozen=True)
class ScaleUpMessage:
    runner_config: str
    job_id: int
    owner: str
    repo: str
    queued_at: float
    # Times a runner was launched for this job while the job stayed queued.
    launches: int = 0
    # Times the message was put back because there was no capacity.
    deferrals: int = 0

    @property
    def repository(self) -> Scope:
        return Scope(self.owner, self.repo)

    @property
    def message_id(self) -> str:
        return f"{self.runner_config}:{self.job_id}:{self.launches}:{self.deferrals}"

    def deferred(self) -> ScaleUpMessage:
        return replace(self, deferrals=self.deferrals + 1)

    def launched(self) -> ScaleUpMessage:
        return replace(self, launches=self.launches + 1)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, body: str | bytes) -> ScaleUpMessage:
        return cls(**json.loads(body))


@dataclass(frozen=True)
class TerminateMessage:
    vm_name: str
    owner: str
    repo: str

    @property
    def message_id(self) -> str:
        return self.vm_name

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, body: str | bytes) -> TerminateMessage:
        return cls(**json.loads(body))


class Queue(Protocol):
    def scale_up(self, message: ScaleUpMessage, delay_seconds: float = 0) -> None: ...

    def terminate(self, message: TerminateMessage, delay_seconds: float = 0) -> None: ...


class ServiceBusQueue:
    def __init__(
        self,
        client_factory: Callable[[], object],
        scale_up_queue: str,
        terminate_queue: str,
    ) -> None:
        self._client_factory = client_factory
        self._scale_up_queue = scale_up_queue
        self._terminate_queue = terminate_queue

    def scale_up(self, message: ScaleUpMessage, delay_seconds: float = 0) -> None:
        # One session per runner configuration: Service Bus hands a session to
        # one consumer at a time, so the maximum count can't be raced.
        self._send(self._scale_up_queue, message, delay_seconds, session_id=message.runner_config)

    def terminate(self, message: TerminateMessage, delay_seconds: float = 0) -> None:
        self._send(self._terminate_queue, message, delay_seconds)

    def _send(
        self,
        queue: str,
        message: ScaleUpMessage | TerminateMessage,
        delay_seconds: float,
        session_id: str | None = None,
    ) -> None:
        from azure.servicebus import ServiceBusMessage

        scheduled = None
        if delay_seconds > 0:
            scheduled = datetime.fromtimestamp(time.time(), UTC) + timedelta(seconds=delay_seconds)
        with self._client_factory() as client, client.get_queue_sender(queue) as sender:
            sender.send_messages(
                ServiceBusMessage(
                    message.to_json(),
                    message_id=message.message_id,
                    session_id=session_id,
                    scheduled_enqueue_time_utc=scheduled,
                    content_type="application/json",
                )
            )
