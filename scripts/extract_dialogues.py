#!/usr/bin/env py
"""Extract Bubble Dreamer dialogue .wav.ckd (RAKI/MS-ADPCM) -> playable WAV.

RAKI layout (vgmstream ubi_raki.c): u32be version@0(=11), 'RAKI'@4,
platform 'Win '@12, 'adpc'@16, headerSize@20 LE, dataStart@24 LE,
chunkCount@28 LE, unk@32, chunk table @36 (12B each: id, offset,
size — LE offsets/sizes), fmt chunk @60 (MS-ADPCM fmt, 50B),
data @110. Decode MS-ADPCM mono/stereo blocks.
"""
import pathlib
import struct
import sys
import wave

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from ipk_extract import parse_entries, extract  # noqa: E402

ROOT = pathlib.Path(r"G:\Games\RaymanLegends")
WORK = ROOT / "_arabic_work"
DESKTOP = pathlib.Path(r"C:\Users\ghenemi\Desktop\RaymanLegends_Dialogues_Audio")
COEFS = [(256, 0), (512, -256), (0, 0), (192, 64), (240, 0), (460, -208), (392, -232)]
ADAPT = [230, 230, 230, 230, 307, 409, 512, 614, 768, 614, 512, 409, 307, 230, 230, 230]


def decode_msadpcm(data, block_align, channels, samples_per_block):
    # MS-ADPCM block header: bCoefficient[channel] bytes first, then per
    # channel (delta u16, sample1 i16, sample2 i16). Data nibbles are
    # high-first, interleaved per channel per sample frame.
    out = []
    for boff in range(0, len(data), block_align):
        blk = data[boff:boff + block_align]
        hdr = 7 * channels
        if len(blk) < hdr:
            break
        chans = []
        for ch in range(channels):
            bcoef = blk[ch]
            # grouped fields: all deltas, then all sample1s, then sample2s
            base = channels + ch * 2
            delta = struct.unpack("<H", blk[base:base + 2])[0]
            s1 = struct.unpack("<h", blk[base + channels * 2:base + channels * 2 + 2])[0]
            s2 = struct.unpack("<h", blk[base + channels * 4:base + channels * 4 + 2])[0]
            chans.append([bcoef, delta, s1, s2])  # [coef, delta, prev, recent]
        nibbles = []
        for byte in blk[hdr:]:
            nibbles.append(byte >> 4)
            nibbles.append(byte & 15)
        seqs = [[c[2], c[3]] for c in chans]
        deltas = [c[1] for c in chans]
        for fi in range(samples_per_block - 2):
            for ch in range(channels):
                ni = fi * channels + ch
                if ni >= len(nibbles):
                    break
                nib = nibbles[ni]
                diff = nib - 16 if nib >= 8 else nib
                bcoef = chans[ch][0]
                c1, c2 = COEFS[bcoef] if bcoef < 7 else COEFS[0]
                prev, recent = seqs[ch][-2], seqs[ch][-1]
                pred = (recent * c1 + prev * c2) >> 8
                ns = max(-32768, min(32767, pred + diff * deltas[ch]))
                seqs[ch].append(ns)
                deltas[ch] = max(16, (deltas[ch] * ADAPT[abs(diff) & 15]) >> 8)
        for i in range(samples_per_block):
            for ch in range(channels):
                out.append(seqs[ch][i] if i < len(seqs[ch]) else 0)
    return out


def convert(ckd_bytes):
    assert ckd_bytes[4:8] == b"RAKI", ckd_bytes[:8]
    header_size = struct.unpack("<I", ckd_bytes[20:24])[0]
    data_start = struct.unpack("<I", ckd_bytes[24:28])[0]
    fmt_off = struct.unpack("<I", ckd_bytes[40:44])[0]
    _tag, channels, rate = struct.unpack("<HHI", ckd_bytes[fmt_off:fmt_off + 8])
    block_align = struct.unpack("<H", ckd_bytes[fmt_off + 12:fmt_off + 14])[0]
    spb = struct.unpack("<H", ckd_bytes[fmt_off + 18:fmt_off + 20])[0]
    data = ckd_bytes[data_start:]
    samples = decode_msadpcm(data, block_align, channels, spb)
    return rate, channels, samples


def main():
    info = parse_entries(WORK / "backup_original" / "ipk" / "Bundle_PC.ipk.orig")
    entries = [e for e in info["entries"] if "800_dials" in e["path"]]
    print(f"800_dials entries: {len(entries)}")
    # loc8 index: path string -> id (original English loc8 from backup)
    sys.path.insert(0, str(WORK / "scripts"))
    from parse_loc8 import parse as parse_loc8
    orig_loc8 = (ROOT / "_arabic_work" / "backup_original" / "localisation.loc8.orig").read_bytes()
    sections, _t = parse_loc8(orig_loc8)
    en = {i: t for i, t in sections[0]["entries"]}
    path_to_id = {}
    for _id, text in en.items():
        if text.endswith(".wav"):
            path_to_id[pathlib.Path(text).name] = _id
    print(f"loc8 wav-path ids: {len(path_to_id)}")

    DESKTOP.mkdir(parents=True, exist_ok=True)
    index = ["file\tduration_sec\tsample_rate\tchannels\tloc8_id\tipk_path"]
    for e in entries:
        raw = extract(WORK / "backup_original" / "ipk" / "Bundle_PC.ipk.orig", e,
                      WORK / "reports" / "tmp_vox.bin")
        rate, channels, samples = convert(raw)
        name = pathlib.Path(e["path"]).name
        assert name.endswith(".wav.ckd"), name
        out_name = name[:-4]
        sub = "eng_bubbledreamer" if "localized_files" in e["path"] else "temp_talks"
        out_dir = DESKTOP / sub
        out_dir.mkdir(exist_ok=True)
        out_path = out_dir / out_name
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(rate)
            wf.writeframes(struct.pack("<%dh" % len(samples), *samples))
        dur = len(samples) / channels / rate
        rms = (sum(s * s for s in samples) / max(1, len(samples))) ** 0.5
        loc_id = path_to_id.get(out_name, "")
        index.append(f"{sub}/{out_name}\t{dur:.2f}\t{rate}\t{channels}\t{loc_id}\t{e['path']}")
        print(f"{out_name}: {dur:.2f}s rate={rate} ch={channels} rms={rms:.0f} loc8_id={loc_id}")
    (DESKTOP / "INDEX.tsv").write_text("\n".join(index), encoding="utf-8")
    (DESKTOP / "README.txt").write_text(
        "Rayman Legends — extracted dialogue audio (Bubble Dreamer voice lines)\n"
        "Source: Bundle_PC.ipk (800_dials), RAKI/MS-ADPCM converted to WAV PCM.\n"
        "eng_bubbledreamer/: 30 localized voice clips referenced by loc8 wav-path strings.\n"
        "temp_talks/: 15 temp talk/think clips.\n"
        "Note: no .srt subtitle files exist in the game. See INDEX.tsv for loc8 id mapping.\n",
        encoding="utf-8")
    print("Desktop folder:", DESKTOP)


if __name__ == "__main__":
    main()
