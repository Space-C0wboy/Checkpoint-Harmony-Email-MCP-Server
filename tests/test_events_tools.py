import httpx
import pytest
import respx

from checkpoint_harmony_mcp.config import Settings
from checkpoint_harmony_mcp.errors import HarmonyError
from checkpoint_harmony_mcp.tools import events

AUTH_URL = "https://gw.example/auth/external"
API_URL = "https://gw.example/app/hec-api"


def _settings():
    return Settings(
        checkpoint_client_id="cid",
        checkpoint_secret="sec",
        checkpoint_auth_url=AUTH_URL,
        checkpoint_api_url=API_URL,
        checkpoint_scope="s1",
    )


def _auth():
    return respx.post(AUTH_URL).mock(
        return_value=httpx.Response(200, json={"success": True, "data": {"token": "tok"}})
    )


@respx.mock
async def test_get_by_id():
    _auth()
    respx.get(f"{API_URL}/v1.0/event/E1").mock(
        return_value=httpx.Response(200, json={"responseData": [{"eventId": "E1"}]})
    )
    out = await events.events_get_by_id(_settings(), event_id="E1")
    assert out["responseData"][0]["eventId"] == "E1"


@respx.mock
async def test_query():
    _auth()
    route = respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(200, json={"responseData": []})
    )
    out = await events.events_query(
        _settings(), filters={"startDate": "x", "severities": ["Critical"]}
    )
    assert out == {"responseData": []}
    body = route.calls.last.request.read()
    assert b"requestData" in body and b"severities" in body


@respx.mock
async def test_action():
    _auth()
    route = respx.post(f"{API_URL}/v1.0/action/event").mock(
        return_value=httpx.Response(200, json={"responseData": [{"taskId": 7}]})
    )
    out = await events.events_action(
        _settings(),
        event_ids=["E1"],
        event_action_name="quarantine",
        event_action_param="spam",
        wait=False,
    )
    assert out["responseData"][0]["taskId"] == 7
    body = route.calls.last.request.read()
    assert b"eventIds" in body and b"eventActionName" in body


@respx.mock
async def test_get_task_status():
    _auth()
    respx.get(f"{API_URL}/v1.0/task/T9").mock(
        return_value=httpx.Response(
            200, json={"responseData": {"actions": [{"action_status": "completed"}]}}
        )
    )
    out = await events.events_get_task_status(_settings(), task_id="T9")
    assert out["status"] == "completed"


@respx.mock
async def test_shared_client_authenticates_once_across_calls():
    from checkpoint_harmony_mcp.client import HarmonyClient

    auth = _auth()
    respx.get(f"{API_URL}/v1.0/event/E1").mock(return_value=httpx.Response(200, json={}))
    respx.get(f"{API_URL}/v1.0/event/E2").mock(return_value=httpx.Response(200, json={}))
    async with HarmonyClient(_settings()) as shared:
        await events.events_get_by_id(_settings(), "E1", client=shared)
        await events.events_get_by_id(_settings(), "E2", client=shared)
    assert auth.call_count == 1


def _event(eid):
    return {
        "eventId": eid,
        "type": "phishing",
        "severity": "4",
        "state": "remediated",
        "confidenceIndicator": "malicious",
        "eventCreated": "2026-05-28T00:00:00Z",
        "saas": "office365_emails",
        "senderAddress": "a@b.com",
        "description": "Phishing",
        "entityId": "ENT1",
        "entityLink": "https://x",
        "data": "HEAVY-BLOB",
        "additionalData": None,
        "actions": [{"x": 1}],
    }


@respx.mock
async def test_query_compacts_by_default():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 2, "scrollId": "S1"},
                "responseData": [_event("E1"), _event("E2")],
            },
        )
    )
    out = await events.events_query(_settings(), filters={"startDate": "x", "endDate": "y"})
    rec = out["responseData"][0]
    assert rec["eventId"] == "E1"
    assert "data" not in rec and "actions" not in rec
    assert set(rec).issubset(
        {
            "eventId",
            "type",
            "severity",
            "state",
            "confidenceIndicator",
            "eventCreated",
            "saas",
            "senderAddress",
            "description",
            "entityId",
            "entityLink",
        }
    )
    assert out["responseEnvelope"]["scrollId"] == "S1"


@respx.mock
async def test_query_limit_truncates():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200, json={"responseData": [_event("E1"), _event("E2"), _event("E3")]}
        )
    )
    out = await events.events_query(_settings(), filters={"startDate": "x"}, limit=2)
    assert len(out["responseData"]) == 2


