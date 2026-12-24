# Daystat

Daystat is a small personal Django app for tracking daily health and expense
data. It keeps daily records for weight, calories, and cycle starts, shows
calendar and chart summaries, stores expenses sorted into personal categories,
and counts all savings in dollars.

The app is built around a daily check-in flow: each date has a single record per
user, so the diary page can be used as a compact journal for the current day and
as an archive for previous dates. A record is written only when something is
saved, so browsing an archived date leaves no empty rows behind. The rest of the interface turns those daily
records into calendar markers, predictions, charts, and summary tables.

## Features

- Home screen with tiles for every section.
- Daily page for weight, calories, and cycle start tracking.
- Calendar with recorded values and predicted cycle dates.
- Analytics with three tabs: weight and calorie charts, cycle length, weekly
  averages.
- Expense tracker with personal categories and weekly and monthly summaries.
- Capital: savings in any currency and crypto, counted in dollars at Yahoo
  Finance rates, with a history of records.
- User login, logout, profile editing, and password change pages.
- A gender setting in the profile: men's profiles hide everything about the
  cycle and use a blue palette instead of the pink one.
- Django admin for users, `Daystat`, `Expense`, expense categories, and capital
  records, with filters by user, date, and other fields. Capital is only shown
  there: the site itself keeps every place together with its rate.

## Functional Overview

### Daily Tracking

The diary page at `/day/` opens the record for the current day. A user can enter weight,
calories, and mark whether the day is the start of a new cycle. The page also
shows the current cycle day based on the latest previous cycle start. The cycle
switch is shown to women only; a save made without it keeps the stored cycle
starts as they are.

Past days are available through dated URLs, so existing records can be edited
after the fact. A save changes only the fields edited on the page, so two open
tabs do not undo each other. Future dates are intentionally blocked with a
separate page, because the app is designed around recording known daily data
rather than planning future entries.

### Calendar

The calendar shows daily records in a month view. Each recorded day can display
weight and calories, and cycle start days are highlighted separately.

The app also predicts upcoming cycle start dates from recent cycle history. It
uses the last year of recorded cycle starts, gives more weight to newer cycles,
and projects dates for the next year. The calendar page shows the next predicted
cycle date and whether it is upcoming, today, or overdue. For men the calendar
shows weight and calories only: no cycle markers, predictions, or legend.

### Analytics

Charts and summaries live on one page with tabs. The charts tab
lets the user switch between metrics and time ranges: week, month, six months,
year, and five years. Longer ranges smooth the
data with the same moving-average helper used by the chart API, so long-term
trends are easier to read. The averaging window is centred and narrows evenly
towards both ends of the period, so the line starts and ends at the real first
and last values instead of lagging behind the latest record.

Smoothing flattens the real highs and lows, so the chart also marks the real
days and labels their values: one high and one low on a week, two of each on
a month, three on six months, four on a year, and five on five years. They are
the most prominent peaks and dips of the raw values (the highest and the
lowest day always among them), kept apart so that they mark different
stretches of the period. The chart API returns them as `highs` and `lows`
next to `data`. A tap or hover within 24 px of a key point picks it, so on a
long range a finger does not land on a neighbouring date of the line.

The cycle tab compares completed cycle lengths with smoothed weight
over the full available history. Cycle length points are plotted on the date of
the next cycle start, because that is when the previous cycle length becomes
known. The tab and its chart API are available to women only; for men
`?tab=cycle` falls back to the charts tab.

### Weekly Summary

The weekly tab groups records by ISO year and week, then shows the average weight
and the average calories of each week that has either. ISO numbering keeps a
week that spans the new year as a single row.

### Expenses

The expense tracker stores expense records with a value, an optional category,
and an optional note. The main expense page shows the expenses of the current
week and provides a form for adding new ones; the category is picked with chips.
Existing expenses can be opened from the table, edited, or deleted; the form
then returns to the list it was opened from.

A very large purchase can be marked «Не учитывать за неделю». It stays in the
week's list, marked, but is left out of every weekly total: the home tile, the
current week, and the weekly summary. The monthly summary still counts it.

Every user keeps their own list of categories on the «Категории» tab: add,
rename, or delete them there. Names are unique per user regardless of case and
of «ё», as the summaries join them, and «Без категории» is taken. A category is
optional, so expenses recorded before categories existed stay uncategorized, and
deleting a category keeps its expenses without one.

There are also weekly and monthly expense summary pages. They group expenses by
calendar period, total the values, and break the total down by category. An
expense without a category counts under its note instead, with the same notes
summed into one line and a note joining a category of the same name; only
expenses with neither stay «Без категории». A period of such bare
amounts only gets no breakdown. Every period opens a page with all its
expenses, so older records can be fixed too.

### Capital

