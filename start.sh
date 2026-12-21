#!/usr/bin/env bash
set -o errexit

python manage.py migrate --noinput

if [ "${AUTO_SEED_DEMO:-True}" = "True" ] || [ "${AUTO_SEED_DEMO:-true}" = "true" ]; then
  python manage.py seed_demo
fi

exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-2}"
