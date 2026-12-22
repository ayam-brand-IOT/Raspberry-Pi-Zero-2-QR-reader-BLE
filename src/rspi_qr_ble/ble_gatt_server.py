from __future__ import annotations

import logging
import os
import socket
import time
from typing import Iterable, List

from .config import Settings
from .qr_buffer import NO_QR, QRBuffer


LOG = logging.getLogger(__name__)

BLUEZ_SERVICE_NAME = "org.bluez"
DBUS_OM_IFACE = "org.freedesktop.DBus.ObjectManager"
DBUS_PROP_IFACE = "org.freedesktop.DBus.Properties"
LE_ADVERTISEMENT_IFACE = "org.bluez.LEAdvertisement1"
LE_ADVERTISING_MANAGER_IFACE = "org.bluez.LEAdvertisingManager1"
GATT_MANAGER_IFACE = "org.bluez.GattManager1"
GATT_SERVICE_IFACE = "org.bluez.GattService1"
GATT_CHRC_IFACE = "org.bluez.GattCharacteristic1"
ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"

#  Liveness probe: the station writes PING every few seconds and expects PONG
#  by notification. It never touches the QR buffer.
PING = "PING"
PONG = "PONG"


def _to_dbus_bytes(text: str):
    import dbus

    return dbus.Array([dbus.Byte(b) for b in text.encode("utf-8")], signature="y")


class InvalidArgsException(Exception):
    pass


class NotSupportedException(Exception):
    pass


class FailedException(Exception):
    pass


class Application:
    def __init__(self, bus, path: str) -> None:
        self.bus = bus
        self.path = path
        self.services: List[Service] = []

    def get_path(self):
        import dbus

        return dbus.ObjectPath(self.path)

    def add_service(self, service: "Service") -> None:
        self.services.append(service)

    def get_managed_objects(self):
        response = {}
        for service in self.services:
            response[service.get_path()] = service.get_properties()
            for characteristic in service.characteristics:
                response[characteristic.get_path()] = characteristic.get_properties()
        return response


class Service:
    PATH_BASE = "/org/bluez/rspi_qr_ble/service"

    def __init__(self, bus, index: int, uuid: str, primary: bool = True) -> None:
        self.path = self.PATH_BASE + str(index)
        self.bus = bus
        self.uuid = uuid
        self.primary = primary
        self.characteristics: List[Characteristic] = []

    def get_properties(self):
        import dbus

        return {
            GATT_SERVICE_IFACE: {
                "UUID": self.uuid,
                "Primary": dbus.Boolean(self.primary),
                "Characteristics": dbus.Array(self.get_characteristic_paths(), signature="o"),
            }
        }

    def get_path(self):
        import dbus

        return dbus.ObjectPath(self.path)

    def add_characteristic(self, characteristic: "Characteristic") -> None:
        self.characteristics.append(characteristic)

    def get_characteristic_paths(self) -> Iterable:
        return [characteristic.get_path() for characteristic in self.characteristics]


class Characteristic:
    def __init__(self, bus, index: int, uuid: str, flags: List[str], service: Service) -> None:
        self.path = service.path + "/char" + str(index)
        self.bus = bus
        self.uuid = uuid
        self.flags = flags
        self.service = service

    def get_properties(self):
        return {
            GATT_CHRC_IFACE: {
                "Service": self.service.get_path(),
                "UUID": self.uuid,
                "Flags": self.flags,
            }
        }

    def get_path(self):
        import dbus

        return dbus.ObjectPath(self.path)


class QRDataCharacteristic(Characteristic):
    def __init__(self, bus, index: int, uuid: str, service: Service, qr_buffer: QRBuffer) -> None:
        super().__init__(bus, index, uuid, ["read", "notify"], service)
        self._buffer = qr_buffer
        self._notifying = False
        self._value = _to_dbus_bytes(NO_QR)

    def set_value(self, text: str) -> None:
        self._value = _to_dbus_bytes(text)

    def read_value(self):
        value = self._buffer.current_value()
        self.set_value(value)
        return self._value

    def start_notify(self) -> None:
        if self._notifying:
            return
        self._notifying = True
        LOG.info("[BLE] Notifications enabled")

    def stop_notify(self) -> None:
        self._notifying = False
        LOG.info("[BLE] Notifications disabled")

    @property
    def notifying(self) -> bool:
        return self._notifying

    def notify_value(self, text: str) -> None:
        self.set_value(text)
        if not self._notifying:
            LOG.info("[BLE] Client requested value but notifications are not enabled")
            return
        self.properties_changed({ "Value": self._value }, [])

    def properties_changed(self, changed, invalidated):
        pass


