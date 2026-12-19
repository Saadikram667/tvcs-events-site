"""Run a manage.py command against the PRODUCTION database, using the values in .env.vercel (gitignored).

    .\\.venv\\Scripts\\python.exe scripts\\prod_manage.py create_staff_user alice --role admin --superuser
    .\\.venv\\Scripts\\python.exe scripts\\prod_manage.py migrate
    .\\.venv\\Scripts\\python.exe scripts\\prod_manage.py setup_storage

Secrets go only into the child process environment and are never printed. The password prompt of
create_staff_user is typed here, in your own terminal. migrate uses DATABASE_URL_MIGRATE (see config/settings.py).
"""
import os
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
env = dict(os.environ)
for line in (ROOT / os.environ.get("PROD_ENV_FILE", ".env.vercel")).read_text(encoding="utf-8").splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
env["DJANGO_DEBUG"] = "false"
env.pop("DEMO_MODE", None)  # never demo data on the live database
env.setdefault("DJANGO_SECRET_KEY", secrets.token_urlsafe(72))  # throw-away: this process signs nothing that is kept
sys.exit(subprocess.run([sys.executable, str(ROOT / "manage.py"), *sys.argv[1:]], env=env, cwd=ROOT).returncode)