The section at `/capital/` answers how much money there is in total, in
dollars. A record is made for the current day, one a day, and lists the places
where money is kept: a name, a kind (cash, bank, crypto, other, owed to the
user, owed by the user), an amount, and a currency. Debts of the user are
entered as positive amounts and subtracted from the total.

A new record starts as a copy of the latest one, so only the changed amounts
need an edit. The rates are never copied: an old rate saved by mistake would
spoil the total. The current ones load from Yahoo Finance by themselves, for all
the copied currencies at once and for a new one as soon as it is picked, with
the previous rate shown below. A button next to every rate reloads only that
one, and every rate can be corrected by hand. The rates are stored with the
record, so old totals never change. A form left open past midnight still saves
to the day it was opened on. An old record can be edited, but its date stays,
and the rates there neither load nor reload: the current ones have nothing to do
with it.

A save replaces the whole record with what is on the page. A page that was
opened before the record was saved from another tab comes back with a warning
first, and only the second save replaces it. A rate is sent under the name of
its symbol and unit (`Asset.rate_key`), so a number typed before the unit was
changed in another tab is asked for again and never read in the wrong unit.

Currencies are added on the «Валюты» tab by typing a name. The hints come from
two places: all the currencies, the main coins, gold, and silver are listed in
`capital/catalog.py`, and stocks, funds, and other coins are looked up by the
search of Yahoo Finance, which understands English only. The coins keep their
English names, as the stocks do, and are found by the Russian ones too. A picked
hint fills in the symbol, the name, and the switches; a switch left alone
follows Yahoo Finance even when the form is sent before its answer. An exact
Yahoo Finance symbol can be typed too: `EURUSD=X`, `USDRUB=X`, `BTC-USD`. It is
checked on the spot and has to be priced in dollars or in units per dollar;
which of the two is detected automatically. If Yahoo Finance renames an asset,
its symbol can be changed, and the records stay with it. The dollar is always in
the list. A currency marked as volatile is counted separately, and one used in
records cannot be deleted.

A currency can show its rate the other way round: 357 AMD for a dollar instead
of $0.0028 for a dram. The form takes the rate the same way, while the database
keeps every rate in dollars for a unit, whichever way Yahoo Finance quotes it.
The switch is suggested for a rate below one.

The «Обзор» tab shows the latest record in short: the total, the total without
the volatile assets, and the change since the previous record, split in two:
what the old amounts gained or lost because of the rates, and the rest, which is
money added or spent and trades. Below are the current rates of all the
currencies and a chart over all records. The rates load after the page, so a
slow answer of Yahoo Finance does not delay it. The places with their amounts, a
subtotal for every kind, and the edit button are on the page of a record.

The whole section, the form included, follows one order: everything goes
alphabetically, and of several rows with the same place the larger sum in
dollars goes first. Only the records themselves go from the newest to the
oldest.

### User Account

The app uses Django authentication with a custom user model, `users.User`.
Logged-in users can update their profile, change password, and keep their day
statistics, expenses, and capital separated from other users' data.

The profile has a gender setting, female by default. It switches two things:
men do not see anything about the menstrual cycle, and the interface uses a
blue palette instead of the pink one. The stored cycle data is kept, so
switching back to female brings it all back.

## Tech Stack

- Python 3.13+
- Django 5.2
- SQLite
- Tailwind CSS 4 via `django-tailwind-cli` (standalone binary, no Node.js)
- Chart.js with the Luxon adapter for charts, self-hosted
- `yfinance` for exchange rates, loaded on first use because it brings pandas
- Phosphor duotone icons as a single SVG sprite
- Self-hosted Nunito and Comfortaa fonts
- Poetry for dependency management
- Docker Compose with Gunicorn and Caddy for containerized deployment

## Environment

Create a local `.env` file from the example:

```bash
cp .env.example .env
```

Available settings:

```env
SECRET_KEY=any-random-text
DEBUG=True
ALLOWED_HOSTS=127.0.0.1, localhost
CSRF_TRUSTED_ORIGINS=http://127.0.0.1:8000, http://localhost:8000
```

The site does not work without a `SECRET_KEY`. For production, use a long random
one, set `DEBUG=False`, and replace `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` with
the real domain names.

## Local Development

Install dependencies:

```bash
poetry install
```

Apply migrations:

```bash
poetry run python manage.py migrate
```

Create an admin user:

```bash
poetry run python manage.py createsuperuser
```

Run the development server together with the Tailwind watcher:

```bash
poetry run python manage.py tailwind runserver
```

The first run downloads the standalone Tailwind CLI into `.django_tailwind_cli/`.
To build the stylesheet once (for example before `collectstatic`):

```bash
poetry run python manage.py tailwind build
```

Open the app at:

```text
http://127.0.0.1:8000/
```

## Docker

