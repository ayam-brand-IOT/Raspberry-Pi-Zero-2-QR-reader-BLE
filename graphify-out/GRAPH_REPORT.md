# Graph Report - /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE  (2026-12-21)

## Corpus Check
- 22 files · ~34,827 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 335 nodes · 810 edges · 11 communities detected
- Extraction: 59% EXTRACTED · 41% INFERRED · 0% AMBIGUOUS · INFERRED: 329 edges (avg confidence: 0.66)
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
- [[_COMMUNITY_Community 9|Community 9]]
- [[_COMMUNITY_Community 10|Community 10]]

## God Nodes (most connected - your core abstractions)
1. `Settings` - 63 edges
2. `QRBuffer` - 52 edges
3. `PolarityPlanner` - 35 edges
4. `ScanGate` - 32 edges
5. `DecodePipeline` - 31 edges
6. `main()` - 17 edges
7. `collect()` - 16 edges
8. `CameraScanner` - 16 edges
9. `QRDataCharacteristic` - 14 edges
10. `healthy_sample()` - 13 edges

## Surprising Connections (you probably didn't know these)
- `test_env_file_overrides_defaults()` --calls--> `Settings`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tests/test_ble_link.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/config.py
- `_LocatingDecoder` --uses--> `Settings`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/config.py
- `Meter` --uses--> `Settings`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/config.py
- `FrameStore` --uses--> `Settings`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/config.py
- `MjpegHandler` --uses--> `Settings`  [INFERRED]
  /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/tools/qr_debug_live.py → /Users/elw/Documents/Programacion/Fish_proyect/Projects/Tote/Rspi_QR_BLE/src/rspi_qr_ble/config.py

## Communities

### Community 0 - "Community 0"
Cohesion: 0.06
Nodes (42): main(), Exit (and let systemd restart us) if the BLE main loop stops ticking: a     wedg, _start_watchdog(), CameraScanner, CameraUnavailableError, DecoderUnavailableError, make_decoder(), _OpenCVCapture (+34 more)

### Community 1 - "Community 1"
Cohesion: 0.07
Nodes (58): append_history(), bluetooth_adapter(), collect(), compact(), config(), default_gateway(), evaluate(), freq_to_channel() (+50 more)

### Community 2 - "Community 2"
Cohesion: 0.08
Nodes (34): DecodePipeline, _invert(), PolarityPlanner, FrameStore, _LocatingDecoder, main(), Meter, MjpegHandler (+26 more)

### Community 3 - "Community 3"
Cohesion: 0.06
Nodes (21): Application, Characteristic, _disconnect_stale_devices(), FailedException, _find_adapter(), InvalidArgsException, NotSupportedException, QRDataCharacteristic (+13 more)

### Community 4 - "Community 4"
Cohesion: 0.14
Nodes (21): QRRequestCharacteristic, BufferSnapshot, QRBuffer, Drops the buffered QR if its TTL ran out. Returns True when it did., Holds the last QR the camera read until the ESP32 confirms it with ACK.      Two, Called on every decoded frame: refreshes the buffered code's sighting time., make_link(), test_ping_answers_pong_without_touching_the_buffer() (+13 more)

### Community 5 - "Community 5"
Cohesion: 0.17
Nodes (13): BLEServer, Tracks which stations are linked, from the periodic BlueZ listing., _age(), Live status of the reader for the health service (tools/cam_health.py).  Every f, Seconds since a monotonic timestamp, None when it never happened., Atomic: the health service never reads half a file., StatusReporter, Clock (+5 more)

### Community 6 - "Community 6"
Cohesion: 0.21
Nodes (12): Advertisement, Decides which connected centrals to drop: those that have written nothing     (t, SilentLinkReaper, fake_dbus(), The PING/PONG liveness probe and the advertising interval., Just enough of python-dbus for the characteristic objects (no BlueZ)., test_advertisement_carries_fast_interval_by_default(), test_advertisement_interval_can_be_turned_off() (+4 more)

### Community 7 - "Community 7"
Cohesion: 0.26
Nodes (9): _decode_frame(), FakeDetector, Guards against the OpenCV failure seen on the plant Pi: detectAndDecodeMulti rai, The expensive multi pass must not run unless it was asked for., test_a_crash_in_both_passes_yields_no_code(), test_blank_decode_is_none(), test_multi_crash_falls_back_to_the_single_pass(), test_multi_result_wins_when_it_works() (+1 more)

### Community 8 - "Community 8"
Cohesion: 1.0
Nodes (2): collect_samples(), monitor()

### Community 9 - "Community 9"
Cohesion: 1.0
Nodes (1): QR camera reader over BLE for Raspberry Pi Zero 2.

### Community 10 - "Community 10"
Cohesion: 1.0
Nodes (0): 

## Knowledge Gaps
- **19 isolated node(s):** `Same Rspi_QR_BLE/.env the reader uses; the service's environment wins.`, ``vcgencmd get_throttled` -> {"raw": "0x50005", "under_voltage_now": True, ...}.`, `Retry and loss counters from `iw dev wlan0 station dump` (cumulative).`, `iputils ping summary -> sent, received, duplicates, errors, loss %, rtt.`, `The reader's own status file; `stale_s` says how old it is.` (+14 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **Thin community `Community 9`** (2 nodes): `QR camera reader over BLE for Raspberry Pi Zero 2.`, `__init__.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 10`** (1 nodes): `conftest.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Settings` connect `Community 0` to `Community 2`, `Community 3`, `Community 4`, `Community 5`, `Community 6`?**
  _High betweenness centrality (0.465) - this node is a cross-community bridge._
- **Why does `QRBuffer` connect `Community 4` to `Community 0`, `Community 3`, `Community 5`, `Community 6`?**
  _High betweenness centrality (0.174) - this node is a cross-community bridge._
- **Why does `FrameStore` connect `Community 2` to `Community 0`?**
  _High betweenness centrality (0.118) - this node is a cross-community bridge._
- **Are the 62 inferred relationships involving `Settings` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`Settings` has 62 INFERRED edges - model-reasoned connections that need verification._
- **Are the 38 inferred relationships involving `QRBuffer` (e.g. with `The PING/PONG liveness probe and the advertising interval.` and `Just enough of python-dbus for the characteristic objects (no BlueZ).`) actually correct?**
  _`QRBuffer` has 38 INFERRED edges - model-reasoned connections that need verification._
- **Are the 29 inferred relationships involving `PolarityPlanner` (e.g. with `_LocatingDecoder` and `Meter`) actually correct?**
  _`PolarityPlanner` has 29 INFERRED edges - model-reasoned connections that need verification._
- **Are the 28 inferred relationships involving `ScanGate` (e.g. with `CameraUnavailableError` and `DecoderUnavailableError`) actually correct?**
  _`ScanGate` has 28 INFERRED edges - model-reasoned connections that need verification._