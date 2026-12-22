from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Callable, Deque, List, Optional, Sequence, Tuple

from .config import Settings
from .scan_gate import ScanGate


LOG = logging.getLogger(__name__)


class CameraUnavailableError(RuntimeError):
    pass


class DecoderUnavailableError(RuntimeError):
    pass


def make_decoder(preference: str, detect_multi: bool = False) -> Callable[[object], Optional[str]]:
    """
    Returns `decode(frame) -> code | None`.

    "auto" prefers zbar and quietly falls back to OpenCV; naming a backend
    explicitly makes a missing one an error, so a site that decided on zbar
    finds out at boot instead of silently running 3x slower.
    """
    preference = (preference or "auto").lower()

    if preference in ("auto", "zbar"):
        try:
            return _ZbarDecoder()
        except ImportError as exc:
            if preference == "zbar":
                raise DecoderUnavailableError(
                    "pyzbar is not installed. Run `apt install libzbar0` and "
                    "`pip install pyzbar`, or set QR_DECODER=opencv."
                ) from exc
            LOG.info("pyzbar not available, using the OpenCV decoder")

    elif preference != "opencv":
        raise DecoderUnavailableError(
            f"Unknown QR_DECODER {preference!r}: expected auto, zbar or opencv"
        )

    return _OpenCVDecoder(detect_multi)


class _ZbarDecoder:
    """zbar, fed a grayscale frame — measured 56 ms vs 73 ms on colour."""

    def __init__(self) -> None:
        from pyzbar import pyzbar   # raises ImportError when absent

        self._pyzbar = pyzbar
        self._symbols = [pyzbar.ZBarSymbol.QRCODE]
        LOG.info("QR decoder: zbar")

    def __call__(self, frame) -> Optional[str]:
        # The picamera2 capture already hands over the Y plane; only the
        # OpenCV (USB) capture still delivers BGR, so only it needs cv2.
        if frame.ndim == 2:
            gray = frame
        else:
            import cv2

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        for result in self._pyzbar.decode(gray, symbols=self._symbols):
            text = result.data.decode("utf-8", errors="replace").strip()
            if text:
                return text
        return None


class _OpenCVDecoder:
    def __init__(self, detect_multi: bool) -> None:
        import cv2

        self._detector = cv2.QRCodeDetector()
        self._multi = detect_multi
        LOG.info("QR decoder: OpenCV (multi=%s)", detect_multi)

    def __call__(self, frame) -> Optional[str]:
        return CameraScanner._decode_frame(self._detector, frame, self._multi)


def _invert(frame):
    # numpy instead of cv2.bitwise_not: same result on uint8 frames, and it
    # keeps OpenCV out of the picamera2 + zbar path entirely.
    import numpy

    return numpy.invert(frame)


class PolarityPlanner:
    """
    Decides which polarity each frame is decoded in, so white-on-black labels
    read too without decoding any frame twice.

    With nothing locked the polarity alternates frame by frame; a hit locks
    the polarity that read, and a miss in the locked polarity releases it.
    The decision is taken when a frame is submitted and corrected when its
    result comes back, because with several frames in flight the next one is
    planned before the previous one has been read.
    """

    def __init__(self, enabled: bool = True) -> None:
        self._enabled = enabled
        self._locked: Optional[bool] = None
        self._next = False

    def plan(self) -> bool:
        """True when the next frame should be decoded inverted."""
        if not self._enabled:
            return False
        if self._locked is not None:
            return self._locked
        inverted, self._next = self._next, not self._next
        return inverted

    def report(self, inverted: bool, hit: bool) -> None:
        if hit:
            self._locked = inverted
        elif self._locked == inverted:
            self._locked = None


