# Graph Report - /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE  (2026-11-17)

## Corpus Check
- 15 files · ~25,068 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 210 nodes · 511 edges · 9 communities detected
- Extraction: 57% EXTRACTED · 43% INFERRED · 0% AMBIGUOUS · INFERRED: 219 edges (avg confidence: 0.65)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- [[_COMMUNITY_Community 0|Community 0]]
- [[_COMMUNITY_Community 1|Community 1]]
- [[_COMMUNITY_Community 2|Community 2]]
- [[_COMMUNITY_Community 3|Community 3]]
- [[_COMMUNITY_Community 4|Community 4]]
- [[_COMMUNITY_Community 5|Community 5]]
- [[_COMMUNITY_Community 6|Community 6]]
- [[_COMMUNITY_Community 7|Community 7]]
- [[_COMMUNITY_Community 8|Community 8]]

## God Nodes (most connected - your core abstractions)
1. `Settings` - 41 edges
2. `QRBuffer` - 37 edges
3. `PolarityPlanner` - 35 edges
4. `DecodePipeline` - 31 edges
5. `ScanGate` - 26 edges
6. `main()` - 17 edges
7. `CameraScanner` - 15 edges
8. `QRDataCharacteristic` - 12 edges
9. `FakeClock` - 11 edges
10. `FakeDetector` - 11 edges

## Surprising Connections (you probably didn't know these)
- `_LocatingDecoder` --uses--> `DecodePipeline`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py
- `_LocatingDecoder` --uses--> `PolarityPlanner`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py
- `_LocatingDecoder` --uses--> `Settings`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/config.py
- `Meter` --uses--> `DecodePipeline`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py
- `Meter` --uses--> `PolarityPlanner`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py

## Communities

### Community 0 - "Community 0"
Cohesion: 0.07
Nodes (15): main(), Advertisement, Application, BLEServer, Characteristic, FailedException, _find_adapter(), InvalidArgsException (+7 more)

### Community 1 - "Community 1"
Cohesion: 0.08
Nodes (14): CameraUnavailableError, _OpenCVCapture, _Picamera2Capture, FrameStore, _LocatingDecoder, main(), Meter, MjpegHandler (+6 more)

### Community 2 - "Community 2"
Cohesion: 0.16
Nodes (23): DecodePipeline, PolarityPlanner, drain(), FakeDecoder, invert(), White-on-black labels and parallel decoding.  Found in Malaysia: an inverted tot, Frame 'a' is slow and 'b' fast; 'a' must still be reported first., OpenCV's detector is not thread-safe: never share one across workers. (+15 more)

### Community 3 - "Community 3"
Cohesion: 0.19
Nodes (15): QRBuffer, Drops the buffered QR if its TTL ran out. Returns True when it did., Holds the last QR the camera read until the ESP32 confirms it with ACK.      Two, Called on every decoded frame: refreshes the buffered code's sighting time., FakeClock, Nov 17 14:20: T011 left the station unused; the next tote got its ID., test_ack_clears_only_after_send(), test_continuous_sightings_keep_qr_fresh() (+7 more)

### Community 4 - "Community 4"
Cohesion: 0.15
Nodes (20): CameraScanner, _decode_frame(), DecoderUnavailableError, _invert(), make_decoder(), _OpenCVDecoder, FakeDetector, Guards against the OpenCV failure seen on the plant Pi: detectAndDecodeMulti rai (+12 more)

### Community 5 - "Community 5"
Cohesion: 0.13
Nodes (16): True when the next frame should be decoded inverted., Decodes frames on several threads and hands results back in capture order., Queues a frame and returns, oldest first, every result that is ready.         Bl, Keeps trying. A camera that is unplugged, still enumerating at boot, or, Keeps trying. A camera that is unplugged, still enumerating at boot, or, Returns `decode(frame) -> code | None`.      "auto" prefers zbar and quietly fal, Decodes at most one symbol per frame.          The multi-symbol pass is opt-in b, Decodes at most one symbol per frame.          The multi-symbol pass is opt-in b (+8 more)

### Community 6 - "Community 6"
Cohesion: 0.27
Nodes (3): QRDataCharacteristic, _to_dbus_bytes(), main()

### Community 7 - "Community 7"
Cohesion: 1.0
Nodes (1): QR camera reader over BLE for Raspberry Pi Zero 2.

### Community 8 - "Community 8"
Cohesion: 1.0
Nodes (0): 

## Knowledge Gaps
- **5 isolated node(s):** `Holds the last QR the camera read until the ESP32 confirms it with ACK.      Two`, `Called on every decoded frame: refreshes the buffered code's sighting time.`, `Drops the buffered QR if its TTL ran out. Returns True when it did.`, `Emit a QR value only on a new sighting edge.      A camera can decode the same Q`, `QR camera reader over BLE for Raspberry Pi Zero 2.`
  These have ≤1 connection - possible missing edges or undocumented components.
- **Thin community `Community 7`** (2 nodes): `QR camera reader over BLE for Raspberry Pi Zero 2.`, `__init__.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 8`** (1 nodes): `conftest.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Settings` connect `Community 5` to `Community 0`, `Community 1`, `Community 2`, `Community 4`, `Community 6`?**
  _High betweenness centrality (0.459) - this node is a cross-community bridge._
- **Why does `QRBuffer` connect `Community 3` to `Community 0`, `Community 6`?**
  _High betweenness centrality (0.258) - this node is a cross-community bridge._
- **Why does `PolarityPlanner` connect `Community 2` to `Community 1`, `Community 4`, `Community 5`?**
  _High betweenness centrality (0.161) - this node is a cross-community bridge._
- **Are the 40 inferred relationships involving `Settings` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`Settings` has 40 INFERRED edges - model-reasoned connections that need verification._
- **Are the 23 inferred relationships involving `QRBuffer` (e.g. with `FakeClock` and `Nov 17 14:20: T011 left the station unused; the next tote got its ID.`) actually correct?**
  _`QRBuffer` has 23 INFERRED edges - model-reasoned connections that need verification._
- **Are the 29 inferred relationships involving `PolarityPlanner` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`PolarityPlanner` has 29 INFERRED edges - model-reasoned connections that need verification._
- **Are the 24 inferred relationships involving `DecodePipeline` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`DecodePipeline` has 24 INFERRED edges - model-reasoned connections that need verification._