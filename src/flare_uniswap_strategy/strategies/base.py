from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

from flare_uniswap_strategy.models import Bar, RuntimeState, Signal


class Strategy(ABC):
    @abstractmethod
    def on_bar(self, bar: Bar, prior_bars: Sequence[Bar], state: RuntimeState) -> Signal:
        raise NotImplementedError

