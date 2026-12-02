"""The PING/PONG liveness probe and the advertising interval."""
from __future__ import annotations

import sys
import types

import pytest

from rspi_qr_ble.config import Settings
from rspi_qr_ble.qr_buffer import NO_QR, QRBuffer


@pytest.fixture(autouse=True)
def fake_dbus(monkeypatch):
    """Just enough of python-dbus for the characteristic objects (no BlueZ)."""
    mod = types.ModuleType("dbus")
    mod.Byte = int
    mod.Array = lambda items, signature=None: list(items)
    mod.String = str
    mod.UInt32 = int
    mod.Boolean = bool
    mod.ObjectPath = str
    monkeypatch.setitem(sys.modules, "dbus", mod)
    return mod


def make_link(buffer: QRBuffer):
    from rspi_qr_ble.ble_gatt_server import QRDataCharacteristic, QRRequestCharacteristic

    service = types.SimpleNamespace(path="/svc", get_path=lambda: "/svc")
    sent = []

    class Data(QRDataCharacteristic):
        def properties_changed(self, changed, invalidated):
            sent.append(bytes(changed["Value"]).decode())

    data = Data(None, 0, "uuid-data", service, buffer)
    data.start_notify()
    request = QRRequestCharacteristic(None, 1, "uuid-req", service, buffer, data)
    return request, sent


def test_ping_answers_pong_without_touching_the_buffer():
    buffer = QRBuffer(15000)
    buffer.store_scan("T001")
    request, sent = make_link(buffer)

    request.write_value(b"PING")

    assert sent == ["PONG"]
    # The QR is still there, unsent, for the next GET.
    request.write_value(b"GET")
    assert sent == ["PONG", "T001"]


def test_ping_with_empty_buffer_is_still_pong():
    request, sent = make_link(QRBuffer(15000))
    request.write_value(b"PING")
    request.write_value(b"GET")
    assert sent == ["PONG", NO_QR]


def test_ping_does_not_count_as_ack():
    buffer = QRBuffer(15000)
    buffer.store_scan("T002")
    request, sent = make_link(buffer)

    request.write_value(b"GET")
    request.write_value(b"PING")
    request.write_value(b"ACK")

    assert sent == ["T002", "PONG"]
    request.write_value(b"GET")
    assert sent[-1] == NO_QR


def test_advertisement_carries_fast_interval_by_default():
    from rspi_qr_ble.ble_gatt_server import LE_ADVERTISEMENT_IFACE, Advertisement

    props = Advertisement(None, 0, Settings()).get_properties()[LE_ADVERTISEMENT_IFACE]
    assert props["MinInterval"] == 100
    assert props["MaxInterval"] == 150


def test_advertisement_interval_can_be_turned_off():
    from rspi_qr_ble.ble_gatt_server import LE_ADVERTISEMENT_IFACE, Advertisement

    ad = Advertisement(None, 0, Settings())
    ad.min_interval_ms = ad.max_interval_ms = 0
    props = ad.get_properties()[LE_ADVERTISEMENT_IFACE]
    assert "MinInterval" not in props and "MaxInterval" not in props


def test_env_file_overrides_defaults(tmp_path, monkeypatch):
    import importlib

    env = tmp_path / "site.env"
    env.write_text("# inbound\nQR_FRESH_MS=0\nADV_MIN_INTERVAL_MS = 200\n")
    monkeypatch.setenv("RSPI_QR_BLE_ENV", str(env))
    monkeypatch.delenv("QR_FRESH_MS", raising=False)
    monkeypatch.delenv("ADV_MIN_INTERVAL_MS", raising=False)
    import rspi_qr_ble.config as config

    try:
        settings = importlib.reload(config).Settings()
        assert settings.qr_fresh_ms == 0
        assert settings.adv_min_interval_ms == 200
    finally:
        monkeypatch.delenv("QR_FRESH_MS", raising=False)
        monkeypatch.delenv("ADV_MIN_INTERVAL_MS", raising=False)
        monkeypatch.delenv("RSPI_QR_BLE_ENV", raising=False)
        importlib.reload(config)


def test_reaper_drops_a_central_that_never_writes():
    from rspi_qr_ble.ble_gatt_server import SilentLinkReaper

    reaper = SilentLinkReaper(20)
    dev = {"/dev/a": "AA"}
    assert reaper.check(dev, last_write=0.0, now=100.0) == []      # first seen
    assert reaper.check(dev, last_write=0.0, now=119.0) == []
    assert reaper.check(dev, last_write=0.0, now=121.0) == ["/dev/a"]
    # just dropped: not again right away
    assert reaper.check(dev, last_write=0.0, now=125.0) == []


def test_reaper_keeps_a_central_that_pings():
    from rspi_qr_ble.ble_gatt_server import SilentLinkReaper

    reaper = SilentLinkReaper(20)
    dev = {"/dev/a": "AA"}
    for t in range(100, 300, 5):
        assert reaper.check(dev, last_write=float(t), now=float(t) + 1) == []


def test_reaper_forgets_disconnected_and_can_be_off():
    from rspi_qr_ble.ble_gatt_server import SilentLinkReaper

    reaper = SilentLinkReaper(20)
    reaper.check({"/dev/a": "AA"}, last_write=0.0, now=100.0)
    reaper.check({}, last_write=0.0, now=110.0)                     # gone
    assert reaper.check({"/dev/a": "AA"}, last_write=0.0, now=125.0) == []  # timer restarted
    assert SilentLinkReaper(0).check({"/dev/a": "AA"}, last_write=0.0, now=1e6) == []
