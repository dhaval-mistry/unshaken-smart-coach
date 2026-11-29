"""Replaceable provider boundary with explicit retention rights and bounded I/O."""

import asyncio
from dataclasses import dataclass
import json
import os
from typing import Protocol
from urllib.parse import quote

import httpx


class ProviderUnavailable(Exception):
    """An adapter could not return validated data inside its request budget."""


class RetentionNotPermitted(Exception):
    """The configured provider's reference and snapshot rights are not cleared."""


@dataclass(frozen=True)
class ProviderReference:
    """The only provider-derived information accepted by selection persistence."""

    provider_id: str
    name: str


class ExerciseProvider(Protocol):
    """Trusted server adapter contract; clients cannot supply adapters or rights."""

    name: str
    retention_permitted: bool

    async def search(self, query: str, budget: float) -> tuple[list[ProviderReference], bool]:
        """Return up to twenty validated previews and an independent trim flag."""
        ...

    async def resolve(self, provider_id: str, budget: float) -> ProviderReference:
        """Resolve an exact reference outside any persistence transaction."""
        ...


def validated_reference(reference: ProviderReference) -> ProviderReference:
    """Defend the persistence boundary even when another adapter is installed."""
    if (not isinstance(reference, ProviderReference)
            or not isinstance(reference.provider_id, str)
            or not 1 <= len(reference.provider_id) <= 200
            or reference.provider_id != reference.provider_id.strip()
            or not isinstance(reference.name, str)
            or not 1 <= len(reference.name.strip()) <= 200):
        raise ProviderUnavailable()
    return ProviderReference(reference.provider_id, reference.name.strip())


class ExerciseDBProvider:
    """Read-only RapidAPI adapter until permanent ID/name rights are confirmed."""

    name = 'exercisedb'
    retention_permitted = False

    async def search(self, query: str, budget: float):
        """Bound bytes/time and omit descriptions, media and raw vendor fields."""
        key = os.environ.get('EXERCISE_DB_API_KEY', '')
        if (not key or os.environ.get('EXERCISE_DB_BASE_URL', 'https://exercisedb.p.rapidapi.com')
                != 'https://exercisedb.p.rapidapi.com'
                or os.environ.get('EXERCISE_DB_HOST', 'exercisedb.p.rapidapi.com')
                != 'exercisedb.p.rapidapi.com'):
            raise ProviderUnavailable('not_configured')
        try:
            async with asyncio.timeout(max(0.001, min(3.0, budget))):
                async with httpx.AsyncClient(timeout=min(3.0, budget), follow_redirects=False,
                                             trust_env=False) as client:
                    async with client.stream('GET',
                        'https://exercisedb.p.rapidapi.com/exercises/name/' + quote(query, safe=''),
                        params={'limit': 21, 'offset': 0}, headers={
                            'X-RapidAPI-Key': key, 'X-RapidAPI-Host': 'exercisedb.p.rapidapi.com',
                        }) as response:
                        if response.status_code != 200:
                            raise ProviderUnavailable()
                        content = bytearray()
                        async for chunk in response.aiter_bytes():
                            content.extend(chunk)
                            if len(content) > 262144:
                                raise ProviderUnavailable()
                    data = json.loads(content)
                    if not isinstance(data, list):
                        raise ProviderUnavailable()
                    items = []
                    for row in data[:21]:
                        if not isinstance(row, dict):
                            raise ProviderUnavailable()
                        items.append(validated_reference(ProviderReference(row.get('id'), row.get('name'))))
                    return items[:20], len(data) > 20
        except (httpx.TimeoutException, TimeoutError):
            raise TimeoutError() from None
        except (httpx.HTTPError, ValueError, TypeError):
            raise ProviderUnavailable() from None

    async def resolve(self, provider_id: str, budget: float):
        """Reject retention before any restricted real-provider detail is requested."""
        raise RetentionNotPermitted()


def configured_provider(app) -> ExerciseProvider:
    """Use server-owned injection for adapters, with read-only ExerciseDB default.

    Synthetic implementations live in tests. There is no request parameter,
    public debug route or environment flag that grants retention permission.
    """
    return getattr(app.state, 'exercise_provider', None) or ExerciseDBProvider()
