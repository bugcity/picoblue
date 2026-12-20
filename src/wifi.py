import network
import time

import watchdog


# Last wlan.status() seen while connecting (3 = connected, -1 failed,
# -2 no AP found, -3 wrong password).
last_status = None

# Times Wi-Fi was connected again since boot. The first connection is not
# counted.
reconnects = 0

_connected_once = False


def connect_wifi(
    ssid,
    password,
    wlan=None,
    static_ip=None,
    timeout=30,
    force=False,
):
    """Connect to Wi-Fi and keep the connection open.

    static_ip: (ip, netmask, gateway, dns) or None for DHCP.
    force: re-initialize the driver even if isconnected() is True.
    """
    global last_status, reconnects, _connected_once

    if wlan is None:
        wlan = network.WLAN(network.STA_IF)

    if wlan.isconnected() and not force:
        return wlan

    print("Connecting to Wi-Fi...")

    try:
        wlan.disconnect()
    except Exception as e:
        print("Wi-Fi disconnect failed:", e)

    try:
        wlan.active(False)
    except Exception as e:
        print("Wi-Fi deactivate failed:", e)

    watchdog.sleep(1)

    wlan.active(True)

    if static_ip:
        wlan.ifconfig(static_ip)

    wlan.connect(ssid, password)

    started = time.ticks_ms()

    while not wlan.isconnected():
        watchdog.feed()

        status = wlan.status()
        last_status = status
        print("Wi-Fi status:", status)

        elapsed = time.ticks_diff(time.ticks_ms(), started)

        if elapsed >= timeout * 1000:
            try:
                wlan.disconnect()
                wlan.active(False)
            except Exception:
                pass

            raise RuntimeError(
                "Wi-Fi connection timeout: status={}".format(status)
            )

        watchdog.sleep(1)

    last_status = wlan.status()

    if _connected_once:
        reconnects += 1
    else:
        _connected_once = True

    print("Wi-Fi connected:", wlan.ifconfig())
    return wlan


def wifi_info(wlan):
    """RSSI, BSSID and channel for Zabbix, only while connected."""
    info = {}

    if not wlan.isconnected():
        return info

    try:
        info["pico.wifi.rssi"] = wlan.status("rssi")
    except Exception:
        pass

    try:
        # MicroPython 1.23 to 1.29 have no config("bssid"). 0x2e is
        # WLC_GET_BSSID (23) * 2 for the CYW43 driver. It does not raise
        # on failure, so all zeros means it did not work.
        buf = bytearray(6)
        wlan.ioctl(0x2E, buf)
        if any(buf):
            info["pico.wifi.bssid"] = ":".join(
                "{:02x}".format(b) for b in buf
            )
    except Exception:
        pass

    try:
        info["pico.wifi.channel"] = wlan.config("channel")
    except Exception:
        pass

    return info
