import asyncio
import time as _time
from datetime import UTC, datetime

import httpx
import pytest
import respx

from checkpoint_harmony_mcp.client import HarmonyClient
from checkpoint_harmony_mcp.config import Settings
from checkpoint_harmony_mcp.errors import HarmonyError
from checkpoint_harmony_mcp.tools._common import (
    TokenBucket,
    aggregate_action_results,
    default_window,
    paginate,
    wait_for_task,
)


def test_default_window_counts_back_from_end_date():
    assert default_window(None, "2026-03-31T12:00:00Z") == "2026-03-01T12:00:00Z"
    assert default_window(None, "2026-03-31") == "2026-03-01T00:00:00Z"
    assert default_window(None, "2026-03-31T02:00:00+02:00") == "2026-03-01T00:00:00Z"
    # a future end_date must not push the start past the last 30 days
    assert default_window(None, "2999-01-01T00:00:00Z") <= default_window(None)
    with pytest.raises(HarmonyError, match="ISO 8601"):
        default_window(None, "last tuesday")


def test_default_window_passthrough_and_default():
    assert default_window("2026-01-01T00:00:00Z") == "2026-01-01T00:00:00Z"
    # empty string is treated as "no date" -> returns a generated default, not ""
    assert default_window("") != ""
    got = default_window(None)
    parsed = datetime.strptime(got, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    delta = (datetime.now(UTC) - parsed).total_seconds()
    assert 29 * 86400 <= delta <= 30 * 86400 + 2  # ~30 days, +2s CI slack


AUTH = "https://gw.example/auth/external"
API = "https://gw.example/app/hec-api"


def _settings():
    return Settings(
        checkpoint_client_id="c",
        checkpoint_secret="s",
        checkpoint_auth_url=AUTH,
        checkpoint_api_url=API,
        checkpoint_scope="s1",
    )


def _auth():
    respx.post(AUTH).mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"token": "t"}})
    )


@respx.mock
async def test_paginate_aggregates_until_scroll_exhausted():
    _auth()
    respx.post(f"{API}/v1.0/search/query").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 3, "scrollId": "S1"},
                    "responseData": [{"id": 1}, {"id": 2}],
                },
            ),
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 3, "scrollId": "S2"},
                    "responseData": [{"id": 3}],
                },
            ),
        ]
    )
    async with HarmonyClient(_settings()) as c:
        records, _env, truncated = await paginate(
            c, "/v1.0/search/query", {"entityFilter": {}}, max_records=100
        )
    assert [r["id"] for r in records] == [1, 2, 3]
    assert truncated is False


@respx.mock
async def test_paginate_stops_at_cap_and_flags_truncated():
    _auth()
    respx.post(f"{API}/v1.0/search/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 9, "scrollId": "S1"},
                "responseData": [{"id": 1}, {"id": 2}],
            },
        )
    )
    async with HarmonyClient(_settings()) as c:
        records, env, truncated = await paginate(
            c, "/v1.0/search/query", {"entityFilter": {}}, max_records=2
        )
        cut, cut_env, cut_truncated = await paginate(
            c, "/v1.0/search/query", {"entityFilter": {}}, max_records=3
        )
    assert len(records) == 2
    assert truncated is True
    assert env["scrollId"] == "S1"  # whole pages were returned, so the cursor is safe
    assert len(cut) == 3 and cut_truncated is True
    assert cut_env == {"recordsNumber": 9}  # record 4 was cut and the cursor is past it


@respx.mock
async def test_wait_for_task_returns_on_completed():
    _auth()
    respx.get(f"{API}/v1.0/task/T1").mock(
        side_effect=[
            httpx.Response(200, json={"responseData": {"actions": [{"action_status": "init"}]}}),
            httpx.Response(
                200,
                json={
                    "responseData": {
                        "actions": [{"action_status": "completed", "action_message": "ok"}]
                    }
                },
            ),
        ]
    )
    async with HarmonyClient(_settings()) as c:
        out = await wait_for_task(c, "T1", timeout=5, interval=0)
    assert out["status"] == "completed"


@respx.mock
async def test_wait_for_task_times_out():
    _auth()
    respx.get(f"{API}/v1.0/task/T1").mock(
        return_value=httpx.Response(
            200, json={"responseData": {"actions": [{"action_status": "init"}]}}
        )
    )
    async with HarmonyClient(_settings()) as c:
        out = await wait_for_task(c, "T1", timeout=0, interval=0)
    assert out["status"] == "inprogress"
    assert out["timedOut"] is True


@respx.mock
async def test_wait_for_task_counts_request_time_toward_timeout():
    _auth()

    async def _slow(request):
        await asyncio.sleep(30)
        return httpx.Response(200, json={})

    respx.get(f"{API}/v1.0/task/T1").mock(side_effect=_slow)
    async with HarmonyClient(_settings()) as c:
        start = _time.monotonic()
        out = await wait_for_task(c, "T1", timeout=0, interval=0)
    assert _time.monotonic() - start < 5
    assert out["status"] == "unknown"
    assert out["timedOut"] is True


