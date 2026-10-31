"""
White-on-black labels and parallel decoding.

Found in Malaysia: an inverted tote label was invisible to both decoders
while the same code printed black-on-white read instantly, and the scanner
crawled at 8.8 fps on the Pi Zero 2 W. PolarityPlanner reads either polarity
without decoding a frame twice; DecodePipeline spreads frames over several
threads but must hand results back in capture order, or ScanGate would see
a label flicker that never happened.
"""
from __future__ import annotations

import threading
import time

from rspi_qr_ble.camera_scanner import DecodePipeline, PolarityPlanner


def invert(frame: str) -> str:
    return "inv:" + frame


# ── PolarityPlanner ──────────────────────────────────────────────────────────

def run_sequential(planner: PolarityPlanner, readable: str, frames: int):
    """One frame at a time, as with a single worker."""
    results = []
    for _ in range(frames):
        inverted = planner.plan()
        hit = (invert("f") if inverted else "f") == readable
        planner.report(inverted, hit)
        results.append(hit)
    return results


def test_normal_label_reads_on_the_first_frame():
    assert run_sequential(PolarityPlanner(), "f", 3) == [True, True, True]


def test_inverted_label_locks_after_one_frame():
    assert run_sequential(PolarityPlanner(), "inv:f", 5) == [False, True, True, True, True]


def test_empty_frames_alternate_polarity():
    planner = PolarityPlanner()
    plans = []
    for _ in range(4):
        plans.append(planner.plan())
        planner.report(plans[-1], hit=False)
    assert plans == [False, True, False, True]


def test_a_miss_in_the_locked_polarity_releases_it():
    """Label gone: go back to looking for either polarity."""
    planner = PolarityPlanner()
    planner.report(True, hit=True)
    assert planner.plan() is True
    planner.report(True, hit=False)
    assert {planner.plan(), planner.plan()} == {False, True}


def test_disabled_planner_never_inverts():
    planner = PolarityPlanner(enabled=False)
    planner.report(True, hit=False)
    assert [planner.plan() for _ in range(4)] == [False] * 4


# ── DecodePipeline ───────────────────────────────────────────────────────────

class FakeDecoder:
    """Reads one kind of frame; can be made slow for a given frame."""

    def __init__(self, readable="f", delays=None):
        self.readable = readable
        self.delays = delays or {}
        self.calls = 0
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def __call__(self, frame):
        with self._lock:
            self.calls += 1
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            time.sleep(self.delays.get(frame.split(":")[-1], 0.01))
            return "T003" if frame == self.readable else None
        finally:
            with self._lock:
                self.active -= 1


def drain(pipeline, frames):
    results = []
    for frame in frames:
        results.extend(pipeline.feed(frame))
    # Flush whatever is still in flight, the way more frames would.
    while len(results) < len(frames):
        results.extend(pipeline.feed("empty"))
    pipeline.close()
    return results[:len(frames)]


def test_results_come_back_in_capture_order():
    """Frame 'a' is slow and 'b' fast; 'a' must still be reported first."""
    shared = FakeDecoder(readable="a", delays={"a": 0.15, "b": 0.0})
    pipeline = DecodePipeline([shared, shared], PolarityPlanner(enabled=False), invert)

    assert drain(pipeline, ["a", "b"]) == ["T003", None]


def test_workers_decode_in_parallel():
    decoders = [FakeDecoder(delays={"f": 0.1}), FakeDecoder(delays={"f": 0.1})]
    pipeline = DecodePipeline(decoders, PolarityPlanner(enabled=False), invert)

    started = time.monotonic()
    drain(pipeline, ["f"] * 6)
    elapsed = time.monotonic() - started

    assert elapsed < 0.5, f"6 × 100 ms on 2 workers took {elapsed:.2f}s"


def test_each_decoder_serves_one_frame_at_a_time():
    """OpenCV's detector is not thread-safe: never share one across workers."""
    decoders = [FakeDecoder(delays={"f": 0.05}) for _ in range(2)]
    pipeline = DecodePipeline(decoders, PolarityPlanner(enabled=False), invert)

    drain(pipeline, ["f"] * 8)

    assert all(d.max_active == 1 for d in decoders)
    assert sum(d.calls for d in decoders) >= 8


def test_no_frame_is_decoded_twice():
    """Inversion replaces a decode, never adds one: empty frames stay cheap."""
    seen = []
    pipeline = DecodePipeline([lambda frame: seen.append(frame)],
                              PolarityPlanner(), invert)

    results = []
    for i in range(6):
        results.extend(pipeline.feed(f"f{i}"))
    pipeline.close()

    frame_ids = [frame.split(":")[-1] for frame in seen]
    assert len(frame_ids) == len(set(frame_ids)) >= len(results)
    assert any(frame.startswith("inv:") for frame in seen)


def test_inverted_label_reads_through_the_pipeline():
    decoders = [FakeDecoder(readable="inv:f") for _ in range(2)]
    pipeline = DecodePipeline(decoders, PolarityPlanner(), invert)

    results = drain(pipeline, ["f"] * 6)

    assert results.count("T003") >= 4
