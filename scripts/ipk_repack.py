#!/usr/bin/env py
"""In-place IPK repacker for Rayman Legends (UbiArt BundleFile v5, big-endian).

Rebuilds an .ipk replacing the *contents* of named entries while preserving
everything else byte-for-byte where possible:

  * Header (48 bytes) preserved verbatim, except FilesStart (u32 @12) which is
    recomputed if the directory size ever changes (it does not change when
    paths / position-counts are unchanged, as here).
  * Per-entry directory records preserved verbatim: the leading u32 field
    present from the 2nd entry on (values observed: 2, plus 9 zeros in
    Bundle_PC.ipk -- preserved, not interpreted), flush time, path-hash,
    and the directory/filename strings. Only OriginalSize, CompressedSize
    and positions[] of replaced / shifted entries change.
  * The 4-byte trailer after the last directory entry (value 2 in both
    shipped bundles) and any bytes between it and FilesStart are preserved.
  * Data region: entries are laid out in original position order with their
    original inter-file gaps preserved (gap is 0 everywhere in both shipped
    bundles). Replaced entries are re-encoded: zlib when the original entry
    was compressed (CompressedSize != 0), stored raw when it was stored.
    Subsequent entries shift by the size delta; nothing is aligned
    (positions in the shipped files have no alignment padding).

Positions are relative to FilesStart. Entry count (positions count) is 1 for
every entry in this install; replacing the contents of a multi-position
entry is refused (untouched multi-position entries are shifted whole).

Usage:
  py ipk_repack.py SRC.ipk DST.ipk --replace INTERNAL_PATH=LOCAL_FILE [...]
  py ipk_repack.py SRC.ipk --dry-run --replace INTERNAL_PATH=LOCAL_FILE [...]
  py ipk_repack.py SRC.ipk --in-place --replace INTERNAL_PATH=LOCAL_FILE [...]

INTERNAL_PATH is the full path stored in the IPK directory, e.g.
  cache/itf_cooked/pc/enginedata/misc/fonts/font02_0.tga.ckd
A unique suffix (after a '/') is also accepted.
Never writes to the game directory unless DST / --in-place points there.
"""

import argparse
import dataclasses
import hashlib
import pathlib
import struct
import sys
import zlib

CHUNK = 1024 * 1024


def _u32(b, o=0):
    return int.from_bytes(b[o:o + 4], "big")


@dataclasses.dataclass
class RawEntry:
    index: int
    lead_bytes: bytes          # None for entry 0; 4 bytes for entries >= 1
    positions_count: int
    orig_size: int
    comp_size: int
    flush_bytes: bytes         # 8 bytes, i64 BE FILETIME-ish; preserved raw
    positions: list            # relative to FilesStart
    dir_bytes: bytes
    file_bytes: bytes
    hash_bytes: bytes          # 4 bytes; preserved raw

    @property
    def path(self):
        return (self.dir_bytes + self.file_bytes).decode("utf-8", "surrogateescape")

    @property
    def stored_len(self):
        return self.comp_size if self.comp_size != 0 else self.orig_size

    @property
    def compressed(self):
        return self.comp_size != 0


@dataclasses.dataclass
class ParsedIpk:
    path: pathlib.Path
    header_bytes: bytes        # 48 bytes (with pack count @44)
    files_start: int
    files_count: int
    pack_count: int
    entries: list
    trailer_bytes: bytes       # 4 bytes after last entry
    post_dir_gap: bytes        # bytes between trailer and FilesStart (b'' in this install)
    file_size: int
    tail_pad_len: int          # bytes after last data blob (0 in this install)