@respx.mock
async def test_paginate_not_truncated_when_cap_equals_total():
    _auth()
    respx.post(f"{API}/v1.0/search/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 2, "scrollId": "S1"},
                "responseData": [{"id": 1}, {"id": 2}],
            },
        )
    )
    async with HarmonyClient(_settings()) as c:
        records, _env, truncated = await paginate(
            c, "/v1.0/search/query", {"entityFilter": {}}, max_records=2
        )
    assert len(records) == 2
    assert truncated is False


async def test_token_bucket_throttles_to_rate():
    # rate=2/sec, burst=2 -> 4 acquires should take at least ~1.0s (2 free, then 1 every 0.5s)
    b = TokenBucket(rate_per_sec=2.0, burst=2)
    start = _time.monotonic()
    for _ in range(4):
        await b.acquire()
    elapsed = _time.monotonic() - start
    assert elapsed >= 0.9, f"expected throttling, took only {elapsed:.2f}s"


async def test_token_bucket_throttles_parallel_callers():
    # 5 callers at 20/sec, burst 1: the last one needs 4 refills, about 0.2s
    b = TokenBucket(rate_per_sec=20.0, burst=1)
    start = _time.monotonic()
    await asyncio.gather(*(b.acquire() for _ in range(5)))
    elapsed = _time.monotonic() - start
    assert elapsed >= 0.17, f"expected throttling, took only {elapsed:.2f}s"


@respx.mock
async def test_aggregate_action_results_polls_each_task_and_fetches_entity_state():
    _auth()
    respx.get(f"{API}/v1.0/task/T1").mock(
        return_value=httpx.Response(
            200, json={"responseData": {"actions": [{"action_status": "completed"}]}}
        )
    )
    respx.get(f"{API}/v1.0/task/T2").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseData": {
                    "actions": [{"action_status": "failed", "action_message": "denied"}]
                }
            },
        )
    )
    respx.get(f"{API}/v1.0/search/entity/ENT1").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseData": [
                    {
                        "entityInfo": {"entityId": "ENT1", "entityActionState": "quarantined"},
                        "entityPayload": {"isQuarantined": True, "isRestored": False},
                    }
                ]
            },
        )
    )
    respx.get(f"{API}/v1.0/search/entity/ENT2").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseData": [
                    {
                        "entityInfo": {"entityId": "ENT2", "entityActionState": "links_replaced"},
                        "entityPayload": {"isQuarantined": False, "isRestored": False},
                    }
                ]
            },
        )
    )
    async with HarmonyClient(_settings()) as c:
        out = await aggregate_action_results(
            c,
            [{"entityId": "ENT1", "taskId": "T1"}, {"entityId": "ENT2", "taskId": "T2"}],
            timeout=0,
        )
    assert {t["entityId"] for t in out["tasks"]} == {"ENT1", "ENT2"}
    assert out["summary"] == {
        "total": 2,
        "completed": 1,
        "failed": 1,
        "inProgress": 0,
        "unknown": 0,
        "timedOut": 0,
    }


@respx.mock
async def test_aggregate_survives_one_task_poll_failure():
    """A failing task poll must not poison the rest of the batch."""
    _auth()
    # T1: polling returns HTTP 500 (mapped to ApiError); T2 completes cleanly.
    respx.get(f"{API}/v1.0/task/T1").mock(return_value=httpx.Response(500, text="boom"))
    respx.get(f"{API}/v1.0/task/T2").mock(
        return_value=httpx.Response(
            200, json={"responseData": {"actions": [{"action_status": "completed"}]}}
        )
    )
    respx.get(f"{API}/v1.0/search/entity/ENT2").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseData": [
                    {
                        "entityInfo": {"entityId": "ENT2", "entityActionState": "quarantined"},
                        "entityPayload": {"isQuarantined": True},
                    }
                ]
            },
        )
    )
    async with HarmonyClient(_settings()) as c:
        out = await aggregate_action_results(
            c,
            [{"entityId": "ENT1", "taskId": "T1"}, {"entityId": "ENT2", "taskId": "T2"}],
            timeout=0,
        )
    # Both rows present; T1 marked unknown (with poll-error message), T2 completed.
    by_id = {t["entityId"]: t for t in out["tasks"]}
    assert by_id["ENT1"]["status"] == "unknown"
    assert "poll failed" in (by_id["ENT1"]["message"] or "").lower()
    assert by_id["ENT2"]["status"] == "completed"
    assert out["summary"]["total"] == 2
    assert out["summary"]["completed"] == 1
    assert out["summary"]["failed"] == 0
    assert out["summary"]["unknown"] == 1
