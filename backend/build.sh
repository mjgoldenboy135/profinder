#!/usr/bin/env bash
# Render build script for the Profinder Django backend.
set -o errexit

pip install -r requirements.txt

mkdir -p media/profile_pictures
python manage.py collectstatic --no-input
python manage.py migrate

# One-off data migration to Neon. Runs only when both NEON_DATABASE_URL is set
# and RUN_NEON_COPY=1 (both configured temporarily in the Render dashboard).
# No-op on every normal deploy.
if [ -n "$NEON_DATABASE_URL" ] && [ "$RUN_NEON_COPY" = "1" ]; then
  echo "== RUN_NEON_COPY=1: copying data from the current DB into Neon =="
  python manage.py copy_to_neon
fi
