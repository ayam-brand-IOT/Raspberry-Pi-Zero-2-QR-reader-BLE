# Graph Report - /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE  (2026-10-29)

## Corpus Check
- 15 files · ~6,948 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 189 nodes · 441 edges · 9 communities detected
- Extraction: 59% EXTRACTED · 41% INFERRED · 0% AMBIGUOUS · INFERRED: 182 edges (avg confidence: 0.63)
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
1. `Settings` - 39 edges
2. `PolarityPlanner` - 35 edges
3. `DecodePipeline` - 31 edges
4. `ScanGate` - 24 edges
5. `QRBuffer` - 22 edges
6. `main()` - 17 edges
7. `CameraScanner` - 15 edges
8. `QRDataCharacteristic` - 12 edges
9. `FakeDetector` - 11 edges
10. `Renderer` - 10 edges

## Surprising Connections (you probably didn't know these)
- `Decodes at most one symbol per frame.          The multi-symbol pass is opt-in b` --uses--> `Settings`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/config.py
- `_LocatingDecoder` --uses--> `DecodePipeline`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py
- `_LocatingDecoder` --uses--> `PolarityPlanner`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py
- `Meter` --uses--> `DecodePipeline`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py
- `Meter` --uses--> `PolarityPlanner`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/camera_scanner.py

## Communities

### Community 0 - "Community 0"
Cohesion: 0.08
Nodes (16): BLEServer, Characteristic, FailedException, InvalidArgsException, NotSupportedException, QRDataCharacteristic, QRRequestCharacteristic, QRService (+8 more)

### Community 1 - "Community 1"
Cohesion: 0.14
Nodes (25): DecodePipeline, PolarityPlanner, Decodes frames on several threads and hands results back in capture order., Queues a frame and returns, oldest first, every result that is ready.         Bl, drain(), FakeDecoder, invert(), White-on-black labels and parallel decoding.  Found in Malaysia: an inverted tot (+17 more)

### Community 2 - "Community 2"
Cohesion: 0.13
Nodes (13): _OpenCVCapture, Settings, FrameStore, _LocatingDecoder, main(), Meter, MjpegHandler, Dibuja y comprime en su propio hilo el cuadro mas reciente. Si se atrasa,     lo (+5 more)

### Community 3 - "Community 3"
Cohesion: 0.1
Nodes (7): main(), CameraScanner, CameraUnavailableError, _invert(), _OpenCVDecoder, _Picamera2Capture, Keeps trying. A camera that is unplugged, still enumerating at boot, or

### Community 4 - "Community 4"
Cohesion: 0.14
Nodes (20): _find_adapter(), _decode_frame(), DecoderUnavailableError, make_decoder(), Returns `decode(frame) -> code | None`.      "auto" prefers zbar and quietly fal, RuntimeError, FakeDetector, Guards against the OpenCV failure seen on the plant Pi: detectAndDecodeMulti rai (+12 more)

### Community 5 - "Community 5"
Cohesion: 0.17
Nodes (9): True when the next frame should be decoded inverted., Decodes at most one symbol per frame.          The multi-symbol pass is opt-in b, zbar, fed a grayscale frame — measured 56 ms vs 73 ms on colour., Decides which polarity each frame is decoded in, so white-on-black labels     re, _ZbarDecoder, Emit a QR value only on a new sighting edge.      A camera can decode the same Q, ScanGate, test_different_code_emits_immediately() (+1 more)

### Community 6 - "Community 6"
Cohesion: 0.22
Nodes (2): Advertisement, Application

### Community 7 - "Community 7"
Cohesion: 1.0
Nodes (1): QR camera reader over BLE for Raspberry Pi Zero 2.

### Community 8 - "Community 8"
Cohesion: 1.0
Nodes (0): 

## Knowledge Gaps
- **2 isolated node(s):** `Emit a QR value only on a new sighting edge.      A camera can decode the same Q`, `QR camera reader over BLE for Raspberry Pi Zero 2.`
  These have ≤1 connection - possible missing edges or undocumented components.
- **Thin community `Community 7`** (2 nodes): `QR camera reader over BLE for Raspberry Pi Zero 2.`, `__init__.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 8`** (1 nodes): `conftest.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Settings` connect `Community 2` to `Community 0`, `Community 1`, `Community 3`, `Community 4`, `Community 5`, `Community 6`?**
  _High betweenness centrality (0.460) - this node is a cross-community bridge._
- **Why does `PolarityPlanner` connect `Community 1` to `Community 2`, `Community 3`, `Community 5`?**
  _High betweenness centrality (0.178) - this node is a cross-community bridge._
- **Why does `DecodePipeline` connect `Community 1` to `Community 2`, `Community 3`, `Community 5`?**
  _High betweenness centrality (0.131) - this node is a cross-community bridge._
- **Are the 38 inferred relationships involving `Settings` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`Settings` has 38 INFERRED edges - model-reasoned connections that need verification._
- **Are the 29 inferred relationships involving `PolarityPlanner` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`PolarityPlanner` has 29 INFERRED edges - model-reasoned connections that need verification._
- **Are the 24 inferred relationships involving `DecodePipeline` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`DecodePipeline` has 24 INFERRED edges - model-reasoned connections that need verification._
- **Are the 20 inferred relationships involving `ScanGate` (e.g. with `CameraUnavailableError` and `DecoderUnavailableError`) actually correct?**
  _`ScanGate` has 20 INFERRED edges - model-reasoned connections that need verification._