# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0] - 2026-12-25

### Changed (breaking)
- With an API key that has several scopes and a blank `CHECKPOINT_SCOPE`, every write is now refused with an error that lists the scopes. Since 0.2.0 it was sent with all of them. Reads still cover every scope. To make changes, set `CHECKPOINT_SCOPE` and restart the server.

### Fixed
- `scripts\setup.ps1` now stops with uv's exit code when `uv venv` or `uv pip install` fails. It went on and printed "Setup complete".
- `scripts/run.sh http` and `scripts\run.ps1 http` without a port now use `MCP_HTTP_PORT`. They always passed `--port 8765`, which overrode the setting.
- A lowercase `LOG_LEVEL` such as `info` no longer stops the server from starting.
- `entities_download` now decodes an encoded `filename*=UTF-8''...` header. The name came back with the `UTF-8''` prefix and percent escapes in it.
- Event descriptions are no longer mangled when an embedded token has a `}` in its label or a nested object, so `events_find` with `text_contains` matches them. A token that is not valid JSON now stays in the text instead of being removed.
- The `timeout` of a waiting `events_action` or `entities_action` now counts the time spent in status requests and retries, not only the pauses between them. If no status request answered in time, the task has status `unknown` and `timedOut: true`.
- The client-side rate limit now holds for parallel calls: each waits for its own slot. Callers that found the bucket empty used to go together, so parallel exception writes could exceed the documented rate.
- A rate limit reply (429) whose `Retry-After` is a date or otherwise not a usable number now waits 1 second and retries, instead of failing with "could not convert string to float". A wait longer than 30 seconds is no longer slept through: the call fails at once with a rate limit error that names the wait.
- `events_find` now sets `truncated: true` when `limit` cuts the matches on the last page of the search. It reported `false` there.
- `events_find` and `entities_find` with only `end_date` now search the 30 days before it. The start was always 30 days before now, so an older `end_date` gave an impossible range. An `end_date` that is not ISO 8601 is now refused unless `start_date` is set.
- `count_only` on `events_query` and `entities_query` now builds its histogram from up to 500 records instead of the first page only (so it may send several requests), adds `histogramSampleSize`, and sets `truncated: true` when the histogram covers fewer records than `recordsNumber`.
- `events_query` and `entities_query` no longer return a `scrollId` when `limit` or `max_records` cut the fetched page, because continuing from it skipped the records that were cut. They set `truncated: true` instead. To page by hand, set `limit=500` so that whole pages come back.
- `events_action` and `entities_action` no longer raise, or report `failed`, when the action was accepted and only the follow-up check failed. A task that cannot be read now has status `unknown` (bulk calls count it in the new `summary.unknown`, no longer in `summary.failed`) and keeps its `taskId`. If the entity cannot be read, `finalState` is null, `finalStateSettled` is false and `message` says why.

### Removed
- `checkpoint_harmony_mcp.__version__`, which still said 0.1.0. To read the installed version, use `importlib.metadata.version("checkpoint-harmony-mcp")`.

### CI
- The release build installs its build backend and that backend's dependencies only at the versions and hashes in `uv.lock`. The separate twine step is gone from the build job, because the publish action checks the package metadata itself.

## [0.3.0] - 2026-12-24

### Changed (breaking)
- Restore, dismiss, `severityChange`, every exception update or delete, and creating an exception that lets mail through (`whitelist`, `spam_whitelist`, `allow-url`, `allow-domain`, all DLP types) now need `confirm=true`. `events_action` and `entities_action` accept only the documented action names.
- Exception tools refuse a `fields` entry that names the exception type, in any case or with other separators, nested values included. `exception_type` used to be dropped silently and other spellings were sent on to the API.

### Security
- Exception types are validated and every id is URL-encoded, so a crafted value can no longer send a request to a different API endpoint. URL Reputation and DLP lookups by full URL are now sent with the slashes encoded.
- A configuration error at startup no longer prints part of the client secret.
- Every tool now carries MCP `readOnlyHint` / `destructiveHint` annotations, so clients can tell reads from writes.

