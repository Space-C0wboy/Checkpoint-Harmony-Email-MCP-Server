"""Safety rails checked the way a caller meets them: through an MCP client on the full server."""

import httpx
import pytest
import respx
from fastmcp import Client
from fastmcp.exceptions import ToolError
from pydantic import ValidationError

from checkpoint_harmony_mcp.server import build_server

HOST = "https://gw.example"
API = "/app/hec-api/v1.0"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("CHECKPOINT_CLIENT_ID", "cid")
    monkeypatch.setenv("CHECKPOINT_SECRET", "sec")
    monkeypatch.setenv("CHECKPOINT_SCOPE", "s1")
    monkeypatch.setenv("CHECKPOINT_AUTH_URL", f"{HOST}/auth/external")
    monkeypatch.setenv("CHECKPOINT_API_URL", f"{HOST}/app/hec-api")


@pytest.fixture
async def mcp(env):
    async with Client(build_server()) as client:
        yield client


@pytest.fixture
def api():
    """Answers everything; ``api.calls`` minus the token request is what reached the API."""
    with respx.mock(assert_all_called=False) as router:
        router.post(f"{HOST}/auth/external").mock(
            return_value=httpx.Response(200, json={"success": True, "data": {"token": "tok"}})
        )
        router.route(host="gw.example", name="api").mock(
            return_value=httpx.Response(200, json={"responseData": []})
        )
        yield router


def sent(api) -> list[str]:
    raw = [c.request.url.raw_path.decode() for c in api.calls]
    return [p for p in raw if p != "/auth/external"]


# --- ids and types stay inside their own URL segment ------------------------------


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("exceptions_list", {"exc_type": "../action/entity"}),
        ("exceptions_get", {"exc_type": "../action/entity", "exc_id": "1"}),
        ("exceptions_create", {"exc_type": "../action/entity", "fields": {}}),
        ("exceptions_update", {"exc_type": "../x", "exc_id": "1", "fields": {}}),
        ("exceptions_delete", {"exc_type": "../x", "exc_id": "1", "confirm": True}),
        ("exceptions_get", {"exc_type": "blacklist", "exc_id": ".."}),
        ("events_get_by_id", {"event_id": ".."}),
        ("events_get_by_id", {"event_id": "."}),
        ("entities_get_by_id", {"entity_id": ""}),
    ],
)
async def test_unsafe_path_values_are_refused(mcp, api, tool, args):
    with pytest.raises(ToolError, match="must be one of|not a valid id"):
        await mcp.call_tool(tool, args)
    assert sent(api) == []


ID = "../a/b?c=1#d"
ENC = "..%2Fa%2Fb%3Fc%3D1%23d"


@pytest.mark.parametrize(
    ("tool", "args", "path"),
    [
        ("exceptions_get", {"exc_type": "blacklist", "exc_id": ID}, f"exceptions/blacklist/{ENC}"),
        (
            "exceptions_update",
            {"exc_type": "blacklist", "exc_id": ID, "fields": {}, "confirm": True},
            f"exceptions/blacklist/{ENC}",
        ),
        (
            "exceptions_delete",
            {"exc_type": "blacklist", "exc_id": ID, "confirm": True},
            f"exceptions/blacklist/delete/{ENC}",
        ),
        ("events_get_by_id", {"event_id": ID}, f"event/{ENC}"),
        ("events_get_task_status", {"task_id": ID}, f"task/{ENC}"),
        ("entities_get_by_id", {"entity_id": ID}, f"search/entity/{ENC}"),
        ("entities_find", {"entity_id": ID}, f"search/entity/{ENC}"),
        ("entities_download", {"entity_id": ID}, f"download/entity/{ENC}"),
        (
            "urlrep_get",
            {"exception_type": "block-url", "exception_str": ID},
            f"sectool-exceptions/avanan_url/exceptions/block-url/{ENC}",
        ),
        (
            "dlp_get",
            {"exception_type": "hash", "exception_str": ID},
            f"sectool-exceptions/avanan_dlp/exceptions/hash/{ENC}",
        ),
    ],
)
async def test_ids_are_sent_as_one_path_segment(mcp, api, tool, args, path):
    await mcp.call_tool(tool, args)
    assert sent(api) == [f"{API}/{path}"]


