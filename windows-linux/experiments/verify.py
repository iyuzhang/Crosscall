"""Checks the published records offline. No Windows code or FFmpeg runs here."""

import csv
import json
import re
import statistics
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path


def main():
    """Checks archived claims using only Python's standard library."""
    root = Path(__file__).resolve().parent
    check_files(root)
    check_sqlite(root / "sqlite")
    check_ffmpeg(root / "ffmpeg")
    compare_grid(root / "ffmpeg")
    check_routes(root)
    check_layout(root / "ffmpeg")
    check_timings(root / "ffmpeg")
    check_history(root / "admission")
    print("OK  Archive consistency only. No experiment was re-run.")


def check_files(root):
    """Checks the downloaded data files against the publication manifest."""
    rows = _text(root / "SHA256SUMS").splitlines()
    expected = set()
    for line in rows:
        digest, name = line.split("  ", 1)
        path = (root / name).resolve()
        _require(root in path.parents and path not in expected, f"unexpected path {name}")
        _require(sha256(path.read_bytes()).hexdigest() == digest, f"digest mismatch in {name}")
        expected.add(path)
    data = {p.resolve() for p in root.rglob("*") if p.suffix in {".json", ".csv", ".sha256", ".txt"}}
    _require(expected == data and len(data) > 0, "file manifest coverage")
    print(f"OK  {len(data)} published data files")


def check_sqlite(folder):
    """Checks the three SQLite builds, the callback sequence and a separate eight-way run."""
    upstream = _read(folder / "upstream.json")
    control = _read(folder / "controls.json")["database"]
    expected = control["native"]["result"]["database"]
    _require(expected["rows"] == 2056 and expected["quick_check"] == "ok", "catalog control")
    _require(all(row["result"]["database"] == expected for row in control.values()), "MSYS2 SQLite")
    _require(set(upstream["comparisons"]) == {"memory", "direct"}, "input modes")
    for mode, row in upstream["comparisons"].items():
        _require(row["database"] == expected and row["version"] == "3.55.0", "upstream SQLite")
        _require(row["reads"] == {"memory": 0, "direct": 4029}[mode], "positional reads")
        _require(row["callbacks"] == 64, "host callbacks")
    _require(upstream["denied"] == 2, "read refusals")
    _require("reentrant_queries: 8\n" in upstream["catalog"]["result"], "nested queries")
    api = _read(folder / "interfaces.json")
    _require(len(set(api["matched"])) == 88 and len(set(api["commands"])) == 18, "C API set")
    _, hits = _trace(folder / "trace.txt")
    order = ["sqlite3_step", "mdb_get", "yaml_parser_parse", "sqlite3_result_text"]
    _require(list(hits)[:4] == order and len({hits[k][1] for k in order}) == 1, "catalog order")
    _require(hits["official PE entry"][0] == 2, "entry point")
    cases = _read(folder / "catalog.json")["results"]
    _require(len(cases) == 8 and {r["mask"] for r in cases} == {f"{n:03b}" for n in range(8)},
             "catalog combinations")
    _require(len({r["sha256"] for r in cases}) == 1, "catalog output")
    print("OK  SQLite: 2,056 rows, 4,029 direct reads, 8 nested queries, one traced thread")


