"""Cooperative cancellation signal, shared between use case and adapters."""

import threading

from .errors import DomainError, ErrorCode


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout: float) -> bool:
        """Waits until cancellation; returns True if cancelled."""
        return self._event.wait(timeout)

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise DomainError(ErrorCode.CANCELLED)
