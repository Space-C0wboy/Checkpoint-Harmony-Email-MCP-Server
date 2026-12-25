import logging

from checkpoint_harmony_mcp import server

EXPECTED_TOOLS = {
    "scopes_list",
    "events_get_by_id",
    "events_query",
    "events_action",
    "events_get_task_status",
    "entities_get_by_id",
    "entities_query",
    "entities_action",
    "exceptions_list",
    "exceptions_get",
    "exceptions_create",
    "exceptions_update",
    "exceptions_delete",
    "events_find",
    "entities_find",
    "entities_download",
    "urlrep_list",
    "urlrep_get",
    "urlrep_create",
    "urlrep_update",
    "urlrep_delete",
    "dlp_list",
    "dlp_get",
    "dlp_create",
    "dlp_update",
    "dlp_delete",
}


def _env(monkeypatch):
    monkeypatch.setenv("CHECKPOINT_CLIENT_ID", "cid")
    monkeypatch.setenv("CHECKPOINT_SECRET", "sec")
    monkeypatch.setenv("CHECKPOINT_AUTH_URL", "https://gw.example/auth/external")
    monkeypatch.setenv("CHECKPOINT_API_URL", "https://gw.example/app/hec-api")
    monkeypatch.setenv("CHECKPOINT_SCOPE", "scope-1")


def test_build_server_returns_fastmcp(monkeypatch):
    _env(monkeypatch)
    app = server.build_server()
    assert app is not None
    assert app.name == "checkpoint-harmony"


def test_lowercase_log_level_starts(monkeypatch):
    _env(monkeypatch)
    monkeypatch.setenv("LOG_LEVEL", "debug")
    # basicConfig ignores the level when the root logger already has a handler, as under pytest.
    monkeypatch.setattr(logging.root, "handlers", [])
    monkeypatch.setattr(logging.root, "level", logging.root.level)
    server.build_server()
    assert logging.root.level == logging.DEBUG


async def test_all_tools_registered(monkeypatch):
    _env(monkeypatch)
    app = server.build_server()
    names = {t.name for t in await app.list_tools()}
    assert names == EXPECTED_TOOLS


async def test_extended_filter_param_is_array(monkeypatch):
    _env(monkeypatch)
    app = server.build_server()
    tools = {t.name: t for t in await app.list_tools()}
    prop = tools["entities_query"].to_mcp_tool().inputSchema["properties"]["extended_filter"]
    types = [prop.get("type")] + [s.get("type") for s in prop.get("anyOf", [])]
    assert "array" in types
