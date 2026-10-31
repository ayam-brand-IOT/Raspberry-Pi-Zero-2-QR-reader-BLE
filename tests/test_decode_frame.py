"""
Guards against the OpenCV failure seen on the plant Pi: detectAndDecodeMulti
raising an internal kmeans assertion on real IMX296 frames. One bad frame must
never take the scanner down.
"""
from __future__ import annotations

import pytest

cv2 = pytest.importorskip("cv2", reason="OpenCV is required for the decode guard")

from rspi_qr_ble.camera_scanner import CameraScanner


class FakeDetector:
    def __init__(self, multi=None, single=None):
        self._multi, self._single = multi, single
        self.multi_calls = self.single_calls = 0

    def detectAndDecodeMulti(self, frame):
        self.multi_calls += 1
        if isinstance(self._multi, Exception):
            raise self._multi
        return self._multi

    def detectAndDecode(self, frame):
        self.single_calls += 1
        if isinstance(self._single, Exception):
            raise self._single
        return self._single


def test_single_pass_is_the_default():
    """The expensive multi pass must not run unless it was asked for."""
    d = FakeDetector(single=("TOTE001", None, None))
    assert CameraScanner._decode_frame(d, object()) == "TOTE001"
    assert d.multi_calls == 0
    assert d.single_calls == 1


def test_multi_crash_falls_back_to_the_single_pass():
    d = FakeDetector(multi=cv2.error("kmeans assertion"), single=("TOTE001", None, None))
    assert CameraScanner._decode_frame(d, object(), multi=True) == "TOTE001"
    assert d.single_calls == 1


def test_a_crash_in_both_passes_yields_no_code():
    d = FakeDetector(multi=cv2.error("boom"), single=cv2.error("boom"))
    assert CameraScanner._decode_frame(d, object(), multi=True) is None


def test_multi_result_wins_when_it_works():
    d = FakeDetector(multi=(True, ["", "TOTE042"], None, None))
    assert CameraScanner._decode_frame(d, object(), multi=True) == "TOTE042"
    assert d.single_calls == 0


def test_blank_decode_is_none():
    assert CameraScanner._decode_frame(FakeDetector(single=("   ", None, None)), object()) is None


# ── selección de decodificador ───────────────────────────────────────────────

from rspi_qr_ble.camera_scanner import (  # noqa: E402
    DecoderUnavailableError,
    _OpenCVDecoder,
    make_decoder,
)


def test_opencv_can_be_requested_explicitly():
    assert isinstance(make_decoder("opencv"), _OpenCVDecoder)


def test_unknown_backend_is_rejected():
    with pytest.raises(DecoderUnavailableError, match="expected auto, zbar or opencv"):
        make_decoder("quirc")


def test_auto_falls_back_to_opencv_without_pyzbar(monkeypatch):
    """A Pi missing libzbar must still scan, just slower."""
    import builtins

    real_import = builtins.__import__

    def no_pyzbar(name, *args, **kwargs):
        if name.startswith("pyzbar"):
            raise ImportError("no pyzbar")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_pyzbar)
    assert isinstance(make_decoder("auto"), _OpenCVDecoder)


def test_naming_zbar_explicitly_fails_loudly_when_missing(monkeypatch):
    """A site that chose zbar should find out at boot, not run 3x slower."""
    import builtins

    real_import = builtins.__import__

    def no_pyzbar(name, *args, **kwargs):
        if name.startswith("pyzbar"):
            raise ImportError("no pyzbar")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_pyzbar)
    with pytest.raises(DecoderUnavailableError, match="apt install libzbar0"):
        make_decoder("zbar")
