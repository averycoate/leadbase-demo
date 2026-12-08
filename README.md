# LeadBase RE

> **Portfolio project.** You're welcome to look around and run it, but please don't copy or reuse the code.
> This is the public version. The full app is available on request.
> To request access, reach out through the contact links on my GitHub profile.

LeadBase RE is a web app for people who find and work off-market real estate deals. This version has Build a List and
the Deal Analyzer. The other parts (CRM, Dialer, texting and email, Contracts, teams and reports) are still in the
menus, and open a short note: "Available in the full version, on request."

![Landing page](docs/screenshots/home.jpg)

## What it does

- **Build a List**: search properties with 100+ filters or a plain-English description, see them on a map, save
  searches, export CSV.
- **Deal Analyzer**: wholesale, flip, rental, novation and seller-finance numbers, comparable sales nearby, a repair
  estimate from a description or photos, and side-by-side comparison of saved analyses.

## Screenshots

| | |
|---|---|
| ![Build a List](app/static/app/shots/build-list.jpg) | ![Deal Analyzer](app/static/app/shots/deal-results.jpg) |

## Stack

- Python 3.13, Django 6. SQLite in development, PostgreSQL in production.
- Server-rendered templates with plain JavaScript and CSS (no build step), Leaflet maps, an installable PWA.
- The Claude API for the AI features (plain-English search, repair estimates, deal explanations). Without a key they
  fall back to built-in rules.
- Accounts with email confirmation, two-step login, one login per device and rate limits.

## Running locally

```
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py import_properties sample_properties.csv
python manage.py runserver
```

Log in at http://127.0.0.1:8000 with the account you made in `createsuperuser`.

Without `DJANGO_SECRET_KEY` the app runs in debug mode, and emails are printed in the terminal. The sample CSV is
made-up data.

The map tiles need a free CARTO key. Copy `.env.example` to `.env` and fill in `CARTO_API_KEY`. Every other setting
is optional. See `.env.example` for the full list.

## Tests

```
python manage.py test app --parallel 1
ruff check . && ruff format --check .
```

## Layout

```
leadbase/          settings, URLs, WSGI/ASGI
app/               models/, views, templates/, static/, tests/, migrations/
app/ai_features/   the AI features and their fallbacks
docs/              DEPLOY.md
```

## License

Copyright © 2026 the LeadBase RE authors. All rights reserved. You may view it and run it on your own computer to
evaluate it; see [LICENSE](LICENSE).