def check_ffmpeg(folder):
    """Matches FFmpeg probes to their image inventory and checks decoded outputs separately."""
    files, hits = _trace(folder / "trace.txt")
    images = _read(folder / "images.json")
    names = {r["dll"] for r in images}
    probes = {r["probe"] for r in images}
    _require(len(names) == len(probes) == len(images) == 19 and names == set(files), "image catalog")
    _require(probes <= set(hits), "missing Windows probe")
    size = sum(files.values())
    _require(size == 19401144, "unique .text bytes")
    to_bridge = hits["oggpackB_write to bridge"]
    to_linux = hits["oggpackB_write in libogg.so.0.8.5"]
    _require(to_bridge[1] == to_linux[1] and "oggpack_readinit" in hits, "Ogg routes")
    summary = _read(folder / "studio.json")
    direct = [r["profile"] for r in images if r["role"] == "root"]
    _require(len(direct) == 15 and set(direct) == set(summary["selected"]), "direct substitutions")
    _require(all(summary["calls"][name] > 0 for name in direct), "inactive substitution")
    streams = summary["streams"]
    _require(len(streams) == 9 and len(set(summary["outputs"])) == 6, "stream count")
    _require({r["file"] for r in streams} == set(summary["outputs"]), "stream files")
    for row in streams:
        same = row["sha256"] == row["linux_sha256"]
        _require(same == row["identical"], row["codec"])
        if "frames" in row:
            _require(same or row["psnr_db"] > 39, row["codec"])
        else:
            _require(row["correlation"] > 0.999, row["codec"])
    exact = sum(r["identical"] for r in streams)
    _require(summary["exact"] == exact == 5 and summary["workers"] == 8, "output summary")
    print(f"OK  FFmpeg: {len(names)} DLLs, {size:,} .text bytes, {exact}/9 exact decoded streams")


def compare_grid(folder):
    """Pairs configurations that differ by exactly one provider for each switch."""
    data = _read(folder / "grid.json")
    columns, outputs, rows = data["columns"], data["streams"], data["results"]
    _require(len(set(columns)) == len(columns) == 9 and len(set(outputs)) == len(outputs) == 6, "grid axes")
    by_mask = {r["mask"]: r["streams"] for r in rows}
    _require(len(rows) == 512 and set(by_mask) == {f"{n:09b}" for n in range(512)}, "grid missing masks")
    for row in rows:
        label = "".join("1" if n > 0 else "0" for n in row["hits"])
        _require(label == row["mask"], f"call markers at {label}")
        _require(row["workers"] == 3 * int(label[columns.index("vp9")]), "worker count")
        _require(len(row["streams"]) == 6 and all(_digest(x) for x in row["streams"]), "stream hash")
    print("OK  Grid: 512 assignments, 3,072 decoded stream hashes")
    print("    Pairs with changed decoded bytes out of 256 per row")
    print("    {:12}".format("switch") + "".join(f"{s:>8}" for s in outputs))
    expected = {"theora": {"theora": 256}, "opus": {"opus": 256, "mp3": 256}, "mp3": {"mp3": 256}}
    for i, name in enumerate(columns):
        changes = [0] * len(outputs)
        for mask, streams in by_mask.items():
            if mask[i] == "1":
                continue
            other = by_mask[mask[:i] + "1" + mask[i + 1:]]
            for j, digest in enumerate(streams):
                changes[j] += int(digest != other[j])
        for j, count in enumerate(changes):
            _require(not count or name in data["dependencies"][outputs[j]], f"unexpected {name} effect")
        observed = {key: count for key, count in zip(outputs, changes) if count}
        _require(observed == expected.get(name, {}), f"chart mismatch in {name}")
        print(f"    {name:12}" + "".join(f"{n:8}" for n in changes))


def check_routes(root):
    """Checks distinct placements under each caller against the recorded reference."""
    routes = _read(root / "routes.json")
    _require(sum(map(len, routes.values())) == 18, "route count")
    for caller, rows in routes.items():
        _require(len({tuple(sorted(row["windows"])) for row in rows}) == len(rows), f"repeated {caller}")
        _require(len({row["sha256"] for row in rows}) == 1, f"{caller} output changed")
    markers = {tuple(r["windows"]): r["linux_calls"]["oggpackB_write"] for r in routes["theora"]}
    _require(markers == {(): 166301, ("libogg-0.dll",): 0}, "Ogg provider counters")
    print("OK  18 dependency placements, one output digest for each of four callers")


def check_layout(folder):
    """Checks offsets and widths in the article against the saved transfer plan."""
    record = _read(folder / "ogg-layout.json")["method"]["transfer"]
    _require((record["guest"], record["host"]) == (32, 40), "oggpack_buffer sizes")
    expected = {
        "endbyte": (0, 4, 0, 8),
        "endbit": (4, 4, 8, 4),
        "buffer": (8, 8, 16, 8),
        "ptr": (16, 8, 24, 8),
        "storage": (24, 4, 32, 8),
    }
    measured = {
        f["name"]: (f["guest"], f["in_bytes"], f["host"], f["out_bytes"])
        for f in record["fields"]
    }
    _require(measured == expected, "oggpack_buffer offsets and widths")
    print("OK  oggpack_buffer: 32 bytes on Windows, 40 bytes on Linux")


