"""CLI: ``python -m qurylys.research.prep {anonymize|mixed} ...``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

from qurylys.research.prep.anonymize import Pseudonymizer
from qurylys.research.prep.mixed import (
    MIXED_RULES,
    AlignmentError,
    build_mixed,
    split_numbered_clauses,
    split_table_rows,
)


def _under_var(path: Path) -> bool:
    """True if a directory named ``var`` is among the parents (relative to cwd if inside it)."""
    try:
        parts = path.relative_to(Path.cwd().resolve()).parts
    except ValueError:
        parts = path.parts
    return "var" in parts[:-1]


def _cmd_anonymize(args: argparse.Namespace) -> int:
    salt = args.salt or os.environ.get("QURYLYS_PREP_SALT", "")
    if not salt:
        print("error: provide --salt or QURYLYS_PREP_SALT", file=sys.stderr)
        return 2
    mapping_path = Path(args.mapping).resolve()
    if not _under_var(mapping_path) and not args.allow_mapping_outside_var:
        print("error: mapping contains originals; it must live under var/", file=sys.stderr)
        return 2
    src, dst = Path(args.in_dir), Path(args.out_dir)
    groups: dict[Path, list[Path]] = defaultdict(list)
    for f in sorted(src.rglob("*.txt")):
        groups[f.parent].append(f)
    pseud = Pseudonymizer(salt, pseudonymize_orgs=args.pseudonymize_orgs)
    for parent in sorted(groups):
        files = groups[parent]
        texts = {f.name: f.read_text(encoding="utf-8") for f in files}
        for name, out in pseud.apply_all(texts).items():
            target = dst / parent.relative_to(src) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(out, encoding="utf-8")
    pseud.save(mapping_path)
    print(json.dumps(pseud.report().model_dump(), ensure_ascii=False, indent=2))
    return 0


def _cmd_mixed(args: argparse.Namespace) -> int:
    split = split_numbered_clauses if args.mode == "clauses" else split_table_rows
    ru = split(Path(args.ru).read_text(encoding="utf-8"))
    kk = split(Path(args.kk).read_text(encoding="utf-8"))
    try:
        res = build_mixed(ru, kk, args.rule)
    except AlignmentError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(res.text + "\n", encoding="utf-8")
    meta = {
        "construction_method": res.rule,
        "segment_language_map": res.segment_language_map,
        "warnings": res.warnings,
    }
    out.with_suffix(out.suffix + ".segments.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    for w in res.warnings:
        print(f"warning: {w}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m qurylys.research.prep")
    sub = parser.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("anonymize", help="pseudonymize *.txt version files per sample folder")
    a.add_argument("--in", dest="in_dir", required=True)
    a.add_argument("--out", dest="out_dir", required=True)
    a.add_argument("--mapping", required=True, help="OUT.json (must be under var/)")
    a.add_argument("--salt", default="")
    a.add_argument("--pseudonymize-orgs", action="store_true")
    a.add_argument("--allow-mapping-outside-var", action="store_true")
    a.set_defaults(func=_cmd_anonymize)
    m = sub.add_parser("mixed", help="build a MIXED version from aligned RU and KK files")
    m.add_argument("--ru", required=True)
    m.add_argument("--kk", required=True)
    m.add_argument("--rule", required=True, choices=MIXED_RULES)
    m.add_argument("--out", required=True)
    m.add_argument("--mode", choices=("clauses", "rows"), default="clauses")
    m.set_defaults(func=_cmd_mixed)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
