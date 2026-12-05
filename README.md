# Business Analyst AI Agent

A Django-based business intelligence dashboard that analyzes CSV/XLSX datasets, calculates deterministic KPIs with pandas, and provides retrieval-augmented business answers using Google Gemini and FAISS.

## Current status

This repository contains a sanitized prototype suitable for continued development. It is **not yet production-ready for untrusted, multi-user business data**. Before deployment, add authentication and per-user ownership, secure dataset/index storage, background processing and quotas, stronger upload validation, privacy/consent controls for external AI processing, and a safe strategy for FAISS index loading.

## Features

- CSV and Excel upload
- Dataset preview, data-quality metrics, KPI summaries, trends, and charts
- Business insights and recommendations
- Ask Your Data endpoint using Gemini + FAISS retrieval
- Analysis history stored through Django ORM
- PDF and Excel report downloads in the browser

## Local setup

1. Create and activate a Python 3.12 virtual environment.
2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `config/.env` and set local values. Keep `config/.env` private.
4. Apply migrations and start Django:

   ```powershell
   python manage.py migrate
   python manage.py runserver
   ```

The local default database is SQLite. Configure the `MYSQL_*` variables and set `DB_ENGINE=django.db.backends.mysql` when using MySQL.

## Deployment

The included `Procfile` runs:

```text
web: gunicorn config.wsgi:application
```

Configure these environment variables in the hosting platform:

- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG=False`
- `DJANGO_ALLOWED_HOSTS`
- `DJANGO_CSRF_TRUSTED_ORIGINS` when needed
- `GOOGLE_API_KEY`
- Database variables when using MySQL

Run the following release steps:

```powershell
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
```

## Security and data handling

- Never commit `config/.env`, `db.sqlite3`, `user_datasets/`, or `faiss_indexes/`.
- The Google API key and database password that were previously present in the local project must be rotated before use.
- Uploaded datasets may contain confidential business or personal data. Obtain appropriate approval before sending data to an external AI provider.
- Do not expose the history or delete endpoints publicly until authentication and ownership checks are implemented.

## Validation

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
python -m compileall -q config dashboard manage.py
```
