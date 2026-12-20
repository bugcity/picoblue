import gc
import machine
import rp2
import sys
import time
import ubluetooth

import bootinfo
import config
import queue
import watchdog
import wifi
from bluebot import (
    SwitchBotTempAndHumidSensorMeter,
    SwitchBotTempAndHumidSensorOutdoor,
    SwitchBotPlugMini,
)
from picotemp import get_pico_temperature
from wifi import connect_wifi, wifi_info
from zabbix_client import ZabbixClient


PICO_TEMPERATURE_ITEM_KEY = "switchbot.meter.temperature"

switchbot_meters = {
    "meter": SwitchBotTempAndHumidSensorMeter,
    "outdoor-meter": SwitchBotTempAndHumidSensorOutdoor,
    "plug-mini": SwitchBotPlugMini,
}


# Kept in RAM and sent with the Pico's own data. Nothing goes to flash.
_boot_time = time.time()
_boot_reason = None  # sent once, with the first data after boot
_send_fail = 0       # failed sends since boot
_down_since = None   # time.time() when the current failure was noticed
_last_fail = None    # how the last outage started, sent once after it
_outage = None       # seconds the last outage lasted, sent once after it
_last_rssi = 0


def log(msg):
    """Print only. Seen when a PC is connected; nothing is written to flash."""
    print(msg)


def log_exception(prefix, e):
    print("{}: {}".format(prefix, e))
    sys.print_exception(e)


def uptime():
    return time.time() - _boot_time


def wlan_status(wlan):
    try:
        return wlan.status()
    except Exception:
        return None


def note_failure(stage, status):
    """Remember a failed send until it is sent to Zabbix."""
    global _down_since, _last_fail

    if _down_since is None:
        _down_since = time.time()
        _last_fail = "{} status={}".format(stage, status)

    # If the board has to reset, the next boot reports this stage.
    bootinfo.note_stage(stage, status)


def note_sent():
    global _down_since, _outage

    if _down_since is not None:
        _outage = time.time() - _down_since
        _down_since = None
        bootinfo.note_stage(None, 0)


def failed_stage(stage, zc):
    if stage is not None:
        return stage
    return "zbx_" + (zc.stage or "connect")


def failed_status(stage, wlan):
    if stage == "wifi_down" and wifi.last_status is not None:
        # connect_wifi() turns Wi-Fi off after a timeout, so the status it
        # saw while waiting tells more.
        return wifi.last_status
    return wlan_status(wlan)


def pico_status(wlan, loop_ms):
    """Values about the Pico itself, sent with its temperature."""
    global _boot_reason, _last_fail, _outage, _last_rssi

    data = wifi_info(wlan)

    rssi = data.get("pico.wifi.rssi")
    if rssi is not None:
        _last_rssi = rssi

    up = uptime()
    bootinfo.note_alive(_last_rssi, up)

    data["pico.wifi.reconnects"] = wifi.reconnects
    data["pico.zabbix.send_fail"] = _send_fail
    data["pico.uptime"] = up

    gc.collect()
    data["pico.mem_free"] = gc.mem_free()

    if loop_ms is not None:
        data["pico.loop.ms"] = loop_ms

    if _boot_reason is not None:
        data["pico.boot.reason"] = _boot_reason
        _boot_reason = None

    if _outage is not None:
        data["pico.wifi.outage"] = _outage
        if _last_fail is not None:
            data["pico.wifi.last_fail"] = _last_fail
        _outage = None
        _last_fail = None

    return data


def reset_cause_name():
    names = {}

    for name in (
        "PWRON_RESET",
        "HARD_RESET",
        "WDT_RESET",
        "DEEPSLEEP_RESET",
        "SOFT_RESET",
    ):
        value = getattr(machine, name, None)
        if value is not None:
            names[value] = name

    cause = machine.reset_cause()
    return names.get(cause, str(cause))


def wifi_connect(wlan=None, force=False):
    return connect_wifi(
        config.WIFI_SSID,
        config.WIFI_PASSWORD,
        wlan=wlan,
        static_ip=getattr(config, "STATIC_IP", None),
        force=force,
    )


def send_zabbix_data(wlan, zc, zabbix_data):
    global _send_fail

    stage = None

    try:
        if not wlan.isconnected():
            stage = "wifi_down"
            note_failure(stage, wlan_status(wlan))
            wlan = wifi_connect(wlan)
            stage = None

        zc.send(zabbix_data)
        note_sent()
        return wlan

    except Exception as send_error:
        print("Zabbix send failed:", send_error)
        _send_fail += 1
        stage = failed_stage(stage, zc)
        note_failure(stage, failed_status(stage, wlan))

    stage = None

    try:
        # isconnected()の結果にかかわらずWi-Fiを再初期化する
        stage = "wifi_down"
        wlan = wifi_connect(wlan, force=True)
        stage = None

        # 同じデータを1回だけ再送する
        zc.send(zabbix_data)
        print("Zabbix resend succeeded")
        note_sent()

        return wlan

    except Exception as recovery_error:
        _send_fail += 1
        stage = failed_stage(stage, zc)
        note_failure(stage, failed_status(stage, wlan))
        log_exception("recovery failed", recovery_error)
        watchdog.reboot(bootinfo.RECOVERY_FAILED)


def startup():
    global _boot_reason

    rp2.country(config.COUNTRY)

    _boot_reason = bootinfo.take(
        reset_cause_name(),
        machine.reset_cause() == machine.PWRON_RESET,
    )
    log("boot: {}".format(_boot_reason))

    if getattr(config, "WATCHDOG", True):
        watchdog.start()
        print("Watchdog started. Ctrl-C stops main.py and the watchdog.")
    else:
        print("Watchdog disabled by config")


def main():
    wlan = wifi_connect()

    data_queue = queue.Queue()

    ble = ubluetooth.BLE()
    ble.active(True)

    pico_zc = ZabbixClient(
        config.ZABBIX_SERVER,
        config.ZABBIX_PORT,
        config.ZABBIX_HOST,
    )

    devices = []

    for meter_conf in config.METERS:
        zc = ZabbixClient(
            config.ZABBIX_SERVER,
            config.ZABBIX_PORT,
            meter_conf["ZABBIX_HOST"],
        )

        device_class = switchbot_meters[meter_conf["MODEL"]]

        device = device_class(
            ble,
            meter_conf["MACADDR"],
            zc,
            data_queue,
        )

        devices.append(device)

    loop_ms = None

    while True:
        started = time.ticks_ms()
        watchdog.feed()

        for device in devices:
            device.receive_data()

        pico_data = {
            PICO_TEMPERATURE_ITEM_KEY: get_pico_temperature(),
        }
        pico_data.update(pico_status(wlan, loop_ms))

        data_queue.put((pico_zc, pico_data))

        while True:
            item = data_queue.get()
            if item is None:
                break

            zc, zabbix_data = item

            if (
                len(zabbix_data) == 1
                and list(zabbix_data.keys())[0] == "info"
            ):
                continue

            wlan = send_zabbix_data(
                wlan,
                zc,
                zabbix_data,
            )

        # Sent with the next round's data.
        loop_ms = time.ticks_diff(time.ticks_ms(), started)

        watchdog.sleep(config.INTERVAL)


try:
    startup()
    main()
except KeyboardInterrupt:
    # Thonny, rshell and mpremote send Ctrl-C when they connect.
    watchdog.stop()
    print("Stopped by Ctrl-C. Watchdog stopped.")
except Exception as fatal_error:
    log_exception("fatal", fatal_error)
    watchdog.reboot(bootinfo.FATAL)
