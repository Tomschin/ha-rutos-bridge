"""Repairs entries for added features that are switched off in the router, and
for Tailscale when it is on but not connected."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.translation import async_get_translations

from .catalog import GROUP_GNSS, GROUP_TAILSCALE, OFF_CHECKS, OffCheck
from .const import CONF_HOME_FOLLOWS_GPS, DOMAIN, LOGGER
from .entity import router_url
from .rights import page_link

if TYPE_CHECKING:
    from collections.abc import Mapping

    from . import RutosConfigEntry
    from .coordinator import RutosCoordinator


# Tailscale may reconnect by itself, e.g. after a gap in mobile coverage.
TAILSCALE_GRACE = 600  # seconds


def _tailscale_issue_id(entry: RutosConfigEntry) -> str:
    return f"tailscale_disconnected_{entry.entry_id}"


def _issue_id(check: OffCheck, entry: RutosConfigEntry) -> str:
    return f"switched_off_{check.group}_{entry.entry_id}"


def off_name(tr: Mapping[str, str], check: OffCheck) -> str:
    """Name of what is off: the feature, or the part of it."""
    prefix = f"component.{DOMAIN}.selector"
    if check.whole:
        return tr.get(f"{prefix}.section.options.{check.area}", check.area)
    return tr.get(f"{prefix}.groups.options.{check.group}", check.group)


def off_page(check: OffCheck, url: str) -> str:
    """Link to the router page to switch it on again."""
    return page_link(check.endpoint, url)


@callback
def async_delete_issues(
    hass: HomeAssistant, entry: RutosConfigEntry, keep: list[OffCheck] | None = None
) -> None:
    """Delete the entries, except those of features still added."""
    for check in OFF_CHECKS:
        if check not in (keep or []):
            ir.async_delete_issue(hass, DOMAIN, _issue_id(check, entry))
            if check.group == GROUP_TAILSCALE:
                ir.async_delete_issue(hass, DOMAIN, _tailscale_issue_id(entry))


@callback
def _setup_tailscale(
    hass: HomeAssistant, entry: RutosConfigEntry, coordinator: RutosCoordinator
) -> None:
    """Tell when Tailscale stays disconnected (e.g. the login has expired)."""
    since: float | None = None

    @callback
    def check() -> None:
        nonlocal since
        tailscale = coordinator.data.tailscale if coordinator.data else None
        if tailscale is None or tailscale.state is None:
            return
        if tailscale.state in ("connected", "disabled"):
            since = None
            ir.async_delete_issue(hass, DOMAIN, _tailscale_issue_id(entry))
            return
        now = time.monotonic()
        if since is None:
            since = now
        if now - since < TAILSCALE_GRACE:
            return
        ir.async_create_issue(
            hass,
            DOMAIN,
            _tailscale_issue_id(entry),
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="tailscale_disconnected",
            translation_placeholders={
                "router": entry.title,
                "page": page_link("tailscale/", router_url(entry)),
            },
        )

    entry.async_on_unload(coordinator.async_add_listener(check))
    check()


async def async_setup_switched_off(
    hass: HomeAssistant, entry: RutosConfigEntry, coordinator: RutosCoordinator
) -> None:
    """Create and delete the entries after each poll."""
    tr = await async_get_translations(hass, hass.config.language, "selector", {DOMAIN})
    checks = coordinator.off_checks()
    async_delete_issues(hass, entry, keep=checks)
    if any(c.group == GROUP_TAILSCALE for c in checks):
        _setup_tailscale(hass, entry, coordinator)
    reported: dict[str, bool] = {}

    @callback
    def check_all() -> None:
        for check in checks:
            off = coordinator.switched_off.get(check.group)
            before = reported.get(check.group)
            if off is None or off == before:
                continue
            reported[check.group] = off
            if off:
                follows = check.group == GROUP_GNSS and entry.options.get(CONF_HOME_FOLLOWS_GPS)
                ir.async_create_issue(
                    hass,
                    DOMAIN,
                    _issue_id(check, entry),
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="switched_off_home" if follows else "switched_off",
                    translation_placeholders={
                        "router": entry.title,
                        "feature": off_name(tr, check),
                        "page": off_page(check, router_url(entry)),
                    },
                )
                continue
            ir.async_delete_issue(hass, DOMAIN, _issue_id(check, entry))
            if before:
                # Values the router did not offer while it was off.
                LOGGER.info("%s is switched on again; reloading", check.group)
                hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(coordinator.async_add_listener(check_all))
    check_all()