@respx.mock
async def test_query_full_returns_verbatim():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(200, json={"responseData": [_event("E1")]})
    )
    out = await events.events_query(_settings(), filters={"startDate": "x"}, full=True)
    assert out["responseData"][0]["data"] == "HEAVY-BLOB"


@respx.mock
async def test_events_query_requires_date():
    with pytest.raises(HarmonyError):
        await events.events_query(_settings(), filters={"severities": ["Critical"]})


@respx.mock
async def test_events_query_max_records_paginates():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 3, "scrollId": "S1"},
                    "responseData": [_event("E1"), _event("E2")],
                },
            ),
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 3, "scrollId": "S2"},
                    "responseData": [_event("E3")],
                },
            ),
        ]
    )
    out = await events.events_query(_settings(), filters={"startDate": "x"}, max_records=10)
    assert len(out["responseData"]) == 3
    assert "data" not in out["responseData"][0]


@respx.mock
async def test_events_query_count_only():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 42},
                "responseData": [_event("E1"), {**_event("E2"), "type": "spam"}],
            },
        )
    )
    out = await events.events_query(_settings(), filters={"startDate": "x"}, count_only=True)
    assert out["recordsNumber"] == 42
    assert out["histogram"]["phishing"] == 1 and out["histogram"]["spam"] == 1
    assert out["histogramSampleSize"] == 2 and out["truncated"] is True
    assert "responseData" not in out


@respx.mock
@pytest.mark.parametrize("total,pages,partial", [(250, 3, False), (500, 5, False), (1302, 5, True)])
async def test_events_query_count_only_covers_all_pages_up_to_cap(total, pages, partial):
    _auth()
    # Every page but the first is spam, so a first-page histogram would miss it.
    sizes = [min(100, total - 100 * i) for i in range(pages)]
    route = respx.post(f"{API_URL}/v1.0/event/query").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": total, "scrollId": "S"},
                    "responseData": [{**_event("E"), "type": "spam" if i else "phishing"}] * size,
                },
            )
            for i, size in enumerate(sizes)
        ]
    )
    out = await events.events_query(_settings(), filters={"startDate": "x"}, count_only=True)
    assert route.call_count == pages
    assert out["recordsNumber"] == total
    assert out["histogram"] == {"phishing": 100, "spam": sum(sizes) - 100}
    assert out["histogramSampleSize"] == sum(sizes)
    assert out.get("truncated", False) is partial


@respx.mock
async def test_events_query_cleans_description():
    _auth()
    ev = {**_event("E1"), "description": 'User #{"label": "alice@x.com"} reported phishing'}
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(200, json={"responseData": [ev]})
    )
    out = await events.events_query(_settings(), filters={"startDate": "x"})
    assert out["responseData"][0]["description"] == "User alice@x.com reported phishing"


@respx.mock
async def test_events_find_by_sender():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 2, "scrollId": ""},
                "responseData": [
                    {**_event("E1"), "senderAddress": "bad@x.com"},
                    {**_event("E2"), "senderAddress": "ok@y.com"},
                ],
            },
        )
    )
    out = await events.events_find(
        _settings(), sender="BAD@x.com", start_date="2026-06-01T00:00:00Z"
    )
    assert len(out["matches"]) == 1
    assert out["matches"][0]["eventId"] == "E1"
    assert out["pagesScanned"] == 1 and out["scanCapHit"] is False


@respx.mock
async def test_events_find_requires_filter():
    with pytest.raises(HarmonyError):
        await events.events_find(_settings(), start_date="2026-06-01T00:00:00Z")


@respx.mock
async def test_events_find_uses_description_prefilter():
    _auth()
    route = respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 1, "scrollId": ""},
                "responseData": [{**_event("E1"), "senderAddress": "bad@x.com"}],
            },
        )
    )
    out = await events.events_find(
        _settings(), sender="bad@x.com", start_date="2026-06-01T00:00:00Z"
    )
    assert out["matchMode"] == "exact" and len(out["matches"]) == 1
    import json as _json

    rd = _json.loads(route.calls.last.request.read())["requestData"]
    assert rd["description"] == "bad@x.com"


@respx.mock
async def test_events_find_event_id_uses_event_ids_filter():
    _auth()
    route = respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 1, "scrollId": ""},
                "responseData": [_event("E1")],
            },
        )
    )
    out = await events.events_find(_settings(), event_id="E1", start_date="2026-06-01T00:00:00Z")
    import json as _json

    rd = _json.loads(route.calls.last.request.read())["requestData"]
    assert rd["eventIds"] == ["E1"]
    assert len(out["matches"]) == 1


