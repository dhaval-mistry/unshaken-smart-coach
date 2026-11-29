"""Bound search-body rejection at the actual ASGI route without private services."""

import asyncio
import time

import httpx
import pytest
from fastapi import Request

from app import main
from app.api import exercises


@pytest.fixture
def reject_body_resources(monkeypatch):
    """Ensure malformed search requests cannot touch DB/provider work or buffer bodies."""
    def unexpected_database(_app):
        """Rejected request bodies must fail before acquiring a connection."""
        raise AssertionError('Unexpected database access')

    async def unexpected_full_body(_request):
        """Any full-body buffering is a regression even if HTTP 422 eventually follows."""
        raise AssertionError('Search must not buffer a complete body')

    monkeypatch.setattr(exercises, '_get_database_resources', unexpected_database)
    monkeypatch.setattr(Request, 'body', unexpected_full_body)


def _assert_rejected(response):
    """Preserve the safe validation response and server correlation contract."""
    assert response.status_code == 422, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert response.json()['error']['code'] == 'invalid_request'
    assert response.json()['error']['request_id'] == response.headers['x-request-id']
    assert 'synthetic-private-body' not in response.text


def test_declared_oversized_search_body_is_rejected_without_reading(reject_body_resources):
    """Reject an advertised 128 MiB body before requesting its first byte."""
    received = []

    async def content():
        """Supply no large allocation and fail if the application requests data."""
        received.append(True)
        raise AssertionError('Declared body should not be consumed')
        yield b''

    async def run():
        """Exercise middleware, route admission and shared validation handling."""
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url='https://localhost:8443') as client:
            return await client.request('GET', '/api/v1/exercises/search?q=test&live=false',
                                        content=content(), headers={'Content-Length': str(128 * 1024 * 1024)})

    _assert_rejected(asyncio.run(run()))
    assert received == []


def test_unknown_length_oversized_search_stops_at_first_chunk(reject_body_resources):
    """A chunked oversized upload cannot make the handler accumulate or drain it."""
    received = []

    async def content():
        """Represent a large stream without allocating it or sending later chunks."""
        received.append(1)
        yield b'synthetic-private-body' * 128
        received.append(2)
        raise AssertionError('The remainder of the upload must not be consumed')

    async def run():
        """Send unknown-length input through the real ASGI entry point."""
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url='https://localhost:8443') as client:
            return await client.request('GET', '/api/v1/exercises/search?q=test&live=false',
                                        content=content())

    _assert_rejected(asyncio.run(run()))
    assert received == [1]


def test_slow_search_body_has_absolute_read_deadline(reject_body_resources):
    """Cancel a stalled body read before authentication, database or provider access."""
    cancelled = []

    async def content():
        """Delay the first byte well beyond the server's admission deadline."""
        try:
            await asyncio.sleep(5)
            yield b'synthetic-private-body'
        finally:
            cancelled.append(True)

    async def run():
        """Measure the bounded HTTP result without relying on a client timeout."""
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url='https://localhost:8443') as client:
            return await client.request('GET', '/api/v1/exercises/search?q=test&live=false',
                                        content=content())

    started = time.monotonic()
    _assert_rejected(asyncio.run(run()))
    assert time.monotonic() - started < 1.0
    assert cancelled == [True]


@pytest.mark.parametrize('content_length', ['0', '00', ' 0 '])
def test_empty_search_body_preserves_authentication_behavior(reject_body_resources, content_length):
    """Valid empty-body framing proceeds to the existing authentication boundary."""
    async def run():
        """A bodyless request should be denied for missing identity, not its framing."""
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                     base_url='https://localhost:8443') as client:
            return await client.get('/api/v1/exercises/search?q=test&live=false',
                                    headers={'Content-Length': content_length})

    response = asyncio.run(run())
    assert response.status_code == 401
    assert response.json()['error']['code'] == 'authentication_required'
