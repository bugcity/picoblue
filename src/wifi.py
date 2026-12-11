import network
import rp2
import time


class WIFI:
    def __init__(
        self,
        country: str,
        ssid: str,
        password: str,
        connect_timeout: int = 15,
        retry_interval: int = 5,
        max_retries: int = 12,
    ):
        self.country = country
        self.ssid = ssid
        self.password = password
        self.connect_timeout = connect_timeout
        self.retry_interval = retry_interval
        self.max_retries = max_retries
        self._wifi = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.disconnect()

    def connect(self):
        rp2.country(self.country)

        for attempt in range(1, self.max_retries + 1):
            print(
                "wifi connect attempt: {}/{}".format(
                    attempt,
                    self.max_retries,
                )
            )

            # WLANドライバをいったん停止して状態を初期化する
            self.disconnect()
            time.sleep(1)

            self._wifi = network.WLAN(network.STA_IF)
            self._wifi.active(True)
            time.sleep(1)

            self._wifi.connect(self.ssid, self.password)

            for _ in range(self.connect_timeout):
                if self._wifi.isconnected():
                    print("wifi connected:", self._wifi.ifconfig())
                    return

                status = self._wifi.status()
                print("wifi status:", status)
                time.sleep(1)

            print("wifi connection timed out")
            self.disconnect()
            time.sleep(self.retry_interval)

        raise RuntimeError("wifi reconnect failed")

    def is_connected(self):
        return self._wifi is not None and self._wifi.isconnected()

    def disconnect(self):
        if self._wifi is None:
            return

        try:
            self._wifi.disconnect()
        except Exception:
            pass

        try:
            self._wifi.active(False)
        except Exception:
            pass

        self._wifi = None