@respx.mock
async def test_events_find_sender_falls_back_to_contains():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 1, "scrollId": ""},
                    "responseData": [{**_event("E1"), "senderAddress": "real-bad@x.com"}],
                },
            ),
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 1, "scrollId": ""},
                    "responseData": [{**_event("E1"), "senderAddress": "real-bad@x.com"}],
                },
            ),
        ]
    )
    out = await events.events_find(
        _settings(), sender="bad@x.com", start_date="2026-06-01T00:00:00Z"
    )
    assert out["matchMode"] == "contains" and len(out["matches"]) == 1


@respx.mock
async def test_events_find_defaults_window_when_no_start_date():
    _auth()
    route = respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200, json={"responseEnvelope": {"recordsNumber": 0, "scrollId": ""}, "responseData": []}
        )
    )
    await events.events_find(_settings(), sender="a@b.com")
    import json as _json

    rd = _json.loads(route.calls.last.request.read())["requestData"]
    assert rd.get("startDate")


@respx.mock
async def test_events_action_wait_returns_final_state():
    _auth()
    respx.post(f"{API_URL}/v1.0/action/event").mock(
        return_value=httpx.Response(
            200, json={"responseData": [{"eventId": "E1", "entityId": "ENT1", "taskId": "T7"}]}
        )
    )
    respx.get(f"{API_URL}/v1.0/task/T7").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseData": {
                    "actions": [{"action_status": "completed", "action_message": "ok"}]
                }
            },
        )
    )
    respx.get(f"{API_URL}/v1.0/search/entity/ENT1").mock(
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
    out = await events.events_action(
        _settings(), event_ids=["E1"], event_action_name="quarantine", timeout=0
    )
    assert out["status"] == "completed"
    assert out["taskId"] == "T7"
    assert out["finalState"]["isQuarantined"] is True


@respx.mock
async def test_events_action_no_wait_returns_taskid():
    _auth()
    respx.post(f"{API_URL}/v1.0/action/event").mock(
        return_value=httpx.Response(
            200, json={"responseData": [{"eventId": "E1", "entityId": "ENT1", "taskId": "T7"}]}
        )
    )
    out = await events.events_action(
        _settings(), event_ids=["E1"], event_action_name="quarantine", wait=False
    )
    assert out["responseData"][0]["taskId"] == "T7"


@respx.mock
async def test_events_get_task_status_normalized():
    _auth()
    respx.get(f"{API_URL}/v1.0/task/T7").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseData": {
                    "actions": [{"action_status": "completed"}],
                    "status": "inprogress",
                }
            },
        )
    )
    out = await events.events_get_task_status(_settings(), task_id="T7")
    assert out["status"] == "completed"


@respx.mock
async def test_events_find_scan_cap_hit():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 999, "scrollId": "S1"},
                "responseData": [{**_event("E1"), "senderAddress": "bad@x.com"}],
            },
        )
    )
    out = await events.events_find(
        _settings(), sender="bad@x.com", start_date="2026-06-01T00:00:00Z", max_pages=1
    )
    assert out["scanCapHit"] is True
    assert out["pagesScanned"] == 1
    assert len(out["matches"]) == 1


@respx.mock
async def test_action_body_uses_scalars():
    _auth()
    route = respx.post(f"{API_URL}/v1.0/action/event").mock(
        return_value=httpx.Response(
            200, json={"responseData": [{"eventId": "E1", "entityId": "ENT1", "taskId": "T7"}]}
        )
    )
    await events.events_action(
        _settings(),
        event_ids=["E1"],
        event_action_name="quarantine",
        event_action_param="spam",
        wait=False,
    )
    import json as _json

    body = _json.loads(route.calls.last.request.read())
    rd = body["requestData"]
    assert rd["eventIds"] == ["E1"]
    assert rd["eventActionName"] == "quarantine"  # scalar, not ["quarantine"]
    assert rd["eventActionParam"] == "spam"  # scalar, not ["spam"]
    assert "entityType" not in rd  # events have no entityType
    assert "scope" not in rd


@respx.mock
async def test_events_find_text_contains_only_reports_contains_mode():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 1, "scrollId": ""},
                "responseData": [
                    {**_event("E1"), "description": "Spam from someone - widget invoice attached"}
                ],
            },
        )
    )
    out = await events.events_find(
        _settings(), text_contains="invoice", start_date="2026-06-01T00:00:00Z"
    )
    assert out["matchMode"] == "contains" and len(out["matches"]) == 1


@respx.mock
async def test_events_find_event_id_reports_exact_mode():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 1, "scrollId": ""},
                "responseData": [_event("E1")],
            },
        )
    )
    out = await events.events_find(_settings(), event_id="E1", start_date="2026-06-01T00:00:00Z")
    assert out["matchMode"] == "exact"


