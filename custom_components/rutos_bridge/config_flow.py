"""Config flow for RutOS Bridge."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import section as form_section
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, format_mac
from homeassistant.helpers.selector import (
    BooleanSelector,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from homeassistant.helpers.translation import async_get_translations

from .api import (
    RutosApi,
    RutosApiBlockedError,
    RutosAuthError,
    RutosConnectionError,
    RutosError,
)
from .catalog import (
    CONF_AREA,
    CONF_AREAS,
    OFF_CHECKS,
    PERSONAL_AREAS,
    SCAN_OPTIONS,
    SECTION_SYSTEM,
    SECTIONS,
    SUBENTRY_FEATURE,
    area_section,
    available_areas,
    scan_seconds,
    section_data,
    section_subentry,
    selected_areas,
    subentry_areas,
)
from .const import (
    CONF_SCHEME,
    DOMAIN,
    EP_SYSTEM_DEVICE,
    LOGGER,
)
from .entity import router_url
from .estimate import count_entities
from .parse import parse_default_gateway, parse_device, split_address
from .probe import Probe, async_probe, async_read_off
from .switched_off import off_name, off_page

# Address of a Teltonika router out of the box.
FALLBACK_HOST = "192.168.1.1"
CONF_CONSENT = "consent"
# Router setup section of the README (own user and group).
SETUP_URL = "https://github.com/Tomschin/ha-rutos-bridge#router-setup-recommended"

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default=FALLBACK_HOST): str,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Optional(CONF_VERIFY_SSL, default=False): bool,
    }
)


def _default_gateway() -> str | None:
    """Home Assistant's default gateway: usually the router."""
    try:
        routes = Path("/proc/net/route").read_text(encoding="ascii")
    except OSError:
        return None
    return parse_default_gateway(routes)


