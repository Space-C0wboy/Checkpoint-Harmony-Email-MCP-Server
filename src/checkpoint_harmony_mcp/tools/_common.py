import asyncio
import json
import re
import time as _time_mod
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from ..config import Settings
from ..errors import HarmonyError

if TYPE_CHECKING:
    from ..client import HarmonyClient


@asynccontextmanager
async def acquire_client(
    settings: Settings, client: "HarmonyClient | None"
) -> AsyncIterator["HarmonyClient"]:
    """Yield a shared client if provided, else a short-lived one bound to settings.

    A provided (shared) client is NOT closed here -- its lifetime is owned by the
    caller (the server). A short-lived client is opened and closed per call.
    """
    from ..client import HarmonyClient

    if client is not None:
        yield client
    else:
        async with HarmonyClient(settings) as owned:
            yield owned


# MCP tool annotations. Every write here releases, removes or overwrites something, or changes
# what gets filtered, so all of them count as destructive.
READ_ONLY = {"readOnlyHint": True}
DESTRUCTIVE = {"readOnlyHint": False, "destructiveHint": True}


def may_hold_instructions(param: Any) -> bool:
    """Whether an action parameter is an object or list, or a string holding one as JSON."""
    return isinstance(param, (dict, list)) or (
        isinstance(param, str) and param.lstrip().startswith(("{", "["))
    )


def require_confirm(confirm: bool, action: str) -> None:
    """Block a call that releases mail, loosens filtering or deletes an entry unless confirmed."""
    if not confirm:
        raise HarmonyError(
            f"{action} was not sent: it needs confirm=true. Check the target with the user first."
        )


_TYPE_KEYS = {"exceptiontype", "exctype"}


def reject_type_keys(fields: Any, also: frozenset[str] = frozenset({"type"})) -> None:
    """Refuse a second exception type in ``fields``: the checked argument is the only one.

    A plain ``type`` is refused at the top level only; deeper it may be a real condition.
    """
    if isinstance(fields, dict):
        bad = [k for k in fields if re.sub(r"[\W_]", "", k).lower() in _TYPE_KEYS | also]
        if bad:
            raise HarmonyError(f"fields may not set {bad}: use the exception type argument instead")
        fields = list(fields.values())
    if isinstance(fields, list):
        for value in fields:
            reject_type_keys(value, also=frozenset())


def path_segment(value: Any) -> str:
    """Encode an id so it stays one URL path segment and cannot reach another endpoint."""
    text = str(value)
    if text in ("", ".", ".."):  # quote() leaves dots alone and the URL would be normalised
        raise HarmonyError(f"{text!r} is not a valid id")
    return quote(text, safe="")


_DEFAULT_WINDOW_DAYS = 30


def default_window(start_date: str | None, end_date: str | None = None) -> str:
    """Return ``start_date`` if provided, else an ISO-8601 UTC timestamp
    ``_DEFAULT_WINDOW_DAYS`` days before ``end_date`` (or now, if that is earlier or
    there is no ``end_date``). Server-side filtering makes a wide default window cheap,
    so callers need not always specify a date."""
    if start_date:
        return start_date
    end = datetime.now(UTC)
    if end_date:
        try:
            given = datetime.fromisoformat(end_date)
        except ValueError:
            raise HarmonyError(
                f"end_date {end_date!r} is not ISO 8601: fix it or also set start_date"
            ) from None
        end = min(end, given if given.tzinfo else given.replace(tzinfo=UTC))
    past = end.astimezone(UTC) - timedelta(days=_DEFAULT_WINDOW_DAYS)
    return past.strftime("%Y-%m-%dT%H:%M:%SZ")


def _without_cursor(envelope: Any) -> Any:
    """Drop ``scrollId``: it points past the whole page, so after a cut it would skip records."""
    if not isinstance(envelope, dict):
        return envelope
    return {k: v for k, v in envelope.items() if k != "scrollId"}


