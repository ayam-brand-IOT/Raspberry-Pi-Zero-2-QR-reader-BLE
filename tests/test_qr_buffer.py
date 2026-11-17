from rspi_qr_ble.qr_buffer import NO_QR, QRBuffer


def test_request_without_qr_returns_no_qr():
    buffer = QRBuffer(ack_timeout_ms=1000)
    assert buffer.request_payload() == NO_QR


def test_ack_clears_only_after_send():
    buffer = QRBuffer(ack_timeout_ms=1000)
    buffer.store_scan("ABC")
    assert buffer.acknowledge() is False
    assert buffer.request_payload() == "ABC"
    assert buffer.acknowledge() is True
    assert buffer.current_value() == NO_QR


class FakeClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_stale_qr_is_withheld_until_seen_again():
    """Nov 17 14:20: T011 left the station unused; the next tote got its ID."""
    clock = FakeClock()
    buffer = QRBuffer(ack_timeout_ms=15000, fresh_ms=5000, ttl_ms=0, clock=clock)
    buffer.store_scan("T011")
    clock.now += 23 * 60
    assert buffer.request_payload() == NO_QR
    assert buffer.acknowledge() is False

    buffer.mark_seen("T011")
    assert buffer.request_payload() == "T011"


def test_new_tote_replaces_stale_one():
    clock = FakeClock()
    buffer = QRBuffer(ack_timeout_ms=15000, fresh_ms=5000, ttl_ms=0, clock=clock)
    buffer.store_scan("T011")
    clock.now += 600
    assert buffer.request_payload() == NO_QR
    buffer.store_scan("T014")
    assert buffer.request_payload() == "T014"


def test_continuous_sightings_keep_qr_fresh():
    clock = FakeClock()
    buffer = QRBuffer(ack_timeout_ms=15000, fresh_ms=5000, ttl_ms=0, clock=clock)
    buffer.store_scan("T014")
    for _ in range(60):
        clock.now += 1
        buffer.mark_seen("T014")
    assert buffer.request_payload() == "T014"


def test_sighting_of_other_code_does_not_refresh():
    clock = FakeClock()
    buffer = QRBuffer(ack_timeout_ms=15000, fresh_ms=5000, ttl_ms=0, clock=clock)
    buffer.store_scan("T011")
    clock.now += 10
    buffer.mark_seen("T099")
    assert buffer.request_payload() == NO_QR


def test_ttl_drops_unseen_qr():
    clock = FakeClock()
    buffer = QRBuffer(ack_timeout_ms=15000, fresh_ms=0, ttl_ms=180000, clock=clock)
    buffer.store_scan("T011")
    clock.now += 179
    assert buffer.expire() is False
    assert buffer.current_value() == "T011"
    clock.now += 2
    assert buffer.expire() is True
    assert buffer.request_payload() == NO_QR
    buffer.mark_seen("T011")  # cleared: a later sighting alone does not restore it
    assert buffer.request_payload() == NO_QR


def test_ttl_does_not_drop_qr_awaiting_ack():
    clock = FakeClock()
    buffer = QRBuffer(ack_timeout_ms=15000, fresh_ms=0, ttl_ms=1000, clock=clock)
    buffer.store_scan("T014")
    assert buffer.request_payload() == "T014"
    clock.now += 2
    assert buffer.expire() is False
    assert buffer.acknowledge() is True


def test_guards_off_keep_old_behaviour():
    clock = FakeClock()
    buffer = QRBuffer(ack_timeout_ms=15000, clock=clock)
    buffer.store_scan("T011")
    clock.now += 3600
    assert buffer.expire() is False
    assert buffer.request_payload() == "T011"