def _clean_host(user_input: Mapping[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Form input with the bare host, and the scheme if one was typed."""
    host, scheme = split_address(user_input[CONF_HOST])
    return {**user_input, CONF_HOST: host}, scheme


async def _validate(
    hass: HomeAssistant,
    data: Mapping[str, Any],
    probe: bool = False,
    scheme: str | None = None,
) -> dict[str, Any]:
    """Log in, read identity (and, for a new router, what it can deliver).
    Returns extra data for the entry. ``scheme``: use only this one (typed by
    the user, or stored: the password must not go unencrypted by itself to a
    router that was reached with HTTPS)."""
    api = RutosApi(
        async_get_clientsession(hass, verify_ssl=data.get(CONF_VERIFY_SSL, False)),
        data[CONF_HOST],
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        verify_ssl=data.get(CONF_VERIFY_SSL, False),
    )
    if scheme:
        api.scheme = scheme
        await api.async_login()
    else:
        scheme = await api.async_detect_scheme()
    info = parse_device(await api.get(EP_SYSTEM_DEVICE))
    found = await async_probe(api) if probe else None
    await api.async_logout()
    unique = info.serial or (format_mac(info.mac) if info.mac else None) or data[CONF_HOST]
    title = info.name or info.model or data[CONF_HOST]
    return {"scheme": scheme, "unique_id": str(unique), "title": title, "probe": found}


async def _texts(hass: HomeAssistant) -> dict[str, str]:
    return await async_get_translations(hass, hass.config.language, "selector", {DOMAIN})


def _area_name(tr: Mapping[str, str], area: str) -> str:
    return tr.get(f"component.{DOMAIN}.selector.section.options.{area}", area)


def _count(probe: Probe, area: str) -> int:
    return count_entities(area, probe.status, probe.responses)


def _off_list(tr: Mapping[str, str], probe: Probe, url: str) -> str:
    """Features not offered because they are switched off in the router."""
    return "".join(
        f"\n- {off_name(tr, c)} ({off_page(c, url)})"
        for c in OFF_CHECKS
        if c.whole and probe.off.get(c.group)
    )


def _off_hint(tr: Mapping[str, str], probe: Probe, url: str) -> str:
    """The same as a paragraph below the form's text (empty if none)."""
    features = _off_list(tr, probe, url)
    hint = tr.get(f"component.{DOMAIN}.selector.words.options.off_hint", "")
    return f"\n\n{hint}\n{features}" if features else ""


def _section_name(tr: Mapping[str, str], section_key: str) -> str:
    return tr.get(f"component.{DOMAIN}.selector.words.options.{section_key}", section_key)


def _in_page_order(tr: Mapping[str, str], areas: list[str]) -> list[str]:
    """Features as Home Assistant lists them on the integration page: groups
    and devices sorted by name."""
    return sorted(
        areas, key=lambda a: (_section_name(tr, area_section(a)).casefold(), _area_name(tr, a).casefold())
    )


def _area_selector(tr: Mapping[str, str], areas: list[str], multiple: bool) -> SelectSelector:
    """Features to pick, each with a short note on what it brings."""
    # Labels come from selector.area in strings.json, so Home Assistant shows
    # them in the user's language.
    return SelectSelector(
        SelectSelectorConfig(
            options=_in_page_order(tr, areas),
            translation_key="area",
            multiple=multiple,
            mode=SelectSelectorMode.LIST,
        )
    )


def _section_subentry(tr: Mapping[str, str], section: str, areas: list[str]) -> dict[str, Any]:
    """Subentry of a section with its features."""
    return {
        # Each group is its own subentry type (System, Connectivity, Home network).
        "subentry_type": section,
        "title": _section_name(tr, section),
        "data": section_data(section, areas),
        "unique_id": section,
    }


class RutosConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow."""

    VERSION = 1

    def __init__(self) -> None:
        self._new: dict[str, Any] = {}
        self._areas: list[str] = []

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Features can be added (and deleted) on the integration page."""
        return {SUBENTRY_FEATURE: RutosFeatureFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for host and credentials."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input, scheme = _clean_host(user_input)
            try:
                result = await _validate(self.hass, user_input, probe=True, scheme=scheme)
            except RutosApiBlockedError:
                errors["base"] = "api_blocked"
            except RutosAuthError:
                errors["base"] = "invalid_auth"
            except RutosConnectionError:
                errors["base"] = "cannot_connect"
            except RutosError:
                LOGGER.exception("Unexpected RutOS response")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(result["unique_id"])
                existing = self.hass.config_entries.async_entry_for_domain_unique_id(
                    DOMAIN, result["unique_id"]
                )
                self._abort_if_unique_id_configured(
                    updates={CONF_HOST: user_input[CONF_HOST], CONF_SCHEME: result["scheme"]},
                    # A running entry reloads itself on changes (update listener).
                    reload_on_update=not (existing and existing.update_listeners),
                )
                self._new = {
                    "title": result["title"],
                    "data": {**user_input, CONF_SCHEME: result["scheme"]},
                    "probe": result["probe"],
                }
                return await self.async_step_features()
        if user_input is None:
            gateway = await self.hass.async_add_executor_job(_default_gateway)
            suggested = {CONF_HOST: gateway or FALLBACK_HOST}
        else:
            suggested = user_input
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, suggested),
            errors=errors,
            description_placeholders={"setup_url": SETUP_URL},
        )

    async def async_step_features(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Checklist of the features, nothing ticked."""
        if user_input is not None:
            self._areas = [
                a
                for key in SECTIONS
                for a in (user_input.get(key) or {}).get(CONF_AREAS, [])
            ]
            return await self.async_step_summary()
        probe = self._new["probe"]
        data = self._new["data"]
        url = f"{data[CONF_SCHEME]}://{data[CONF_HOST]}"
        tr = await _texts(self.hass)
        available = available_areas(probe.status, probe.off)
        # One heading per group, in the order of the integration page.
        schema: dict[Any, Any] = {}
        for key in sorted(SECTIONS, key=lambda s: _section_name(tr, s).casefold()):
            areas = [a for a in SECTIONS[key] if a in available]
            if areas:
                schema[vol.Required(key)] = form_section(
                    vol.Schema(
                        {
                            vol.Optional(CONF_AREAS, default=[]): _area_selector(
                                tr, areas, multiple=True
                            )
                        }
                    ),
                    {"collapsed": False},
                )
        return self.async_show_form(
            step_id="features",
            data_schema=vol.Schema(schema),
            description_placeholders={"off_hint": _off_hint(tr, probe, url)},
        )

    async def async_step_summary(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """How many entities that makes; consent for presence detection."""
        probe = self._new["probe"]
        personal = [a for a in self._areas if a in PERSONAL_AREAS]
        tr = await _texts(self.hass)
        if user_input is not None:
            consent = user_input.get(CONF_CONSENT, False)
            chosen = [a for a in self._areas if consent or a not in PERSONAL_AREAS]
            # System holds the router itself, so it is always there.
            subentries = [
                _section_subentry(tr, section, [a for a in chosen if a in areas])
                for section, areas in SECTIONS.items()
                if section == SECTION_SYSTEM or set(chosen) & set(areas)
            ]
            return self.async_create_entry(
                title=self._new["title"], data=self._new["data"], subentries=subentries
            )
        schema: dict[Any, Any] = {}
        if personal:
            schema[vol.Required(CONF_CONSENT, default=False)] = BooleanSelector()
        return self.async_show_form(
            step_id="summary_presence" if personal else "summary",
            data_schema=vol.Schema(schema),
            description_placeholders={
                "count": str(sum(_count(probe, a) for a in self._areas)),
                "features": ", ".join(_area_name(tr, a) for a in personal),
            },
        )

    async def async_step_summary_presence(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The summary with the consent box."""
        return await self.async_step_summary(user_input)

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        """Home Assistant saw a router that is set up here: take over a new address.

        Never offers a new router; only devices registered by this integration
        get here (``registered_devices`` in the manifest).
        """
        entry = self._entry_by_mac(discovery_info.macaddress)
        if entry is None:
            return self.async_abort(reason="wrong_device")
        await self.async_set_unique_id(entry.unique_id, raise_on_progress=False)
        host = discovery_info.ip
        if entry.disabled_by or entry.data[CONF_HOST] == host:
            return self.async_abort(reason="already_configured")
        # The set address may be a name or a second address of the router:
        # keep it as long as this router answers there.
        if await self._same_router(entry, entry.data[CONF_HOST]):
            return self.async_abort(reason="already_configured")
        result = await self._same_router(entry, host)
        if result is None:
            return self.async_abort(reason="cannot_connect")
        LOGGER.info("%s has a new address: %s", entry.title, host)
        return self._update_and_abort(
            entry,
            {**entry.data, CONF_HOST: host, CONF_SCHEME: result["scheme"]},
            "already_configured",
        )

    def _update_and_abort(
        self, entry: ConfigEntry, data: dict[str, Any], reason: str
    ) -> ConfigFlowResult:
        """Store new connection data and reload once: a running entry does so
        itself on changes (update listener)."""
        changed = self.hass.config_entries.async_update_entry(entry, data=data)
        if not (changed and entry.update_listeners):
            # Not running, or unchanged and polling stopped after a failed login.
            self.hass.config_entries.async_schedule_reload(entry.entry_id)
        return self.async_abort(reason=reason)

    def _entry_by_mac(self, mac: str) -> ConfigEntry | None:
        """Entry whose router (not one of its clients) has this MAC address."""
        connection = (CONNECTION_NETWORK_MAC, format_mac(mac))
        devices = dr.async_get(self.hass).async_get_devices(connections={connection})
        identifiers = {identifier for device in devices for identifier in device.identifiers}
        for entry in self._async_current_entries():
            if (DOMAIN, entry.unique_id or entry.entry_id) in identifiers:
                return entry
        return None

    async def _same_router(self, entry: ConfigEntry, host: str) -> dict[str, Any] | None:
        """Login result if the entry's router answers at this address."""
        try:
            result = await _validate(
                self.hass, {**entry.data, CONF_HOST: host}, scheme=entry.data.get(CONF_SCHEME)
            )
        except RutosError as err:
            LOGGER.debug("%s does not answer at %s: %s", entry.title, host, err)
            return None
        return result if result["unique_id"] == entry.unique_id else None

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Credentials stopped working."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for new credentials."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            try:
                result = await _validate(self.hass, data, scheme=entry.data.get(CONF_SCHEME))
            except RutosApiBlockedError:
                errors["base"] = "api_blocked"
            except RutosAuthError:
                errors["base"] = "invalid_auth"
            except RutosConnectionError:
                errors["base"] = "cannot_connect"
            except RutosError:
                LOGGER.exception("Unexpected RutOS response")
                errors["base"] = "unknown"
            else:
                return self._update_and_abort(
                    entry, {**data, CONF_SCHEME: result["scheme"]}, "reauth_successful"
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_USERNAME, default=entry.data[CONF_USERNAME]): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host / credentials of an existing entry."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input, scheme = _clean_host(user_input)
            try:
                result = await _validate(self.hass, user_input, scheme=scheme)
            except RutosApiBlockedError:
                errors["base"] = "api_blocked"
            except RutosAuthError:
                errors["base"] = "invalid_auth"
            except RutosConnectionError:
                errors["base"] = "cannot_connect"
            except RutosError:
                LOGGER.exception("Unexpected RutOS response")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(result["unique_id"])
                self._abort_if_unique_id_mismatch(reason="wrong_device")
                return self._update_and_abort(
                    entry,
                    {**user_input, CONF_SCHEME: result["scheme"]},
                    "reconfigure_successful",
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                USER_SCHEMA, user_input or dict(entry.data)
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return RutosOptionsFlow()


def _duration(seconds: int, tr: Mapping[str, str]) -> str:
    """Readable duration: 30 s, 5 min, 6 h, 7 days."""
    prefix = f"component.{DOMAIN}.selector.duration_unit.options"
    for size, unit in ((86400, "days"), (3600, "h"), (60, "min")):
        if seconds >= size and seconds % size == 0:
            count = seconds // size
            if unit == "days":
                unit = "day" if count == 1 else "days"
            return f"{count} {tr.get(f'{prefix}.{unit}', unit)}"
    return f"{seconds} {tr.get(f'{prefix}.s', 's')}"


class RutosFeatureFlow(ConfigSubentryFlow):
    """"Add feature": one of the features not added yet."""

    def __init__(self) -> None:
        self._probe: Probe | None = None
        self._area = ""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Pick the feature."""
        entry = self._get_entry()
        if user_input is not None:
            self._area = user_input[CONF_AREA]
            if self._area in PERSONAL_AREAS:
                return await self.async_step_consent()
            return await self._async_add()
        if entry.state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="not_loaded")
        # The answers from the last start are enough; ask only if there are none.
        self._probe = entry.runtime_data.coordinator.cached_probe()
        try:
            if self._probe is None:
                self._probe = await async_probe(entry.runtime_data.api)
            else:
                # Always fresh: the user may just have switched something on.
                self._probe.off = await async_read_off(entry.runtime_data.api)
        except RutosError:
            return self.async_abort(reason="cannot_connect")
        tr = await _texts(self.hass)
        added = selected_areas(entry)
        self._probe.off = {
            c.group: self._probe.off.get(c.group) for c in OFF_CHECKS if c.area not in added
        }
        missing = [
            a for a in available_areas(self._probe.status, self._probe.off) if a not in added
        ]
        if not missing:
            if features := _off_list(tr, self._probe, router_url(entry)):
                return self.async_abort(
                    reason="switched_off", description_placeholders={"features": features}
                )
            return self.async_abort(reason="all_added")
        selector = _area_selector(tr, missing, multiple=False)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_AREA): selector}),
            description_placeholders={
                "off_hint": _off_hint(tr, self._probe, router_url(entry))
            },
        )

    async def async_step_consent(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        """Devices of other people: only with consent."""
        if user_input is not None:
            if not user_input.get(CONF_CONSENT):
                return self.async_abort(reason="no_consent")
            return await self._async_add()
        return self.async_show_form(
            step_id="consent",
            data_schema=vol.Schema(
                {vol.Required(CONF_CONSENT, default=False): BooleanSelector()}
            ),
            description_placeholders={
                "features": _area_name(await _texts(self.hass), self._area)
            },
        )

    async def _async_add(self) -> SubentryFlowResult:
        entry = self._get_entry()
        section = area_section(self._area)
        group = section_subentry(entry, section)
        if group is not None:
            # Joins its section; the entry reloads.
            self.hass.config_entries.async_update_subentry(
                entry,
                group,
                data=section_data(section, [*subentry_areas(group.data), self._area]),
            )
            return self.async_abort(
                reason="added_to_group", description_placeholders={"group": group.title}
            )
        # A new group: its subentry type gives the line under its name, so it
        # is added here instead of as a subentry of this flow's type.
        data = _section_subentry(await _texts(self.hass), section, [self._area])
        self.hass.config_entries.async_add_subentry(
            entry,
            ConfigSubentry(
                data=MappingProxyType(data["data"]),
                subentry_type=data["subentry_type"],
                title=data["title"],
                unique_id=data["unique_id"],
            ),
        )
        return self.async_abort(
            reason="added_to_group", description_placeholders={"group": data["title"]}
        )


class RutosOptionsFlow(OptionsFlow):
    """One setting: how often the router is read."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The read interval."""
        if user_input is not None:
            options = {
                k: v
                for k, v in self.config_entry.options.items()
                # Read speeds of older versions.
                if not k.startswith(("tier_", "speed_", "interval_"))
            }
            options[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
            return self.async_create_entry(data=options)
        tr = await async_get_translations(
            self.hass, self.hass.config.language, "selector", {DOMAIN}
        )
        current = scan_seconds(self.config_entry.options)
        choices = [
            SelectOptionDict(value=str(v), label=_duration(v, tr))
            for v in sorted({*SCAN_OPTIONS, current})
        ]
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SCAN_INTERVAL, default=str(current)): SelectSelector(
                        SelectSelectorConfig(options=choices, mode=SelectSelectorMode.DROPDOWN)
                    )
                }
            ),
            description_placeholders={"url": router_url(self.config_entry)},
        )
