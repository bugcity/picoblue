# Configuration for SwitchBot Meter and Plug Mini.
# Copy this file to config.py and fill in your values.
# config.py is listed in .gitignore, so it is never committed.

# Seconds to wait between rounds
INTERVAL = 10

# Watchdog (resets the board if the program hangs for 30 seconds).
# Set False only while debugging.
WATCHDOG = True

# 2.4GHz Wi-fi only
WIFI_SSID = 'your wifi SSID'
WIFI_PASSWORD = 'your wifi password'
COUNTRY = 'JP'  # JP, US, etc.

# Static IP: (ip, netmask, gateway, dns), or None to use DHCP
STATIC_IP = None

# Meter
METERS = [
    {'MACADDR': '00:11:22:33:44:55', 'MODEL': 'meter', 'ZABBIX_HOST': 'host name meter'},
    {'MACADDR': 'aa:bb:cc:dd:ee:ff', 'MODEL': 'outdoor-meter', 'ZABBIX_HOST': 'host name outdoor-meter'},
    {'MACADDR': 'dd:bb:cc:dd:ee:ff', 'MODEL': 'plug-mini', 'ZABBIX_HOST': 'host name plug-mini'},
]

# Zabbix
ZABBIX_SERVER = 'your.zabbix.server'
ZABBIX_PORT = 10051

# Zabbix host for the Pico's own temperature
ZABBIX_HOST = 'pico1'
