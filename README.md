# Email Agent

This folder is the main project root.

## Active Structure

- `backend/`: FastAPI backend for Gmail + Groq integration
- `extension/`: Chrome extension for Gmail UI injection

## Backend

Run from this folder:

```powershell
cd email_agent
uvicorn backend.main:app --reload
```

Backend configuration lives in `backend/.env`.

Backend source layout:

- `backend/app/`: application package
- `backend/main.py`: stable uvicorn entrypoint shim
- `backend/tests/`: backend API tests

Expected files inside `backend/`:

- `credentials.json`
- `token.json`

Health check:

```text
http://localhost:8000/api/health
```

## Chrome Extension

Load the unpacked extension from:

```text
email_agent/extension
```

Open Chrome extension management:

```text
chrome://extensions
```

Then:

1. Enable Developer mode.
2. Click Load unpacked.
3. Select the `email_agent/extension` folder.

## Tests

Run backend tests from the project root:

```powershell
cd email_agent
..\.venv\Scripts\python.exe -m pytest backend/tests -q
```
