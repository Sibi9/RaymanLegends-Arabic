#!/usr/bin/env py
"""Build the publishable Arabic localization package from the INSTALLED
game files (single source of truth = what's in the game dir right now).
Only extracted font/font-effect data + our loc8/SRT are included.
No original game data blobs are copied.
"""
import hashlib
import json
import pathlib
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from ipk_extract import parse_entries, extract  # noqa: E402

ROOT = pathlib.Path(r"G:\Games\RaymanLegends")
WORK = ROOT / "_arabic_work"
REL = WORK / "release" / "RaymanLegends-Arabic"
FILES = REL / "files"
FILES.mkdir(parents=True, exist_ok=True)
TMP = WORK / "reports" / "release_tmp.bin"


def take(ipk, suffix, dest_name):
    info = parse_entries(ipk)
    e = [x for x in info["entries"] if x["path"].endswith(suffix)]
    assert len(e) == 1, (suffix, len(e))
    data = extract(ipk, e[0], TMP)
    (FILES / dest_name).write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    print(f"{dest_name}: {len(data)} bytes sha256={sha[:16]}...")
    return sha


hashes = {}
hashes["font02.tfn.ckd"] = take(ROOT / "Bundle_PC.ipk", "/font02.tfn.ckd", "font02.tfn.ckd")
hashes["font02_0.tga.ckd"] = take(ROOT / "persistentLoading_PC.ipk", "/font02_0.tga.ckd", "font02_0.tga.ckd")
hashes["fonteffectpresets.isg.ckd"] = take(
    ROOT / "Bundle_PC.ipk", "/fonteffectpresets.isg.ckd", "fonteffectpresets.isg.ckd")

for src, name in [
    (ROOT / "EngineData" / "Localisation" / "localisation.loc8", "localisation.loc8"),
    (ROOT / "video" / "cine_gameintro.srt", "cine_gameintro.srt"),
]:
    data = src.read_bytes()
    (FILES / name).write_bytes(data)
    hashes[name] = hashlib.sha256(data).hexdigest()
    print(f"{name}: {len(data)} bytes sha256={hashes[name][:16]}...")

# translation sources (JSON) — our own work product
srcdir = REL / "src"
srcdir.mkdir(exist_ok=True)
for name in ["loc8_ar.json", "loc8_ar_shaped.json"]:
    shutil.copy(WORK / "translated" / name, srcdir / name)
for f in sorted((WORK / "translated" / "long_batches").glob("*_ar.json")):
    shutil.copy(f, srcdir / f.name)
print("src json copied")

# scripts (our tooling, MIT-style credit to wukko noted in README)
sdir = REL / "scripts"
sdir.mkdir(exist_ok=True)
for name in ["parse_loc8.py", "build_loc8.py", "arabic_shape.py", "ipk_extract.py",
             "ipk_repack.py", "font_build_final.py", "loc8_status.py",
             "extract_dialogues.py", "make_release.py"]:
    p = WORK / "scripts" / name
    if p.exists():
        shutil.copy(p, sdir / name)
print("scripts copied")

meta = {
    "package": "Rayman Legends Arabic localization",
    "version": "1.0",
    "game_sha256_original_loc8": "1320f7fd12840d1928c51511d3b6ce6119335c1a5b7d97c912b9f5779641df4d",
    "files_sha256": hashes,
    "strings_translated": 1713,
    "note": ("Requires Rayman Legends PC. Arabic occupies the Finnish (16) "
             "language slot; installer backs up touched files to "
             "_arabic_backup and sets codex.ini Language=finnish when present, "
             "plus cmdline.txt with language=16 as fallback."),
}
(REL / "RELEASE.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
print("release dir:", REL)