def parse_raw_ipk(path):
    """Parse header + directory exactly as stored. Does not read file data."""
    path = pathlib.Path(path)
    with open(path, "rb") as f:
        head = f.read(48)
        if len(head) < 48:
            raise ValueError(f"{path}: file too short for IPK header")
        magic, _ver, _platform, files_start, files_count = struct.unpack(">5I", head[:20])
        if magic != 0x50EC12BA:
            raise ValueError(f"{path}: bad magic {magic:#010x} (expected BundleFile 0x50EC12BA)")
        pack_count = _u32(head, 44)
        entries = []
        for idx in range(pack_count):
            lead = f.read(4) if idx > 0 else None
            if idx > 0 and len(lead) < 4:
                raise ValueError(f"{path}: truncated at entry {idx} lead field")
            raw = f.read(12)
            cnt, orig, comp = struct.unpack(">3I", raw)
            flush = f.read(8)
            positions = [struct.unpack(">Q", f.read(8))[0] for _ in range(cnt)]
            dl = _u32(f.read(4))
            dirb = f.read(dl)
            fl = _u32(f.read(4))
            fileb = f.read(fl)
            hb = f.read(4)
            if len(flush) < 8 or len(dirb) < dl or len(fileb) < fl or len(hb) < 4:
                raise ValueError(f"{path}: truncated directory at entry {idx}")
            entries.append(RawEntry(idx, lead, cnt, orig, comp, flush, positions, dirb, fileb, hb))
        dir_end = f.tell()
        trailer = f.read(4)
        if len(trailer) < 4:
            raise ValueError(f"{path}: missing 4-byte trailer after directory")
        post_gap_len = files_start - (dir_end + 4)
        if post_gap_len < 0:
            raise ValueError(f"{path}: directory overlaps data (dir_end={dir_end}, FilesStart={files_start})")
        post_gap = f.read(post_gap_len)
        f.seek(0, 2)
        file_size = f.tell()
    # Validate data layout: blobs in position order, no overlaps.
    if any(e.positions_count == 0 for e in entries):
        raise ValueError(f"{path}: entry with zero positions")
    by_pos = sorted(entries, key=lambda e: e.positions[0])
    tail = file_size - files_start
    prev_end = 0
    for e in by_pos:
        if e.positions[0] < prev_end:
            raise ValueError(f"{path}: overlapping data at entry {e.index} ({e.path})")
        # multi-position entries: only positions[0] is treated as the blob start
        prev_end = e.positions[0] + e.stored_len
        if prev_end > tail:
            raise ValueError(f"{path}: entry {e.index} ({e.path}) data extends past EOF")
    return ParsedIpk(path, head, files_start, files_count, pack_count, entries,
                     trailer, post_gap, file_size, tail - prev_end)


def _resolve_key(entries, key):
    key = key.replace("\\", "/")
    exact = [e for e in entries if e.path == key]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise ValueError(f"path {key!r} matches {len(exact)} entries; refusing ambiguous replacement")
    suffix = [e for e in entries if e.path.endswith("/" + key)]
    if len(suffix) == 1:
        return suffix[0]
    if len(suffix) > 1:
        raise ValueError(f"suffix {key!r} matches {len(suffix)} entries: "
                         + ", ".join(e.path for e in suffix[:5]) + "; use the full internal path")
    near = [e.path for e in entries if key in e.path][:5]
    hint = (" near matches: " + ", ".join(near)) if near else ""
    raise ValueError(f"no entry matches {key!r}.{hint}")


