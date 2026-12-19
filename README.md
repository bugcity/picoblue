# Raspberry Pi Pico W MicroPython SwitchBot Hub Mini Data Sending Script

This script operates on Raspberry Pi Pico W using MicroPython, fetching temperature and humidity data from SwitchBot Hub Mini and power from Plug-Mini via Bluetooth, and sending them to Zabbix.

## Prerequisites

- Raspberry Pi Pico W is set up, and MicroPython is installed.
- Zabbix server is available, and an endpoint to receive data is configured.

## Installation and Configuration

1. Clone this repository:

    ```bash
    git clone https://github.com/bugcity/picoblue.git
    ```

2. Copy `src/config_example.py` to `src/config.py` and edit it.
   `config.py` holds your Wi-Fi password, so it is listed in `.gitignore` and never committed.

    ```python
    # config.py
    INTERVAL = 10          # seconds between rounds
    WATCHDOG = True        # hardware watchdog; set False only while debugging

    # 2.4GHz Wi-fi only
    WIFI_SSID = 'your wifi SSID'
    WIFI_PASSWORD = 'your wifi password'
    COUNTRY = 'JP'         # JP, US, etc.
    STATIC_IP = None       # or ('192.168.0.10', '255.255.255.0', '192.168.0.1', '192.168.0.1')

    METERS = [
        {'MACADDR': '00:11:22:33:44:55', 'MODEL': 'meter', 'ZABBIX_HOST': 'host name meter'},
        {'MACADDR': 'aa:bb:cc:dd:ee:ff', 'MODEL': 'outdoor-meter', 'ZABBIX_HOST': 'host name outdoor-meter'},
        {'MACADDR': 'dd:bb:cc:dd:ee:ff', 'MODEL': 'plug-mini', 'ZABBIX_HOST': 'host name plug-mini'},
    ]

    ZABBIX_SERVER = 'your.zabbix.server'
    ZABBIX_PORT = 10051
    ZABBIX_HOST = 'pico1'  # host for the Pico's own temperature
    ```

3. Copy all files in `src/` (including your `config.py`) to the Pico W, for example with `poe push`.

## How it recovers

- Wi-Fi stays connected. Each device is read in turn and the results are sent to Zabbix through a queue.
- If a send fails, Wi-Fi is re-initialized and the same data is sent once more. If that also fails, the board is reset.
- A watchdog resets the board if the program stops feeding it for 30 seconds anywhere, including BLE waits and Zabbix sockets. It runs from a timer interrupt, so Ctrl-C stops it.
- Nothing is written to flash. Messages are only printed, so they show while a PC is connected.
- Before the board resets itself, the reason is kept in the RP2040 watchdog scratch registers 0-3, which survive a reset. The next boot sends it to Zabbix as `pico.boot.reason`. A power-on clears them.

## What the Pico sends about itself

These values go to `ZABBIX_HOST` in the same send as the Pico's temperature. Create trapper items with these keys on that host. A key without an item only counts as `failed` in Zabbix's answer; the temperature is still stored.

| Key | Type | Units | When | Value |
| --- | --- | --- | --- | --- |
| `pico.wifi.rssi` | Numeric (float) | dBm | every round while connected | RSSI (negative, so not unsigned) |
| `pico.wifi.bssid` | Text | | every round while connected | MAC of the AP in use, e.g. `aa:bb:cc:dd:ee:ff`; left out if the driver returns zeros |
| `pico.wifi.channel` | Numeric (unsigned) | | every round while connected | Wi-Fi channel |
| `pico.wifi.reconnects` | Numeric (unsigned) | | every round | Wi-Fi reconnections since boot (the first connection is not counted) |
| `pico.zabbix.send_fail` | Numeric (unsigned) | | every round | failed sends since boot |
| `pico.uptime` | Numeric (unsigned) | uptime | every round | seconds since boot |
| `pico.mem_free` | Numeric (unsigned) | B | every round | `gc.mem_free()` after `gc.collect()` |
| `pico.loop.ms` | Numeric (unsigned) | ms | every round from the second | time the previous round took |
| `pico.wifi.last_fail` | Text | | once, after a failed send recovered | how it started: stage and `wlan.status()`, e.g. `zbx_connect status=3` |
| `pico.wifi.outage` | Numeric (unsigned) | s | once, after a failed send recovered | seconds from noticing the failure to the next successful send |
| `pico.boot.reason` | Text | | once, with the first data after boot | e.g. `PWRON_RESET`, `WDT_RESET recovery_failed stage=wifi_down status=-2 rssi=-72 up=5400`, `WDT_RESET soft_wdt rssi=-70 up=86000`, `WDT_RESET unknown ...` |

Stages: `wifi_down` (Wi-Fi was down or could not reconnect), `zbx_connect`, `zbx_send`, `zbx_recv`.
`wlan.status()`: 0 down, 1 joining, 2 no IP, 3 connected, -1 failed, -2 no AP found, -3 bad password.

## Updating files on the Pico

Thonny, rshell and mpremote send Ctrl-C when they connect. That stops `main.py` and the watchdog, so files can be copied at any time.
A soft reset (Ctrl-D) runs `main.py` again and restarts the watchdog.
Set `WATCHDOG = False` in `config.py` to run without it while debugging.

## License

This script is provided under the MIT license.
