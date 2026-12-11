import ubluetooth
import time

import watchdog


class SwitchBotDevice:
    def __init__(self, ble, address, zc, data_queue):
        self.ble = ble
        self.address = address.lower()
        self.zc = zc
        self.data_queue = data_queue
        self.done = False

    def decode_data(self, data):
        raise NotImplementedError("Must be implemented in subclass")

    def receive_data(self):
        raise NotImplementedError("Must be implemented in subclass")

    def is_done(self):
        raise NotImplementedError("Must be implemented in subclass")

    def log(self, level, msg):
        print(msg)
        data = {level: msg}
        self.data_queue.put((self.zc, data))

    def info(self, msg):
        self.log("info", msg)

    def error(self, msg):
        self.log("error", msg)


class GATTDevice(SwitchBotDevice):
    CONNECT_TIMEOUT_MS = 10000
    NOTIFICATION_TIMEOUT_MS = 10000
    DISCONNECT_TIMEOUT_MS = 3000

    def __init__(
        self,
        ble,
        address,
        zc,
        data_queue,
        service_uuid,
        tx_uuid,
        rx_uuid,
    ):
        super().__init__(ble, address, zc, data_queue)

        self.connected = False
        self.connecting = False

        self.service_uuid = ubluetooth.UUID(service_uuid)
        self.tx_uuid = ubluetooth.UUID(tx_uuid)
        self.rx_uuid = ubluetooth.UUID(rx_uuid)

        self.conn_handle = None
        self.value_handle = None
        self.start_handle = None
        self.end_handle = None
        self.found_service = False

    def clear_handle(self):
        self.conn_handle = None
        self.value_handle = None
        self.start_handle = None
        self.end_handle = None
        self.found_service = False

    def connect(self):
        self.info(
            "Connecting to GATT device at {}...".format(self.address)
        )

        self.clear_handle()
        self.connected = False
        self.connecting = True

        try:
            mac_address_bin = bytes(
                int(value, 16)
                for value in self.address.split(":")
            )

            self.ble.gap_connect(0, mac_address_bin)

        except Exception:
            self.connecting = False
            raise

    def cancel_connect(self):
        # MicroPython's BTstack never times out gap_connect(). An attempt
        # that did not finish stays pending, and the next gap_connect()
        # fails until it is cancelled.
        try:
            self.ble.gap_connect(None)
            self.info(
                "Cancelled connection attempt to {}".format(self.address)
            )
        except Exception:
            pass

    def disconnect(self):
        if self.conn_handle is None:
            self.connected = False
            self.connecting = False
            self.clear_handle()
            return

        conn_handle = self.conn_handle

        try:
            self.info(
                "Disconnecting from {}...".format(self.address)
            )

            self.ble.gap_disconnect(conn_handle)

            started = time.ticks_ms()

            # Wait for the disconnect event itself, not only for the
            # connected flag, so the IRQ handler is still set when it comes.
            while self.conn_handle is not None:
                elapsed = time.ticks_diff(
                    time.ticks_ms(),
                    started,
                )

                if elapsed >= self.DISCONNECT_TIMEOUT_MS:
                    self.error(
                        "BLE disconnect timeout: {}".format(
                            self.address
                        )
                    )
                    break

                watchdog.feed()
                time.sleep_ms(100)

        except Exception as e:
            self.error(
                "Failed to disconnect from {} with error: {}".format(
                    self.address,
                    e,
                )
            )

        finally:
            self.connected = False
            self.connecting = False
            self.clear_handle()

    def bt_irq(self, event, data):
        try:
            if event == 7:
                # _IRQ_PERIPHERAL_CONNECT
                conn_handle, _, _ = data

                self.conn_handle = conn_handle
                self.ble.gattc_discover_services(conn_handle)

            elif event == 8:
                # _IRQ_PERIPHERAL_DISCONNECT
                conn_handle, _, _ = data

                # Ignore a disconnect of an older connection.
                if conn_handle == self.conn_handle:
                    self.on_disconnect()

            elif event == 9:
                # _IRQ_GATTC_SERVICE_RESULT
                conn_handle, start_handle, end_handle, uuid = data

                if (
                    conn_handle == self.conn_handle
                    and uuid == self.service_uuid
                ):
                    self.start_handle = start_handle
                    self.end_handle = end_handle
                    self.found_service = True

            elif event == 10:
                # _IRQ_GATTC_SERVICE_DONE
                conn_handle, status = data

                if conn_handle != self.conn_handle:
                    return

                if status != 0:
                    raise RuntimeError(
                        "GATT service discovery failed: status={}".format(
                            status
                        )
                    )

                if not self.found_service:
                    raise RuntimeError(
                        "GATT service not found"
                    )

                self.ble.gattc_discover_characteristics(
                    self.conn_handle,
                    self.start_handle,
                    self.end_handle,
                )

            elif event == 11:
                # _IRQ_GATTC_CHARACTERISTIC_RESULT
                (
                    conn_handle,
                    _,
                    value_handle,
                    _,
                    uuid,
                ) = data

                if (
                    conn_handle == self.conn_handle
                    and uuid == self.rx_uuid
                ):
                    self.value_handle = value_handle

            elif event == 12:
                # _IRQ_GATTC_CHARACTERISTIC_DONE
                conn_handle, status = data

                if conn_handle != self.conn_handle:
                    return

                if status != 0:
                    raise RuntimeError(
                        "GATT characteristic discovery failed: "
                        "status={}".format(status)
                    )

                if self.value_handle is None:
                    raise RuntimeError(
                        "GATT RX characteristic not found"
                    )

                self.connecting = False
                self.on_connect()

            elif event == 17:
                # _IRQ_GATTC_WRITE_DONE
                conn_handle, value_handle, status = data

                if (
                    conn_handle == self.conn_handle
                    and value_handle == self.value_handle
                    and status != 0
                ):
                    raise RuntimeError(
                        "GATT write failed: status={}".format(
                            status
                        )
                    )

            elif event == 18:
                # _IRQ_GATTC_NOTIFY
                conn_handle, value_handle, notify_data = data

                # The plug answers on its TX characteristic, not on the
                # RX characteristic that value_handle points to, so only
                # check the connection (as switchbotpico does).
                if conn_handle == self.conn_handle:
                    self.on_rx_notification(bytes(notify_data))

        except Exception as e:
            self.connecting = False
            self.error(
                "Error in bt_irq for {}: {}".format(
                    self.address,
                    e,
                )
            )

    def on_connect(self):
        self.connected = True
        self.connecting = False
        self.enable_notifications()

    def on_disconnect(self):
        self.info(
            "Disconnected from {}".format(self.address)
        )

        self.connected = False
        self.connecting = False
        self.clear_handle()

    def enable_notifications(self):
        self.info(
            "Enabling notifications for {}...".format(
                self.address
            )
        )

        command = self.send_command()

        self.ble.gattc_write(
            self.conn_handle,
            self.value_handle,
            command,
            1,
        )

    def send_command(self):
        raise NotImplementedError(
            "Must be implemented in subclass"
        )

    def on_rx_notification(self, data):
        decoded_data = self.decode_data(data)

        if decoded_data:
            self.info(
                "put {}".format(decoded_data)
            )
            self.data_queue.put(
                (self.zc, decoded_data)
            )

    def receive_data(self):
        self.done = False
        self.connected = False
        self.connecting = False
        self.clear_handle()

        self.ble.irq(self.bt_irq)

        try:
            self.connect()

            started = time.ticks_ms()

            while not self.connected:
                elapsed = time.ticks_diff(
                    time.ticks_ms(),
                    started,
                )

                if elapsed >= self.CONNECT_TIMEOUT_MS:
                    raise RuntimeError(
                        "GATT connection timeout"
                    )

                if not self.connecting:
                    raise RuntimeError(
                        "GATT connection failed"
                    )

                watchdog.feed()
                time.sleep_ms(100)

            started = time.ticks_ms()

            while not self.done:
                elapsed = time.ticks_diff(
                    time.ticks_ms(),
                    started,
                )

                if elapsed >= self.NOTIFICATION_TIMEOUT_MS:
                    raise RuntimeError(
                        "GATT notification timeout"
                    )

                if not self.connected:
                    raise RuntimeError(
                        "GATT disconnected before notification"
                    )

                watchdog.feed()
                time.sleep_ms(100)

        except Exception as e:
            self.error(
                "Failed to receive from {}: {}".format(
                    self.address,
                    e,
                )
            )

        finally:
            never_connected = self.conn_handle is None

            if not never_connected:
                self.disconnect()

            self.ble.irq(None)

            if never_connected:
                # After irq(None), so the cancelled attempt's event is
                # dropped instead of being taken for a new connection.
                self.cancel_connect()


