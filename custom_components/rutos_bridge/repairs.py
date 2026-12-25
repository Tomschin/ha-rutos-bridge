"""Repairs entries with a button."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.repairs import RepairsFlow
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .const import LOGGER
from .orphans import find_orphans


class RemoveOrphansFlow(RepairsFlow):
    """Remove the entities the router no longer delivers, after a click."""

    def __init__(self, entry_id: str, entities: list[str]) -> None:
        self._entry_id = entry_id
        self._entities = entities

    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        """Start with the question."""
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None):
        """Ask, then remove."""
        if user_input is None:
            issue = ir.async_get(self.hass).async_get_issue(self.handler, self.issue_id)
            return self.async_show_form(
                step_id="confirm",
                data_schema=vol.Schema({}),
                description_placeholders=issue.translation_placeholders if issue else None,
            )
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if (
            entry is None
            or entry.state is not ConfigEntryState.LOADED
            or not entry.runtime_data.coordinator.last_update_success
        ):
            return self.async_abort(reason="not_loaded")
        # Only what was listed, and only what is still missing.
        missing = find_orphans(self.hass, entry, entry.runtime_data.coordinator)
        registry = er.async_get(self.hass)
        for entity_id in self._entities:
            if entity_id in missing:
                LOGGER.info("Removing %s: the router no longer delivers it", entity_id)
                registry.async_remove(entity_id)
        return self.async_create_entry(data={})


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, Any] | None
) -> RepairsFlow:
    """Flow of the only entry with a button."""
    data = data or {}
    return RemoveOrphansFlow(
        str(data.get("entry_id")), [e for e in str(data.get("entities") or "").split(",") if e]
    )
