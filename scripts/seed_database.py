"""
Seed the database with initial city zone profiles and resource histories.

Usage:
    python scripts/seed_database.py
    python scripts/seed_database.py --reset    # Clear existing data first
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.logging_config import configure_logging, get_logger
from config.settings import settings
from memory.ltm_store import LTMStore
from memory.seed_data import CITY_ZONE_PROFILES, INITIAL_ZONE_HISTORIES

configure_logging()
logger = get_logger(__name__)


def seed_zone_profiles(ltm: LTMStore, reset: bool = False) -> None:
    """Insert all city zone profiles into the database."""
    if reset:
        logger.warning("Reset mode: clearing existing zone profiles")
        ltm._execute_write("DELETE FROM zone_resource_history")
        ltm._execute_write("DELETE FROM city_zone_profiles")

    for profile in CITY_ZONE_PROFILES:
        try:
            ltm.upsert_zone_profile(profile)
            logger.info(
                "Zone profile seeded",
                zone_id=profile["zone_id"],
                vulnerability_index=profile["vulnerability_index"],
            )
        except Exception as e:
            logger.error("Failed to seed zone profile", zone_id=profile["zone_id"], error=str(e))


def seed_zone_histories(ltm: LTMStore) -> None:
    """Insert initial resource histories for all zones."""
    for history in INITIAL_ZONE_HISTORIES:
        zone_id = history["zone_id"]
        try:
            # Check if history already exists
            existing = ltm.get_zone_history(zone_id)
            if existing.get("total_grants_lifetime", 0) == 0 and not existing.get("zone_id"):
                ltm.update_zone_history_after_resolution(zone_id, was_granted=False)
                logger.info("Zone history initialized", zone_id=zone_id)
            else:
                logger.info("Zone history already exists, skipping", zone_id=zone_id)
        except Exception as e:
            logger.error("Failed to seed zone history", zone_id=zone_id, error=str(e))


def run_sql_seed(ltm: LTMStore) -> None:
    """Run the SQL seed file for additional data."""
    seed_file = Path(__file__).parent.parent / "db" / "seed" / "seed_zones.sql"
    if seed_file.exists():
        sql = seed_file.read_text(encoding="utf-8")
        try:
            ltm._execute_write(sql)
            logger.info("SQL seed file executed", file=str(seed_file))
        except Exception as e:
            logger.error("SQL seed failed", error=str(e))


def main():
    parser = argparse.ArgumentParser(description="Seed AUIN database with city zone data")
    parser.add_argument("--reset", action="store_true", help="Clear existing data before seeding")
    args = parser.parse_args()

    logger.info("Starting database seed", reset=args.reset)

    ltm = LTMStore()
    try:
        run_sql_seed(ltm)
        logger.info("Database seeded successfully")
    except Exception as e:
        logger.error("Seeding failed", error=str(e))
        sys.exit(1)
    finally:
        ltm.close()


if __name__ == "__main__":
    main()
