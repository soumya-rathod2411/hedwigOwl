"""
hedwig_db.py -- the one small module that talks to Supabase.

Used by hedwig_reporter.py (after each new report) and by
migrate_to_supabase.py (one-time copy of the old reports).

Design rules:
  * It reads its settings from environment variables, which on GitHub come
    from Actions secrets:  SUPABASE_URL  and  SUPABASE_SERVICE_KEY.
    The key is never printed and never written to any file.
  * If those variables are missing, everything here quietly does nothing,
    so the pipeline still works exactly as before.
  * save_report() NEVER raises. A database problem must not make the nightly
    report fail -- the repo copy of the report is still saved either way.
"""

import os
import requests

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()

PDF_BUCKET = "reports-pdf"
RAW_BUCKET = "raw-data"
TIMEOUT = 30  # seconds -- never let a stuck request hang the whole job


def is_configured():
    """True only when both settings exist and the URL looks like a real https address."""
    return bool(SUPABASE_URL.startswith("https://") and SERVICE_KEY)


def _headers(content_type=None, extra=None):
    h = {"apikey": SERVICE_KEY}
    # Older-style (JWT) keys start with "eyJ" and also go in the Authorization
    # header. Newer-style secret keys ("sb_secret_...") are sent as apikey only.
    if SERVICE_KEY.startswith("eyJ"):
        h["Authorization"] = "Bearer " + SERVICE_KEY
    if content_type:
        h["Content-Type"] = content_type
    if extra:
        h.update(extra)
    return h


def _check(response, what):
    """Raises a readable error (status + a short piece of the reply, never headers/keys)."""
    if not response.ok:
        raise RuntimeError(f"{what} failed: HTTP {response.status_code} {response.text[:200]}")


def upload_file(bucket, name, data, content_type):
    """Uploads (or overwrites) one file into a storage bucket."""
    url = f"{SUPABASE_URL}/storage/v1/object/{bucket}/{name}"
    r = requests.post(url, data=data, timeout=TIMEOUT,
                      headers=_headers(content_type, {"x-upsert": "true"}))
    _check(r, f"upload {bucket}/{name}")


def upsert_report_row(row):
    """Inserts the report row, or replaces it if that date already exists."""
    url = f"{SUPABASE_URL}/rest/v1/reports?on_conflict=report_date"
    r = requests.post(url, json=row, timeout=TIMEOUT, headers=_headers(
        "application/json", {"Prefer": "resolution=merge-duplicates,return=minimal"}))
    _check(r, "save report row")


def save_report(report_date, generated_at, pdf_file, body_text, preview, raw_file=None):
    """
    Saves one report to Supabase: its PDF, its raw data file (if any) and its
    database row. Returns True on success, False on any problem. Never raises.
    """
    if not is_configured():
        print("Supabase not configured (SUPABASE_URL / SUPABASE_SERVICE_KEY missing) -- skipping.")
        return False
    try:
        pdf_name = f"hedwig_report_{report_date}.pdf"
        with open(pdf_file, "rb") as f:
            upload_file(PDF_BUCKET, pdf_name, f.read(), "application/pdf")

        raw_name = None
        if raw_file and os.path.exists(raw_file):
            raw_name = f"hedwig_data_{report_date}.jsonl"
            with open(raw_file, "rb") as f:
                upload_file(RAW_BUCKET, raw_name, f.read(), "text/plain")

        upsert_report_row({
            "report_date": report_date,
            "generated_at": generated_at,
            "pdf_path": pdf_name,
            "raw_path": raw_name,
            "preview": preview,
            "body_text": body_text,
        })
        print(f"Saved to Supabase: report {report_date} (PDF, raw data, text).")
        return True
    except Exception as e:
        print(f"WARNING: could not save to Supabase ({e}). The repo copy is unaffected.")
        return False
