"""Gọi API ngoài có thử lại: giãn cách tăng dần, tôn trọng ``Retry-After`` khi gặp 429."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence

import httpx

log = logging.getLogger(__name__)

Sleep = Callable[[float], Awaitable[None]]
RETRY_STATUS = frozenset({429, 500, 502, 503, 504})


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _retry_after(resp: httpx.Response, fallback: float) -> float:
    value = resp.headers.get("Retry-After")
    try:
        return max(float(value), 0.0) if value is not None else fallback
    except ValueError:
        return fallback


async def get_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    delays: Sequence[float],
    headers: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    sleep: Sleep = asyncio.sleep,
) -> httpx.Response:
    """GET có thử lại; trả về response 2xx hoặc 304, ngược lại ném ``ApiError``.

    Số lần thử tối đa = ``len(delays) + 1``.
    """
    last_error = ""
    for attempt in range(len(delays) + 1):
        try:
            resp = await client.get(url, headers=headers, params=params)
        except httpx.TransportError as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            status = None
        else:
            if resp.status_code < 300 or resp.status_code == 304:
                return resp
            if resp.status_code not in RETRY_STATUS:
                raise ApiError(f"HTTP {resp.status_code} cho {url}", resp.status_code)
            last_error = f"HTTP {resp.status_code}"
            status = resp.status_code
        if attempt == len(delays):
            break
        wait = delays[attempt]
        if status == 429:
            wait = _retry_after(resp, wait)
        log.warning(
            "api_retry", extra={"url": url, "attempt": attempt + 1, "wait_s": wait, "error": last_error}
        )
        await sleep(wait)
    raise ApiError(f"Gọi {url} thất bại: {last_error}")
