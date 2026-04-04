from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from flare_uniswap_strategy.models import Bar, PricePoint


class FixedIntervalBarBuilder:
    def __init__(self, interval_s: int) -> None:
        self.interval_s = interval_s
        self.current_bucket: int | None = None
        self.current_bar: Bar | None = None
        self.closed_bars: list[Bar] = []

    def update(self, price: PricePoint) -> Optional[Bar]:
        bucket = int(price.ts.timestamp()) // self.interval_s
        if self.current_bucket is None:
            self.current_bucket = bucket
            self.current_bar = self._new_bar(bucket, price)
            return None

        assert self.current_bar is not None
        if bucket == self.current_bucket:
            self.current_bar.high = max(self.current_bar.high, price.price)
            self.current_bar.low = min(self.current_bar.low, price.price)
            self.current_bar.close = price.price
            return None

        finished_bar = self.current_bar
        self.closed_bars.append(finished_bar)
        self.current_bucket = bucket
        self.current_bar = self._new_bar(bucket, price)
        return finished_bar

    def _new_bar(self, bucket: int, price: PricePoint) -> Bar:
        open_ts = datetime.fromtimestamp(bucket * self.interval_s, tz=timezone.utc)
        close_ts = datetime.fromtimestamp((bucket + 1) * self.interval_s, tz=timezone.utc)
        return Bar(
            open_ts=open_ts,
            close_ts=close_ts,
            open=price.price,
            high=price.price,
            low=price.price,
            close=price.price,
        )

