#!/usr/bin/env py
"""Phase 1+2 of PLAN_arabic_font: expanded atlas 2048x1024 + new TFN.

- Left half of atlas = original mip0 (original BC2 blocks reused verbatim).
- Right half: shelf-packed Arabic presentation glyphs (Arial calibrated).
- All mips regenerated for levels>=1; mip0 right half BC2-encoded
  (white endpoints, rounded alpha nibbles).
- TFN: seg17 scaleW 1024->2048, glyphCount += N, f4 recomputed
  (align4(384+15) + 148*pages + 40*chars + 8 slack; pages=1),
  N records appended (44B BE each).
Outputs: extracted/fonts/final/
"""
import json
import pathlib
import struct
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from tfn_parse import parse_tfn  # noqa: E402
from PIL import Image, ImageFont  # noqa: E402

ROOT = pathlib.Path(r"G:\Games\RaymanLegends")
WORK = ROOT / "_arabic_work"
FONTS = WORK / "extracted" / "fonts"
OUT = FONTS / "final"
OUT.mkdir(parents=True, exist_ok=True)
ARIAL = r"C:\Windows\Fonts\arial.ttf"
HARAKAT = {0x064B, 0x064C, 0x064D, 0x064E, 0x064F, 0x0650, 0x0651, 0x0652, 0x0670}
ASSUMED_BASE_ADV = 38


