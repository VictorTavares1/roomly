import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """Limita quantos pedidos cada utilizador pode fazer numa janela de tempo.

    Os endpoints correm em várias threads, por isso "contar e registar" acontece com um lock:
    sem ele, pedidos simultâneos viam o mesmo lugar livre e passavam todos.
    Fica em memória: conta só os pedidos deste processo. Com vários processos da API, cada um
    teria a sua contagem (o limite real seria o valor vezes o número de processos).
    """

    def __init__(self, max_events: int, window_seconds: float, clock=time.monotonic) -> None:
        self.max_events = max_events
        self.window = window_seconds
        self.clock = clock
        self.events: dict[int, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: int) -> bool:
        with self._lock:
            now = self.clock()
            recent = self.events[key]
            while recent and now - recent[0] >= self.window:
                recent.popleft()
            if len(recent) >= self.max_events:
                return False
            recent.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self.events.clear()
