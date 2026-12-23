from typing import Any

from ..client import HarmonyClient
from ..config import Settings
from ..errors import HarmonyError
from ._common import DESTRUCTIVE, READ_ONLY, acquire_client, path_segment, require_confirm

_URLREP_TYPES = ("allow-url", "allow-domain", "block-url", "block-domain")
_DLP_TYPES = ("hash", "text_content", "sender_email", "recipient_email")


def _validate_type(family: str, exception_type: str, allowed: tuple[str, ...]) -> None:
    if exception_type not in allowed:
        raise HarmonyError(f"{family} exception_type must be one of: " + ", ".join(allowed))


# -- URL Reputation (/v1.0/sectool-exceptions/avanan_url) --


async def urlrep_list(
    settings: Settings, exception_type: str, client: HarmonyClient | None = None
) -> dict[str, Any]:
    """List URL-reputation exceptions for one type
    (allow-url | allow-domain | block-url | block-domain)."""
    _validate_type("urlrep", exception_type, _URLREP_TYPES)
    async with acquire_client(settings, client) as c:
        return await c.get(f"/v1.0/sectool-exceptions/avanan_url/exceptions/{exception_type}")


async def urlrep_get(
    settings: Settings,
    exception_type: str,
    exception_str: str,
    client: HarmonyClient | None = None,
) -> dict[str, Any]:
    """Get a single URL-reputation exception."""
    _validate_type("urlrep", exception_type, _URLREP_TYPES)
    async with acquire_client(settings, client) as c:
        return await c.get(
            f"/v1.0/sectool-exceptions/avanan_url/exceptions/{exception_type}/{path_segment(exception_str)}"
        )


