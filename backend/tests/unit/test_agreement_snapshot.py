"""Inter-annotator agreement uses the pre-adjudication A/B snapshot (audit 6a-8, thesis A7)."""

import uuid
from datetime import UTC, datetime, timedelta

from qurylys.db.research_models import GoldLabel
from qurylys.research.dataset import agreement_snapshots, compute_agreement
from qurylys.research.gold import adjudication_start, agreement_snapshot, resolve_labels

T0 = datetime(2026, 1, 1, tzinfo=UTC)
S1, S2 = uuid.UUID(int=1), uuid.UUID(int=2)


def lab(
    role: str,
    value: str,
    n: int,
    *,
    field: str = "currency",
    sample: uuid.UUID = S1,
    supersedes: GoldLabel | None = None,
) -> GoldLabel:
    return GoldLabel(
        id=uuid.uuid4(),
        sample_id=sample,
        sample_variant_id=None,
        supersedes_id=supersedes.id if supersedes else None,
        field_name=field,
        line_key="",
        annotator=role,
        role=role,
        canonical_value=value,
        flag="value",
        rationale="r" if role == "adjudicator" else None,
        created_at=T0 + timedelta(seconds=n),
    )


UNIT = (None, "currency", "")


def test_no_adjudicator_is_latest_non_superseded() -> None:
    a1 = lab("A", "KZT", 1)
    a2 = lab("A", "RUB", 2, supersedes=a1)
    b = lab("B", "RUB", 3)
    assert adjudication_start([a1, a2, b]) is None
    snap = agreement_snapshot([a1, a2, b], None)
    assert snap.heads == {("A", UNIT): a2, ("B", UNIT): b}
    assert snap.late_ignored == 0 and not snap.excluded


def test_revision_after_adjudication_is_ignored_for_agreement_not_for_gold() -> None:
    a = lab("A", "KZT", 1)
    b1 = lab("B", "RUB", 2)
    adj = lab("adjudicator", "KZT", 3)
    b2 = lab("B", "KZT", 4, supersedes=b1)  # B copies the adjudicator's decision
    labels = [a, b1, adj, b2]
    start = adjudication_start(labels)
    assert start == adj.created_at
    snap = agreement_snapshot(labels, start)
    assert snap.heads == {("A", UNIT): a, ("B", UNIT): b1}
    assert snap.late_ignored == 1
    stats, unpaired = compute_agreement(labels)
    assert stats["currency"].n == 1 and stats["currency"].agreed == 0
    assert unpaired == []
    units, problems = resolve_labels(labels)  # gold resolution unchanged: adjudicator wins
    assert units[UNIT].status == "adjudicated" and units[UNIT].value.canonical == "KZT"
    assert problems == []


def test_label_created_exactly_at_cutoff_is_not_pre_adjudication() -> None:
    a = lab("A", "KZT", 1)
    b1 = lab("B", "RUB", 2)
    adj = lab("adjudicator", "KZT", 3)
    b2 = lab("B", "KZT", 3)  # same timestamp as the first adjudicator label
    snap = agreement_snapshot([a, b1, adj, b2], adjudication_start([a, b1, adj, b2]))
    assert snap.heads[("B", UNIT)] is b1 and snap.late_ignored == 1


def test_cutoff_is_dataset_wide() -> None:
    # Adjudication on sample 1 starts the cutoff; B's revision on sample 2 afterwards is ignored.
    a1, b1 = lab("A", "KZT", 1), lab("B", "RUB", 2)
    adj = lab("adjudicator", "KZT", 3)
    a2, b2 = lab("A", "USD", 4, sample=S2), lab("B", "EUR", 5, sample=S2)
    b2_rev = lab("B", "USD", 10, sample=S2, supersedes=b2)
    start, snaps = agreement_snapshots([a1, b1, adj, a2, b2, b2_rev])
    assert start == adj.created_at
    # sample 2 had no pre-cutoff labels: the first statement per role is used (import order)
    assert snaps[S2].heads == {("A", UNIT): a2, ("B", UNIT): b2}
    assert snaps[S2].late_ignored == 1 and snaps[S1].late_ignored == 0
    stats, unpaired = compute_agreement([a1, b1, adj, a2, b2, b2_rev])
    assert (stats["currency"].n, stats["currency"].agreed) == (2, 0)
    assert unpaired == []


def test_import_interleaving_keeps_every_first_label() -> None:
    # A dataset import inserts [A, B, adjudicator] for sample 1, then A/B of sample 2: the
    # sample-2 labels come after the cutoff but are first statements, so agreement is unchanged.
    labels = [
        lab("A", "KZT", 1),
        lab("B", "RUB", 2),
        lab("adjudicator", "KZT", 3),
        lab("A", "USD", 4, sample=S2),
        lab("B", "USD", 5, sample=S2),
    ]
    stats, unpaired = compute_agreement(labels)
    assert (stats["currency"].n, stats["currency"].agreed) == (2, 1)
    assert unpaired == []
    _, snaps = agreement_snapshots(labels)
    assert all(s.late_ignored == 0 and not s.excluded for s in snaps.values())


def test_first_label_after_unit_adjudication_excludes_unit_without_unpairing() -> None:
    a = lab("A", "KZT", 1)
    adj = lab("adjudicator", "KZT", 2)
    b = lab("B", "KZT", 3)  # B's first label on the unit follows its adjudication
    other_a, other_b = lab("A", "m2", 4, field="unit"), lab("B", "m2", 5, field="unit")
    labels = [a, adj, b, other_a, other_b]
    snap = agreement_snapshot(labels, adjudication_start(labels))
    assert snap.excluded == {UNIT}
    stats, unpaired = compute_agreement(labels)
    assert "currency" not in stats
    assert (stats["unit"].n, stats["unit"].agreed) == (1, 1)
    assert unpaired == []


def test_missing_annotator_still_reported_with_snapshot() -> None:
    a = lab("A", "KZT", 1)
    adj = lab("adjudicator", "KZT", 2)
    _, unpaired = compute_agreement([a, adj])
    assert unpaired == [(S1, "B", "currency", "")]


def test_pre_cutoff_supersession_is_respected() -> None:
    a1 = lab("A", "RUB", 1)
    a2 = lab("A", "KZT", 2, supersedes=a1)  # self-correction before adjudication: counts
    b = lab("B", "KZT", 3)
    adj = lab("adjudicator", "KZT", 4, field="unit")
    labels = [a1, a2, b, adj]
    snap = agreement_snapshot(labels, adjudication_start(labels))
    assert snap.heads[("A", UNIT)] is a2 and snap.late_ignored == 0
