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
- On every boot the reset cause (power-on or watchdog) is appended to `log.txt` on the Pico, together with recovery failures and fatal errors.

## Updating files on the Pico

Thonny, rshell and mpremote send Ctrl-C when they connect. That stops `main.py` and the watchdog, so files can be copied at any time.
A soft reset (Ctrl-D) runs `main.py` again and restarts the watchdog.
Set `WATCHDOG = False` in `config.py` to run without it while debugging.

## License

This script is provided under the MIT license.