class DecodePipeline:
    """
    Decodes frames on several threads and hands results back in capture order.

    zbar runs in C through ctypes and releases the GIL, so on the Pi Zero 2 W
    two workers double throughput: 14.9 fps on one thread, 30 fps (the
    camera's own rate) on two. Results are released oldest-first so ScanGate
    sees the same sequence a single thread would have produced.

    Each worker gets its own decoder: OpenCV's QRCodeDetector is not
    thread-safe, and building them all up front keeps a missing decoder a
    boot-time error.
    """

    def __init__(self, decoders: Sequence[Callable[[object], Optional[str]]],
                 planner: PolarityPlanner,
                 invert: Callable[[object], object] = _invert) -> None:
        self._workers = len(decoders)
        self._idle: "queue.SimpleQueue[Callable[[object], Optional[str]]]" = queue.SimpleQueue()
        for decode in decoders:
            self._idle.put(decode)
        self._planner = planner
        self._invert = invert
        self._pool = ThreadPoolExecutor(self._workers, thread_name_prefix="qr-decode")
        self._inflight: Deque[Tuple[bool, "Future[Optional[str]]"]] = deque()

    def _decode(self, frame, inverted: bool) -> Optional[str]:
        decode = self._idle.get()
        try:
            return decode(self._invert(frame) if inverted else frame)
        finally:
            self._idle.put(decode)

    def feed(self, frame) -> List[Optional[str]]:
        """
        Queues a frame and returns, oldest first, every result that is ready.
        Blocks only when more frames are waiting than there are workers.
        """
        inverted = self._planner.plan()
        self._inflight.append((inverted, self._pool.submit(self._decode, frame, inverted)))

        results: List[Optional[str]] = []
        while self._inflight and (len(self._inflight) > self._workers
                                  or self._inflight[0][1].done()):
            was_inverted, future = self._inflight.popleft()
            code = future.result()
            self._planner.report(was_inverted, code is not None)
            results.append(code)
        return results

    def close(self) -> None:
        self._inflight.clear()
        self._pool.shutdown(wait=True, cancel_futures=True)


