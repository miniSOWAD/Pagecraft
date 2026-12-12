# Pagecraft PDF Studio — Backend

This is the FastAPI backend for Pagecraft PDF Studio. It includes PDF merging, inclusive page-range deletion, and a non-destructive full-document PDF preview endpoint.

## Start locally

```bash
python -m venv .venv
# Activate the virtual environment, then:
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

Run the API tests with:

```bash
PYTHONPATH=. python -m pytest -q
```

The backend ZIP includes `.env.example`, but not a live `.env` file. Set your own environment variables and storage credentials.