### CI
- Releases are tested and built in a job without publishing rights. Actions are pinned to full commit SHAs, and twine, uv and the build backend to exact versions.

## [0.2.5] - 2026-11-05

### Changed
- Moved to **fastmcp 4** (from 3.4) (mcp SDK 2.3). Tool input schemas now carry `additionalProperties: false`, so calls with unexpected arguments are rejected.
- Dependency updates, including security fixes: authlib 1.9.1, joserfc 1.7.6, opentelemetry-api 1.45.1, mcp 1.30.

### CI
- Workflows run with a read-only token by default; jobs that publish get only the grants they need.
- ruff pinned at 0.17.3 with a `ruff format --check` step; the codebase is formatted.
- Lint rules now match the other servers (`E, F, I, UP, B, W`); Dependabot runs weekly.

## [0.2.4] - 2026-06-06

First published release on PyPI. No functional changes to the MCP tools since 0.2.3 —
this release covers packaging and repository hardening.

### Changed
- CI installs dependencies via `uv sync` + runs through `uv run`, replacing a
  `uv pip install --system` step that failed on the runner's externally-managed
  system Python (PEP 668).
- The publish workflow now verifies the pushed tag matches the `pyproject.toml` version
  and runs `twine check` on the built artifacts before uploading.

### Removed
- Internal development docs (design specs and plans) and the vendored OpenAPI spec are no
  longer tracked in the repository.

[0.2.4]: https://github.com/Space-C0wboy/Checkpoint-Harmony-Email-MCP-Server/releases/tag/v0.2.4

## [0.2.3] - 2026-06-06

### Changed
- `events_find` now caps results to a `limit` (default 25), stopping the page scan early
  once enough matches are collected, and returns a `truncated` flag (`true` when the limit
  or the page-scan cap was hit). This prevents oversized responses when a sender matches
  thousands of events. `entities_find` was already capped.

[0.2.3]: https://github.com/Space-C0wboy/Checkpoint-Harmony-Email-MCP-Server/releases/tag/v0.2.3

## [0.2.2] - 2026-06-06

### Changed
- `entities_find` and `events_find` now filter **server-side** and default to the **last
  30 days** when `start_date` is omitted. Matching tries exact first and falls back to
  contains, reported via a new `matchMode` field (`exact` | `contains` | `none`).
  `entities_find` uses precise `entityExtendedFilter` operators and no longer returns
  `pagesScanned`/`scanCapHit`; `events_find` narrows via the `description` filter (or
  `eventIds` for `event_id`) and retains `pagesScanned`/`scanCapHit`. `entities_find`
  also gains `limit`/`max_records` and an `entity_id` direct-lookup short-circuit.

### Fixed
- `entities_query`'s `extended_filter` is now a properly-typed array, so MCP clients
  serialize it as JSON instead of a rejected string; it also accepts a JSON string
  defensively. Server-side entity filtering is now usable directly.

[0.2.2]: https://github.com/Space-C0wboy/Checkpoint-Harmony-Email-MCP-Server/releases/tag/v0.2.2

## [0.2.1] - 2026-06-06

### Fixed
- Reverted a v0.2.0 regression that sent `events_action`/`entities_action` action names
  and params as JSON arrays and dropped the required `entityType` field, which caused the
  live API to reject quarantine/restore. Action bodies now use scalar enum names and
  scalar params again; `entities_action` again requires `entity_type` (the entity's
  `saasEntityType`, e.g. `office365_emails_email`).
- Corrected `urlrep_delete`/`dlp_delete` to delete exceptions via
  `DELETE /v1.0/sectool-exceptions/{family}/exceptions` with a
  `{requestData: {exception_type, exception_str_list}}` body. The previous
  `POST .../exceptions` call with an `exception_str` field was rejected by the API
  ("Exception is invalid!").

