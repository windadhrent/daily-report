"""簡單的行程內 TTL 快取，取代原本 Streamlit 版本裡的 st.cache_data。

單一後端行程使用，不需要 Redis。行為刻意對齊舊程式的快取分層：
指數 15 分鐘、法人/族群/FB/8zz 1 小時、財經新聞 30 分鐘。
"""
from __future__ import annotations

import functools
import threading
import time
from typing import Any, Callable


class TTLCache:
    def __init__(self) -> None:
        self._store: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get_or_set(self, key: Any, ttl: int, factory: Callable[[], Any]) -> Any:
        now = time.time()
        with self._lock:
            entry = self._store.get(key)
            if entry is not None and now - entry[0] < ttl:
                return entry[1]
        value = factory()
        with self._lock:
            self._store[key] = (now, value)
        return value

    def invalidate(self, key: Any) -> None:
        with self._lock:
            self._store.pop(key, None)

    def clear_prefix(self, prefix: str) -> None:
        """清掉某個函式（不分參數）的全部快取，給手動重新整理用。"""
        with self._lock:
            for key in list(self._store.keys()):
                if isinstance(key, tuple) and key and key[0] == prefix:
                    del self._store[key]

    def clear_all(self) -> None:
        with self._lock:
            self._store.clear()

    def latest_timestamp(self, prefix: str) -> float | None:
        """給設定頁 /settings/overview 用：某個函式（不分參數）最近一次被快取
        的時間，當作「資料新鮮度」的依據，不用另外維護一份時間戳記錄。"""
        with self._lock:
            matches = [ts for key, (ts, _) in self._store.items()
                       if isinstance(key, tuple) and key and key[0] == prefix]
        return max(matches) if matches else None


cache = TTLCache()


def cached(ttl: int):
    """裝飾器版本：@cached(ttl=900)，等同原本的 @st.cache_data(ttl=900)。"""

    def decorator(fn: Callable) -> Callable:
        prefix = f"{fn.__module__}.{fn.__qualname__}"

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = (prefix, args, tuple(sorted(kwargs.items())))
            return cache.get_or_set(key, ttl, lambda: fn(*args, **kwargs))

        wrapper.cache_prefix = prefix  # 讓呼叫端可以用 cache.clear_prefix(fn.cache_prefix) 強制重抓
        return wrapper

    return decorator
