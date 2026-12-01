import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """Limita quantos pedidos cada utilizador pode fazer numa janela de tempo (em memória)."""

    def __init__(self, max_events: int, window_seconds: float, clock=time.monotonic) -> None:
        self.max_events = max_events
        self.window = window_seconds
        self.clock = clock
        self.events: dict[int, deque[float]] = defaultdict(deque)

    def allow(self, key: int) -> bool:
        now = self.clock()
        recent = self.events[key]
        while recent and now - recent[0] >= self.window:
            recent.popleft()
        if len(recent) >= self.max_events:
            return False
        recent.append(now)
        return True

    def reset(self) -> None:
        self.events.clear()
