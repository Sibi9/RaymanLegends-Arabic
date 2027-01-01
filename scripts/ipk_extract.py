#!/usr/bin/env py
"""Minimal UbiArt IPK (BundleFile v5, big-endian) reader/extractor.

Layout (from BinarySerializer.UbiArt BundleBootHeader/FilePackMaster/
BundleFile_FileEntry, verified empirically against this install):
  Header 40 bytes: magic50EC12BA, version, platform, filesStart,
    filesCount, compressedFlag, binaryScene, binaryLogic,
    dataSignature, engineSignature  (all u32 BE)
  u32 filePackCount (again)
  Entries:
    u32 count, u32 originalSize, u32 compressedSize, i64 flushTime,
    u64 positions[count], u32 dirLen, dir bytes, u32 fileLen,
    file bytes, u32 hash
  Data at positions[]; compressed (zlib) iff compressedSize != 0.
"""
import pathlib
import struct
import sys
import zlib

ROOT = pathlib.Path(r"G:\Games\RaymanLegends")


def u32(b, o):
    return int.from_bytes(b[o:o + 4], "big")


def parse_dir(path):
    data_start = None
    with open(path, "rb") as f:
        head = f.read(64)
        magic, ver, platform, files_start, files_count = struct.unpack(">5I", head[:20])
        pack_count = u32(head, 40)
        assert magic == 0x50EC12BA, hex(magic)
        f.seek(44)
        entries = []
        for i in range(pack_count):
            cnt, orig, comp = struct.unpack(">3I", f.read(12))
            flush = struct.unpack(">q", f.read(8))[0]
            positions = [struct.unpack(">Q", f.read(8))[0] for _ in range(cnt)]
            dl = u32(f.read(4), 0) if False else int.from_bytes(f.read(4), "big") if False else None
            entries.append(None)  # placeholder replaced below
            break
    return None


def parse_entries(path):
    with open(path, "rb") as f:
        head = f.read(64)
        magic, ver, platform, files_start, files_count = struct.unpack(">5I", head[:20])
        pack_count = int.from_bytes(head[44:48], "big")
        f.seek(48)
        entries = []
        for idx in range(pack_count):
            if idx > 0:
                f.read(4)  # leading/trailing u32 field present from 2nd entry on
            cnt, orig, comp = struct.unpack(">3I", f.read(12))
            flush = struct.unpack(">q", f.read(8))[0]
            positions = [struct.unpack(">Q", f.read(8))[0] for _ in range(cnt)]
            dl = int.from_bytes(f.read(4), "big")
            directory = f.read(dl).decode("utf-8", "replace")
            fl = int.from_bytes(f.read(4), "big")
            filename = f.read(fl).decode("utf-8", "replace")
            h = f.read(4).hex()
            entries.append({
                "path": directory + filename,
                "count": cnt, "orig": orig, "comp": comp,
                "flush": flush, "positions": positions, "hash": h,
            })
        end = f.tell()
    return {"version": ver, "files_start": files_start,
            "files_count": files_count, "pack_count": pack_count,
            "dir_end": end, "entries": entries}


def extract(path, entry, out_path):
    with open(path, "rb") as f:
        f.seek(12)
        files_start = int.from_bytes(f.read(4), "big")
        f.seek(files_start + entry["positions"][0])
        raw = f.read(entry["comp"] or entry["orig"])
    if entry["comp"]:
        data = zlib.decompress(raw)
    else:
        data = raw
    assert len(data) == entry["orig"], (len(data), entry["orig"])
    out_path = pathlib.Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    return data


if __name__ == "__main__":
    for name in ["persistentLoading_PC.ipk", "Bundle_PC.ipk"]:
        info = parse_entries(ROOT / name)
        print(f"== {name}: version={info['version']} count={info['files_count']} "
              f"pack={info['pack_count']} dir_end={info['dir_end']} "
              f"files_start={info['files_start']} match={info['dir_end'] == info['files_start']}")
        fonts = [e for e in info["entries"]
                 if "font" in e["path"].lower() or e["path"].lower().endswith(".tfn")]
        print(f"   font-related entries: {len(fonts)}")
        for e in fonts:
            print(f"   {e['path']} orig={e['orig']} comp={e['comp']} pos={e['positions']}")