def check_timings(folder):
    """Recomputes medians and the within-codec comparison."""
    data = _read(folder / "timings.json")
    cases = data["cases"]
    for name, row in cases.items():
        _require(len(row["times_ms"]) == data["iterations"] == 13, "timing count")
        _require(statistics.median(row["times_ms"]) == row["median_ms"], name)
    target, base = cases["generated"], cases["default_ffi"]
    _require(target["calls"] == base["calls"] == 553544, "write count")
    _require(target["decoded_sha256"] == base["decoded_sha256"], "different Theora output")
    drop = round(100 * (1 - target["median_ms"] / base["median_ms"]), 2)
    _require(drop == data["generated_reduction_percent"], "median comparison")
    print(f"OK  48-frame Theora job: {drop:.2f}% lower median elapsed time vs libffi")


def check_history(folder):
    """Separates first attempts from later runs and matches the last replay."""
    with (folder / "history.csv").open(encoding="utf-8", newline="") as stream:
        history = list(csv.DictReader(stream))
    for wave, goal in enumerate([(8, 1, 8), (11, 0, 10), (9, 0, 6), (10, 0, 7), (12, 2, 7)], 1):
        batch = [row for row in history if row["wave"] == str(wave)]
        result = (len(batch), sum(r["initial"] == "pass" for r in batch), sum(r["later"] == "pass" for r in batch))
        _require(result == goal, f"wave {wave} totals")
    batch = [row for row in history if row["wave"] == "6"]
    _require(len(history) == 62 and len(batch) == 12, "case count")
    records = _read(folder / "first.json")
    selection = _read(folder / "selection.json")
    roster = _text(folder / "tasks.txt").splitlines()
    _require(list(records) == list(selection) == [line.split()[0] for line in roster], "preselection")
    _require([r["case"] for r in batch] == list(records), "last wave ledger")
    _require(all(r["selection"]["matches"] > 0 for r in selection.values()), "no matched symbol")
    _require(len(_text(folder / "frozen-files.sha256").splitlines()) == 148, "freeze inventory")
    _require(Counter(r["status"] for r in records.values()) == {"blocked": 7, "build failed": 1, "stopped": 4},
             "first run breakdown")
    replay = _text(folder / "replay.txt").splitlines()
    for row in batch:
        key = row["case"]
        _require(row["initial"] == records[key]["status"], key)
        _require(row["candidate"] == selection[key]["dll"], key)
        _require(f"{key} {records[key]}" in replay, f"replay {key}")
    _require({r["case"] for r in batch if r["later"] == "individual pass"} ==
             {"yajl", "giflib", "pixman", "xvidcore"}, "retest cases")
    print("OK  Last wave: 12 candidates, 0/12 first passes, four later individual reports")


def _read(path):
    return json.loads(_text(path))


def _text(path):
    return path.read_text(encoding="utf-8")


def _digest(value):
    return bool(re.fullmatch("[0-9a-f]{64}", value)) and value != sha256(b"").hexdigest()


def _trace(path):
    files, hits, pids = {}, {}, set()
    for line in _text(path).splitlines():
        image = re.fullmatch(r"PASS (\d+) (\S+\.dll) (\d+) unchanged \.text bytes .+ private ELF", line)
        call = re.fullmatch(r"PASS (\d+) (.+) hardware hits (\d+) internal \d+ TID \[(\d+)\]", line)
        if image:
            pid, name, count = image.groups()
            pids.add(pid)
            _require(files.setdefault(name, int(count)) == int(count), name)
        if call:
            pid, name, count, tid = call.groups()
            pids.add(pid)
            _require(name not in hits and int(count) > 0, name)
            hits[name] = int(count), tid
    _require(len(pids) == 1 and "exited normally" in _text(path), f"process in {path.name}")
    return files, hits


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        sys.exit(f"FAIL  {error}")
