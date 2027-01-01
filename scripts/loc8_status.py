import hashlib
import json
import pathlib

ROOT = pathlib.Path(r"G:\Games\RaymanLegends")
WORK = ROOT / "_arabic_work"


def sha(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest() if pathlib.Path(p).exists() else None


en_path = WORK / "extracted" / "loc8_en.json"
ar_path = WORK / "translated" / "loc8_ar.json"
en = json.loads(en_path.read_text(encoding="utf-8")) if en_path.exists() else {}
ar = json.loads(ar_path.read_text(encoding="utf-8")) if ar_path.exists() else {}
filled = [k for k, v in ar.items() if isinstance(v, str) and v.strip()]
empty_en = [k for k, v in en.items() if v == ""]
status = {
    "total_strings": len(en),
    "arabic_filled": len(filled),
    "arabic_remaining": len([k for k, v in en.items() if v != "" and not (ar.get(k) or "").strip()]),
    "empty_english_ids": empty_en,
    "game_loc8_sha256": sha(ROOT / "EngineData" / "Localisation" / "localisation.loc8"),
    "backup_loc8_sha256": sha(WORK / "backup_original" / "localisation.loc8.orig"),
    "backup_securefat_sha256": sha(WORK / "backup_original" / "secure_fat.gf.orig"),
    "backup_matches_game_loc8": sha(ROOT / "EngineData" / "Localisation" / "localisation.loc8")
    == sha(WORK / "backup_original" / "localisation.loc8.orig"),
}
print(json.dumps(status, ensure_ascii=False, indent=1))
