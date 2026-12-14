# T3 Racing hosted workspace

Each engineer signs in with an individual account. A newly created workspace is
private to its owner. Invite an editor or viewer from the Workspaces page using
a one-time link that expires after 48 hours.

- **Owner** creates invitations, edits shared state and can restart a practice replay.
- **Editor** edits shared strategy and race settings.
- **Viewer** can open the dashboard and read the team's data. The server rejects
  shared writes from this role.
- Each workspace has its own sample or simulated timing source. All members of
  a practice workspace see the same replay clock. Its owner can restart it.
- Shared inputs include both plans, ballast, actual-stint corrections, car number
  and pit-exit estimate. Dashboard layout and column widths are per browser,
  account and workspace.
- When a teammate saves changes, use **Reload workspace** to pick them up.
  Changes are checked every five seconds. A version check prevents conflicting
  edits to the same section from silently overwriting one another. Download an
  unsaved draft before reloading if you hit a conflict.
- The previous desktop app's browser storage and account are separate from
  this app. Existing plans do not transfer automatically.

## Run locally

From the repository directory, using Python 3.12 or newer:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:T3_DEV = "1"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

Open http://127.0.0.1:8000. On macOS or Linux use `python3` to create the
virtual environment, `export T3_DEV=1`, and `.venv/bin/python` for the
remaining commands. Local development uses SQLite.

## Deploy an invite-only staging site on Render

1. Put the files in this bundle at the root of a private Git repository.
2. Connect that repository to Render and create a Blueprint from `render.yaml`.
   Review the web and database plans and their recurring charges before creating them.
3. After the deployment succeeds, run `python manage.py createsuperuser` in
   the web service shell to create the first account.
4. Sign in at the generated HTTPS URL, create a practice workspace, and use
   **Invite an engineer** to create the second account or invite an existing one.
5. For a staging acceptance test, have the engineers open two private replays,
   restart one, then verify the other keeps running. Join the same workspace,
   save a strategy change from one account, and reload from the other.

The Blueprint configures PostgreSQL, HTTPS cookie settings, application
migrations and a health route. Set `T3_ALLOWED_HOSTS` to the permitted
hostnames if adding a custom domain and include the Render hostname if it
should continue to serve the site. Keep `T3_DEV` off on Render.

## Engineer workflow

Run `python manage.py test` with `T3_DEV=1`. The included GitHub Actions
workflow runs the tests and checks migrations. The invite and workspace backend
is in `race/views.py`. The current dashboard is in `race/assets/dashboard.html`,
the browser persistence adapter is in `race/assets/storage.js`, and the
deterministic practice replay is in `race/replay.py`.

This milestone covers sample and C1 practice workspaces. The public TeamStream
demo and Portimão live ingestion need a hosted timing worker. Before using the
online app for a real race, verify the host's network access, the event
credentials and the timing payload with the timekeeper.
