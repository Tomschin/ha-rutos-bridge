"""Base entities for RutOS Bridge."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .catalog import (
    DEVICE_FIRMWARE,
    Group,
    entity_device,
    entity_group,
    item_delivered,
    section_subentries,
    subentry_areas,
    system_subentry,
)
from .const import CONF_SCHEME, DOMAIN, EP_FOTA_CONFIG, MANUFACTURER
from .coordinator import FirmwareCoordinator, RutosCoordinator
from .parse import FotaConfig, Modem


def router_url(entry) -> str:
    """Address of the router's web interface."""
    return f"{entry.data.get(CONF_SCHEME, 'https')}://{entry.data['host']}"


def router_device_info(coordinator: RutosCoordinator) -> DeviceInfo:
    """Device registry entry of the router itself."""
    entry = coordinator.config_entry
    dev = coordinator.data.device
    return DeviceInfo(
        identifiers={(DOMAIN, entry.unique_id or entry.entry_id)},
        connections={(CONNECTION_NETWORK_MAC, format_mac(dev.mac))} if dev.mac else set(),
        manufacturer=MANUFACTURER,
        model=dev.model,
        # Shown in the group System as "Basic functions".
        translation_key="basic",
        sw_version=dev.firmware,
        hw_version=dev.hw_version,
        serial_number=dev.serial,
        configuration_url=router_url(entry),
    )


def topic_device_id(base: str, topic: str) -> str:
    """Identifier of a topic sub-device (Mobile, Internet, ...)."""
    return f"{base}_topic_{topic}"


def topic_device(hass: HomeAssistant, coordinator: RutosCoordinator, topic: str) -> str | None:
    """Device registry id of a topic sub-device, if it exists yet."""
    entry = coordinator.config_entry
    wanted = (DOMAIN, topic_device_id(entry.unique_id or entry.entry_id, topic))
    registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        if wanted in device.identifiers:
            return device.id
    return None


def device_info(coordinator: RutosCoordinator, topic: str | None) -> DeviceInfo:
    """The router, or the device of one feature (names in strings.json,
    device.<topic>)."""
    if topic is None:
        return router_device_info(coordinator)
    entry = coordinator.config_entry
    router_id = entry.runtime_data.router_device_id
    base = entry.unique_id or entry.entry_id
    return DeviceInfo(
        identifiers={(DOMAIN, topic_device_id(base, topic))},
        manufacturer=MANUFACTURER,
        model=coordinator.data.device.model,
        translation_key=topic,
        configuration_url=router_url(entry),
        **({"via_device_id": router_id} if router_id else {}),
    )


def subentry_id(entry, area: str | None) -> str | None:
    """Config subentry of a feature (None: the router itself, in System)."""
    if area is None:
        system = system_subentry(entry)
        return system.subentry_id if system else None
    return next(
        (s.subentry_id for s in section_subentries(entry) if area in subentry_areas(s.data)),
        None,
    )


def by_area(entry, async_add_entities: AddConfigEntryEntitiesCallback):
    """Entity adder that puts each entity into the subentry of its feature
    (``entity.area``; None: the router itself). Entities of features the user
    did not add are left out."""

    def add(entities) -> None:
        groups: dict[str | None, list[Entity]] = {}
        for entity in entities:
            area = getattr(entity, "area", None)
            sid = subentry_id(entry, area)
            if area and sid is None:
                continue
            groups.setdefault(sid, []).append(entity)
        for sid, found in groups.items():
            async_add_entities(found, config_subentry_id=sid)

    return add


def suggest_entity_id(entity: Entity, coordinator: RutosCoordinator) -> None:
    """Entity id of a new entity: <router device name>_<entity name>, e.g.
    switch.muc_rut_output, whatever child device it is on. (Home Assistant
    would build it from the child device: switch.i_o_output.) Entities that
    are already registered keep their id."""
    if entity.entity_id is not None or entity.unique_id is None:
        return
    domain = entity.platform.domain
    if er.async_get(entity.hass).async_get_entity_id(domain, DOMAIN, entity.unique_id):
        return
    name = entity.name
    if not isinstance(name, str) or not name:
        return
    # The router's name (the integration entry), not the device "Basic functions".
    router = coordinator.config_entry.title
    entity.entity_id = f"{domain}.{slugify(f'{router} {name}')}"


