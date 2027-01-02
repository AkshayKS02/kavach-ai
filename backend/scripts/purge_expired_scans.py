"""Operator CLI for Kavach's 90-day retention purge (dry-run by default).

Examples:
    python scripts/purge_expired_scans.py --dry-run --days 90
    python scripts/purge_expired_scans.py --execute --confirm PURGE-EXPIRED-SCANS --days 90
    python scripts/purge_expired_scans.py --execute --confirm PURGE-EXPIRED-SCANS --allow-supabase --days 90

Safety:
- Defaults to dry-run; refuses `--execute` without the exact `--confirm` phrase.
- Refuses `--execute` against Supabase unless `--allow-supabase` is also supplied.
- Never prints device IDs, document text, API keys, or signed URLs.
- Not scheduled automatically in production during closed beta.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Optional

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.config import load_settings
from app.db import create_store
from app.retention import (
    DEFAULT_RETENTION_DAYS,
    PURGE_CONFIRMATION_TOKEN,
    purge_expired_scans,
)


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Inspect or purge expired Kavach scans (dry-run by default)."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        default=True,
        help="List aggregate expired scan counts without deleting anything (default).",
    )
    mode.add_argument(
        "--execute",
        action="store_true",
        default=False,
        help="Delete expired scans and their owned storage objects (requires --confirm).",
    )
    parser.add_argument(
        "--confirm",
        default="",
        help=f"Exact confirmation token required with --execute: {PURGE_CONFIRMATION_TOKEN}",
    )
    parser.add_argument(
        "--allow-supabase",
        action="store_true",
        default=False,
        help="Explicitly allow --execute when backend resolves to live Supabase.",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_RETENTION_DAYS,
        help=f"Retention window in days (default: {DEFAULT_RETENTION_DAYS}).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum expired scans to inspect/process per run (default: 100).",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    settings = load_settings()
    backend = settings.storage_backend
    mode_name = "execute" if args.execute else "dry-run"
    print(
        f"Kavach retention purge: backend={backend} mode={mode_name} days={args.days}",
        file=sys.stderr,
    )

    if args.execute and args.confirm != PURGE_CONFIRMATION_TOKEN:
        print(
            json.dumps(
                {
                    "error": "Refusing --execute without exact confirmation token.",
                    "backend": backend,
                    "required_confirm": PURGE_CONFIRMATION_TOKEN,
                }
            ),
            file=sys.stderr,
        )
        return 2

    if args.execute and backend == "supabase" and not args.allow_supabase:
        print(
            json.dumps(
                {
                    "error": "Refusing --execute against Supabase without explicit --allow-supabase flag.",
                    "backend": backend,
                }
            ),
            file=sys.stderr,
        )
        return 2

    store = create_store(settings)
    report = purge_expired_scans(
        store,
        retention_days=args.days,
        dry_run=not args.execute,
        limit=args.limit,
    )
    print(json.dumps(report.to_dict(), indent=2))
    return 1 if report.failed_scans > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
