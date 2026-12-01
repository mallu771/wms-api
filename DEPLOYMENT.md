# Deployment: Neon (database) + Render (API and UI)

These steps have **not yet been run**. Check each provider's current free-tier terms first.

Why this pairing: [Render's free documentation](https://render.com/docs/free) says a free web service
sleeps after 15 idle minutes (about a minute to wake), loses local files, and that free Render Postgres
expires after 30 days. So the data goes in an external PostgreSQL service (Neon), never in SQLite on Render.

## 1. Publish both repositories

Create two **public** GitHub repositories, for example `wms-api` and `wms-ui`. In each project folder:

```bash
git init -b main
git add .
git status          # confirm no .env, database, node_modules or .venv is listed
git commit -m "Warehouse management system"
git remote add origin https://github.com/mallu771/wms-api.git or git remote add origin https://github.com/mallu771/wms-ui.git
git push -u origin main
```

## 2. Database

Create a free Neon project and copy its connection string (it includes `sslmode=require`).

## 3. API on Render

New → Blueprint → select the API repository (`render.yaml`). Enter:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Neon connection string |
| `DJANGO_ALLOWED_HOSTS` | the service hostname, for example `wms-api-xxxx.onrender.com` (no `https://`) |
| `CORS_ALLOWED_ORIGINS` | the UI origin, filled in after step 4 (use a placeholder first) |
| `EVAL_ADMIN_PASSWORD`, `EVAL_AUDITOR_PASSWORD`, `EVAL_TECHNICIAN_PASSWORD` | three **different** passwords, 12-128 characters, no whitespace |

To make one password: `python3 -c "import secrets; print(secrets.token_urlsafe(18))"`.
Keep them in a password manager. You need them for the submission form. Never commit them.

Set the Python version to 3.13 if Render does not pick up `.python-version`.
Check that `https://<api-host>/health/` returns `{"status": "ok"}`.

## 4. UI on Render

New → Blueprint → select the UI repository. Set `API_BASE_URL=https://<api-host>` (no trailing `/api`).
After it deploys, set the API's `CORS_ALLOWED_ORIGINS` to the exact UI origin
(`https://<ui-host>`, no trailing slash) and redeploy the API. If a hostname changed, update both variables.

## 5. Check the hosted demo

- [ ] Sign in as each of the three users.
- [ ] Refresh on `/dashboard`; the page should load, not 404.
- [ ] As technician, load a pallet; watch it appear in a second browser within 5 s; unload it.
- [ ] As auditor, confirm the chart has 7 days and there are no stock buttons.
- [ ] As admin, create a user, then remove its access.
- [ ] Open the UI on your phone.

Do **not** run the Playwright suite against the hosted demo.

## 6. Finalise

1. Replace every `<UI_REPO_URL>`, `<API_REPO_URL>`, `<HOSTED_UI_URL>` and `<HOSTED_API_URL>` in both repositories
   (`grep -rn "_URL>" --exclude-dir=node_modules .`).
2. Update the "not yet deployed" statements in this file and AI_USAGE.md, and complete "Candidate review".
3. Commit, push, then copy each full 40-character SHA with `git rev-parse HEAD`.
4. Submit the form **once**.

Keep both services and the database running for 14 days after the deadline. If the chart should show
varied sample history on the demo, create the Neon database close to submission time.
