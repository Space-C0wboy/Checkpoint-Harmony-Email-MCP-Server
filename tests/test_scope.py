import httpx
import pytest
import respx

from checkpoint_harmony_mcp.client import HarmonyClient
from checkpoint_harmony_mcp.config import Settings
from checkpoint_harmony_mcp.errors import HarmonyError

AUTH = "https://gw.example/auth/external"
API = "https://gw.example/app/hec-api"


def _settings(scope=""):
    return Settings(
        checkpoint_client_id="c",
        checkpoint_secret="s",
        checkpoint_auth_url=AUTH,
        checkpoint_api_url=API,
        checkpoint_scope=scope,
    )


def _auth():
    respx.post(AUTH).mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"token": "t"}})
    )


@respx.mock
async def test_explicit_scope_used_no_discovery():
    _auth()
    scopes_route = respx.get(f"{API}/v1.0/scopes").mock(
        return_value=httpx.Response(200, json={"responseData": ["X"]})
    )
    route = respx.get(f"{API}/v1.0/event/E1").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    async with HarmonyClient(_settings(scope="explicit")) as c:
        await c.get("/v1.0/event/E1")
    assert route.calls.last.request.headers["scopes"] == "explicit"
    assert scopes_route.call_count == 0


@respx.mock
async def test_single_scope_auto_discovered_and_cached():
    _auth()
    scopes_route = respx.get(f"{API}/v1.0/scopes").mock(
        return_value=httpx.Response(200, json={"responseData": ["auto-1"]})
    )
    ev = respx.get(f"{API}/v1.0/event/E1").mock(return_value=httpx.Response(200, json={"ok": True}))
    async with HarmonyClient(_settings()) as c:
        await c.get("/v1.0/event/E1")
        await c.get("/v1.0/event/E1")
    assert ev.calls.last.request.headers["scopes"] == "auto-1"
    assert scopes_route.call_count == 1


@respx.mock
async def test_scopes_endpoint_does_not_recurse():
    _auth()
    scopes_route = respx.get(f"{API}/v1.0/scopes").mock(
        return_value=httpx.Response(200, json={"responseData": ["a", "b"]})
    )
    async with HarmonyClient(_settings()) as c:
        out = await c.get("/v1.0/scopes")
    assert out["responseData"] == ["a", "b"]
    assert scopes_route.call_count == 1
    assert scopes_route.calls.last.request.headers["scopes"] == ""


@respx.mock
async def test_multiple_scopes_joined_as_csv():
    _auth()
    scopes_route = respx.get(f"{API}/v1.0/scopes").mock(
        return_value=httpx.Response(200, json={"responseData": ["alpha", "beta"]})
    )
    ev = respx.get(f"{API}/v1.0/event/E1").mock(return_value=httpx.Response(200, json={"ok": True}))
    async with HarmonyClient(_settings()) as c:
        await c.get("/v1.0/event/E1")
    assert ev.calls.last.request.headers["scopes"] == "alpha,beta"
    assert scopes_route.call_count == 1


@respx.mock
async def test_zero_scopes_still_raises():
    _auth()
    respx.get(f"{API}/v1.0/scopes").mock(
        return_value=httpx.Response(200, json={"responseData": []})
    )
    async with HarmonyClient(_settings()) as c:
        with pytest.raises(HarmonyError):
            await c.get("/v1.0/event/E1")


@respx.mock
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/v1.0/action/entity"),
        ("post", "/v1.0/action/event"),
        ("post", "/v1.0/exceptions/whitelist"),
        ("post", "/v1.0/exceptions/whitelist/delete/1"),
        ("put", "/v1.0/sectool-exceptions/avanan_url"),
        ("delete", "/v1.0/sectool-exceptions/avanan_dlp/exceptions"),
    ],
)
async def test_write_with_several_discovered_scopes_is_refused(method, path):
    _auth()
    respx.get(f"{API}/v1.0/scopes").mock(
        return_value=httpx.Response(200, json={"responseData": ["alpha", "beta"]})
    )
    write = respx.route(method=method.upper(), url=f"{API}{path}").mock(
        return_value=httpx.Response(200, json={"ok": True})
    )
    async with HarmonyClient(_settings()) as c:
        with pytest.raises(HarmonyError, match="CHECKPOINT_SCOPE.*alpha, beta"):
            await getattr(c, method)(path, json={})
    assert write.call_count == 0
    # A scope the user set is used as given.
    async with HarmonyClient(_settings(scope="alpha")) as c:
        await getattr(c, method)(path, json={})
    assert write.calls.last.request.headers["scopes"] == "alpha"


@respx.mock
@pytest.mark.parametrize("path", ["/v1.0/event/query", "/v1.0/search/query"])
async def test_query_with_several_discovered_scopes_covers_all(path):
    _auth()
    respx.get(f"{API}/v1.0/scopes").mock(
        return_value=httpx.Response(200, json={"responseData": ["alpha", "beta"]})
    )
    query = respx.post(f"{API}{path}").mock(return_value=httpx.Response(200, json={}))
    async with HarmonyClient(_settings()) as c:
        await c.post(path, json={})
    assert query.calls.last.request.headers["scopes"] == "alpha,beta"
