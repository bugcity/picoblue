import network
import time

import watchdog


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

    print("Wi-Fi connected:", wlan.ifconfig())
    return wlan