@pytest.mark.parametrize("count", [1, 2])  # one row and several rows take different code paths
@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("events_action", {"event_ids": ["E"], "event_action_name": "quarantine"}),
        (
            "entities_action",
            {"entity_ids": ["N"], "entity_type": "t", "entity_action_name": "quarantine"},
        ),
    ],
)
async def test_ids_returned_by_an_action_are_encoded_too(mcp, api, tool, args, count):
    rows = [{"taskId": ID, "entityId": ID}] * count
    api["api"].mock(
        side_effect=lambda request: httpx.Response(
            200, json={"responseData": {} if "/task/" in request.url.path else rows}
        )
    )
    await mcp.call_tool(tool, {**args, "timeout": 0})
    assert set(sent(api)[1:]) == {f"{API}/task/{ENC}", f"{API}/search/entity/{ENC}"}


# --- credentials ------------------------------------------------------------------


def test_startup_error_does_not_echo_the_secret(env, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("CHECKPOINT_SECRET", "DUMMY-SECRET-VALUE")
    # The error text keeps the end of the inputs, so the secret has to be the last one set.
    for name in ("CHECKPOINT_AUTH_URL", "CHECKPOINT_API_URL", "CHECKPOINT_SCOPE"):
        monkeypatch.delenv(name)
    with pytest.raises(ValidationError) as err:
        build_server()
    assert "checkpoint_api_url" in str(err.value)
    assert "SECRET-VALUE" not in str(err.value)


# --- every tool is classified -----------------------------------------------------

# A new tool must be added here deliberately, otherwise it has to be labelled as a write.
READ_ONLY_TOOLS = {
    "dlp_get",
    "dlp_list",
    "entities_download",
    "entities_find",
    "entities_get_by_id",
    "entities_query",
    "events_find",
    "events_get_by_id",
    "events_get_task_status",
    "events_query",
    "exceptions_get",
    "exceptions_list",
    "scopes_list",
    "urlrep_get",
    "urlrep_list",
}


async def test_every_tool_declares_whether_it_writes(mcp):
    tools = {t.name: t.annotations for t in await mcp.list_tools()}
    assert sorted(n for n, a in tools.items() if a is None) == []
    hints = {n: a.model_dump(by_alias=True) for n, a in tools.items()}
    assert {n for n, h in hints.items() if h["readOnlyHint"]} == READ_ONLY_TOOLS
    assert all(hints[n]["destructiveHint"] for n in set(tools) - READ_ONLY_TOOLS)


# --- action allowlist and confirm=true --------------------------------------------

EVENT = {"event_ids": ["E1"], "wait": False}
ENTITY = {"entity_ids": ["N1"], "entity_type": "office365_emails_email", "wait": False}


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("events_action", {**EVENT, "event_action_name": "purge", "confirm": True}),
        ("entities_action", {**ENTITY, "entity_action_name": "dismiss", "confirm": True}),
    ],
)
async def test_undocumented_actions_are_refused(mcp, api, tool, args):
    with pytest.raises(ToolError, match="must be one of"):
        await mcp.call_tool(tool, args)
    assert sent(api) == []