class SwitchBotPlugMini(GATTDevice):
    def __init__(self, ble, address, zc, data_queue):
        service_uuid = (
            "cba20d00-224d-11e6-9fb8-0002a5d5c51b"
        )
        tx_uuid = (
            "cba20003-224d-11e6-9fb8-0002a5d5c51b"
        )
        rx_uuid = (
            "cba20002-224d-11e6-9fb8-0002a5d5c51b"
        )

        super().__init__(
            ble,
            address,
            zc,
            data_queue,
            service_uuid,
            tx_uuid,
            rx_uuid,
        )

    def send_command(self):
        return bytearray(
            [0x57, 0x0F, 0x51, 0x06]
        )

    def decode_data(self, resp):
        if len(resp) < 15:
            raise ValueError(
                "Plug Mini response is too short: {}".format(
                    len(resp)
                )
            )

        self.done = True

        return {
            "switchbot.plug.status": resp[0],
            "switchbot.plug.on_time":
                (resp[7] << 8) | resp[8],
            "switchbot.plug.power":
                ((resp[13] << 8) | resp[14]) / 10,
            "switchbot.plug.voltage":
                ((resp[9] << 8) | resp[10]) / 10,
            "switchbot.plug.electric":
                (resp[11] << 8) | resp[12],
            "switchbot.plug.today_energy_used":
                (
                    (resp[1] << 16)
                    | (resp[2] << 8)
                    | resp[3]
                ),
            "switchbot.plug.yesterday_energy_used":
                (
                    (resp[4] << 16)
                    | (resp[5] << 8)
                    | resp[6]
                ),
        }

    def is_done(self):
        return self.done