The Docker setup runs the Django app behind Caddy. Static files are collected on
container startup and served by Caddy.

If the SQLite file does not exist yet, create it before starting Compose:

```bash
touch db.sqlite3
```

Start the stack:

```bash
docker compose up --build
```

Open the app at:

```text
http://127.0.0.1:8005/
```

Useful commands:

```bash
docker compose exec app python manage.py createsuperuser
docker compose exec app python manage.py migrate
docker compose logs -f app
```

## Deployment

The GitHub Actions workflow `.github/workflows/deploy.yml` updates the server.
It is started by hand only: GitHub → Actions → «Deploy project to server» → Run
workflow, or `gh workflow run deploy.yml`. It connects over SSH and runs:

```bash
cd <PROJECT_FOLDER> &&
git pull &&
docker compose up -d --build --wait &&
docker image prune -f
```

The image is built while the old version still works, so the site stops for a
few seconds only. The workflow succeeds when Gunicorn of the new version accepts
connections (the healthcheck in `docker-compose.yml`). When a step fails, the
rest is skipped. Migrations are applied by `entrypoint.sh`.

The workflow needs these GitHub secrets:

- `HOST`
- `USER`
- `PASSWORD`
- `PROJECT_FOLDER`

The server needs a clone of the repository in `PROJECT_FOLDER`, with `.env` and
`db.sqlite3` in it.

## Dependency Updates

Every Monday Dependabot (`.github/dependabot.yml`) opens a pull request with the
result of `poetry update`: new versions within the limits of `pyproject.toml`,
with only `poetry.lock` changed. Versions beyond the limits are not proposed. To
see them, run `poetry show --outdated --top-level`.

Every pull request is checked by `.github/workflows/tests.yml`: it builds the
Docker image and runs the tests inside it. The tests never ask Yahoo Finance, so
after an update of `yfinance` look whether the rates load on the capital page.
Merging changes nothing on the server until the deploy workflow is started.

Not covered: Tailwind CSS itself, which every image build takes in the newest 4.x
version (`TAILWIND_CLI_VERSION` in the settings), the scripts in
`staticfiles/js/vendor/`, and a new Python, which is set by hand in the
`Dockerfile` and in `requires-python`.

## Main Routes

- `/` - home screen with tiles for every section.
- `/day/` - today's daily record.
- `/daystats/<YYYY-MM-DD>/` - archived daily record.
- `/calendar/` - calendar and cycle prediction.
- `/analytics/` - charts and weekly summaries (`?tab=trends|cycle|weeks`).
- `/expenses/` - expense tracker.
- `/expenses/weeks/` - weekly expense summary.
- `/expenses/months/` - monthly expense summary.
- `/expenses/weeks/<year>/<week>/`, `/expenses/months/<year>/<month>/` - all
  expenses of an ISO week or a month.
- `/expenses/categories/` - the user's expense categories.
- `/capital/` - the latest capital record and the chart.
- `/capital/records/`, `/capital/records/new/`, `/capital/records/<id>/` - all
  capital records, a new one, and one record.
- `/capital/assets/` - the user's currencies and assets.
- `/auth/login/`, `/auth/logout/` - sign in and out.
- `/auth/profile_edit/` - profile, including gender.
- `/auth/password_change/` - password change.
- `/admin/` - Django admin.

The old chart routes (`/chart/`, `/cycle_weight_chart/`, `/calories_summary/`)
redirect to the matching analytics tab.

## Frontend

The interface is a pastel "liquid glass" theme with light and dark modes.
Design tokens (colors, surfaces, radii, motion) live in
`assets/css/source.css` inside the Tailwind `@theme` and `@layer base`
blocks; the compiled result is written to `staticfiles/css/tailwind.css`, which
is generated and therefore not tracked by Git.

Only the header, the bottom bar, and the menus blur the page under them
(`.glass`). A card (`.card`) is just translucent: a blur is drawn anew on every
frame, and one of the size of a card made scrolling and charts stutter on
tablets.

- The theme follows the system setting and can be overridden with the header
  toggle; the choice is stored in `localStorage`.
- There are two palettes: pink, the default for women's profiles and the login
  page, and blue for men's profiles. The `palette` context processor
  (`core/context_processors/palette.py`) renders `User.palette` as
  `data-palette` on `<html>` and keeps the browser chrome color of each
  palette; the `[data-palette="blue"]` blocks in
  `source.css` override only the tokens that carry a hue; status colors stay
  the same. Charts and the confetti read their colors from CSS custom
  properties, so they follow the palette too.
- Navigation is a glass header on wide screens and a bottom tab bar on narrow
  ones. Expenses and capital share one item there, «Финансы», and are tabs of
  that section.
