# LeadBase RE

> **Confidential.** Shared for hiring evaluation only. See [LICENSE](LICENSE).

LeadBase RE is a web app for people who find and work off-market real estate deals. This is the public version:
it has Build a List and the Deal Analyzer. The other parts (CRM, Dialer, texting and email, Contracts, teams and
reports) are still in the menus, and open a short note: "Available in the full version, on request."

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
python manage.py import_properties sample_properties.csv
python manage.py runserver
```

Without `DJANGO_SECRET_KEY` the app runs in debug mode, and emails are printed in the terminal. The sample CSV is
made-up data. `.env.example` lists every setting.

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

Copyright © 2026 the LeadBase RE authors. All rights reserved. Shared for viewing and evaluation only; see
[LICENSE](LICENSE).