def apply_view(
    resp: dict[str, Any],
    limit: int,
    full: bool,
    compactor: Callable[[dict[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    """Trim ``responseData`` to ``limit`` records and, unless ``full``, map each
    record through ``compactor``. All other keys are preserved, except that when
    records are cut, ``truncated`` is set and the envelope loses its ``scrollId``. Returns ``resp`` unchanged when there is no non-empty list under
    ``responseData``. Does not mutate the input.
    """
    data = resp.get("responseData")
    if not isinstance(data, list) or not data:
        return resp
    # Clamp to avoid negative-index surprises (e.g. limit=-1 dropping the last record).
    sliced = data[: max(limit, 0)]
    new_data = sliced if full else [compactor(r) for r in sliced]
    out = {**resp, "responseData": new_data}
    if len(sliced) < len(data):
        out["truncated"] = True
        if "responseEnvelope" in out:
            out["responseEnvelope"] = _without_cursor(out["responseEnvelope"])
    return out


_JSON = json.JSONDecoder()
# shortcut: a longer token stays raw. The cap keeps many bad tokens from costing quadratic time.
_MAX_TOKEN = 10_000


def clean_description(text):
    """Replace Harmony embedded-entity tokens (``#{...json...}``) with their human
    label, leaving surrounding text intact. A token that is not valid JSON stays as it is.
    Non-strings / token-free text pass through."""
    if not isinstance(text, str) or "#{" not in text:
        return text
    out: list[str] = []
    done = 0
    start = text.find("#{")
    while start != -1:
        # The decoder finds the end of the token: a "}" may sit in a label or a nested object.
        try:
            obj, size = _JSON.raw_decode(text[start + 1 : start + 1 + _MAX_TOKEN])
        except (ValueError, RecursionError):
            start = text.find("#{", start + 2)
            continue
        out += text[done:start], str(obj.get("label") or obj.get("display") or "")
        done = end = start + 1 + size
        start = text.find("#{", end)
    return "".join(out) + text[done:]


def _cmp(actual: Any, expected: str, mode: str) -> bool:
    e = (expected or "").lower()
    if mode == "exact":
        return isinstance(actual, str) and actual.lower() == e
    if mode == "contains":
        return isinstance(actual, str) and e in actual.lower()
    if mode == "in":
        return isinstance(actual, list) and any(
            isinstance(x, str) and x.lower() == e for x in actual
        )
    return False


def record_matches(comparisons: "list[tuple[Any, str, str]]") -> bool:
    """AND of (actual, expected, mode) comparisons. mode in {'exact','contains','in'};
    all case-insensitive. Caller includes only the filters that were provided."""
    return all(_cmp(actual, expected, mode) for actual, expected, mode in comparisons)


def normalize_task_status(task_json: dict[str, Any]) -> dict[str, Any]:
    """Derive a reliable task status from the inner per-action statuses (the outer
    ``status`` lags). Returns {status, message, actions, raw}."""
    actions = (task_json.get("responseData") or {}).get("actions") or []
    statuses = [a.get("action_status") for a in actions]
    if any(s == "failed" for s in statuses):
        status = "failed"
    elif actions and all(s == "completed" for s in statuses):
        status = "completed"
    else:
        status = "inprogress"
    inner = [
        {
            "name": a.get("action_name"),
            "status": a.get("action_status"),
            "message": a.get("action_message"),
        }
        for a in actions
    ]
    message = "; ".join(filter(None, (a.get("action_message") for a in actions)))
    return {"status": status, "message": message, "actions": inner, "raw": task_json}


_MAX_RECORDS_CAP = 500


async def paginate(client, path, request_data, max_records):
    """POST {requestData: request_data} to ``path``, follow ``scrollId`` and aggregate
    ``responseData`` up to ``max_records`` (clamped to 500). Returns
    (records, last_envelope, truncated). ``truncated`` is True if the cap was hit while
    more records remained. The envelope has no ``scrollId`` when the cap cut a page."""
    cap = max(1, min(int(max_records), _MAX_RECORDS_CAP))
    records: list[Any] = []
    envelope: dict[str, Any] = {}
    rd = dict(request_data)
    truncated = False
    while True:
        resp = await client.post(path, json={"requestData": rd})
        envelope = resp.get("responseEnvelope") or {}
        page = resp.get("responseData") or []
        records.extend(page)
        scroll = envelope.get("scrollId")
        total = envelope.get("recordsNumber")
        if len(records) >= cap:
            # Only truncated if records beyond the cap actually remain. If the cap
            # happens to equal the total available, nothing is dropped.
            exhausted = isinstance(total, int) and cap >= total
            truncated = bool(scroll) and len(page) > 0 and not exhausted
            if len(records) > cap:
                truncated = True
                envelope = _without_cursor(envelope)
                records = records[:cap]
            break
        if isinstance(total, int) and len(records) >= total:
            break
        if not page or not scroll:
            break
        rd = {**request_data, "scrollId": scroll}
    return records, envelope, truncated


async def count_histogram(client, path, request_data, key):
    """Count records by ``key(record)`` over up to 500 records. ``recordsNumber`` is the
    total for the whole query, so ``truncated`` is set when the histogram covers less."""
    records, envelope, truncated = await paginate(client, path, request_data, _MAX_RECORDS_CAP)
    total = envelope.get("recordsNumber")
    out = {
        "recordsNumber": total,
        "histogram": dict(Counter(key(r) or "unknown" for r in records)),
        "histogramSampleSize": len(records),
    }
    if truncated or (isinstance(total, int) and len(records) < total):
        out["truncated"] = True
    return out


async def wait_for_task(client, task_id, timeout=60, interval=5):
    """Poll /v1.0/task/{task_id}, normalizing status, until terminal or ``timeout``
    seconds. Returns the normalized status dict; sets ``timedOut`` True on timeout.
    Request time counts toward ``timeout``; the last poll may run past it by up to
    ``interval`` seconds (at least 1). Status is ``unknown`` if no poll answered in time."""
    deadline = _time_mod.monotonic() + timeout
    norm = {
        "status": "unknown",
        "message": "task status not read before the timeout. The action was accepted: check "
        "events_get_task_status before repeating it.",
    }
    while True:
        # A slow or retried request must not outlast the deadline.
        limit = max(deadline - _time_mod.monotonic(), interval, 1)
        try:
            task = await asyncio.wait_for(client.get(f"/v1.0/task/{path_segment(task_id)}"), limit)
        except TimeoutError:
            break
        norm = normalize_task_status(task)
        if norm["status"] in ("completed", "failed"):
            return norm
        remaining = deadline - _time_mod.monotonic()
        if remaining <= 0:
            break
        await asyncio.sleep(min(interval, remaining))
    norm["timedOut"] = True
    return norm


async def aggregate_action_results(
    client, rows: list[dict[str, Any]], timeout: int
) -> dict[str, Any]:
    """For a bulk-action ``responseData`` (list of {entityId, taskId, ...}), poll each
    task to terminal status in parallel and fetch each entity's post-action state.
    Returns ``{"tasks": [...], "summary": {total, completed, failed, inProgress, unknown,
    timedOut}}``. The action is already accepted here, so a failed poll gives status
    ``unknown``, not ``failed``, and a failed entity read only leaves ``finalState`` empty."""

    async def _one(row: dict[str, Any]) -> dict[str, Any]:
        tid = row.get("taskId")
        eid = row.get("entityId")
        if tid:
            try:
                norm = await wait_for_task(client, tid, timeout=timeout)
            except Exception as exc:  # noqa: BLE001 -- one task's poll error MUST NOT poison the whole batch
                norm = {
                    "status": "unknown",
                    "message": f"task poll failed: {type(exc).__name__}: {exc}. The action was "
                    "accepted: check events_get_task_status before repeating it.",
                }
        else:
            norm = {"status": "failed", "message": "no taskId"}
        message = norm.get("message")
        final_state = None
        if eid:
            try:
                ent = await client.get(f"/v1.0/search/entity/{path_segment(eid)}")
                ent_row = (ent.get("responseData") or [{}])[0]
                info = ent_row.get("entityInfo") or {}
                payload = ent_row.get("entityPayload") or {}
                final_state = {
                    "entityId": eid,
                    "isQuarantined": payload.get("isQuarantined"),
                    "isRestored": payload.get("isRestored"),
                    "entityActionState": info.get("entityActionState"),
                }
            except Exception as exc:  # noqa: BLE001 -- never let one entity fetch poison the whole result
                note = f"final state not read: {type(exc).__name__}: {exc}"
                message = f"{message}; {note}" if message else note
        return {
            "entityId": eid,
            "taskId": tid,
            "status": norm.get("status"),
            "message": message,
            "finalState": final_state,
            "timedOut": norm.get("timedOut", False),
        }

    tasks = await asyncio.gather(*[_one(r) for r in rows])
    summary = {
        "total": len(tasks),
        "completed": sum(1 for t in tasks if t["status"] == "completed"),
        "failed": sum(1 for t in tasks if t["status"] == "failed"),
        "inProgress": sum(1 for t in tasks if t["status"] == "inprogress"),
        "unknown": sum(1 for t in tasks if t["status"] == "unknown"),
        "timedOut": sum(1 for t in tasks if t["timedOut"]),
    }
    return {"tasks": tasks, "summary": summary}


class TokenBucket:
    """Async-safe token bucket. ``acquire()`` returns after a token is available;
    sleeps proportionally when the bucket is empty."""

    def __init__(self, rate_per_sec: float, burst: int):
        self._rate = float(rate_per_sec)
        self._capacity = float(burst)
        self._tokens = float(burst)
        self._last = _time_mod.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = _time_mod.monotonic()
            self._tokens = min(self._capacity, self._tokens + (now - self._last) * self._rate)
            self._last = now
            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return
            # Sleep with the lock held, so parallel callers queue for one slot each.
            await asyncio.sleep((1.0 - self._tokens) / self._rate)
            self._tokens = 0.0
            self._last = _time_mod.monotonic()
