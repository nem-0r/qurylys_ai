"""Generator for SYNTHETIC research datasets used by software tests (never real documents).

Usage: python make_synthetic.py <out_dir> <name> <kind> <n_contract> <n_boq> <group_prefix>
The committed fixture `synthetic_pilot_v1/` was produced by:
    python make_synthetic.py synthetic_pilot_v1 synthetic-pilot pilot 2 3 SYN-PILOT --disagree
All texts are marked [SYNTHETIC]; names, numbers and amounts are made up.
"""

import json
import sys
from pathlib import Path

CONDITIONS = [
    "RU_STANDARD",
    "RU_VARIANT",
    "KZ_STANDARD",
    "KZ_VARIANT",
    "MIXED_STANDARD",
    "MIXED_VARIANT",
]
METHODS = {
    "RU_STANDARD": "original",
    "RU_VARIANT": "glossary_substitution",
    "KZ_STANDARD": "human_translation",
    "KZ_VARIANT": "glossary_substitution",
    "MIXED_STANDARD": "mixed_rule",
    "MIXED_VARIANT": "mixed_rule",
}
WHEN = "2026-11-03T00:00:00Z"
CONTRACT_FIELDS = {
    "contract_number": "SYN-{i:03d}",
    "contract_date": "2026-01-{d:02d}",
    "customer": "Тест-Заказчик {i}",
    "contractor": "Тест-Подрядчик {i}",
    "total_amount": "{amt}",
    "currency": "KZT",
    "completion_deadline": "DUR:90:D:calendar",
}


def _text(doc_type: str, i: int, cond: str) -> str:
    lang = cond.split("_")[0]
    head = f"[SYNTHETIC] {doc_type} sample {i} condition {cond}"
    if doc_type == "contract":
        return (
            f"{head}\nДоговор № SYN-{i:03d} от 2026-01-{(i % 27) + 1:02d} ({lang})\n"
            f"Заказчик: Тест-Заказчик {i}; Подрядчик: Тест-Подрядчик {i}\n"
            f"Цена: {1000 * (i + 1)} KZT. Срок: 90 календарных дней.\n"
        )
    rows = "\n".join(
        f"{n}. Тестовая работа {n}; м2; {n * 10}; 100; {n * 1000}" for n in range(1, 6)
    )
    return f"{head}\nВедомость ({lang})\n{rows}\n"


def _labels(doc_type: str, i: int, disagree: bool) -> list[dict[str, object]]:
    """Complete gold matrix (RESEARCH_DESIGN 7): contract = 7 fields; BoQ = 5 primary fields per
    gold line + condition-specific `description` per condition text (labelled with
    `condition`). With --disagree, B differs on C00/contract_number and an adjudicator
    resolves it, so the unit is `adjudicated` and agreement is reported below 1."""
    out: list[dict[str, object]] = []

    def add(
        field: str, value: str, line_key: str = "", *, raw: str | None = None,
        condition: str | None = None,
    ) -> None:  # fmt: skip
        # Party gold is stored in the frozen normaliser's canonical form "<legal form>|<core>"
        # (no legal form in the synthetic texts); the scorer compares it verbatim (RD 8).
        canonical = f"|{value.casefold()}" if field in ("customer", "contractor") else value
        for role, who in (("A", "annotator-a"), ("B", "annotator-b")):
            val = value
            if disagree and i == 0 and field == "contract_number" and role == "B":
                val = value + "-X"
            label: dict[str, object] = {
                "field_name": field,
                "line_key": line_key,
                "annotator": who,
                "role": role,
                "raw_value": raw if raw is not None and val == value else val,
                "canonical_value": canonical if val == value else val,
                "flag": "value",
                "guideline_version": "syn-1",
            }
            if condition is not None:
                label["condition"] = condition
            out.append(label)
        if disagree and i == 0 and field == "contract_number":
            out.append(
                {
                    "field_name": field,
                    "line_key": line_key,
                    "annotator": "adjudicator-1",
                    "role": "adjudicator",
                    "raw_value": value,
                    "canonical_value": canonical,
                    "flag": "value",
                    "rationale": "clause 1 of the synthetic text",
                    "guideline_version": "syn-1",
                }
            )

    if doc_type == "contract":
        for f, tmpl in CONTRACT_FIELDS.items():
            add(f, tmpl.format(i=i, d=(i % 27) + 1, amt=1000 * (i + 1)))
    else:
        for n in range(1, 6):
            lk = f"L{n:02d}"
            add("item_code", str(n), lk)
            add("unit", "m2", lk, raw="м2")
            add("quantity", str(n * 10), lk)
            add("unit_price", "100", lk)
            add("line_total", str(n * 1000), lk)
            for cond in CONDITIONS:
                add("description", f"тестовая работа {n}", lk, condition=cond)
    return out


def write_dataset(
    out: Path,
    name: str,
    kind: str,
    n_contract: int,
    n_boq: int,
    group_prefix: str,
    *,
    disagree: bool = False,
) -> Path:
    (out / "texts").mkdir(parents=True, exist_ok=True)
    samples = []
    specs = [("contract", i) for i in range(n_contract)] + [("boq", i) for i in range(n_boq)]
    for rank, (doc_type, i) in enumerate(specs):
        ref = f"{group_prefix}-{doc_type[:1].upper()}{i:02d}"
        variants = {}
        for cond in CONDITIONS:
            rel = f"texts/{ref}.{cond}.txt"
            (out / rel).write_text(_text(doc_type, i, cond), encoding="utf-8")
            variants[cond] = {
                "file": rel,
                "construction_method": METHODS[cond],
                "invariants_passed": True,
                "verified_by": "synthetic-generator",
                "verified_at": WHEN,
            }
        samples.append(
            {
                "source_doc_ref": ref,
                "source_doc_group": f"{group_prefix}-GRP-{doc_type}-{i:02d}",
                "doc_type": doc_type,
                "origin": "synthetic",
                "license_note": "synthetic, generated by make_synthetic.py, CC0",
                "source_file_sha256": None,
                "anonymization_status": "not_needed",
                "text_verified_by": "synthetic-generator",
                "text_verified_at": WHEN,
                "selection_rank": rank,
                "variants": variants,
                "gold_lines": (
                    [
                        {"line_key": f"L{n:02d}", "row_order": n, "item_code_canonical": str(n)}
                        for n in range(1, 6)
                    ]
                    if doc_type == "boq"
                    else []
                ),
                "gold_labels": _labels(doc_type, i, disagree),
            }
        )
    manifest = {"name": name, "version": 1, "kind": kind, "samples": samples}
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    return out


if __name__ == "__main__":
    out_dir, name, kind, nc, nb, prefix, *flags = sys.argv[1:]
    write_dataset(
        Path(out_dir), name, kind, int(nc), int(nb), prefix, disagree="--disagree" in flags
    )