async def urlrep_create(
    settings: Settings,
    exception_type: str,
    fields: dict[str, Any],
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Create a URL-reputation exception. ``fields`` must include ``exception_str``;
    may include ``comment``, ``entity_type``, ``entity_id``, ``file_name``,
    ``created_by_email``, ``is_exclusive``."""
    _validate_type("urlrep", exception_type, _URLREP_TYPES)
    if exception_type.startswith("allow-"):
        require_confirm(confirm, f"Creating an exception of type {exception_type}")
    # Validated kwarg wins: drop any caller-supplied "exception_type" in fields so it
    # cannot bypass _validate_type by overriding the path-bearing value.
    request_data = {
        "exception_type": exception_type,
        **{k: v for k, v in fields.items() if k != "exception_type"},
    }
    async with acquire_client(settings, client) as c:
        return await c.post(
            "/v1.0/sectool-exceptions/avanan_url",
            json={"requestData": request_data},
            bucket="exceptions_other",
        )


async def urlrep_update(
    settings: Settings,
    exception_type: str,
    fields: dict[str, Any],
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Update a URL-reputation exception. ``fields`` must include ``exception_str`` and
    may include ``exception_payload`` (the conditions to overwrite)."""
    _validate_type("urlrep", exception_type, _URLREP_TYPES)
    if exception_type.startswith("allow-"):
        require_confirm(confirm, f"Updating an exception of type {exception_type}")
    # Validated kwarg wins: drop any caller-supplied "exception_type" in fields so it
    # cannot bypass _validate_type by overriding the path-bearing value.
    request_data = {
        "exception_type": exception_type,
        **{k: v for k, v in fields.items() if k != "exception_type"},
    }
    async with acquire_client(settings, client) as c:
        return await c.put(
            "/v1.0/sectool-exceptions/avanan_url",
            json={"requestData": request_data},
            bucket="exceptions_other",
        )


async def urlrep_delete(
    settings: Settings,
    exception_type: str,
    exception_str: str,
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Delete one URL-reputation exception by (type, str)."""
    _validate_type("urlrep", exception_type, _URLREP_TYPES)
    require_confirm(confirm, "Deleting a urlrep exception")
    async with acquire_client(settings, client) as c:
        return await c.delete(
            "/v1.0/sectool-exceptions/avanan_url/exceptions",
            json={
                "requestData": {
                    "exception_type": exception_type,
                    "exception_str_list": [exception_str],
                }
            },
            bucket="exceptions_other",
        )


# -- DLP (/v1.0/sectool-exceptions/avanan_dlp) --


async def dlp_list(
    settings: Settings, exception_type: str, client: HarmonyClient | None = None
) -> dict[str, Any]:
    """List DLP exceptions for one type
    (hash | text_content | sender_email | recipient_email)."""
    _validate_type("dlp", exception_type, _DLP_TYPES)
    async with acquire_client(settings, client) as c:
        return await c.get(f"/v1.0/sectool-exceptions/avanan_dlp/exceptions/{exception_type}")


async def dlp_get(
    settings: Settings,
    exception_type: str,
    exception_str: str,
    client: HarmonyClient | None = None,
) -> dict[str, Any]:
    """Get a single DLP exception."""
    _validate_type("dlp", exception_type, _DLP_TYPES)
    async with acquire_client(settings, client) as c:
        return await c.get(
            f"/v1.0/sectool-exceptions/avanan_dlp/exceptions/{exception_type}/{path_segment(exception_str)}"
        )


async def dlp_create(
    settings: Settings,
    exception_type: str,
    fields: dict[str, Any],
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Create a DLP exception. ``fields`` must include ``exception_str``."""
    _validate_type("dlp", exception_type, _DLP_TYPES)
    # Every DLP exception lets matching mail skip DLP, so all types count as allow-type.
    require_confirm(confirm, f"Creating an exception of type {exception_type}")
    # Validated kwarg wins: drop any caller-supplied "exception_type" in fields so it
    # cannot bypass _validate_type by overriding the path-bearing value.
    request_data = {
        "exception_type": exception_type,
        **{k: v for k, v in fields.items() if k != "exception_type"},
    }
    async with acquire_client(settings, client) as c:
        return await c.post(
            "/v1.0/sectool-exceptions/avanan_dlp",
            json={"requestData": request_data},
            bucket="exceptions_other",
        )


async def dlp_update(
    settings: Settings,
    exception_type: str,
    fields: dict[str, Any],
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Update a DLP exception. ``fields`` must include ``exception_str`` and may
    include ``exception_payload`` (the conditions to overwrite)."""
    _validate_type("dlp", exception_type, _DLP_TYPES)
    # Every DLP exception lets matching mail skip DLP, so all types count as allow-type.
    require_confirm(confirm, f"Updating an exception of type {exception_type}")
    # Validated kwarg wins: drop any caller-supplied "exception_type" in fields so it
    # cannot bypass _validate_type by overriding the path-bearing value.
    request_data = {
        "exception_type": exception_type,
        **{k: v for k, v in fields.items() if k != "exception_type"},
    }
    async with acquire_client(settings, client) as c:
        return await c.put(
            "/v1.0/sectool-exceptions/avanan_dlp",
            json={"requestData": request_data},
            bucket="exceptions_other",
        )


async def dlp_delete(
    settings: Settings,
    exception_type: str,
    exception_str: str,
    client: HarmonyClient | None = None,
    confirm: bool = False,
) -> dict[str, Any]:
    """Delete one DLP exception by (type, str)."""
    _validate_type("dlp", exception_type, _DLP_TYPES)
    require_confirm(confirm, "Deleting a dlp exception")
    async with acquire_client(settings, client) as c:
        return await c.delete(
            "/v1.0/sectool-exceptions/avanan_dlp/exceptions",
            json={
                "requestData": {
                    "exception_type": exception_type,
                    "exception_str_list": [exception_str],
                }
            },
            bucket="exceptions_other",
        )


def register(app, settings: Settings, client: HarmonyClient | None = None) -> None:
    # URL Reputation
    @app.tool(name="urlrep_list", annotations=READ_ONLY)
    async def _u_list(exception_type: str) -> dict[str, Any]:
        """List URL-reputation exceptions for one type
        (allow-url | allow-domain | block-url | block-domain)."""
        return await urlrep_list(settings, exception_type, client=client)

    @app.tool(name="urlrep_get", annotations=READ_ONLY)
    async def _u_get(exception_type: str, exception_str: str) -> dict[str, Any]:
        """Get a single URL-reputation exception."""
        return await urlrep_get(settings, exception_type, exception_str, client=client)

    @app.tool(name="urlrep_create", annotations=DESTRUCTIVE)
    async def _u_create(
        exception_type: str, fields: dict[str, Any], confirm: bool = False
    ) -> dict[str, Any]:
        """Create a URL-reputation exception. fields must include exception_str.
        The allow-* types need confirm=true."""
        return await urlrep_create(settings, exception_type, fields, client=client, confirm=confirm)

    @app.tool(name="urlrep_update", annotations=DESTRUCTIVE)
    async def _u_update(
        exception_type: str, fields: dict[str, Any], confirm: bool = False
    ) -> dict[str, Any]:
        """Update a URL-reputation exception. fields must include exception_str.
        The allow-* types need confirm=true."""
        return await urlrep_update(settings, exception_type, fields, client=client, confirm=confirm)

    @app.tool(name="urlrep_delete", annotations=DESTRUCTIVE)
    async def _u_delete(
        exception_type: str, exception_str: str, confirm: bool = False
    ) -> dict[str, Any]:
        """Delete one URL-reputation exception by (type, str). Needs confirm=true."""
        return await urlrep_delete(
            settings, exception_type, exception_str, client=client, confirm=confirm
        )

    # DLP
    @app.tool(name="dlp_list", annotations=READ_ONLY)
    async def _d_list(exception_type: str) -> dict[str, Any]:
        """List DLP exceptions for one type
        (hash | text_content | sender_email | recipient_email)."""
        return await dlp_list(settings, exception_type, client=client)

    @app.tool(name="dlp_get", annotations=READ_ONLY)
    async def _d_get(exception_type: str, exception_str: str) -> dict[str, Any]:
        """Get a single DLP exception."""
        return await dlp_get(settings, exception_type, exception_str, client=client)

    @app.tool(name="dlp_create", annotations=DESTRUCTIVE)
    async def _d_create(
        exception_type: str, fields: dict[str, Any], confirm: bool = False
    ) -> dict[str, Any]:
        """Create a DLP exception. fields must include exception_str.
        Needs confirm=true."""
        return await dlp_create(settings, exception_type, fields, client=client, confirm=confirm)

    @app.tool(name="dlp_update", annotations=DESTRUCTIVE)
    async def _d_update(
        exception_type: str, fields: dict[str, Any], confirm: bool = False
    ) -> dict[str, Any]:
        """Update a DLP exception. fields must include exception_str.
        Needs confirm=true."""
        return await dlp_update(settings, exception_type, fields, client=client, confirm=confirm)

    @app.tool(name="dlp_delete", annotations=DESTRUCTIVE)
    async def _d_delete(
        exception_type: str, exception_str: str, confirm: bool = False
    ) -> dict[str, Any]:
        """Delete one DLP exception by (type, str). Needs confirm=true."""
        return await dlp_delete(
            settings, exception_type, exception_str, client=client, confirm=confirm
        )