class RutosEntity(CoordinatorEntity[RutosCoordinator]):
    """Entity of the router, on the sub-device of its topic."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: RutosCoordinator, key: str) -> None:
        super().__init__(coordinator)
        base = coordinator.config_entry.unique_id or coordinator.config_entry.entry_id
        self._attr_unique_id = f"{base}_{key}"
        self.area = entity_device(key)
        self._attr_device_info = device_info(coordinator, self.area)
        self._group = entity_group(key)

    async def async_prepare_to_add_to_hass(self) -> None:
        await super().async_prepare_to_add_to_hass()
        suggest_entity_id(self, self.coordinator)
        self._enable_if_default()

    def _enable_if_default(self) -> None:
        """A value that is now on by default but was registered disabled by
        an older version (e.g. via "Sensors for all values"): switch it on.
        Entities the user disabled stay disabled."""
        if not self.entity_registry_enabled_default or self.unique_id is None:
            return
        registry = er.async_get(self.hass)
        entity_id = registry.async_get_entity_id(self.platform.domain, DOMAIN, self.unique_id)
        entry = registry.async_get(entity_id) if entity_id else None
        if entry and entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION:
            registry.async_update_entity(entry.entity_id, disabled_by=None)

    async def async_update(self) -> None:
        """Action homeassistant.update_entity: read this entity's feature from
        the router right now; its next regular read is one interval later."""
        if self._group:
            await self.coordinator.async_reread_group(self._group)
        else:
            await super().async_update()


class RutosModemEntity(RutosEntity):
    """Entity of one cellular modem.

    Routers with a single modem keep all modem entities on the router device.
    Multi-modem routers (e.g. RUTX50 with two modems, RUTM) get one sub-device
    per modem so entity names stay short and unambiguous.
    """

    def __init__(self, coordinator: RutosCoordinator, modem_id: str, key: str) -> None:
        super().__init__(coordinator, f"modem_{modem_id}_{key}")
        self.modem_id = modem_id
        if len(coordinator.data.modems) > 1:
            entry = coordinator.config_entry
            base = entry.unique_id or entry.entry_id
            modem = coordinator.data.modems[modem_id]
            router_id = entry.runtime_data.router_device_id
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{base}_modem_{modem_id}")},
                manufacturer=MANUFACTURER,
                model=modem.get("model"),
                sw_version=modem.get("firmware"),
                name=f"{entry.title} Modem {modem_id}",
                configuration_url=router_url(entry),
                **({"via_device_id": router_id} if router_id else {}),
            )

    @property
    def modem(self) -> Modem | None:
        """Current data of this modem."""
        return self.coordinator.data.modems.get(self.modem_id)

    @property
    def available(self) -> bool:
        """Modem still reported?"""
        return super().available and self.modem is not None


class RutosFotaEntity(CoordinatorEntity[FirmwareCoordinator]):
    """One of the router's FOTA settings (System > Firmware > FOTA Settings),
    read with the firmware check; on the Firmware sub-device."""

    _attr_has_entity_name = True

    def __init__(
        self, firmware: FirmwareCoordinator, router: RutosCoordinator, key: str
    ) -> None:
        super().__init__(firmware)
        base = firmware.config_entry.unique_id or firmware.config_entry.entry_id
        self._attr_unique_id = f"{base}_fota_{key}"
        self._attr_translation_key = f"fota_{key}"
        self.area = DEVICE_FIRMWARE
        self._attr_device_info = device_info(router, DEVICE_FIRMWARE)
        self._router = router

    async def async_prepare_to_add_to_hass(self) -> None:
        await super().async_prepare_to_add_to_hass()
        suggest_entity_id(self, self._router)

    @property
    def fota(self) -> FotaConfig | None:
        return self.coordinator.data.fota if self.coordinator.data else None

    @property
    def available(self) -> bool:
        return super().available and self.fota is not None

    async def _async_write(self, field: str, value: bool) -> None:
        """Change one setting on the router (needs write access to System >
        Firmware), then read the settings again."""
        from .control import async_put

        fota = self.fota
        section = fota.section if fota else "general"
        await async_put(
            self.coordinator,
            f"{EP_FOTA_CONFIG}/{section}",
            {field: "1" if value else "0"},
            denied_key="firmware_permission_denied",
        )
        # Right away: a requested refresh waits up to 10 s after the last one,
        # and the old value would show meanwhile.
        await self.coordinator.async_refresh()


# Key part of the unique id, is it there?, create the entity.
type Candidate = tuple[str, bool, Callable[[], Entity]]


@callback
def async_add_as_delivered(
    coordinator: RutosCoordinator,
    async_add_entities: Callable[[list[Entity]], None],
    candidates: Callable[[], Iterable[Candidate]],
) -> None:
    """Add each entity as soon as the router delivers it, and only once.

    Not only at setup: when Home Assistant starts, the modem may still be
    booting, and there may be no mobile signal or no IPv6 yet.
    """
    known: set[str] = set()

    @callback
    def add_new() -> None:
        new: list[Entity] = []
        for key, delivered, create in candidates():
            if delivered and key not in known:
                known.add(key)
                new.append(create())
        if new:
            async_add_entities(new)

    add_new()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(add_new))


def registered_before(coordinator: RutosCoordinator, domain: str) -> Callable[[str], bool]:
    """Test whether an entity was added in an earlier run and its feature is
    still read. Such a value is added again although it is missing right now:
    it shows "unknown" instead of being gone. Not meant for things that can be
    deleted in the router (packages, pins, connections, SIMs)."""
    entry = coordinator.config_entry
    base = entry.unique_id or entry.entry_id
    registry = er.async_get(coordinator.hass)

    def check(key: str) -> bool:
        group = entity_group(key)
        if group is not None and group not in {g.key for g in coordinator.active_groups()}:
            return False
        return registry.async_get_entity_id(domain, DOMAIN, f"{base}_{key}") is not None

    return check


def new_generic_values(
    coordinator: RutosCoordinator,
    known: set[tuple[str, str, str]],
    binary: bool,
) -> list[tuple[Group, str, str]]:
    """Values of generic groups not yet known: yes/no values for the binary
    sensor platform (binary=True), the others for the sensor platform."""
    found: list[tuple[Group, str, str]] = []
    for group in coordinator.active_groups():
        if not group.generic:
            continue
        for endpoint in group.endpoints:
            for path, value in coordinator.data.flat.get(endpoint, {}).items():
                key = (group.key, endpoint, path)
                if key in known or not coordinator.wants_value(group, endpoint, path):
                    continue
                if group.is_bool(endpoint, path, value) != binary:
                    continue
                known.add(key)
                found.append((group, endpoint, path))

    # Added in an earlier run, but the field is missing right now (the speed
    # of a port without a link): add it too, as long as its item is there.
    entry = coordinator.config_entry
    base = entry.unique_id or entry.entry_id
    domain = "binary_sensor" if binary else "sensor"
    active = {g.key: g for g in coordinator.active_groups() if g.generic}
    flat = coordinator.data.flat
    for item in er.async_entries_for_config_entry(er.async_get(coordinator.hass), entry.entry_id):
        unique = item.unique_id.removeprefix(f"{base}_")
        if item.domain != domain or not unique.startswith("g_"):
            continue
        group = active.get(entity_group(unique))
        if group is None:
            continue
        endpoint, _, path = unique.removeprefix(f"g_{group.key}_").partition(":")
        key = (group.key, endpoint, path)
        if (
            key in known
            or endpoint not in flat
            or path in flat[endpoint]
            or not coordinator.wants_value(group, endpoint, path)
            or not item_delivered(unique, flat)
        ):
            continue
        known.add(key)
        found.append((group, endpoint, path))
    return found
