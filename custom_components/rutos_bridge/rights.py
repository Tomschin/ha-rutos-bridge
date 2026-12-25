"""Which router page grants the right for an API path (for Repairs texts)."""

from __future__ import annotations

# Router menu page behind an API path (System > Administration > Access
# Control grants rights per page); first matching prefix wins.
_PAGES: tuple[tuple[str, str], ...] = (
    ("modems/", "Network → Mobile"),
    ("sim_cards/", "Network → Mobile → SIM"),
    ("sim_switch/", "Network → Mobile → SIM switch"),
    ("data_limit/", "Network → Mobile → Data limit"),
    ("data_usage/", "Network → Mobile"),
    ("gps/", "Services → GPS"),
    ("interfaces/", "Network → WAN"),
    ("io/", "Services → Input/Output"),
    ("package_manager/", "System → Package Manager"),
    ("wireless/", "Network → Wireless"),
    ("dhcp/", "Status → Network → LAN"),
    ("topology/", "Status → Network → Topology"),
    ("failover/", "Network → Failover"),
    ("internet_connection/", "Network → Internet Status"),
    ("speedtest/", "System → Maintenance → Speed Test"),
    ("tailscale/", "Services → VPN → Tailscale"),
    ("firmware/", "System → Firmware"),
    ("fota/", "System → Firmware"),
    ("services/", "Status → Services"),
    ("system/device/", "System → Device"),
    ("integrity/", "System → Maintenance → Integrity"),
    ("ports_settings/", "Network → Ports"),
    ("network/devices/", "Network → Devices"),
    ("samba/", "Services → Network Shares"),
)


# Address of a page in the router's web interface (RutOS 7.26); pages not
# listed open the start page.
_PAGE_PATHS: tuple[tuple[str, str], ...] = (
    ("gps/", "/services/gps/general"),
    ("tailscale/", "/services/vpn/tailscale"),
    ("wireless/", "/network/wireless/ssids"),
)


def page_link(path: str, url: str) -> str:
    """Router menu page for an API path as a Markdown link; ``url`` is the
    address of the router's web interface."""
    target = next((to for prefix, to in _PAGE_PATHS if path.startswith(prefix)), "")
    return f"[{page(path)}]({url}{target})"


def page(path: str) -> str:
    """Router menu page that grants the right for an API path."""
    path = path.lstrip("/")
    return next((name for prefix, name in _PAGES if path.startswith(prefix)), path)