def encode_bc2(px):
    ab = bytearray(8)
    for i, (_r, _g, _b, a) in enumerate(px):
        ab[i // 2] |= (min(15, (a + 8) // 17) & 15) << ((i % 2) * 4)
    return bytes(ab) + struct.pack("<HHI", 0xFFFF, 0xFFFF, 0)


def decode_bc2_block(blk):
    alphas = blk[:8]
    c0, c1 = struct.unpack("<HH", blk[8:12])
    idx = struct.unpack("<I", blk[12:16])[0]

    def c565(v):
        return (((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63,
                (v & 31) * 255 // 31)

    cols = [c565(c0), c565(c1)]
    if c0 > c1:
        cols.append(tuple((2 * a + b) // 3 for a, b in zip(cols[0], cols[1])))
        cols.append(tuple((a + 2 * b) // 3 for a, b in zip(cols[0], cols[1])))
    else:
        cols.append(tuple((a + b) // 2 for a, b in zip(cols[0], cols[1])))
        cols.append((0, 0, 0))
    out = []
    for i in range(16):
        r, g, b = cols[(idx >> (i * 2)) & 3]
        a = ((alphas[i // 2] >> ((i % 2) * 4)) & 15) * 17
        out.append((r, g, b, a))
    return out


def calibrate():
    best = None
    for size in range(80, 121):
        f = ImageFont.truetype(ARIAL, size)
        m, _o = f.getmask2("A")
        bb = m.getbbox()
        h = bb[3] - bb[1] if bb else 0
        if best is None or abs(h - 67) < abs(best[1] - 67):
            best = (size, h)
    print(f"Arial size={best[0]} A-ink-h={best[1]}")
    return ImageFont.truetype(ARIAL, best[0])


def metrics(font, ch):
    mask, (ox, oy) = font.getmask2(ch, mode="L")
    bbox = mask.getbbox()
    if bbox is None:
        return None
    trimmed = mask.crop(bbox)
    ascent, _d = font.getmetrics()
    return {"mask": trimmed, "w": trimmed.size[0], "h": trimmed.size[1],
            "ink_left": ox + bbox[0], "ink_above": ascent - (oy + bbox[1]),
            "advance": font.getlength(ch)}


def main():
    # ---- needed glyphs ----
    orig_ar = json.loads((WORK / "translated" / "loc8_ar.json").read_text(encoding="utf-8"))
    shaped = json.loads((WORK / "translated" / "loc8_ar_shaped.json").read_text(encoding="utf-8"))
    filled = [k for k, v in orig_ar.items() if v.strip()]
    need = sorted({ord(c) for k in filled for c in shaped[k] if ord(c) > 127})
    parsed0 = parse_tfn(str(FONTS / "font02.tfn.ckd"))
    existing = {g["codepoint"] for g in parsed0["glyphs"]}
    # Exclude CJK (U+3000-9FFF, U+FF01): only from icon-test string 5909
    # and junk 6479; original font lacks them too (Japanese uses font02_jap).
    wanted = [c for c in need if c not in existing
              and not (0x3000 <= c <= 0x9FFF or c == 0xFF01)]
    print(f"non-ascii needed={len(need)} already-in-font={len(need)-len(wanted)} new={len(wanted)}")

    font = calibrate()
    mets = {}
    skipped = []
    for cp in wanted:
        m = metrics(font, chr(cp))
        if m is None or m["w"] == 0:
            skipped.append(cp)
            print(f"SKIP U+{cp:04X} (no Arial glyph)")
            continue
        mets[cp] = m
    added = sorted(mets)
    print(f"actually adding {len(added)} glyphs; skipped={skipped}")

    # ---- atlas canvas ----
    atlas0 = (FONTS / "font02_0.tga.ckd").read_bytes()
    dds0_off = atlas0.find(b"DDS ")
    orig_mip0 = atlas0[dds0_off + 128: dds0_off + 128 + 1048576]
    canvas = Image.new("RGBA", (2048, 1024), (0, 0, 0, 0))
    orig_img = Image.new("RGBA", (1024, 1024))
    for by in range(256):
        for bx in range(256):
            px = decode_bc2_block(orig_mip0[(by * 256 + bx) * 16:(by * 256 + bx) * 16 + 16])
            for i, rgba in enumerate(px):
                orig_img.putpixel((bx * 4 + i % 4, by * 4 + i // 4), rgba)
    canvas.paste(orig_img, (0, 0))

    # ---- shelf pack right half ----
    records = {}
    x, y, shelf_h = 1030, 4, 0
    for cp in added:
        m = mets[cp]
        rw, rh = m["w"] + 4, m["h"] + 4
        if x + rw > 2044:
            x = 1030
            y += shelf_h + 6
            shelf_h = 0
        if y + rh > 1020:
            sys.exit(f"no atlas space for U+{cp:04X} at y={y}")
        # paste ink
        for yy in range(m["h"]):
            for xx in range(m["w"]):
                a = m["mask"].getpixel((xx, yy))
                if a:
                    canvas.putpixel((x + 2 + xx, y + 2 + yy), (255, 255, 255, a))
        if cp in HARAKAT:
            left = int(round(m["ink_left"])) - 2 - (ASSUMED_BASE_ADV + m["w"]) // 2
            adv = 0
        else:
            left = int(round(m["ink_left"])) - 2
            adv = int(round(m["advance"]))
        top = 92 - int(round(m["ink_above"])) - 2
        records[cp] = {"cp": cp, "x": x, "y": y, "w": rw, "h": rh,
                       "left": left, "top": top, "advance": adv}
        x += rw + 6
        shelf_h = max(shelf_h, rh)
    print(f"packed right half: y_end={y + shelf_h}")

    # ---- encode DDS mips ----
    levels = []
    w, h = 2048, 1024
    cur = canvas
    first = True
    while True:
        levels.append(cur)
        if w == 1 and h == 1:
            break
        w = max(1, w // 2)
        h = max(1, h // 2)
        cur = cur.resize((w, h), Image.LANCZOS)
        first = False
    assert len(levels) == 12, len(levels)
    mip_bytes = []
    for li, lvl in enumerate(levels):
        lw, lh = lvl.size
        bw, bh = (lw + 3) // 4, (lh + 3) // 4
        buf = bytearray(bw * bh * 16)
        for by in range(bh):
            for bx in range(bw):
                if li == 0 and bx < 256:
                    # reuse original compressed block verbatim (left half)
                    src = orig_mip0[(by * 256 + bx) * 16:(by * 256 + bx) * 16 + 16]
                    buf[(by * bw + bx) * 16:(by * bw + bx) * 16 + 16] = src
                    continue
                px = []
                for i in range(16):
                    px_x, px_y = bx * 4 + i % 4, by * 4 + i // 4
                    px.append(lvl.getpixel((min(px_x, lw - 1), min(px_y, lh - 1))))
                buf[(by * bw + bx) * 16:(by * bw + bx) * 16 + 16] = encode_bc2(px)
        mip_bytes.append(bytes(buf))
    total_mips = sum(len(b) for b in mip_bytes)
    print("mip sizes:", [len(b) for b in mip_bytes], "total", total_mips)

    dds_hdr = bytearray(atlas0[dds0_off:dds0_off + 128])
    struct.pack_into("<I", dds_hdr, 16, 2048)          # dwWidth
    struct.pack_into("<I", dds_hdr, 20, len(mip_bytes[0]))  # dwPitchOrLinearSize
    struct.pack_into("<I", dds_hdr, 28, len(mip_bytes))     # dwMipMapCount = 12
    tex_hdr = bytearray(atlas0[:52])
    raw_size = 128 + total_mips
    struct.pack_into(">I", tex_hdr, 12, raw_size)
    struct.pack_into(">H", tex_hdr, 16, 2048)
    struct.pack_into(">I", tex_hdr, 24, raw_size)
    alpha = canvas.getchannel("A")
    hist = alpha.histogram()
    struct.pack_into(">I", tex_hdr, 32, hist[255])
    struct.pack_into(">I", tex_hdr, 36, hist[0])
    new_atlas = bytes(tex_hdr) + bytes(dds_hdr) + b"".join(mip_bytes)
    (OUT / "font02_0.tga.ckd").write_bytes(new_atlas)
    print(f"atlas written {len(new_atlas)} bytes (orig 1398308)")

    # left-half pixel identity check (mip0 canvas vs original decoded)
    diff = 0
    for yy in range(1024):
        for xx in range(0, 1024, 7):
            if canvas.getpixel((xx, yy)) != orig_img.getpixel((xx, yy)):
                diff += 1
    print("left-half sampled pixel diffs (should be 0):", diff)

    # ---- TFN build ----
    tfn = bytearray((FONTS / "font02.tfn.ckd").read_bytes())
    struct.pack_into(">i", tfn, 110, 2048)  # seg17 scaleW
    new_count = parsed0["glyph_count"] + len(added)
    struct.pack_into(">i", tfn, 204, new_count)
    f4 = 400 + 148 + 40 * new_count + 8
    struct.pack_into(">i", tfn, 4, f4)
    print(f"glyphCount {parsed0['glyph_count']} -> {new_count}; f4 -> {f4}")
    for cp in added:
        r = records[cp]
        tfn += struct.pack(">11i", 40, cp, r["x"], r["y"], r["w"], r["h"],
                           r["left"], r["top"], r["advance"], 0, 15)
    (OUT / "font02.tfn.ckd").write_bytes(bytes(tfn))
    rp = parse_tfn(str(OUT / "font02.tfn.ckd"))
    print(f"reparse glyphs={rp['glyph_count']} file={len(tfn)}")
    # overlap check new vs all
    allr = rp["glyphs"]
    bad = 0
    for g in allr:
        if g["x"] + g["w"] > 2048 or g["y"] + g["h"] > 1024:
            bad += 1
            print("OUT OF BOUNDS", g)
    print("out-of-bounds records:", bad)
    missing = [hex(c) for c in added if c not in {g["codepoint"] for g in allr}]
    print("missing after reparse:", missing)

    # ---- visual proof sheet: render sample shaped words via records on canvas ----
    sheet_words = ["4622", "4590", "4620", "4589", "4834", "4649"]
    sheet = Image.new("RGBA", (1200, 90 * len(sheet_words)), (0, 0, 0, 255))
    by_cp = {g["codepoint"]: g for g in allr}
    for wi, wid in enumerate(sheet_words):
        s = shaped[wid]
        pen = 40
        line_top = wi * 90 + 10
        for ch in s:
            cp = ord(ch)
            g = by_cp.get(cp)
            if not g:
                continue
            crop = canvas.crop((g["x"], g["y"], g["x"] + g["w"], g["y"] + g["h"]))
            sheet.alpha_composite(crop, (pen + g["left"], line_top + g["top"]))
            pen += g["advance"]
    sheet.save(OUT / "final_words_sheet.png")
    canvas.crop((1024, 0, 2048, 1024)).save(OUT / "final_right_half.png")
    (OUT / "added_glyphs.json").write_text(json.dumps(
        {"added": added, "records": {hex(k): v for k, v in records.items()},
         "f4": f4, "glyph_count": new_count}, indent=1), encoding="utf-8")
    print("done ->", OUT)


if __name__ == "__main__":
    main()
