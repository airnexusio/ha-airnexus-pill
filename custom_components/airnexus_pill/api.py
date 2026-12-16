"""Small async client for the Pill's local HTTP API (port 1880, no auth)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from .const import DEFAULT_PORT


class PillError(Exception):
    """The Pill could not be reached or answered with an error."""


class PillHTTPError(PillError):
    """The Pill answered and refused the request (not retried)."""


class PillClient:
    """Talks to one Pill."""

    def __init__(self, session: aiohttp.ClientSession, host: str, port: int = DEFAULT_PORT) -> None:
        self._session = session
        self.host = host
        self.port = port
        # One request at a time: the Pill serves at most 5 sockets, shared with the app and the cloud.
        self._lock = asyncio.Lock()

    @property
    def base(self) -> str:
        return f"http://{self.host}:{self.port}"

    async def _req(self, method: str, path: str, body: dict | None = None, timeout: float = 8) -> Any:
        """One request, retried once. Every call closes its socket so none goes stale on the Pill."""
        last: Exception | None = None
        async with self._lock:
            for attempt in range(2):
                if attempt:
                    await asyncio.sleep(1)
                try:
                    return await self._once(method, path, body, timeout)
                except PillHTTPError:
                    raise
                except PillError as e:
                    last = e
        raise last  # type: ignore[misc]

    async def _once(self, method: str, path: str, body: dict | None, timeout: float) -> Any:
        try:
            async with asyncio.timeout(timeout):
                async with self._session.request(
                    method, self.base + path, json=body, headers={"Connection": "close"}
                ) as r:
                    text = await r.text()
                    if r.status >= 400:
                        raise PillHTTPError(f"{path}: HTTP {r.status} {text[:120]}")
                    if not text:
                        return {}
                    try:
                        return json.loads(text)
                    except ValueError as e:
                        raise PillError(f"{path}: bad JSON") from e
        except (aiohttp.ClientError, TimeoutError) as e:
            raise PillError(f"{path}: {e!r}") from e

    async def identify(self) -> dict:
        return await self._req("GET", "/airnexus/identify", timeout=6)

    async def status(self) -> dict:
        return await self._req("GET", "/api/status")

    async def config(self) -> dict:
        return await self._req("GET", "/api/config")

    async def set(self, **fields: Any) -> None:
        await self._req("POST", "/api/set", fields)

    async def set_config(self, fields: dict) -> dict:
        return await self._req("POST", "/api/config", fields)

    async def remote_temp(self, temp: float | None) -> None:
        await self._req("POST", "/api/remote_temp", {"temp": temp})