[0.2.1]: https://github.com/Space-C0wboy/Checkpoint-Harmony-Email-MCP-Server/releases/tag/v0.2.1

## [0.2.0] - 2026-06-05

### Changed (breaking)
- **Action body wire shape:** `eventActionName`/`entityActionName` and their `…Param`
  fields are now sent as JSON arrays per the API reference. Tool argument signatures
  are unchanged (callers still pass a single string); wrapping happens internally.
- **Removed undocumented body/query fields:** dropped the `entity_type=` kwarg from
  `entities_action`, the `scope=` kwarg from `events_action` / `entities_action` /
  all five `exceptions_*` tools, and the `exc_id=` query plumbing in `exceptions_list`.
  None of these appeared in the API reference. Pass scope via `CHECKPOINT_SCOPE`
  or the `scopes` header — never in the body.
- **Bulk action return shape:** when `events_action`/`entities_action` is called with
  multiple IDs and `wait=True`, it now returns `{tasks: [...], summary: {...}}`
  aggregated across all returned tasks. Single-ID + wait still returns the legacy
  `{taskId, status, finalState, raw}` shape.

### Added
- 10 sectool exception tools across two families: **URL Reputation**
  (`urlrep_list/get/create/update/delete` with types `allow-url`, `allow-domain`,
  `block-url`, `block-domain`) and **DLP** (`dlp_list/get/create/update/delete`
  with types `hash`, `text_content`, `sender_email`, `recipient_email`).
- `entities_download` — fetch a secured-entity message as an `.eml`
  (returns `{filename, contentType, sizeBytes, base64}`).
- Proactive client-side rate limiting per the documented limits: 1 rps for
  Anti-Phishing exception writes; 10 rps for URL-rep + DLP exception writes.
- Documented additional `events_action` verbs (`dismiss`, `severityChange`,
  `senttoadmin`) and the `entityExtendedFilter` operator set
  (`is/contains/startsWith/isEmpty/isNot/notContains/isNotEmpty/greaterThan/lessThan`).
- `exceptions_*` tools now accept `spam_whitelist` alongside `whitelist`/`blacklist`.

### Fixed
- Scope auto-discovery: multiple discovered scopes are now joined with commas (per
  the API reference) instead of raising. Multi-scope keys work without manual config.
- Auth: prefer the documented `expiresIn`; if absent, parse the ISO `expires`
  timestamp; if both are absent, fall back to the prior 3600 s default.

[0.2.0]: https://github.com/Space-C0wboy/Checkpoint-Harmony-Email-MCP-Server/releases/tag/v0.2.0

## [0.1.0] - 2026-06-05

Initial release.

### Added
- 15 MCP tools across four areas of the Harmony Email & Collaboration smart-api (v1.50):
  - **Scopes:** `scopes_list`.
  - **Security Events:** `events_get_by_id`, `events_query`, `events_find`,
    `events_action`, `events_get_task_status`.
  - **Secured Entities:** `entities_get_by_id`, `entities_query`, `entities_find`,
    `entities_action`.
  - **Exceptions:** `exceptions_list`, `exceptions_get`, `exceptions_create`,
    `exceptions_update`, `exceptions_delete`.
- Client-credentials auth with token caching/refresh and **automatic scope discovery**
  (optional `CHECKPOINT_SCOPE`).
- Chat-friendly query output: compact summaries, `limit`, `max_records` auto-pagination
  (cap 500), `count_only` histograms, and `full` raw mode.
- `*_find` tools for locating a specific message/event by sender, recipient, subject,
  message-ID, or entity-ID.
- Action tools that wait for task completion by default and return the final entity state;
  normalized task status.
- stdio and HTTP transports; `respx`-mocked test suite; CI on push/PR.

[0.1.0]: https://github.com/Space-C0wboy/Checkpoint-Harmony-Email-MCP-Server/releases/tag/v0.1.0