class QRRequestCharacteristic(Characteristic):
    def __init__(
        self,
        bus,
        index: int,
        uuid: str,
        service: Service,
        qr_buffer: QRBuffer,
        data_characteristic: QRDataCharacteristic,
    ) -> None:
        super().__init__(bus, index, uuid, ["write", "write-without-response"], service)
        self._buffer = qr_buffer
        self._data_characteristic = data_characteristic
        self.last_write = 0.0
        #  For the health report: how many of each write, and when the last
        #  one arrived (time.monotonic(), 0 = never).
        self.counts = {"get": 0, "qr_sent": 0, "no_qr": 0, "ack": 0, "ping": 0}
        self.last = {"get": 0.0, "qr_sent": 0.0, "ack": 0.0, "ping": 0.0}
        self.last_qr_sent = ""

    def _count(self, kind: str, now: float) -> None:
        self.counts[kind] += 1
        self.last[kind] = now

    def write_value(self, value: bytes) -> None:
        now = self.last_write = time.monotonic()
        text = value.decode("utf-8", errors="replace")

        if text == PING:
            LOG.debug("[BLE] PING -> PONG")
            self._count("ping", now)
            self._data_characteristic.notify_value(PONG)
            return

        LOG.info('[BLE] Write recibido: "%s"', text)

        if text == "ACK":
            if self._buffer.acknowledge():
                self._count("ack", now)
                LOG.info("[BLE] ACK recibido - QR confirmado y buffer limpiado")
            return

        self.counts["get"] += 1
        self.last["get"] = now
        payload = self._buffer.request_payload()
        if payload == NO_QR:
            self.counts["no_qr"] += 1
            LOG.info("[BLE] Buffer vacio - enviado NO_QR")
        else:
            self._count("qr_sent", now)
            self.last_qr_sent = payload
            LOG.info("[BLE] QR enviado: %s", payload)
        self._data_characteristic.notify_value(payload)


class QRService(Service):
    def __init__(self, bus, index: int, settings: Settings, qr_buffer: QRBuffer) -> None:
        super().__init__(bus, index, settings.service_uuid, True)
        self.data_characteristic = QRDataCharacteristic(
            bus,
            0,
            settings.qr_data_char_uuid,
            self,
            qr_buffer,
        )
        self.request_characteristic = QRRequestCharacteristic(
            bus,
            1,
            settings.qr_req_char_uuid,
            self,
            qr_buffer,
            self.data_characteristic,
        )
        self.add_characteristic(self.data_characteristic)
        self.add_characteristic(self.request_characteristic)


class Advertisement:
    PATH_BASE = "/org/bluez/rspi_qr_ble/advertisement"

    def __init__(self, bus, index: int, settings: Settings) -> None:
        self.path = self.PATH_BASE + str(index)
        self.bus = bus
        self.ad_type = "peripheral"
        self.local_name = settings.ble_device_name
        self.service_uuids = [settings.service_uuid]
        #  Faster advertising than the kernel default (~1.28 s) so a station that
        #  lost the link finds the reader again in a fraction of a second.
        #  MinInterval/MaxInterval are experimental in BlueZ (bluetoothd -E).
        self.min_interval_ms = settings.adv_min_interval_ms
        self.max_interval_ms = settings.adv_max_interval_ms

    def get_properties(self):
        import dbus

        props = {
            "Type": self.ad_type,
            "ServiceUUIDs": dbus.Array(self.service_uuids, signature="s"),
            "LocalName": dbus.String(self.local_name),
        }
        if self.min_interval_ms > 0 and self.max_interval_ms >= self.min_interval_ms:
            props["MinInterval"] = dbus.UInt32(self.min_interval_ms)
            props["MaxInterval"] = dbus.UInt32(self.max_interval_ms)
        return {LE_ADVERTISEMENT_IFACE: props}

    def get_path(self):
        import dbus

        return dbus.ObjectPath(self.path)


def _find_adapter(bus):
    import dbus

    remote_om = dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, "/"), DBUS_OM_IFACE)
    objects = remote_om.GetManagedObjects()

    fallback = None
    for path, interfaces in objects.items():
        if GATT_MANAGER_IFACE in interfaces:
            fallback = path
        if GATT_MANAGER_IFACE in interfaces and LE_ADVERTISING_MANAGER_IFACE in interfaces:
            return path
    return fallback


