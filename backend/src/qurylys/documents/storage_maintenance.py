"""Operator CLI for abandoned staging; immutable originals are never deleted."""

from qurylys.storage.cleanup import cleanup_staging


def main() -> None:
    """Operator entrypoint: DB connection failure prevents any cleanup."""
    import argparse
    import json

    from sqlalchemy import select

    from qurylys.core.config import get_settings
    from qurylys.db.models import Document
    from qurylys.db.session import SessionLocal

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Delete eligible staging only")
    parser.add_argument("--grace-seconds", type=float, default=86400)
    args = parser.parse_args()

    def references() -> list[str]:
        # Originals-relative keys never equal a staging name, so this protects nothing
        # by itself; it makes cleanup fail closed when PostgreSQL is unreachable.
        with SessionLocal() as session:
            return list(session.scalars(select(Document.storage_key)))

    candidates = cleanup_staging(
        get_settings().storage_root,
        references,
        grace_seconds=args.grace_seconds,
        dry_run=not args.apply,
    )
    print(
        json.dumps(
            {
                "dry_run": not args.apply,
                "staging": candidates,
                "originals": "untouched; orphan retention policy unresolved",
            }
        )
    )


if __name__ == "__main__":
    main()