- The calendar is a server-rendered month grid: weight and calories are shown
  inside the cells at every width, cycle days are marked with dots, and a tap
  opens a detail sheet.
- Icons come from `staticfiles/img/sprite.svg` and are rendered by the
  `{% icon "name" %}` template tag.

## Development Commands

Run the tests:

```bash
poetry run python manage.py test
```

They cover every section and take a couple of seconds: the database lives in
memory, and Yahoo Finance is replaced with prepared answers, so no network is
needed. Each app keeps its own `tests.py`; the shared base class is in
`core/testing.py`.

Run Django checks:

```bash
poetry run python manage.py check
```

Run deployment-oriented Django checks:

```bash
poetry run python manage.py check --deploy
```

Check template formatting:

```bash
poetry run djlint templates --check
```

Format templates:

```bash
poetry run djlint templates --reformat
```

Sort Python imports:

```bash
poetry run isort .
```

Check project metadata:

```bash
poetry check
```

## Data Model

`Daystat` stores one daily record per user and date:

- date
- ISO week number (recalculated on save)
- calories
- weight
- cycle start flag

`User` (`users.User`) is the custom user model. It extends Django's
`AbstractUser` and keeps the original `auth_user` table:

- gender: `Ж` (female, the default) or `М` (male)
- `tracks_cycle` and `palette` properties derived from the gender

`ExpenseCategory` stores a user's category:

- name, unique per user

`Expense` stores a user expense:

- value
- category (optional; cleared when the category is deleted)
- note
- created timestamp

The `capital` app keeps its own models. `Asset` is a currency or another asset
of a user:

- Yahoo Finance symbol, unique per user (`USD` for the dollar itself)
- name
- show reversed flag: the pages show units per dollar
- volatile flag

`Snapshot` is a capital record, one per user and date; the date is set to the
current day on creation, and the time of the last save tells an outdated page.
It owns:

- `Holding` rows: place, kind, asset, amount (never negative, a debt is told by
  its kind)
- `Rate` rows: dollars for one unit of every asset used in the record

The database itself refuses an amount below zero and a rate that is not above
zero. SQLite keeps 15 significant digits of a number, and the forms accept no
more.

## Upgrading a Database From Before the Custom User Model

Databases created before `users.User` existed already have the users in
`auth_user`, and `migrate` refuses to run on them with
`InconsistentMigrationHistory`. Before the first `migrate` with the new code,
mark the initial users migration as applied and move the user content type to
the new app, once per database. Back the database up first.

With Docker, build the new image while the site still runs, then stop the app
and run in bash (fish has no heredoc). The backup goes outside the project
directory, so it never ends up in the image or in Git:

```bash
docker compose build app
docker compose stop app
mkdir -p ../daystat-backups
cp db.sqlite3 ../daystat-backups/db-before-user-model.sqlite3
docker compose run --rm -T --no-deps --entrypoint python app - <<'EOF'
import sqlite3
db = sqlite3.connect('db.sqlite3')
db.execute("INSERT INTO django_migrations (app, name, applied) VALUES ('users', '0001_initial', datetime('now'))")
db.execute("UPDATE django_content_type SET app_label = 'users' WHERE app_label = 'auth' AND model = 'user'")
db.commit()
EOF
docker compose up -d
```

The remaining migrations, including the `gender` column, are applied by
`entrypoint.sh` on startup. Sessions stay valid, so nobody has to sign in again.
New databases need none of this.

If something goes wrong before `docker compose up -d`, the old version still
works with the prepared database: bring it back with `docker compose start app`.
To undo the whole upgrade, copy the backup over `db.sqlite3` and deploy the
previous commit.

## Notes

- With `DEBUG=False` errors and warnings go to `logs/daystat.log` with their
  tracebacks. The folder is mounted into the container, so the file survives a
  deploy. At 100 MB it becomes `daystat.log.1`, and only one such part is kept.
  The container log, `docker compose logs app`, has them too, together with the
  requests.
- With `DEBUG=False` the login and CSRF cookies are sent over HTTPS only.
- The default database is `db.sqlite3`.
- Runtime static files are collected into `static/`. `collectstatic` gives
  every file a content hash in its name (`core.storage.HashedStaticFilesStorage`),
  so a deploy changes the URLs and browsers never mix new pages with stale
  cached CSS or JS. With `DEBUG=False` pages need that collected manifest;
  `entrypoint.sh` runs `collectstatic` before the app starts.
- Source static assets live in `staticfiles/`. The Tailwind input lives in
  `assets/css/` instead: it is no static file, and its `@import
  "tailwindcss"` would fail the hashing in `collectstatic`.
- `staticfiles/css/tailwind.css` and `.django_tailwind_cli/` are build
  artifacts and are ignored by Git.
- Local secrets, virtual environments, collected static files, and SQLite
  database files are ignored by Git.