@respx.mock
async def test_events_action_bulk_returns_summary():
    _auth()
    respx.post(f"{API_URL}/v1.0/action/event").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseData": [
                    {"eventId": "E1", "entityId": "ENT1", "taskId": "T1"},
                    {"eventId": "E2", "entityId": "ENT2", "taskId": "T2"},
                ]
            },
        )
    )
    for tid in ("T1", "T2"):
        respx.get(f"{API_URL}/v1.0/task/{tid}").mock(
            return_value=httpx.Response(
                200, json={"responseData": {"actions": [{"action_status": "completed"}]}}
            )
        )
    for eid in ("ENT1", "ENT2"):
        respx.get(f"{API_URL}/v1.0/search/entity/{eid}").mock(
            return_value=httpx.Response(
                200,
                json={
                    "responseData": [
                        {
                            "entityInfo": {"entityId": eid, "entityActionState": "quarantined"},
                            "entityPayload": {"isQuarantined": True},
                        }
                    ]
                },
            )
        )
    out = await events.events_action(
        _settings(),
        event_ids=["E1", "E2"],
        event_action_name="quarantine",
        timeout=0,
    )
    assert out["summary"]["total"] == 2 and out["summary"]["completed"] == 2
    assert {t["entityId"] for t in out["tasks"]} == {"ENT1", "ENT2"}


@respx.mock
async def test_events_find_limit_caps_and_truncates():
    _auth()
    ev = {**_event("E1"), "senderAddress": "bad@x.com"}
    route = respx.post(f"{API_URL}/v1.0/event/query").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 99, "scrollId": "S1"},
                    "responseData": [ev, ev, ev],
                },
            ),
            httpx.Response(
                200,
                json={
                    "responseEnvelope": {"recordsNumber": 99, "scrollId": "S2"},
                    "responseData": [ev],
                },
            ),
        ]
    )
    out = await events.events_find(
        _settings(), sender="bad@x.com", start_date="2026-06-01T00:00:00Z", limit=2
    )
    assert len(out["matches"]) == 2
    assert out["truncated"] is True
    assert out["pagesScanned"] == 1  # early-stopped after the first page
    assert route.call_count == 1  # did NOT fetch the second page


@respx.mock
async def test_events_find_not_truncated_when_fully_scanned():
    _auth()
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "responseEnvelope": {"recordsNumber": 1, "scrollId": ""},
                "responseData": [{**_event("E1"), "senderAddress": "bad@x.com"}],
            },
        )
    )
    out = await events.events_find(
        _settings(), sender="bad@x.com", start_date="2026-06-01T00:00:00Z"
    )
    assert out["truncated"] is False
    assert len(out["matches"]) == 1


@respx.mock
async def test_events_find_truncated_when_last_page_is_cut():
    _auth()
    ev = {**_event("E1"), "senderAddress": "bad@x.com"}
    respx.post(f"{API_URL}/v1.0/event/query").mock(
        return_value=httpx.Response(
            200, json={"responseEnvelope": {"recordsNumber": 3}, "responseData": [ev, ev, ev]}
        )
    )
    out = await events.events_find(
        _settings(), sender="bad@x.com", start_date="2026-06-01T00:00:00Z", limit=2
    )
    assert len(out["matches"]) == 2
    assert out["truncated"] is True


@respx.mock
@pytest.mark.parametrize("poll_fails", [True, False])
async def test_events_action_survives_failed_follow_up_reads(poll_fails):
    """The action was accepted, so a failed poll or entity read must not raise or say failed."""
    _auth()
    respx.post(f"{API_URL}/v1.0/action/event").mock(
        return_value=httpx.Response(
            200, json={"responseData": [{"entityId": "ENT1", "taskId": "T7"}]}
        )
    )
    done = {"responseData": {"actions": [{"action_status": "completed"}]}}
    respx.get(f"{API_URL}/v1.0/task/T7").mock(
        side_effect=httpx.ReadTimeout("") if poll_fails else [httpx.Response(200, json=done)]
    )
    respx.get(f"{API_URL}/v1.0/search/entity/ENT1").mock(
        return_value=httpx.Response(500, text="boom")
    )
    out = await events.events_action(
        _settings(), event_ids=["E1"], event_action_name="quarantine", timeout=0
    )
    assert out["taskId"] == "T7"
    assert out["status"] == ("unknown" if poll_fails else "completed")
    assert ("task poll failed: ReadTimeout" in out["message"]) is poll_fails
    assert "final state not read: ApiError" in out["message"]
    assert out["finalState"] is None and out["finalStateSettled"] is False
