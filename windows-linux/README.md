# How 19 Windows DLLs ran inside one Linux FFmpeg process

[Crosscall](../README.md) / Windows × Linux · [中文全文](README.zh-CN.md) · [Evidence and methods](experiments/README.md)

**[@iyuzhang](https://github.com/iyuzhang) · December 2026**

All I wanted at first was to open the Linux SQLite shell, type `.load math.dll` and take a square root.

I was willing to write a loader. I was less keen on rewriting the interface to every DLL I might ever want to load. How much of that work could be done once, for a whole class of libraries? That question took the experiment from SQLite to FFmpeg.

Eventually a debugger caught one Linux FFmpeg process executing code from 19 Windows DLLs. Two calls in particular were worth a closer look.

![In one FFmpeg process, Windows Vorbis calls Windows Ogg while Windows Theora reaches Linux Ogg through an ABI adapter.](../assets/ogg-en.svg)

The Vorbis decoder and the Theora encoder were Windows builds. Both named `libogg-0.dll` in their import tables. When Vorbis read a packet, it reached `oggpack_readinit` in the Windows DLL. When Theora wrote bits, `oggpackB_write` landed in Linux `libogg.so.0`.

Those are different functions. What they share is the **name of the library requested by the caller**. The experiment let each caller resolve that dependency independently. I could change the implementation underneath Theora and leave Vorbis alone. [See the debugger transcript.](experiments/ffmpeg/trace.txt)

## A square root that crossed three DLLs

An early control used Winelib to check that callbacks could cross the boundary in a purpose-built host. For the experiments below I tightened the constraints. Keep the Linux applications and Windows release binaries intact. Use no Wine, Winelib, Windows VM or instruction translation. The host was Ubuntu 24.04 on x86-64. The DLLs contained Windows x64 machine code.

In the first standalone prototype the Linux SQLite shell loaded a custom extension, `sqwin.so`, and opened a connection using its virtual file system. Here is an [excerpt from that run](experiments/sqlite/extensions.txt). It depends on the original prototype and the specific plugin builds.

```text
.load ./build/sqwin.so
.open file::memory:?vfs=sqwin
.load ./fixtures/0.30.0/math.dll
.load ./fixtures/0.30.0/text.dll
.load ./fixtures/0.30.0/regexp.dll
SELECT math_sqrt(regexp_substr(text_reverse('18号'), '[0-9]+')) AS result;
```

The result was `9.0`. The text extension reversed `18号` into `号81`. The regex extension picked out `81`. The math extension took its square root. All three came from [Sqlean 0.30.0](https://github.com/nalgeon/sqlean/releases/tag/0.30.0). The interesting part of the query was whether SQLite could take the value from one extension and hand it to the next.

[SQLite's extension mechanism](https://www.sqlite.org/loadext.html) gave us a head start. The host and its plugins already agreed on how to register functions, exchange arguments and return values. How far would that get us outside SQLite?

In a second prototype, Linux Python used a small hand-written interface to Windows zlib. Before the decompressor returned, each block of XML went through a callback into Linux Expat. A second path sent text from Windows Expat into Linux xxHash. Across six observed handoffs, the buffer address and length matched on both sides of each call. That is evidence for buffer reuse at those six points. It tells us little about copies elsewhere in the pipeline. [Callback trace](experiments/callbacks.txt)

## Let the existing application ask for its usual library

A custom Python function still meant changing every call site. The next prototype moved the choice of implementation to the point where the Linux dynamic linker looks for a shared object.

```text
Before launch
ELF imports  +  PE exports and imports  +  C headers for both targets
                             ↓
         match the requested interfaces and build a private .so

Inside one Linux process
application → private .so → Windows DLL ┬→ another Windows DLL
                                       ├→ ABI adapter → Linux .so
                                       └→ supported Windows services on Linux
```

Take CPython. Its existing `_sqlite3` extension still requests `libsqlite3.so.0`. A [per-process library search path](https://man7.org/linux/man-pages/man8/ld.so.8.html) puts a generated ELF library with that name first. The system copy stays in place for other processes.

The scanner walks the program's dynamic dependencies to collect the symbols its callers actually reference. It uses Clang to parse candidate headers separately for the Windows and Linux targets. That narrows the job to the interfaces these callers need. A name match on its own is only a lead.

At runtime, the private library has several jobs.

1. **Check the binary.** Pin the reviewed version by digest, map sections using the [PE format](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format), and handle the supported relocations, imports and initialization steps.
2. **Translate calls.** For ordinary integer and pointer arguments, [System V AMD64](https://www.ucw.cz/~hubicka/papers/abi/node10.html) starts with `RDI, RSI, RDX, RCX`. [Windows x64](https://learn.microsoft.com/en-us/cpp/build/x64-calling-convention?view=msvc-170) starts with `RCX, RDX, R8, R9`. Callbacks need the reverse trip.
3. **Choose a provider for each dependency.** For a given caller, keep the dependency in Windows code or bind a checked set of imports to a Linux library. Functions that create, mutate and destroy the same object have to agree on who owns it.
4. **Supply enough of the runtime.** Implement the file operations, thread-local state, synchronization and callbacks needed by the workload. A verified optional function can sometimes stop the run on first use. Imported data might be read as soon as the library loads.

The original application needs no rebuild. There is still a scanner and a compiler in the preparation step.

## The same C declaration took 32 bytes on Windows and 40 on Linux

Theora calls [`oggpackB_write`](https://github.com/xiph/ogg/blob/master/include/ogg/ogg.h) with a pointer to an `oggpack_buffer`, an `unsigned long` value and a bit count. Both C headers give the same declaration. A `long` occupies four bytes under the [Windows x64 data model](https://learn.microsoft.com/en-us/windows/win32/winprog64/abstract-data-models) and eight on this Linux target.

These offsets and widths come from the [generated field transfer plan](experiments/ffmpeg/ogg-layout.json). All numbers are in bytes.

| Field | Windows offset / width | Linux offset / width |
| --- | ---: | ---: |
| `endbyte` | 0 / 4 | 0 / 8 |
| `endbit` | 4 / 4 | 8 / 4 |
| `buffer` | 8 / 8 | 16 / 8 |
| `ptr` | 16 / 8 | 24 / 8 |
| `storage` | 24 / 4 | 32 / 8 |
| **Structure size** | **32** | **40** |

Pass the Windows pointer straight through and Linux will read `buffer` at offset 16. That happens to be the Windows `ptr` field. Both can be perfectly plausible pointers. The program might keep running.

The generated adapter prepares a 40-byte temporary, transfers each field, calls the Linux function and writes the changes back. It checks the range before narrowing a signed value to 32 bits. The headers gave us **where the fields live**. We still supplied rules about **which changes to copy back and which calls initialize the object**. This tactic would be wrong for a function that keeps the temporary's address after it returns.

We could test that choice in isolation. In a separate Theora encode, the bridge counted 166,301 writes to Linux Ogg. Switching to Windows Ogg brought that bridge count to zero. Both outputs decoded to the same pixel digest. The [18 dependency configurations across four callers](experiments/routes.json) also include libraries that were loaded without exercising the feature in question. Loading a library is weak evidence of execution.

## Putting SQLite on the other side

This time the Windows component was the database engine itself. Stock Linux CPython 3.12 and its `_sqlite3` extension called the [upstream SQLite 3.55.0 DLL for Windows x64](https://www.sqlite.org/download.html). This took the experiment beyond the [MSYS2 UCRT64](https://www.msys2.org/docs/environments/) packages used for most of the work.

We gave the same `proj.db` file to Linux SQLite 3.45.1, the MSYS2 Windows build and the upstream Windows DLL. For the upstream build, we compared an in-memory deserialization against opening the file directly, read-only.

| Check | Observation |
| --- | --- |
| Ordered query over `geodetic_crs` | 2,056 rows, matching digests, `EPSG/4326` returned `WGS 84` |
| `PRAGMA quick_check` | All returned `ok` |
| Positional reads in the upstream DLL test | 4,029 for direct file access, zero for the memory path |
| No file grant, then a grant for the wrong file | Both opens failed, with zero positional reads |

[Linux and MSYS2 controls](experiments/sqlite/controls.json) · [Upstream DLL results and file digests](experiments/sqlite/upstream.json)

Then we asked Python to call back into SQLite **while SQLite was still evaluating a row**. A registered SQL function looked up an index entry in LMDB, parsed it with YAML and returned the name to the outer query. Once every 257 rows, the callback also ran a nested query on the same connection to check the length of that name.

```text
Linux CPython
  └─ Windows SQLite · sqlite3_step
       └─ Linux Python callback
            ├─ Windows LMDB · mdb_get
            ├─ Windows YAML · yaml_parser_parse
            ├─ Windows SQLite · nested query, eight times in total
            └─ Windows SQLite · sqlite3_result_text
```

[Hardware breakpoints](experiments/sqlite/trace.txt) recorded the four named functions in order on one thread. They also caught the upstream DLL entry point at process attach and detach. A [separate run with the MSYS2 SQLite build](experiments/sqlite/catalog.json) tried all eight combinations of the three libraries. Each produced the same final text.

This is also where automatic discovery gets tricky. The two Windows SQLite builds yielded [88 matching adapter entries](experiments/sqlite/interfaces.json). Variadic arguments still depend on the specific operation. Some callback values carry special meanings. For example, [`SQLITE_TRANSIENT`](https://www.sqlite.org/c3ref/bind_blob.html) tells SQLite to copy the input. Treat that value as a real destructor to be called and the bridge is already wrong. An export table cannot tell you that.

## Proving that the DLLs ran

A process map can tell us a DLL is present. FFmpeg could still load a codec and take another path. We used two complementary checks.

**Follow the instruction pointer.** For each target function we combined the original PE export's relative address with the image's mapped base. We compared the mapped `.text` bytes to the original file. [GDB hardware breakpoints](https://www.sourceware.org/gdb/current/onlinedocs/gdb.html/Set-Breaks.html) at the calculated addresses recorded the process and thread. We also checked which module contained the return address. We kept at most four of these breakpoints active at a time, replacing each one after its first qualifying hit. A line saying `hits 1` tells us we caught a call. It is no measure of total call volume.

[One FFmpeg trace](experiments/ffmpeg/trace.txt) shows hits in 15 direct substitutions and four downstream DLLs. The unique images account for 19,401,144 checked bytes of code. The trace lists Theora twice because we revisited its imports to follow Ogg. It counts once. The downstream libraries were Ogg, FreeType, FriBidi and libunibreak. [Versions, digests and probe symbols](experiments/ffmpeg/images.json)

**Check what came out.** A separate output test of the same configuration produced six files containing nine streams. Eight workers started by Windows components ran to completion. An independent Linux FFmpeg decode gave byte-identical output to the all-Linux control for VP9, Speex, WebP, H.264 and JPEG 2000. The two Theora decodes measured 42.23 dB PSNR against each other. Opus, MP3 and MP2 had sample correlations above 0.99998. [Per-stream results](experiments/ffmpeg/studio.json)

The test required video above 39 dB and audio correlation above 0.999 when the bytes differed. Four streams cleared those thresholds with different bytes. Short test signals say little about stability over a long film or perceived audio quality.

### What changes when you switch just one library?

A separate experiment gave nine components a choice of Linux or Windows implementation. We tried all 512 combinations. In each configuration we checked actual call markers and decoded six output streams, yielding [3,072 SHA-256 digests](experiments/ffmpeg/grid.json).

Hold eight switches fixed and flip the ninth. That gives us 256 matched pairs per row.

![All 256 pairs changed for Theora output when Theora switched, for Opus and MP3 when Opus switched, and for MP3 when LAME switched. Every other cell is zero.](../assets/grid-en.svg)

When we switched Opus, the MP3 output changed in every pair. The Speex output changed in none. Both paths consumed decoded Opus audio. If we had examined only the Speex output, we could easily have missed the switch. A call marker tells us which implementation ran. A comparison of decoded samples tells us whether the difference survived the rest of the pipeline.

### The cost of many small calls

In a 48-frame instrumentation run, Windows Theora called `oggpackB_write` 553,544 times. We kept the Windows encoder fixed and compared a general [libffi](https://github.com/libffi/libffi) call with an adapter compiled for that signature. Two more configurations provided context.

| 48-frame encode | Median elapsed time over 13 runs |
| --- | ---: |
| Windows Theora → libffi → Linux Ogg | 229.104 ms |
| Windows Theora → generated adapter → Linux Ogg | 158.051 ms |
| Windows Theora → Windows Ogg | 157.237 ms |
| Linux Theora → Linux Ogg | 176.145 ms |

The run order was shuffled each round. Timing included process startup, loading and encoding. Decode checks ran separately. The median fell **31.01%** between the first two rows. The three configurations using Windows Theora had matching decoded digests. The Linux encoder produced a different digest. This small test supports specializing a frequently used interface. It cannot establish a general speed advantage over native Linux. [All timing samples](experiments/ffmpeg/timings.json)

## Twelve new workloads. Zero first passes.

Once you have made a library work, running it again tells you very little about how much integration work the next library will take.

For the last round we wrote down [twelve workloads](experiments/admission/tasks.txt) and ran each all-Linux control twice. We then froze [148 files covering the scanner, generator, runtime and tests](experiments/admission/frozen-files.sha256) before selecting DLLs from the Windows packages.

The selector walked the Linux program's dependencies, then matched imported names against the exports of the available DLLs. It picked a candidate out of nine DLLs in the HDF5 package, with 189 names in common. Several interfaces required by `h5dump`, including `H5Literate`, were missing from that build.

| Stage | First attempt |
| --- | --- |
| Candidate selection | A candidate in all 12 packages |
| Blocked during interface or dependency analysis | 7 |
| Failed to build | 1 |
| Failed during startup, execution or output checks | 4 |
| **Complete passes** | **0 / 12** |

[Selection](experiments/admission/selection.json) · [Scanner diagnostics](experiments/admission/scan.txt) · [First run](experiments/admission/first.json) · [Replay in a clean directory](experiments/admission/replay.txt)

The failure I would have found easiest to miss was Pixman. Linux `pdftocairo` exited successfully. The page was wrong. After adding support for paired MinGW startup and teardown tables, we rendered the first PDF page again. All 691,200 RGB bytes of the 640 × 360 image matched the native control. An exit-code-only test would have let the original bug stay.

Three more cases passed individual tests after changes. YAJL could proceed when the caller supplied no callback table, and still had to reject truncated JSON. GIF decoding needed a read-only descriptor to become a file stream. Xvid tried to install a signal handler during CPU detection. The runtime refused to change the host's signal handling and returned the [documented CRT error](https://learn.microsoft.com/en-us/cpp/c-runtime-library/reference/signal?view=msvc-170). [Xvid's probe](https://github.com/arthenica/xvidcore/blob/master/xvidcore/src/xvid.c) could then fall back.

There was no final all-suite run after these changes. The [case ledger and retest notes](experiments/README.md) keep individual retests separate from the frozen results.

### Why I would not quote a compatibility rate

Of the 50 original workloads in the first five rounds, 38 passed at some point after changes. Each round started from a different revision. We deliberately picked databases, document processors, codecs and difficult dependency graphs. The set includes custom test clients, packages that shipped only a static library, and a program that failed its own all-Linux control. It cannot represent the population of Windows DLLs.

There was an easy way to make the numbers look better. Linux FFmpeg needed `x264_encoder_open_164`. Our first Windows build was 165. Switching to 164 made the encoder work, and we used that build in the 19-DLL run. The [original 165 case](experiments/admission/history.csv) stayed a failure. The [164 trials](experiments/ffmpeg/x264.json) have their own record.

## Prior work and where I stopped

[Wine and Winelib](https://github.com/wine-mirror/wine) cover a far wider range of Windows behavior. [taviso/loadlibrary](https://github.com/taviso/loadlibrary) already demonstrated a native Linux program loading and calling Windows DLLs. [yabridge](https://github.com/robbert-vdh/yabridge/blob/master/docs/architecture.md) hosts Windows plugins in a separate Wine process and carries calls across that boundary. Process separation has real value when a plugin crashes.

What I can offer another researcher is a worked example of keeping existing Linux callers, choosing providers for different dependencies and catching misleading successes. **Running selected, trusted libraries together is feasible. The evidence falls well short of arbitrary DLL compatibility.**

There is no general Windows environment here. Arbitrary C++ objects and exceptions crossing the boundary remain unsolved. A loaded DLL shares the host's address space. Read-only grants constrain the file interfaces supplied by the prototype. They provide no sandbox for untrusted machine code.

If I reopened this investigation, I would look for reliable metadata about pointer lifetimes, callback ownership and version constraints. Then I would choose fresh workloads, specify acceptance tests, freeze the runtime and count first passes. The result I would most like to see is how many rules the next batch lets us leave unwritten.

[Check the numbers](experiments/README.md) · [Project home](../README.md) · [中文全文](README.zh-CN.md)