class AdvertiseDevice(SwitchBotDevice):
    SCAN_DURATION_MS = 10000
    SCAN_TIMEOUT_MS = 12000

    def decode_data(self, adv_type, adv_data):
        raise NotImplementedError(
            "Must be implemented in subclass"
        )

    def _irq_handler(self, event, data):
        try:
            if event == 5:
                # _IRQ_SCAN_RESULT
                (
                    addr_type,
                    addr,
                    adv_type,
                    rssi,
                    adv_data,
                ) = data

                self.on_advertise(
                    addr_type,
                    bytes(addr),
                    adv_type,
                    rssi,
                    bytes(adv_data),
                )

            elif event == 6:
                # _IRQ_SCAN_DONE
                self.done = True

        except Exception as e:
            self.error(
                "Error in BLE scan IRQ for {}: {}".format(
                    self.address,
                    e,
                )
            )

    def on_advertise(
        self,
        addr_type,
        addr,
        adv_type,
        rssi,
        adv_data,
    ):
        addr_str = ":".join(
            "{:02x}".format(value)
            for value in addr
        )

        if addr_str != self.address:
            return

        index = 0

        while index < len(adv_data):
            length = adv_data[index]

            if length == 0:
                break

            end = index + length + 1

            if end > len(adv_data):
                self.error(
                    "Invalid advertisement length from {}".format(
                        self.address
                    )
                )
                break

            data = adv_data[index:end]
            index = end

            try:
                decoded_data = self.decode_data(
                    adv_type,
                    data,
                )

                if not decoded_data:
                    continue

                self.done = self.is_done()

                self.data_queue.put(
                    (self.zc, decoded_data)
                )

                self.info(
                    "Advertise received from {}: {}".format(
                        self.address,
                        decoded_data,
                    )
                )

                if self.done:
                    try:
                        self.ble.gap_scan(None)
                    except Exception:
                        pass

                    break

            except Exception as e:
                self.error(
                    "Error in on_advertise for {}: {}".format(
                        self.address,
                        e,
                    )
                )

    def receive_data(self):
        self.done = False
        self.ble.irq(self._irq_handler)

        try:
            self.info(
                "Starting BLE scan for {}...".format(
                    self.address
                )
            )

            self.ble.gap_scan(
                self.SCAN_DURATION_MS,
                30000,
                30000,
                True,
            )

            started = time.ticks_ms()

            while not self.done:
                elapsed = time.ticks_diff(
                    time.ticks_ms(),
                    started,
                )

                if elapsed >= self.SCAN_TIMEOUT_MS:
                    raise RuntimeError(
                        "BLE scan timeout"
                    )

                watchdog.feed()
                time.sleep_ms(100)

            self.info("Stop BLE scan.")

        except Exception as e:
            self.error(
                "Error in receive_data for {}: {}".format(
                    self.address,
                    e,
                )
            )

        finally:
            try:
                self.ble.gap_scan(None)
            except Exception:
                pass

            self.ble.irq(None)


