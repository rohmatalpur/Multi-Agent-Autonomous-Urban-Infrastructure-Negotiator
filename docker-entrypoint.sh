#!/bin/bash
set -e

echo "==> Running database migrations..."
python scripts/run_migrations.py

echo "==> Seeding database (skipped if already seeded)..."
python scripts/seed_database.py

echo "==> Starting AUIN..."
exec python main.py "$@"
