from typing import Any

from ..client import HarmonyClient
from ..config import Settings
from ..errors import HarmonyError
from ._common import (
    DESTRUCTIVE,
    READ_ONLY,
    acquire_client,
    path_segment,
    reject_type_keys,
    require_confirm,
)

_TYPES = ("whitelist", "blacklist", "spam_whitelist")
_ALLOW_TYPES = ("whitelist", "spam_whitelist")


def _norm_type(exc_type: str) -> str:
    exc_type = exc_type.strip().lower()
    if exc_type not in _TYPES:
        raise HarmonyError("exc_type must be one of: " + ", ".join(_TYPES))
    return exc_type


async def exceptions_list(
    settings: Settings, exc_type: str, client: HarmonyClient | None = None
) -> dict[str, Any]:
    """List exceptions of a given type. Accepted types (case-insensitive):
    'whitelist', 'blacklist', 'spam_whitelist'."""
    exc_type = _norm_type(exc_type)
    async with acquire_client(settings, client) as c:
        return await c.get(f"/v1.0/exceptions/{exc_type}")


async def exceptions_get(
    settings: Settings, exc_type: str, exc_id: str, client: HarmonyClient | None = None
) -> dict[str, Any]:
    """Get a single exception by type and ID."""
    exc_type = _norm_type(exc_type)
    async with acquire_client(settings, client) as c:
        return await c.get(f"/v1.0/exceptions/{exc_type}/{path_segment(exc_id)}")


async def exceptions_create(
    settings: Settings,
    exc_type: str,
    fields: dict[str, Any],
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Create an exception. `fields` are the documented body fields (senderEmail,
    senderDomain, attachmentMd5, subject, comment, actionNeeded, matching flags, etc.).
    Accepted types (case-insensitive): 'whitelist', 'blacklist', 'spam_whitelist'."""
    exc_type = _norm_type(exc_type)
    reject_type_keys(fields)
    if exc_type in _ALLOW_TYPES:
        require_confirm(confirm, f"Creating an exception of type {exc_type}")
    async with acquire_client(settings, client) as c:
        return await c.post(
            f"/v1.0/exceptions/{exc_type}",
            json={"requestData": fields},
            bucket="exceptions_ap",
        )


async def exceptions_update(
    settings: Settings,
    exc_type: str,
    exc_id: str,
    fields: dict[str, Any],
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Update an existing exception by type and ID."""
    exc_type = _norm_type(exc_type)
    reject_type_keys(fields)
    require_confirm(confirm, f"Updating an exception of type {exc_type}")
    async with acquire_client(settings, client) as c:
        return await c.put(
            f"/v1.0/exceptions/{exc_type}/{path_segment(exc_id)}",
            json={"requestData": fields},
            bucket="exceptions_ap",
        )


async def exceptions_delete(
    settings: Settings,
    exc_type: str,
    exc_id: str,
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Delete an exception by type and ID."""
    exc_type = _norm_type(exc_type)
    require_confirm(confirm, "Deleting an exception")
    async with acquire_client(settings, client) as c:
        return await c.post(
            f"/v1.0/exceptions/{exc_type}/delete/{path_segment(exc_id)}",
            bucket="exceptions_ap",
        )


def register(app, settings: Settings, client: HarmonyClient | None = None) -> None:
    @app.tool(name="exceptions_list", annotations=READ_ONLY)
    async def _exceptions_list(exc_type: str) -> dict[str, Any]:
        """List exceptions of a given type ('whitelist'/'blacklist'/'spam_whitelist',
        case-insensitive)."""
        return await exceptions_list(settings, exc_type, client=client)

    @app.tool(name="exceptions_get", annotations=READ_ONLY)
    async def _exceptions_get(exc_type: str, exc_id: str) -> dict[str, Any]:
        """Get a single exception by type and ID."""
        return await exceptions_get(settings, exc_type, exc_id, client=client)

    @app.tool(name="exceptions_create", annotations=DESTRUCTIVE)
    async def _exceptions_create(
        exc_type: str, fields: dict[str, Any], confirm: bool = False
    ) -> dict[str, Any]:
        """Create an exception. fields holds body fields (senderEmail, senderDomain,
        attachmentMd5, subject, comment, actionNeeded, matching flags, etc.). Types
        (case-insensitive): whitelist, blacklist, spam_whitelist. The two whitelist types
        need confirm=true."""
        return await exceptions_create(settings, exc_type, fields, client=client, confirm=confirm)

    @app.tool(name="exceptions_update", annotations=DESTRUCTIVE)
    async def _exceptions_update(
        exc_type: str, exc_id: str, fields: dict[str, Any], confirm: bool = False
    ) -> dict[str, Any]:
        """Update an existing exception by type and ID. Needs confirm=true."""
        return await exceptions_update(
            settings, exc_type, exc_id, fields, client=client, confirm=confirm
        )

    @app.tool(name="exceptions_delete", annotations=DESTRUCTIVE)
    async def _exceptions_delete(
        exc_type: str, exc_id: str, confirm: bool = False
    ) -> dict[str, Any]:
        """Delete an exception by type and ID. Needs confirm=true."""
        return await exceptions_delete(settings, exc_type, exc_id, client=client, confirm=confirm)
