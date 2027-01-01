#!/usr/bin/env py
"""Parse UbiArt localisation.loc8 (Rayman Legends PC).

Observed layout (all integers big-endian u32):
  u32 section_count (13)
  u32 lang_code[0] (0)
  for each section i:
    u32 entry_count (1719)
    entry_count * { u32 id, u32 byte_len, utf8 bytes (no NUL) }
    if not last: u32 lang_code[i+1]
  trailer: raw trailing bytes (preserved verbatim on rebuild)

Language codes observed: 0=en, 1=fr, 3=de, 4=es, 5=it, 10=pl,
11=ru, 12=nl, 13=da, 14=nb, 15=sv, 16=fi, 17=pt-BR.
Codes 2,6,7,8,9 are absent in this PC file (hypothesis: other
platforms/languages; Arabic not present -- to confirm in exe).
"""
import csv
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(r"G:\Games\RaymanLegends")
SRC = ROOT / "EngineData" / "Localisation" / "localisation.loc8"
WORK = ROOT / "_arabic_work"
LANG_NAMES = {0: "en", 1: "fr", 3: "de", 4: "es", 5: "it", 10: "pl",
              11: "ru", 12: "nl", 13: "da", 14: "nb", 15: "sv",
              16: "fi", 17: "pt-BR"}


def u32(buf, off):
    return int.from_bytes(buf[off:off + 4], "big")


def parse(buf):
    sections = []
    n = u32(buf, 0)
    lang = u32(buf, 4)
    off = 8
    for i in range(n):
        cnt = u32(buf, off); off += 4
        entries = []
        for _ in range(cnt):
            _id = u32(buf, off); off += 4
            ln = u32(buf, off); off += 4
            entries.append((_id, buf[off:off + ln].decode("utf-8")))
            off += ln
        sections.append({"lang": lang, "entries": entries})
        if i + 1 < n:
            lang = u32(buf, off); off += 4
    return sections, buf[off:]


def rebuild(sections, trailer):
    out = bytearray()
    out += len(sections).to_bytes(4, "big")
    for i, s in enumerate(sections):
        out += s["lang"].to_bytes(4, "big")
        out += len(s["entries"]).to_bytes(4, "big")
        for _id, text in s["entries"]:
            b = text.encode("utf-8")
            out += _id.to_bytes(4, "big") + len(b).to_bytes(4, "big") + b
    out += trailer
    return bytes(out)


def main():
    buf = SRC.read_bytes()
    print(f"size={len(buf)} sha256={hashlib.sha256(buf).hexdigest()}")
    sections, trailer = parse(buf)
    print(f"sections={len(sections)} trailer_len={len(trailer)}")
    print(f"trailer_hex={trailer.hex(' ')}")
    rebuilt = rebuild(sections, trailer)
    print(f"roundtrip_identical={rebuilt == buf}")
    assert rebuilt == buf, "round-trip mismatch!"

    ext = WORK / "extracted"
    ext.mkdir(parents=True, exist_ok=True)
    by_lang = {}
    for s in sections:
        name = LANG_NAMES.get(s["lang"], f"lang{s['lang']}")
        by_lang[name] = {str(i): t for i, t in s["entries"]}
        (ext / f"loc8_{name}.json").write_text(
            json.dumps(by_lang[name], ensure_ascii=False, indent=1),
            encoding="utf-8")
        print(f"lang {s['lang']:>2} {name:<6} entries={len(s['entries'])} "
              f"first_id={s['entries'][0][0]} last_id={s['entries'][-1][0]} "
              f"sample={s['entries'][2][1]!r}")

    # check identical id sequence across sections
    ref = [i for i, _ in sections[0]["entries"]]
    for s in sections[1:]:
        assert [i for i, _ in s["entries"]] == ref, f"id order differs lang={s['lang']}"
    print("id sequence identical across all sections: True")

    # aligned translation table: id, reference (en), arabic (empty to fill)
    en = by_lang["en"]
    with open(ext / "translation_table.tsv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "english", "arabic"])
        for _id in ref:
            w.writerow([_id, en[str(_id)].replace("\t", " ").replace("\r", " "), ""])
    print(f"wrote {ext / 'translation_table.tsv'} rows={len(ref)}")


if __name__ == "__main__":
    main()
