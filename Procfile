web: flask --app run.py db upgrade && gunicorn run:app --bind 0.0.0.0:${PORT:-8080} --timeout 60
