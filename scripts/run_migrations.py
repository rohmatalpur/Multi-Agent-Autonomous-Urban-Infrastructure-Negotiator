"""
Run all database migrations in order.

Usage:
    python scripts/run_migrations.py
    python scripts/run_migrations.py --dry-run
"""
import argparse
import sys
from pathlib import Path

import psycopg2

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import settings
from config.logging_config import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)

MIGRATIONS_DIR = Path(__file__).parent.parent / "db" / "migrations"


def run_migrations(dry_run: bool = False) -> None:
    """Execute all SQL migration files in order."""
    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))

    if not migration_files:
        logger.warning("No migration files found", path=str(MIGRATIONS_DIR))
        return

    logger.info("Found migrations", count=len(migration_files))

    if dry_run:
        for f in migration_files:
            print(f"[DRY RUN] Would run: {f.name}")
        return

    conn = psycopg2.connect(settings.postgres_url)
    conn.autocommit = True

    try:
        with conn.cursor() as cur:
            for migration_file in migration_files:
                logger.info("Running migration", file=migration_file.name)
                sql = migration_file.read_text(encoding="utf-8")
                try:
                    cur.execute(sql)
                    logger.info("Migration complete", file=migration_file.name)
                except Exception as e:
                    logger.error("Migration failed", file=migration_file.name, error=str(e))
                    raise
    finally:
        conn.close()

    logger.info("All migrations complete")


def main():
    parser = argparse.ArgumentParser(description="Run AUIN database migrations")
    parser.add_argument("--dry-run", action="store_true", help="Print migrations without executing")
    args = parser.parse_args()
    run_migrations(dry_run=args.dry_run)


if __name__ == "__main__":
    main()
