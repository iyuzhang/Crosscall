# How to read the evidence

[Article](../README.md) · [中文说明](README.zh-CN.md) · [Project](../../README.md)

The experiments ran on Ubuntu 24.04 x86-64 in December 2026. The DLLs were Windows x64 builds. This directory combines observations from **different runs and revisions**. The study ended before a final regression run across every case.

## Start with one pair

In [grid.json](ffmpeg/grid.json), compare `000000000` with `001000000`. The third switch selects the Opus implementation. The recorded marker for `opus_multistream_decode` goes from 0 to 52. Here are the first twelve hex digits of three decoded stream digests.

| Mask | Opus | MP3 | Speex |
| --- | --- | --- | --- |
| `000000000` | `4fcc1875c1f8` | `b471f914ae2d` | `9430983d1966` |
| `001000000` | `36bd648bf817` | `bc394891d379` | `9430983d1966` |

The file's `columns` give the order of the nine bits and the `hits` counters. Zero selects Linux, one selects Windows. The six hashes in each row follow `streams`. The `dependencies` lists describe invariants checked by the experiment. They leave out parts of the call graph. A zero in the [pairwise chart](../../assets/grid-en.svg) means no observed digest change for this input.

To check all 512 masks, run this from the repository root with Python 3.9 or later.

```sh
python3 -I -B -S windows-linux/experiments/verify.py
```

[verify.py](verify.py) checks [file hashes](SHA256SUMS), parses the trace excerpts, compares recorded outputs, computes the pair counts, and recalculates medians. It works offline. It does **not** execute a DLL, regenerate the outputs, or prove how a log was produced. The runtime and original binaries are outside this archive.

## Follow the calls

| Records | How to interpret them |
| --- | --- |
| [FFmpeg trace](ffmpeg/trace.txt) · [image inventory](ffmpeg/images.json) | Match `probe` to a hardware hit and `dll` to a unique code comparison. `profile` groups each root and its private dependencies. The second check of Theora is a duplicate. |
| [Nine-stream output](ffmpeg/studio.json) | Companion run. Compare `sha256` and `linux_sha256` after decoding. The eight workers are a subset of FFmpeg's threads started through the prototype. |
| [Ogg layout](ffmpeg/ogg-layout.json) · [placements](routes.json) | `guest` is Windows, `host` is Linux. In these two signatures `v` is void, `p` a pointer, `u` unsigned 32-bit, `Q` unsigned 64-bit and `i` signed 32-bit. `reviewed_policy` supplied the direction of transfer. `linux_calls` counts only selected markers. |
| [Timings](ffmpeg/timings.json) · [x264 alternate](ffmpeg/x264.json) | A 48-frame Theora trial and an independent H.264 version test. Neither forms part of the 512-mask grid. |
| [Sqlean extensions](sqlite/extensions.txt) · [Python callbacks](callbacks.txt) | Earlier prototypes. Matching `bufN` labels replace equal buffer addresses within a trace. A buffer can be reused between callbacks. |
| [SQLite controls and documents](sqlite/controls.json) · [upstream build](sqlite/upstream.json) | Compare `database.native.result.database` with `comparisons.direct.database`. The digest covers sorted query results. `reads` counts calls to the positional-read service. It cannot measure physical disk activity. |
| [SQLite interface names](sqlite/interfaces.json) · [catalog trace](sqlite/trace.txt) · [eight masks](sqlite/catalog.json) | The first file lists matched names and control operations. The trace uses upstream SQLite. The eight masks use MSYS2 SQLite, LMDB and YAML. An entry hit confirms execution of one function. Other argument combinations can still fail. |

The FFmpeg grid used a one-second 320 × 192 AV1 test pattern at 12 fps and a one-second 440 Hz test tone encoded as Opus at 48 kHz. The nine-stream test also read AV1 via libaom and an Ogg Vorbis input. Tests used fixed inputs and output checks. PDF, spreadsheet, XML and cJSON workloads included purpose-written Linux clients. For example, PDF generation compared two pages after rendering, while the spreadsheet check examined 64 detail rows, a formula, its cached value and ZIP integrity.

## Keep the denominators

The [case ledger](admission/history.csv) counts a workload with its specified consumer and package. Changing either creates a separate trial. “Later” records whether the original task passed at some point after changes. Entry conditions and acceptance tests evolved. The first wave's single initial pass was a small CommonMark check.

| Wave | Original tasks | Initial passes | Later passes |
| --- | ---: | ---: | ---: |
| 1 | 8 | 1 | 8 |
| 2 | 11 | 0 | 10 |
| 3 | 9 | 0 | 6 |
| 4 | 10 | 0 | 7 |
| 5 | 12 | 2 | 7 |
| 6 | 12 | 0 | 4 individual retests only |

The early `mdb_stat` case lacked a replaceable dynamic LMDB dependency. The later Python LMDB run is a separate consumer. Two packages contained no DLL. The Linux-only `dmtxwrite` control in wave 5 aborted. These rows remain visible. None of these observations supports a population-wide compatibility estimate.

### Last wave

[Fixed tasks](admission/tasks.txt) → [native controls](admission/native.txt) → [freeze manifest](admission/frozen-files.sha256) → [selected images](admission/selection.json) → [scanner diagnostics](admission/scan.txt) → [first results](admission/first.json) → [historical replay excerpt](admission/replay.txt)

The freeze manifest identifies 148 local inputs, including source files absent here. The replay used the saved plans. It repeated the initial failures. It did not constitute another blind trial.

| Later individual test | What was observed |
| --- | --- |
| [YAJL valid](admission/retest-yajl-1.txt) · [truncated](admission/retest-yajl-2.txt) | Valid multilingual JSON accepted, premature EOF rejected. |
| [GIF](admission/retest-giflib-1.txt) | A 320 × 192 screen and two image descriptors. |
| [Pixman](admission/retest-pixman-1.txt) | After initialization changes, the first page matched 691,200 native RGB bytes. |
| [Xvid](admission/retest-xvidcore-1.txt) | Two refused signal requests. Twelve decoded frames matched the native result. |

The retest files preserve service counters. Output comparisons in this table come from the contemporaneous test notes. Eight cases remained unresolved. Examples include imported data in libmad and libcaca, C++ runtime dependencies in zimg and Chromaprint, and version mismatches in HDF5.

## Provenance

The JSON measurements for the grid, studio, timings, x264, placements, SQLite controls, upstream SQLite, catalog and first results are copies of saved reports. The image inventory, field layout, interface list, candidate selection and CSV ledger are extracts from local plans or results. The debugger excerpts retain checks, process and thread IDs and selected events. Machine addresses and local paths have been omitted. The charts are computed from archived data. The checksums detect changes to these files. They cannot stand in for an independent audit.