class SilentLinkReaper:
    """
    Decides which connected centrals to drop: those that have written nothing
    (the station writes PING every 5 s) for `silent_s` seconds, counted from
    the later of their connection and the last write.
    """

    def __init__(self, silent_s: float) -> None:
        self.silent_s = silent_s
        self._since: dict = {}

    def check(self, connected, last_write: float, now: float) -> list:
        for path in list(self._since):
            if path not in connected:
                del self._since[path]
        stale = []
        if self.silent_s <= 0:
            return stale
        for path in connected:
            since = self._since.setdefault(path, now)
            if now - max(since, last_write) > self.silent_s:
                stale.append(path)
                self._since[path] = now     # give the disconnect time to land
        return stale


def _connected_devices(bus, adapter_path: str) -> dict:
    import dbus

    om = dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, "/"), DBUS_OM_IFACE)
    found = {}
    for path, interfaces in om.GetManagedObjects().items():
        device = interfaces.get(DEVICE_IFACE)
        if device and str(path).startswith(str(adapter_path) + "/") and bool(device.get("Connected", False)):
            found[str(path)] = str(device.get("Address", path))
    return found


def _disconnect_stale_devices(bus, adapter_path: str) -> None:
    """
    A link that survived a restart of this process still points at the old GATT
    application (stale handles, no subscription): the station would stay
    "connected" but deaf. Drop it so the station reconnects cleanly.
    """
    import dbus

    om = dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, "/"), DBUS_OM_IFACE)
    for path, interfaces in om.GetManagedObjects().items():
        device = interfaces.get(DEVICE_IFACE)
        if not device or not str(path).startswith(str(adapter_path) + "/"):
            continue
        if not bool(device.get("Connected", False)):
            continue
        try:
            dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, path), DEVICE_IFACE).Disconnect()
            LOG.info("[BLE] Conexion previa cerrada: %s", device.get("Address", path))
        except dbus.exceptions.DBusException as exc:
            LOG.warning("[BLE] No se pudo cerrar la conexion previa %s: %s", path, exc)


def sd_notify(message: str) -> None:
    """systemd notification (READY=1, WATCHDOG=1); no-op outside systemd."""
    address = os.environ.get("NOTIFY_SOCKET")
    if not address:
        return
    if address.startswith("@"):
        address = "\0" + address[1:]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(address)
            sock.sendall(message.encode())
    except OSError:
        pass