def _build_plan(parsed, replacements):
    """replacements: {internal_path: new_uncompressed_bytes}. Returns plan dict + per-entry new fields."""
    if not replacements:
        raise ValueError("no replacements given")
    resolved = {}
    for key, data in replacements.items():
        e = _resolve_key(parsed.entries, key)
        if e.index in resolved:
            raise ValueError(f"multiple replacement keys resolve to entry {e.index} ({e.path})")
        if e.positions_count != 1:
            raise ValueError(f"entry {e.index} ({e.path}) has {e.positions_count} positions; "
                             "replacing multi-position entries is not supported")
        data = bytes(data)
        stored = zlib.compress(data) if e.compressed else data
        resolved[e.index] = dict(entry=e, new_orig=len(data), new_comp=(len(stored) if e.compressed else 0),
                                 stored=stored)
    # New positions: position order preserved, original gaps preserved.
    by_pos = sorted(parsed.entries, key=lambda e: e.positions[0])
    new_pos0 = {}
    cursor = by_pos[0].positions[0]  # preserve leading gap relative to FilesStart
    prev_old_end = by_pos[0].positions[0]
    for i, e in enumerate(by_pos):
        if i > 0:
            gap = e.positions[0] - prev_old_end
            cursor += gap
        new_pos0[e.index] = cursor
        new_len = len(resolved[e.index]["stored"]) if e.index in resolved else e.stored_len
        cursor += new_len
        prev_old_end = e.positions[0] + e.stored_len
    # Directory size (unchanged in practice: paths and position counts fixed-width).
    def entry_dir_len(e):
        n = (4 if e.index > 0 else 0) + 12 + 8 + 8 * e.positions_count \
            + 4 + len(e.dir_bytes) + 4 + len(e.file_bytes) + 4
        return n
    old_dir_len = len(parsed.header_bytes) + sum(entry_dir_len(e) for e in parsed.entries) \
        + len(parsed.trailer_bytes) + len(parsed.post_dir_gap)
    assert old_dir_len == parsed.files_start, (old_dir_len, parsed.files_start)
    new_files_start = old_dir_len  # serialized directory has identical length
    plan = dict(
        src=str(parsed.path), file_size_old=parsed.file_size,
        file_size_new=new_files_start + cursor + parsed.tail_pad_len,
        files_start_old=parsed.files_start, files_start_new=new_files_start,
        dir_len_old=old_dir_len, dir_len_new=new_files_start,
        entries=len(parsed.entries),
        replaced=[dict(path=r["entry"].path, index=r["entry"].index,
                       old_orig=r["entry"].orig_size, old_comp=r["entry"].comp_size,
                       new_orig=r["new_orig"], new_comp=r["new_comp"],
                       old_pos=r["entry"].positions[0], new_pos=new_pos0[r["entry"].index],
                       stored_delta=(len(r["stored"]) - r["entry"].stored_len))
                  for r in (resolved[i] for i in sorted(resolved))],
        shifted=sum(1 for e in parsed.entries if new_pos0[e.index] != e.positions[0]),
        tail_pad_len=parsed.tail_pad_len,
    )
    return plan, resolved, new_pos0, by_pos


def _serialize_directory(parsed, resolved, new_pos0, new_files_start):
    out = bytearray(parsed.header_bytes)
    if new_files_start != parsed.files_start:
        struct.pack_into(">I", out, 12, new_files_start)
    for e in parsed.entries:
        if e.index > 0:
            out += e.lead_bytes
        r = resolved.get(e.index)
        orig = r["new_orig"] if r else e.orig_size
        comp = r["new_comp"] if r else e.comp_size
        out += struct.pack(">3I", e.positions_count, orig, comp)
        out += e.flush_bytes
        base = new_pos0[e.index]
        for p in e.positions:
            out += struct.pack(">Q", base + (p - e.positions[0]))
        out += struct.pack(">I", len(e.dir_bytes)) + e.dir_bytes
        out += struct.pack(">I", len(e.file_bytes)) + e.file_bytes
        out += e.hash_bytes
    out += parsed.trailer_bytes
    out += parsed.post_dir_gap
    assert len(out) == new_files_start, (len(out), new_files_start)
    return bytes(out)


def _copy_exact(fin, fout, n):
    remaining = n
    while remaining > 0:
        chunk = fin.read(min(CHUNK, remaining))
        if not chunk:
            raise ValueError("unexpected EOF while copying entry data")
        fout.write(chunk)
        remaining -= len(chunk)


