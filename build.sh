#!/usr/bin/env bash
# Build step for the hosted deployment. Both database commands are safe to repeat.
set -o errexit
pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py seed_demo