class BLEServer:
    def __init__(self, settings: Settings, qr_buffer: QRBuffer) -> None:
        self._settings = settings
        self._buffer = qr_buffer
        #  Refreshed by the main loop every 500 ms; app.py restarts the process
        #  if it stops moving (a wedged D-Bus/GLib loop never recovers by itself).
        self.last_tick = time.monotonic()
        self.stop_reason: str = ""
        #  Read by the status reporter (status.py) from another thread; plain
        #  attribute swaps, so no lock is needed.
        self.started_at = time.monotonic()
        self.gatt_registered = False
        self.advertising = False
        self.adapter_address = ""
        self.centrals: dict = {}            # address -> connected since (monotonic)
        self.counts = {"connects": 0, "disconnects": 0, "reaped": 0,
                       "ack_timeouts": 0, "expired": 0}
        self.last_disconnect = 0.0
        self.request_characteristic = None  # set once the GATT objects exist
        self.data_characteristic = None

    def note_connected(self, addresses, now: float) -> None:
        """Tracks which stations are linked, from the periodic BlueZ listing."""
        current = set(addresses)
        for address in list(self.centrals):
            if address not in current:
                del self.centrals[address]
                self.counts["disconnects"] += 1
                self.last_disconnect = now
                LOG.info("[BLE] Central desconectada: %s", address)
        for address in current:
            if address not in self.centrals:
                self.centrals[address] = now
                self.counts["connects"] += 1
                LOG.info("[BLE] Central conectada: %s", address)

    def run(self) -> None:  # pragma: no cover - runtime BLE path
        import dbus
        import dbus.mainloop.glib
        import dbus.service
        from gi.repository import GLib

        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        bus = dbus.SystemBus()

        adapter_path = _find_adapter(bus)
        if not adapter_path:
            raise RuntimeError("No Bluetooth adapter with GATT manager was found")

        adapter_props = dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, adapter_path), DBUS_PROP_IFACE)
        adapter_props.Set(ADAPTER_IFACE, "Powered", dbus.Boolean(1))
        try:
            self.adapter_address = str(adapter_props.Get(ADAPTER_IFACE, "Address"))
        except dbus.exceptions.DBusException:
            pass

        _disconnect_stale_devices(bus, adapter_path)

        app_path = "/org/bluez/rspi_qr_ble"
        server = self

        class ManagedApplication(Application, dbus.service.Object):
            def __init__(self, bus, path: str):
                Application.__init__(self, bus, path)
                dbus.service.Object.__init__(self, bus, self.path)

            @dbus.service.method(DBUS_OM_IFACE, out_signature="a{oa{sa{sv}}}")
            def GetManagedObjects(self):
                return self.get_managed_objects()

        class ManagedDataCharacteristic(QRDataCharacteristic, dbus.service.Object):
            def __init__(self, bus, index: int, uuid: str, service: Service, qr_buffer: QRBuffer):
                QRDataCharacteristic.__init__(self, bus, index, uuid, service, qr_buffer)
                dbus.service.Object.__init__(self, bus, self.path)

            @dbus.service.method(DBUS_PROP_IFACE, in_signature="s", out_signature="a{sv}")
            def GetAll(self, interface):
                if interface != GATT_CHRC_IFACE:
                    raise InvalidArgsException()
                return self.get_properties()[GATT_CHRC_IFACE]

            @dbus.service.method(GATT_CHRC_IFACE, in_signature="a{sv}", out_signature="ay")
            def ReadValue(self, _options):
                return self.read_value()

            @dbus.service.method(GATT_CHRC_IFACE)
            def StartNotify(self):
                self.start_notify()

            @dbus.service.method(GATT_CHRC_IFACE)
            def StopNotify(self):
                self.stop_notify()

            @dbus.service.signal(DBUS_PROP_IFACE, signature="sa{sv}as")
            def PropertiesChanged(self, interface, changed, invalidated):
                pass

            def properties_changed(self, changed, invalidated):
                self.PropertiesChanged(GATT_CHRC_IFACE, changed, invalidated)

        class ManagedRequestCharacteristic(QRRequestCharacteristic, dbus.service.Object):
            def __init__(
                self,
                bus,
                index: int,
                uuid: str,
                service: Service,
                qr_buffer: QRBuffer,
                data_characteristic: QRDataCharacteristic,
            ):
                QRRequestCharacteristic.__init__(
                    self,
                    bus,
                    index,
                    uuid,
                    service,
                    qr_buffer,
                    data_characteristic,
                )
                dbus.service.Object.__init__(self, bus, self.path)

            @dbus.service.method(DBUS_PROP_IFACE, in_signature="s", out_signature="a{sv}")
            def GetAll(self, interface):
                if interface != GATT_CHRC_IFACE:
                    raise InvalidArgsException()
                return self.get_properties()[GATT_CHRC_IFACE]

            @dbus.service.method(GATT_CHRC_IFACE, in_signature="aya{sv}", out_signature="")
            def WriteValue(self, value, _options):
                self.write_value(bytes(value))

        class ManagedService(Service, dbus.service.Object):
            def __init__(self, bus, index: int, settings: Settings, qr_buffer: QRBuffer):
                Service.__init__(self, bus, index, settings.service_uuid, True)
                dbus.service.Object.__init__(self, bus, self.path)
                self.data_characteristic = ManagedDataCharacteristic(
                    bus,
                    0,
                    settings.qr_data_char_uuid,
                    self,
                    qr_buffer,
                )
                self.request_characteristic = ManagedRequestCharacteristic(
                    bus,
                    1,
                    settings.qr_req_char_uuid,
                    self,
                    qr_buffer,
                    self.data_characteristic,
                )
                self.add_characteristic(self.data_characteristic)
                self.add_characteristic(self.request_characteristic)

            @dbus.service.method(DBUS_PROP_IFACE, in_signature="s", out_signature="a{sv}")
            def GetAll(self, interface):
                if interface != GATT_SERVICE_IFACE:
                    raise InvalidArgsException()
                return self.get_properties()[GATT_SERVICE_IFACE]

        class ManagedAdvertisement(Advertisement, dbus.service.Object):
            def __init__(self, bus, index: int, settings: Settings):
                Advertisement.__init__(self, bus, index, settings)
                dbus.service.Object.__init__(self, bus, self.path)

            @dbus.service.method(DBUS_PROP_IFACE, in_signature="s", out_signature="a{sv}")
            def GetAll(self, interface):
                if interface != LE_ADVERTISEMENT_IFACE:
                    raise InvalidArgsException()
                return self.get_properties()[LE_ADVERTISEMENT_IFACE]

            @dbus.service.method(LE_ADVERTISEMENT_IFACE, in_signature="", out_signature="")
            def Release(self):
                # BlueZ dropped our advertisement (e.g. bluetoothd restarted):
                # nobody can find the reader any more. Exit so systemd restarts
                # us and everything is registered again.
                server.advertising = False
                LOG.error("[BLE] Advertisement released por BlueZ: reiniciando")
                server.stop_reason = "advertisement released"
                loop.quit()

        app = ManagedApplication(bus, app_path)
        service = ManagedService(bus, 0, self._settings, self._buffer)
        app.add_service(service)
        self.request_characteristic = service.request_characteristic
        self.data_characteristic = service.data_characteristic
        ad = ManagedAdvertisement(bus, 0, self._settings)

        gatt_manager = dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, adapter_path), GATT_MANAGER_IFACE)
        ad_manager = dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, adapter_path), LE_ADVERTISING_MANAGER_IFACE)

        loop = GLib.MainLoop()

        reaper = SilentLinkReaper(self._settings.ble_silent_link_s)
        ticks = {"n": 0}

        def _reap_silent_links(now: float) -> None:
            import dbus

            try:
                connected = _connected_devices(bus, adapter_path)
            except dbus.exceptions.DBusException as exc:
                LOG.warning("[BLE] No se pudo listar las centrales conectadas: %s", exc)
                return
            self.note_connected(connected.values(), now)
            last_write = service.request_characteristic.last_write
            for path in reaper.check(connected, last_write, now):
                self.counts["reaped"] += 1
                LOG.warning("[BLE] Central %s sin actividad %ds: desconectando (enlace zombie)",
                            connected[path], reaper.silent_s)
                try:
                    dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, path), DEVICE_IFACE).Disconnect(
                        reply_handler=lambda: None,
                        error_handler=lambda e: LOG.warning("[BLE] Disconnect fallo: %s", e),
                    )
                except dbus.exceptions.DBusException as exc:
                    LOG.warning("[BLE] Disconnect fallo: %s", exc)

        def _tick_ack_timeout():
            self.last_tick = time.monotonic()
            sd_notify("WATCHDOG=1")
            ticks["n"] += 1
            if ticks["n"] % 4 == 0:          # every 2 s
                _reap_silent_links(self.last_tick)
            if self._buffer.rearm_if_timed_out():
                self.counts["ack_timeouts"] += 1
                LOG.info("[BLE] ACK timeout - QR rearmado para proximo request")
            if self._buffer.expire():
                self.counts["expired"] += 1
            return True

        def _on_bluez_owner_changed(name, old_owner, new_owner):
            if name == BLUEZ_SERVICE_NAME and old_owner and old_owner != new_owner:
                LOG.error("[BLE] bluetoothd se reinicio: saliendo para registrar todo de nuevo")
                self.stop_reason = "bluetoothd restarted"
                loop.quit()

        bus.add_signal_receiver(
            _on_bluez_owner_changed,
            signal_name="NameOwnerChanged",
            dbus_interface="org.freedesktop.DBus",
            bus_name="org.freedesktop.DBus",
            arg0=BLUEZ_SERVICE_NAME,
        )

        GLib.timeout_add(500, _tick_ack_timeout)

        def _on_app_registered():
            self.gatt_registered = True
            LOG.info("[BLE] GATT application registered")

        def _on_app_error(error):
            LOG.error("Failed to register GATT application: %s", error)
            self.stop_reason = f"GATT registration error: {error}"
            loop.quit()

        def _on_ad_registered():
            interval = (
                f"{ad.min_interval_ms}-{ad.max_interval_ms} ms" if ad.min_interval_ms else "default"
            )
            self.advertising = True
            LOG.info("[BLE] Advertising activo - nombre: %s (intervalo %s)",
                     self._settings.ble_device_name, interval)
            sd_notify("READY=1")

        def _on_ad_error(error):
            if ad.min_interval_ms:
                # Older BlueZ / no -E: retry with the default interval.
                LOG.warning("[BLE] Intervalo de advertising rechazado (%s); usando el default", error)
                ad.min_interval_ms = ad.max_interval_ms = 0
                ad_manager.RegisterAdvertisement(
                    ad.get_path(), {}, reply_handler=_on_ad_registered, error_handler=_on_ad_error
                )
                return
            LOG.error("Failed to register advertisement: %s", error)
            self.stop_reason = f"advertisement error: {error}"
            loop.quit()

        gatt_manager.RegisterApplication(app.get_path(), {}, reply_handler=_on_app_registered, error_handler=_on_app_error)
        ad_manager.RegisterAdvertisement(ad.get_path(), {}, reply_handler=_on_ad_registered, error_handler=_on_ad_error)

        LOG.info("[SYS] Esperando escaneo de QR...")
        loop.run()
        raise RuntimeError(f"BLE server stopped: {self.stop_reason or 'main loop exited'}")
