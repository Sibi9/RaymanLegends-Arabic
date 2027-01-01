#!/usr/bin/env py
"""Build an Arabic localisation.loc8 from a translation JSON.

Usage:
  py build_loc8.py --ar <loc8_ar.json> --target-lang-code 16 \
      --out <output.loc8> [--validate-only]

- <loc8_ar.json>: {"<id>": "<arabic text>", ...} for every id in the
  English section. Empty allowed only where English is empty.
- Only the target language section is replaced; every other section
  and the 84-byte trailer are preserved byte-for-byte.
- Validation: bracket tags ([actor:...], [m:1], [C:...], [icon:...]),
  {placeholders} and %-placeholders must match English exactly
  (same multiset per string); newline count must match.
"""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from parse_loc8 import parse, rebuild, LANG_NAMES  # noqa: E402

ROOT = pathlib.Path(r"G:\Games\RaymanLegends")
SRC = ROOT / "EngineData" / "Localisation" / "localisation.loc8"
TAG_RE = re.compile(r"\[[^\]]*\]|\{[^}]*\}|%[%a-zA-Z0-9_.]*")


def tokens(s):
    return collections.Counter(TAG_RE.findall(s))


def validate(ar, en):
    errors = []
    if set(ar) != set(en):
        errors.append(f"id set mismatch: missing={sorted(set(en)-set(ar))[:10]} "
                      f"extra={sorted(set(ar)-set(en))[:10]}")
    for _id, en_text in en.items():
        ar_text = ar.get(_id, "")
        if "\x00" in ar_text:
            errors.append(f"{_id}: NUL byte")
        if en_text == "":
            continue
        if ar_text.strip() == "":
            errors.append(f"{_id}: empty arabic for non-empty english")
            continue
        if tokens(ar_text) != tokens(en_text):
            errors.append(f"{_id}: tag mismatch en={dict(tokens(en_text))} "
                          f"ar={dict(tokens(ar_text))}")
        if ar_text.count("\n") != en_text.count("\n"):
            errors.append(f"{_id}: newline count {ar_text.count(chr(10))} != "
                          f"{en_text.count(chr(10))}")
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ar", required=True)
    ap.add_argument("--target-lang-code", type=int, default=16,
                    help="loc8 language code whose section is replaced (default 16=fi)")
    ap.add_argument("--out")
    ap.add_argument("--validate-only", action="store_true")
    args = ap.parse_args()

    buf = SRC.read_bytes()
    sections, trailer = parse(buf)
    by_lang = {s["lang"]: s for s in sections}
    if args.target_lang_code not in by_lang:
        sys.exit(f"target lang code {args.target_lang_code} not in file; "
                 f"available={sorted(by_lang)}")
    en = {str(i): t for i, t in by_lang[0]["entries"]}
    ar = json.loads(pathlib.Path(args.ar).read_text(encoding="utf-8"))
    ar = {str(k): v for k, v in ar.items()}

    errors = validate(ar, en)
    filled = sum(1 for k, v in ar.items() if v.strip())
    print(f"arabic_filled={filled}/{len(en)} errors={len(errors)}")
    for e in errors[:20]:
        print("ERR", e)
    if errors:
        sys.exit(1)
    if args.validate_only:
        print("VALIDATION OK (validate-only, nothing written)")
        return

    target = by_lang[args.target_lang_code]
    # preserve original id order of the target section
    target["entries"] = [(_id, ar[str(_id)]) for _id, _ in target["entries"]]
    out = rebuild(sections, trailer)
    # reparse sanity
    sections2, _ = parse(out)
    assert sections2[0]["entries"] == sections[0]["entries"]
    out_path = pathlib.Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(out)
    print(f"wrote={out_path} size={len(out)} "
          f"sha256={hashlib.sha256(out).hexdigest()}")
    print(f"replaced_lang_code={args.target_lang_code} "
          f"({LANG_NAMES.get(args.target_lang_code, '?')})")


if __name__ == "__main__":
    main()