class CameraScanner:
    def __init__(
        self,
        settings: Settings,
        on_scan: Callable[[str], None],
        on_seen: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._settings = settings
        self._on_scan = on_scan
        #  Every decoded frame, not only new sightings: the buffer uses it to
        #  know whether the code is still in view when the ESP32 asks.
        self._on_seen = on_seen
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._gate = ScanGate(settings.qr_disappear_reset_ms)
        #  For the health report (status.py). Times are time.monotonic(), 0 = never.
        self.camera_up = False
        self.frames = 0
        self.last_frame_at = 0.0
        self.decoded_frames = 0
        self.last_seen_qr = ""
        self.last_seen_at = 0.0
        self.scans = 0
        self.camera_errors = 0
        self.last_error = ""

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="camera-scanner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            # Generous: the thread may be inside a blocking VideoCapture open,
            # which takes ~5 s on a Pi 3 with no camera attached.
            self._thread.join(timeout=8.0)
            self._thread = None

    RETRY_MIN_S = 2.0
    RETRY_MAX_S = 30.0
    STABLE_S = 30.0

    def _run(self) -> None:
        """
        Keeps trying. A camera that is unplugged, still enumerating at boot, or
        briefly wedged used to kill this thread for good, leaving a service
        that looks healthy and scans nothing until somebody restarts it.
        """
        backoff = self.RETRY_MIN_S

        while not self._stop_event.is_set():
            started = time.monotonic()
            try:
                self._run_camera_loop()
            except Exception as exc:  # pragma: no cover - runtime hardware path
                self.camera_errors += 1
                self.last_error = str(exc)[:200]
                LOG.warning("Camera unavailable: %s", exc)
            finally:
                self.camera_up = False

            if self._stop_event.is_set():
                break

            # A loop that ran a while had a working camera; treat the next
            # failure as a fresh one rather than staying at a 30 s retry.
            if time.monotonic() - started >= self.STABLE_S:
                backoff = self.RETRY_MIN_S

            LOG.info("Retrying the camera in %.0fs", backoff)
            if self._stop_event.wait(backoff):
                break
            backoff = min(backoff * 2, self.RETRY_MAX_S)

    def _run_camera_loop(self) -> None:  # pragma: no cover - runtime hardware path
        workers = max(1, self._settings.decode_workers)
        pipeline = DecodePipeline(
            [make_decoder(self._settings.qr_decoder, self._settings.qr_detect_multi)
             for _ in range(workers)],
            PolarityPlanner(self._settings.qr_try_inverted),
        )
        capture = self._open_capture()
        sleep_s = self._settings.scan_interval_ms / 1000.0

        LOG.info("Camera scanner started (%d decode worker%s)",
                 workers, "" if workers == 1 else "s")

        self.camera_up = True
        try:
            while not self._stop_event.is_set():
                # capture.read() blocks until the camera's next frame, so the
                # loop paces itself; no sleep is needed to stay off the CPU.
                frame = capture.read()
                self.frames += 1
                self.last_frame_at = time.monotonic()
                for decoded in pipeline.feed(frame):
                    if decoded:
                        self.decoded_frames += 1
                        self.last_seen_qr = decoded
                        self.last_seen_at = time.monotonic()
                        if self._on_seen is not None:
                            self._on_seen(decoded)
                    emitted = self._gate.observe(decoded)
                    if emitted:
                        self.scans += 1
                        LOG.info("QR detected: %s", emitted)
                        self._on_scan(emitted)
                if sleep_s:
                    time.sleep(sleep_s)
        finally:
            pipeline.close()
            capture.close()
            LOG.info("Camera scanner stopped")

    def _open_capture(self):  # pragma: no cover - runtime hardware path
        if self._settings.camera_backend == "picamera2":
            return _Picamera2Capture(self._settings)
        return _OpenCVCapture(self._settings)

    @staticmethod
    def _decode_frame(detector, frame, multi: bool = False) -> Optional[str]:
        """
        Decodes at most one symbol per frame.

        The multi-symbol pass is opt-in because it is the expensive one and it
        buys nothing here: on a Pi 3 at 640x480 it costs 165 ms on an empty
        frame against 92 ms for the single-symbol pass, and a door sees one
        tote label at a time. Running both — which is what this used to do —
        paid 258 ms for every empty frame, and the belt is empty most of the
        time.
        """
        import cv2

        text = ""

        if multi and hasattr(detector, "detectAndDecodeMulti"):
            try:
                ok, decoded_list, _points, _straight = detector.detectAndDecodeMulti(frame)
            except cv2.error as exc:
                # OpenCV 4.10 throws an internal kmeans assertion on some real
                # camera frames. Observed on the plant Pi with an IMX296. Fall
                # through to the single-symbol pass rather than take the
                # scanner down over one bad frame.
                LOG.debug("detectAndDecodeMulti failed on this frame: %s", exc)
            else:
                if ok:
                    for candidate in decoded_list:
                        if candidate:
                            text = candidate
                            break

        if not text:
            try:
                text, _points, _straight = detector.detectAndDecode(frame)
            except cv2.error as exc:
                LOG.debug("detectAndDecode failed on this frame: %s", exc)
                return None

        return text.strip() or None


class _Picamera2Capture:
    def __init__(self, settings: Settings) -> None:  # pragma: no cover - runtime hardware path
        try:
            from picamera2 import Picamera2
        except ImportError as exc:
            raise CameraUnavailableError(
                "Picamera2 is not installed. Install python3-picamera2 or switch CAMERA_BACKEND=opencv."
            ) from exc

        # YUV420 rather than RGB888: the Y plane IS the grayscale image the
        # decoder wants, so the two colour conversions per frame disappear.
        self._width, self._height = settings.camera_width, settings.camera_height
        self._picam = Picamera2()
        config = self._picam.create_video_configuration(
            main={"size": (self._width, self._height), "format": "YUV420"}
        )
        self._picam.configure(config)
        self._picam.start()
        time.sleep(0.5)

    def read(self):  # pragma: no cover - runtime hardware path
        # The array stacks Y over U and V; the stride may pad the width.
        return self._picam.capture_array()[:self._height, :self._width]

    def close(self) -> None:  # pragma: no cover - runtime hardware path
        # stop() halts the stream but keeps the device acquired: without the
        # close() the next Picamera2() dies with "Failed to acquire camera:
        # Device or resource busy". Harmless when the capture is opened once
        # for the life of the process — fatal with a retry loop, because every
        # retry after the first failure would be locked out for good.
        try:
            self._picam.stop()
        finally:
            self._picam.close()


class _OpenCVCapture:
    def __init__(self, settings: Settings) -> None:  # pragma: no cover - runtime hardware path
        import cv2

        self._cap = cv2.VideoCapture(settings.camera_index)
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.camera_width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.camera_height)
        if not self._cap.isOpened():
            raise CameraUnavailableError(f"Could not open camera index {settings.camera_index}")

    def read(self):  # pragma: no cover - runtime hardware path
        ok, frame = self._cap.read()
        if not ok:
            raise CameraUnavailableError("Failed to read frame from OpenCV capture")
        return frame

    def close(self) -> None:  # pragma: no cover - runtime hardware path
        self._cap.release()
