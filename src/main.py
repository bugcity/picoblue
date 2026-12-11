import io
import machine
import rp2
import sys
import ubluetooth

import config
import logger
import queue
import watchdog
from bluebot import (
    SwitchBotTempAndHumidSensorMeter,
    SwitchBotTempAndHumidSensorOutdoor,
    SwitchBotPlugMini,
)
from picotemp import get_pico_temperature
from wifi import connect_wifi
from zabbix_client import ZabbixClient


PICO_TEMPERATURE_ITEM_KEY = "switchbot.meter.temperature"

switchbot_meters = {
    "meter": SwitchBotTempAndHumidSensorMeter,
    "outdoor-meter": SwitchBotTempAndHumidSensorOutdoor,
    "plug-mini": SwitchBotPlugMini,
}


def log(msg):
    """Print and keep the message in log.txt on flash."""
    try:
        logger.info(msg)
    except Exception as e:
        print(msg)
        print("log write failed:", e)


def log_exception(prefix, e):
    """Log the message and the traceback, so log.txt shows the line."""
    buf = io.StringIO()
    sys.print_exception(e, buf)
    log("{}: {}\n{}".format(prefix, e, buf.getvalue().rstrip()))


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
    try:
        if not wlan.isconnected():
            wlan = wifi_connect(wlan)

        zc.send(zabbix_data)
        return wlan

    except Exception as send_error:
        print("Zabbix send failed:", send_error)

    try:
        # isconnected()の結果にかかわらずWi-Fiを再初期化する
        wlan = wifi_connect(wlan, force=True)

        # 同じデータを1回だけ再送する
        zc.send(zabbix_data)
        print("Zabbix resend succeeded")

        return wlan

    except Exception as recovery_error:
        log_exception("recovery failed", recovery_error)
        watchdog.reboot()


def startup():
    rp2.country(config.COUNTRY)

    log("boot: reset_cause={}".format(reset_cause_name()))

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

    while True:
        watchdog.feed()

        for device in devices:
            device.receive_data()

        pico_data = {
            PICO_TEMPERATURE_ITEM_KEY: get_pico_temperature(),
        }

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
    watchdog.reboot()