def repack_ipk(src, replacements, dst, dry_run=False, in_place=False):
    """Rebuild `src` IPK with `replacements` {internal_path: bytes} written to `dst`.

    Returns the plan dict (see _build_plan). With dry_run=True nothing is written.
    `dst` may equal `src` only with in_place=True (temp file + os.replace).
    """
    src = pathlib.Path(src)
    dst = pathlib.Path(dst) if dst is not None else None
    parsed = parse_raw_ipk(src)
    plan, resolved, new_pos0, by_pos = _build_plan(parsed, replacements)
    plan["dry_run"] = dry_run
    if dry_run:
        return plan
    if dst is None:
        raise ValueError("destination required unless dry_run")
    same = dst.resolve() == src.resolve()
    if same and not in_place:
        raise ValueError("destination equals source; pass in_place=True / --in-place to replace atomically via a temp file")
    write_path = dst
    tmp_path = None
    if same:
        tmp_path = dst.with_name(dst.name + ".repack-tmp")
        write_path = tmp_path
    write_path.parent.mkdir(parents=True, exist_ok=True)
    directory = _serialize_directory(parsed, resolved, new_pos0, plan["files_start_new"])
    try:
        with open(src, "rb") as fin, open(write_path, "wb") as fout:
            fout.write(directory)
            cursor_rel = 0  # read cursor in data region (relative to old FilesStart)
            for e in by_pos:
                gap = e.positions[0] - cursor_rel
                if gap < 0:
                    raise ValueError(f"negative gap before entry {e.index}")
                if gap:
                    fin.seek(parsed.files_start + cursor_rel)
                    _copy_exact(fin, fout, gap)
                    cursor_rel += gap
                # blob
                fin.seek(parsed.files_start + cursor_rel)
                r = resolved.get(e.index)
                if r:
                    fout.write(r["stored"])
                    fin.seek(parsed.files_start + cursor_rel + e.stored_len)
                else:
                    _copy_exact(fin, fout, e.stored_len)
                cursor_rel += e.stored_len
            # tail padding after last blob, verbatim
            if parsed.tail_pad_len:
                fin.seek(parsed.files_start + cursor_rel)
                _copy_exact(fin, fout, parsed.tail_pad_len)
        if same:
            pathlib.Path(tmp_path).replace(dst)
    except Exception:
        if tmp_path and pathlib.Path(tmp_path).exists():
            pathlib.Path(tmp_path).unlink()
        raise
    plan["dst"] = str(dst)
    plan["sha256_new"] = hashlib.sha256(pathlib.Path(dst).read_bytes()).hexdigest() \
        if pathlib.Path(dst).stat().st_size < 256 * 1024 * 1024 else "(skipped: >256MB, see test report)"
    return plan


# Backwards-friendly aliases
plan_repack = lambda src, replacements: repack_ipk(src, replacements, None, dry_run=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Replace entry contents inside an UbiArt .ipk (see module docstring).")
    ap.add_argument("src", help="source .ipk (opened read-only unless --in-place)")
    ap.add_argument("dst", nargs="?", help="destination .ipk (omit with --dry-run or --in-place)")
    ap.add_argument("--replace", action="append", default=[], metavar="INTERNAL_PATH=LOCAL_FILE",
                    help="replace entry contents with LOCAL_FILE bytes (repeatable)")
    ap.add_argument("--dry-run", action="store_true", help="compute and print the plan only; write nothing")
    ap.add_argument("--in-place", action="store_true", help="replace SRC via a temp file in the same directory")
    args = ap.parse_args(argv)
    if not args.replace:
        ap.error("at least one --replace INTERNAL_PATH=LOCAL_FILE is required")
    if args.in_place and args.dst:
        ap.error("--in-place does not take a DST argument")
    if not args.in_place and not args.dry_run and not args.dst:
        ap.error("DST is required unless --dry-run or --in-place")
    replacements = {}
    for spec in args.replace:
        if "=" not in spec:
            ap.error(f"--replace expects INTERNAL_PATH=LOCAL_FILE, got {spec!r}")
        key, local = spec.split("=", 1)
        replacements[key] = pathlib.Path(local).read_bytes()
    dst = args.src if args.in_place else args.dst
    try:
        plan = repack_ipk(args.src, replacements, dst, dry_run=args.dry_run, in_place=args.in_place)
    except (ValueError, FileNotFoundError) as ex:
        print(f"error: {ex}", file=sys.stderr)
        return 2
    print(f"source:          {plan['src']} ({plan['file_size_old']} bytes, {plan['entries']} entries)")
    print(f"FilesStart:      {plan['files_start_old']} -> {plan['files_start_new']} "
          f"(directory {plan['dir_len_old']} -> {plan['dir_len_new']})")
    for r in plan["replaced"]:
        print(f"replace [{r['index']}] {r['path']}")
        print(f"  orig {r['old_orig']} -> {r['new_orig']}, stored/comp {r['old_comp']} -> {r['new_comp']} "
              f"(stored delta {r['stored_delta']:+d}), pos {r['old_pos']} -> {r['new_pos']}")
    print(f"shifted entries: {plan['shifted']}   projected size: {plan['file_size_new']} "
          f"(delta {plan['file_size_new'] - plan['file_size_old']:+d})")
    if args.dry_run:
        print("dry-run: nothing written")
    else:
        print(f"written:         {plan['dst']} ({plan['file_size_new']} bytes)")
        if "sha256_new" in plan:
            print(f"sha256:          {plan['sha256_new']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
