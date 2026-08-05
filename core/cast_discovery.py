"""
JARVIS Cast – Real wireless display/device discovery.

Bluetooth cannot carry a screen/GUI to a TV, so casting to TVs/phones/tablets
happens over Wi-Fi. This module scans the local network for *real* cast-capable
devices using two standard discovery protocols:

  * mDNS / Zeroconf  – Chromecast, Android TV, Apple TV (AirPlay), Roku, Fire TV
  * SSDP / UPnP      – DLNA MediaRenderers and smart TVs

It returns only genuine devices found on the network — no mocked/fake entries.
"""

import asyncio
import socket
import time
import re
from urllib.request import urlopen

# mDNS service types that correspond to screen/media cast targets, mapped to a
# friendly category shown in the UI.
CAST_SERVICE_TYPES = {
    "_googlecast._tcp.local.": "Chromecast / Android TV",
    "_airplay._tcp.local.": "Apple TV / AirPlay",
    "_raop._tcp.local.": "AirPlay Speaker",
    "_roku-rcp._tcp.local.": "Roku",
    "_amzn-wplay._tcp.local.": "Fire TV",
    "_viziocast._tcp.local.": "Vizio SmartCast TV",
    "_androidtvremote2._tcp.local.": "Android TV",
}


def _decode(value):
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8", "replace")
        except Exception:
            return ""
    return value or ""


def _zeroconf_discover(timeout=5.0):
    """Browse mDNS for cast-capable devices. Blocking — run in a thread."""
    try:
        from zeroconf import Zeroconf, ServiceBrowser, ServiceListener
    except Exception:
        return []

    found = {}

    class _Listener(ServiceListener):
        def __init__(self, category):
            self.category = category

        def _record(self, zc, type_, name):
            try:
                info = zc.get_service_info(type_, name, timeout=2500)
            except Exception:
                info = None
            if not info:
                return
            try:
                addresses = info.parsed_addresses()
            except Exception:
                addresses = []
            ip = next((a for a in addresses if ":" not in a), None)  # prefer IPv4
            if not ip:
                return
            props = {}
            for k, v in (info.properties or {}).items():
                kk = _decode(k)
                if kk:
                    props[kk] = _decode(v)
            # Chromecast/cast expose a clean friendly name in 'fn'; model in 'md'
            friendly = (
                props.get("fn")
                or props.get("CtlN")
                or props.get("name")
                or name.split(".")[0]
            )
            model = props.get("md") or props.get("am") or ""
            key = ip  # dedupe by host across service types
            existing = found.get(key)
            entry = {
                "name": friendly.strip(),
                "ip": ip,
                "type": self.category,
                "model": model,
                "id": f"mdns:{ip}",
                "source": "mdns",
            }
            if existing:
                # Keep the richest friendly name / category
                if len(entry["name"]) > len(existing["name"]):
                    existing["name"] = entry["name"]
                if not existing.get("model") and model:
                    existing["model"] = model
            else:
                found[key] = entry

        def add_service(self, zc, type_, name):
            self._record(zc, type_, name)

        def update_service(self, zc, type_, name):
            self._record(zc, type_, name)

        def remove_service(self, zc, type_, name):
            pass

    zc = Zeroconf()
    browsers = []
    try:
        for stype, category in CAST_SERVICE_TYPES.items():
            try:
                browsers.append(ServiceBrowser(zc, stype, _Listener(category)))
            except Exception:
                continue
        time.sleep(timeout)
    finally:
        try:
            zc.close()
        except Exception:
            pass
    return list(found.values())


def _ssdp_friendly_name(location, timeout=1.5):
    """Fetch a UPnP device description and pull <friendlyName>."""
    try:
        with urlopen(location, timeout=timeout) as resp:
            xml = resp.read(8192).decode("utf-8", "replace")
        m = re.search(r"<friendlyName>(.*?)</friendlyName>", xml, re.IGNORECASE | re.DOTALL)
        name = m.group(1).strip() if m else None
        mm = re.search(r"<modelName>(.*?)</modelName>", xml, re.IGNORECASE | re.DOTALL)
        model = mm.group(1).strip() if mm else ""
        return name, model
    except Exception:
        return None, ""


def _ssdp_discover(timeout=3.0):
    """SSDP M-SEARCH for media renderers / smart TVs. Blocking — run in a thread."""
    targets = [
        "urn:schemas-upnp-org:device:MediaRenderer:1",
        "urn:dial-multiscreen-org:service:dial:1",
    ]
    found = {}
    for st in targets:
        msg = "\r\n".join([
            "M-SEARCH * HTTP/1.1",
            "HOST: 239.255.255.250:1900",
            'MAN: "ssdp:discover"',
            "MX: 2",
            f"ST: {st}",
            "", "",
        ]).encode("utf-8")
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            sock.settimeout(timeout)
            sock.sendto(msg, ("239.255.255.250", 1900))
        except Exception:
            continue
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, addr = sock.recvfrom(8192)
            except socket.timeout:
                break
            except Exception:
                break
            text = data.decode("utf-8", "replace")
            loc = re.search(r"LOCATION:\s*(.*)\r", text, re.IGNORECASE)
            if not loc:
                continue
            location = loc.group(1).strip()
            ip = addr[0]
            if ip in found:
                continue
            name, model = _ssdp_friendly_name(location)
            if not name:
                continue
            # Skip obvious non-display renderers (media servers, routers)
            lname = name.lower()
            if any(x in lname for x in ("media server", "router", "gateway")):
                continue
            found[ip] = {
                "name": name,
                "ip": ip,
                "type": "DLNA / Smart TV" if "dial" not in st else "Smart TV (DIAL)",
                "model": model,
                "id": f"ssdp:{ip}",
                "source": "ssdp",
            }
        try:
            sock.close()
        except Exception:
            pass
    return list(found.values())


async def discover_devices(timeout=5.0):
    """Run mDNS + SSDP discovery concurrently and return a merged device list."""
    mdns_task = asyncio.to_thread(_zeroconf_discover, timeout)
    ssdp_task = asyncio.to_thread(_ssdp_discover, min(timeout, 3.0))
    mdns_devices, ssdp_devices = await asyncio.gather(
        mdns_task, ssdp_task, return_exceptions=True
    )
    if isinstance(mdns_devices, Exception):
        mdns_devices = []
    if isinstance(ssdp_devices, Exception):
        ssdp_devices = []

    merged = {}
    for d in list(mdns_devices) + list(ssdp_devices):
        ip = d.get("ip")
        if not ip:
            continue
        if ip not in merged:
            merged[ip] = d
        else:
            # Prefer the entry with a model / longer name
            cur = merged[ip]
            if not cur.get("model") and d.get("model"):
                cur["model"] = d["model"]
            if len(d.get("name", "")) > len(cur.get("name", "")):
                cur["name"] = d["name"]
    return list(merged.values())
