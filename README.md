# Crosscall · Windows DLLs inside Linux processes

[中文首页](README.zh-CN.md) · **[Read the article in English](windows-linux/README.md)** · **[阅读中文全文](windows-linux/README.zh-CN.md)** · [Inspect the evidence](windows-linux/experiments/README.md)

Two Windows codecs asked for `libogg-0.dll` inside the same unmodified Linux FFmpeg process. Vorbis called the Windows DLL. Theora went through an ABI adapter into Linux `libogg.so.0`. A debugger caught both calls in PID 596517.

![Two callers in one Linux FFmpeg process resolve the same imported DLL name to different implementations.](assets/ogg-en.svg)

Crosscall explored cross-OS binary compatibility by choosing the platform **per dependency**. On Ubuntu x86-64, a generated ELF shared object took the place of a Linux library for one process. It adapted calls to a pinned Windows x64 binary. The CPU executed the DLL's machine code directly. These tests used no Wine, Windows VM or instruction translation.

| What we tested | What the records show |
| --- | --- |
| [One FFmpeg process](windows-linux/experiments/ffmpeg/trace.txt) | Hardware breakpoints hit code in 19 distinct Windows DLLs, including four dependencies of other DLLs. |
| [Stock CPython and the upstream Windows SQLite DLL](windows-linux/experiments/sqlite/upstream.json) | 2,056 catalog rows matched the Linux control. A callback test re-entered SQLite eight times. |
| [Nine independent library choices](windows-linux/experiments/ffmpeg/grid.json) | 512 configurations, 3,072 decoded stream hashes. |
| [Twelve fresh workloads](windows-linux/experiments/admission/first.json) | Automatic selection found 12 candidates. **0/12** passed the first run. Four passed individual tests after changes. |

The [article](windows-linux/README.md) walks through the 32-byte structure that became 40 bytes, why matching output alone can be misleading, and where automatic integration broke down.

## Check the numbers

From a checkout, use Python 3.9+ with the standard library.

```sh
python3 -I -B -S windows-linux/experiments/verify.py
```

This is a research archive. It includes measurements, trace excerpts and an offline consistency checker. The runtime, third-party binaries and original test environment are outside this publication. The checker cannot replay the DLL executions.

[Windows on Linux](windows-linux/) · Study concluded in December 2026. [macOS on Linux](macos-linux/) · Directory reserved.

Research notes by [@iyuzhang](https://github.com/iyuzhang) · [Citation metadata](CITATION.cff)