FIELDS = {"fields": {"exception_str": "x"}}


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("events_action", {**EVENT, "event_action_name": "restore"}),
        ("events_action", {**EVENT, "event_action_name": "dismiss"}),
        ("events_action", {**EVENT, "event_action_name": "severityChange"}),
        ("entities_action", {**ENTITY, "entity_action_name": "restore"}),
        (
            "events_action",
            {**EVENT, "event_action_name": "quarantine", "event_action_param": {"a": 1}},
        ),
        (
            "entities_action",
            {**ENTITY, "entity_action_name": "quarantine", "entity_action_param": [1]},
        ),
        (
            "events_action",
            {**EVENT, "event_action_name": "quarantine", "event_action_param": ' {"a": 1}'},
        ),
        (
            "entities_action",
            {**ENTITY, "entity_action_name": "quarantine", "entity_action_param": "[1]"},
        ),
        ("exceptions_create", {"exc_type": "Whitelist", **FIELDS}),
        ("exceptions_create", {"exc_type": "spam_whitelist", **FIELDS}),
        ("exceptions_update", {"exc_type": "spam_whitelist", "exc_id": "1", **FIELDS}),
        ("exceptions_update", {"exc_type": "blacklist", "exc_id": "1", **FIELDS}),
        ("exceptions_delete", {"exc_type": "blacklist", "exc_id": "1"}),
        ("urlrep_create", {"exception_type": "allow-url", **FIELDS}),
        ("urlrep_update", {"exception_type": "allow-domain", **FIELDS}),
        ("urlrep_update", {"exception_type": "block-url", **FIELDS}),
        ("urlrep_delete", {"exception_type": "block-url", "exception_str": "x"}),
        ("dlp_create", {"exception_type": "sender_email", **FIELDS}),
        ("dlp_update", {"exception_type": "hash", **FIELDS}),
        ("dlp_delete", {"exception_type": "hash", "exception_str": "x"}),
    ],
)
async def test_risky_writes_need_confirm(mcp, api, tool, args):
    with pytest.raises(ToolError, match="confirm=true"):
        await mcp.call_tool(tool, args)
    assert sent(api) == []
    await mcp.call_tool(tool, {**args, "confirm": True})
    assert len(sent(api)) == 1


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("events_action", {**EVENT, "event_action_name": "quarantine"}),
        ("events_action", {**EVENT, "event_action_name": "senttoadmin"}),
        ("entities_action", {**ENTITY, "entity_action_name": "quarantine"}),
        ("exceptions_create", {"exc_type": "blacklist", **FIELDS}),
        ("urlrep_create", {"exception_type": "block-domain", **FIELDS}),
    ],
)
async def test_protective_writes_need_no_confirm(mcp, api, tool, args):
    await mcp.call_tool(tool, args)
    assert len(sent(api)) == 1


@pytest.mark.parametrize("key", ["exception_type", "exceptionType", "EXC_TYPE", "Type"])
@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("exceptions_create", {"exc_type": "blacklist"}),
        ("exceptions_update", {"exc_type": "blacklist", "exc_id": "1"}),
        ("urlrep_create", {"exception_type": "block-url"}),
        ("urlrep_update", {"exception_type": "block-url"}),
        ("dlp_create", {"exception_type": "hash"}),
        ("dlp_update", {"exception_type": "hash"}),
    ],
)
async def test_fields_cannot_name_another_type(mcp, api, tool, args, key):
    fields = {"exception_str": "x", "entity_type": "email", key: "allow-url"}
    with pytest.raises(ToolError, match="may not set"):
        await mcp.call_tool(tool, {**args, "fields": fields, "confirm": True})
    assert sent(api) == []


@pytest.mark.parametrize("payload", [{"exceptionType": "x"}, [{"a": {"exc_type": "x"}}]])
async def test_nested_fields_cannot_name_another_type(mcp, api, payload):
    args = {"exception_type": "block-url", "fields": {"exception_payload": payload}}
    with pytest.raises(ToolError, match="may not set"):
        await mcp.call_tool("urlrep_create", args)
    assert sent(api) == []
    # A plain "type" may be a real condition there, so it is sent.
    args["fields"] = {"exception_payload": {"type": "x"}}
    await mcp.call_tool("urlrep_create", args)
    assert len(sent(api)) == 1
