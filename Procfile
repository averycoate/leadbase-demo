web: gunicorn leadbase.wsgi --workers 3 --timeout 60 --log-file -
release: python manage.py migrate --noinput && python manage.py collectstatic --noinput
