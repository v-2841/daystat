#!/bin/sh
set -e

mkdir -p /app/static

python manage.py migrate
python manage.py collectstatic --noinput

# threads: a slow answer of Yahoo Finance must not hold up the other pages
exec gunicorn daystat.wsgi --bind 0.0.0.0:8000 --threads 4 --access-logfile - --error-logfile -
