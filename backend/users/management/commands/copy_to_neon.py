"""One-off data migration: copy everything from the current `default` database
(Render Postgres) into the `neon` database.

Activated only when NEON_DATABASE_URL is set (which defines the 'neon' DB alias
in settings). Safe to re-run: loaddata upserts by primary key and resets
sequences afterwards.

Usage (run from the backend container, which can reach both databases):
    python manage.py copy_to_neon
"""
import os
import tempfile

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

# Django-managed tables that a fresh `migrate` already populates on the target,
# or that we don't want to carry over. Excluding these avoids primary-key
# collisions with rows migrate created on Neon.
EXCLUDE = [
    'contenttypes',          # recreated by migrate
    'auth.permission',       # recreated by migrate
    'admin.logentry',        # admin history, not needed
    'sessions.session',      # users just log in again
]


class Command(BaseCommand):
    help = "Copy all data from the default DB into the 'neon' DB (one-off)."

    def add_arguments(self, parser):
        parser.add_argument(
            '--skip-migrate', action='store_true',
            help="Assume the neon schema already exists; skip running migrate.",
        )

    def handle(self, *args, **opts):
        if 'neon' not in settings.DATABASES:
            raise CommandError(
                "No 'neon' database configured. Set NEON_DATABASE_URL and redeploy."
            )

        self.stdout.write("== Verifying connections ==")
        with connections['default'].cursor() as cur:
            cur.execute("SELECT current_database(), version()")
            src = cur.fetchone()
        with connections['neon'].cursor() as cur:
            cur.execute("SELECT current_database(), version()")
            dst = cur.fetchone()
        self.stdout.write(f"  source (default): {src[0]} / {src[1][:30]}")
        self.stdout.write(f"  target (neon):    {dst[0]} / {dst[1][:30]}")

        if not opts['skip_migrate']:
            self.stdout.write("== Running migrations on neon ==")
            call_command('migrate', database='neon', interactive=False, verbosity=1)

        # Dump from default -> temp file -> load into neon. Primary keys are
        # preserved (no natural keys) so foreign keys line up; loaddata resets
        # Postgres sequences for the loaded models when it finishes.
        fd, path = tempfile.mkstemp(suffix='.json')
        os.close(fd)
        try:
            self.stdout.write("== Dumping data from default ==")
            with open(path, 'w') as fh:
                call_command(
                    'dumpdata',
                    *[f'--exclude={e}' for e in EXCLUDE],
                    '--database=default',
                    stdout=fh,
                )
            size = os.path.getsize(path)
            self.stdout.write(f"  wrote {size} bytes")

            self.stdout.write("== Loading data into neon ==")
            call_command('loaddata', path, database='neon', verbosity=1)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

        self.stdout.write("== Row-count verification (default vs neon) ==")
        tables = [
            'users_user', 'users_userprofile', 'users_userprofile_favorites',
            'users_blockeduser', 'users_report',
            'chat_chat', 'chat_chat_participants', 'chat_message',
            'chat_hiddenchat', 'auth_group',
        ]
        all_match = True
        for t in tables:
            try:
                with connections['default'].cursor() as cur:
                    cur.execute(f'SELECT COUNT(*) FROM {t}')
                    a = cur.fetchone()[0]
                with connections['neon'].cursor() as cur:
                    cur.execute(f'SELECT COUNT(*) FROM {t}')
                    b = cur.fetchone()[0]
            except Exception as exc:  # table may not exist in older schemas
                self.stdout.write(f"  {t}: skipped ({exc})")
                continue
            flag = 'OK' if a == b else 'MISMATCH'
            if a != b:
                all_match = False
            self.stdout.write(f"  {t:40s} default={a:<5} neon={b:<5} {flag}")

        if all_match:
            self.stdout.write(self.style.SUCCESS(
                "== DONE: all tracked tables match. Safe to switch DATABASE_URL to Neon. =="
            ))
        else:
            self.stdout.write(self.style.WARNING(
                "== DONE with MISMATCHES above — do not switch over yet. =="
            ))