class SwitchBotTempAndHumidSensorMeter(
    AdvertiseDevice
):
    def decode_data(self, adv_type, adv_data):
        if len(adv_data) < 10:
            return {}

        if not (
            adv_type == 4
            and adv_data[1] == 0x16
        ):
            return {}

        self.done = True

        battery = adv_data[6] & 0b01111111
        humidity = adv_data[9] & 0b01111111

        temperature = (
            (adv_data[7] & 0b00001111) / 10
            + (adv_data[8] & 0b01111111)
        )

        is_temperature_above_freezing = (
            adv_data[8] & 0b10000000
        )

        if not is_temperature_above_freezing:
            temperature = -temperature

        return {
            "switchbot.meter.battery": battery,
            "switchbot.meter.humidity": humidity,
            "switchbot.meter.temperature": temperature,
        }

    def is_done(self):
        return self.done


class SwitchBotTempAndHumidSensorOutdoor(
    AdvertiseDevice
):
    def __init__(
        self,
        ble,
        address,
        zc,
        data_queue,
    ):
        super().__init__(
            ble,
            address,
            zc,
            data_queue,
        )

        self.recv_decode_service_data = False
        self.recv_decode_manufacturer_data = False

    def decode_data(self, adv_type, adv_data):
        if (
            adv_type == 4
            and len(adv_data) >= 3
            and adv_data[1] == 0x16
            and not self.recv_decode_service_data
        ):
            self.recv_decode_service_data = True
            return self.decode_service_data(adv_data)

        if (
            adv_type == 0
            and len(adv_data) >= 15
            and adv_data[1] == 0xFF
            and not self.recv_decode_manufacturer_data
        ):
            self.recv_decode_manufacturer_data = True
            return self.decode_manufacturer_data(adv_data)

        return {}

    def decode_service_data(self, adv_data):
        if len(adv_data) < 3:
            raise ValueError(
                "Outdoor service data is too short"
            )

        return {
            "switchbot.meter.battery":
                adv_data[2] & 0b01111111
        }

    def decode_manufacturer_data(self, adv_data):
        if len(adv_data) < 15:
            raise ValueError(
                "Outdoor manufacturer data is too short"
            )

        humidity = adv_data[14] & 0b01111111

        temperature = (
            (adv_data[12] & 0b00001111) / 10
            + (adv_data[13] & 0b01111111)
        )

        is_temperature_above_freezing = (
            adv_data[13] & 0b10000000
        )

        if not is_temperature_above_freezing:
            temperature = -temperature

        return {
            "switchbot.meter.humidity": humidity,
            "switchbot.meter.temperature": temperature,
        }

    def receive_data(self):
        self.recv_decode_service_data = False
        self.recv_decode_manufacturer_data = False

        super().receive_data()

    def is_done(self):
        return (
            self.recv_decode_service_data
            and self.recv_decode_manufacturer_data
        )