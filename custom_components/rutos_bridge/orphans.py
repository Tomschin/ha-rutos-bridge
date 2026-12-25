"""Entities the router no longer delivers, e.g. of a deleted network or an
uninstalled package. They are only removed when the user says so (Repairs)."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from homeassistant.const import ATTR_RESTORED
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .catalog import GROUPS_BY_KEY, OFF_CHECKS, STATUS_OK, entity_group, item_delivered
from .const import DOMAIN

if TYPE_CHECKING:
    from . import RutosConfigEntry
    from .coordinator import RutosCoordinator

# Missing this long without a break: not just a connection coming back.
ORPHAN_SECONDS = 3600
# Names listed in the Repairs entry.
MAX_NAMES = 30


def orphans_issue_id(entry: RutosConfigEntry) -> str:
    """Id of the Repairs entry."""
    return f"orphans_{entry.entry_id}"


@callback
def find_orphans(
    hass: HomeAssistant, entry: RutosConfigEntry, coordinator: RutosCoordinator
) -> dict[str, str]:
    """Entity id -> name of entities nothing creates any more, although the
    router answers for their feature."""
    if coordinator.data is None or not coordinator.last_update_success:
        return {}
    active = {g.key for g in coordinator.active_groups()}
    off = {c.group for c in OFF_CHECKS if coordinator.switched_off.get(c.group)}
    base = f"{entry.unique_id or entry.entry_id}_"
    found: dict[str, str] = {}
    for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id):
        state = hass.states.get(item.entity_id)
        # Home Assistant marks registered entities no platform has added.
        if state is None or not state.attributes.get(ATTR_RESTORED):
            continue
        entity_key = item.unique_id.removeprefix(base)
        key = entity_group(entity_key)
        if (
            key is None
            or key not in active
            or key in off
            # Devices of people come and go.
            or GROUPS_BY_KEY[key].personal
            or coordinator.group_status.get(key) != STATUS_OK
            or GROUPS_BY_KEY[key].endpoints[0] not in coordinator.data.raw
            # Only a field is missing, e.g. the speed of an unplugged port.
            or item_delivered(entity_key, coordinator.data.flat)
        ):
            continue
        found[item.entity_id] = state.name
    return found


@callback
def async_setup_orphans(
    hass: HomeAssistant, entry: RutosConfigEntry, coordinator: RutosCoordinator
) -> None:
    """Keep the Repairs entry up to date after each poll."""
    # The entry survives a restart, so a restart does not look like the cure.
    # What it lists has been missing long enough already.
    issue = ir.async_get(hass).async_get_issue(DOMAIN, orphans_issue_id(entry))
    listed = str((issue.data or {}).get("entities") or "") if issue else ""
    reported: set[str] = {e for e in listed.split(",") if e}
    since: dict[str, float] = dict.fromkeys(reported, float("-inf"))

    @callback
    def check() -> None:
        nonlocal reported
        if not coordinator.last_update_success:
            return
        now = time.monotonic()
        current = find_orphans(hass, entry, coordinator)
        for entity_id in set(since) - set(current):
            del since[entity_id]
        for entity_id in current:
            since.setdefault(entity_id, now)
        old = {e for e, start in since.items() if now - start >= ORPHAN_SECONDS}
        if old == reported:
            return
        reported = old
        if not old:
            ir.async_delete_issue(hass, DOMAIN, orphans_issue_id(entry))
            return
        names = sorted((f"{current[e]} (`{e}`)" for e in old), key=str.casefold)
        more = len(names) - MAX_NAMES
        lines = names[:MAX_NAMES] + ([f"+ {more}"] if more > 0 else [])
        ir.async_create_issue(
            hass,
            DOMAIN,
            orphans_issue_id(entry),
            data={"entry_id": entry.entry_id, "entities": ",".join(sorted(old))},
            is_fixable=True,
            is_persistent=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="orphans",
            translation_placeholders={
                "router": entry.title,
                "count": str(len(old)),
                "entities": "".join(f"\n- {line}" for line in lines),
            },
        )

    entry.async_on_unload(coordinator.async_add_listener(check))
