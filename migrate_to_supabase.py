"""
migrate_to_supabase.py -- ONE-TIME copy of your existing reports into Supabase.

For every entry in reports/index.json it uploads:
  * the PDF   (reports/pdf/...)            -> reports-pdf bucket
  * the text  (reports/txt/...)            -> the body_text column
  * the raw JSON archive, if one exists    -> raw-data bucket
                       (data/hedwig_data_archive_<date>.jsonl)
and writes the database row.

It is safe to run again: every upload overwrites and every row is
"insert or replace", so nothing is ever duplicated.
It only READS your repo files; it never changes or deletes them.
"""

import json
import os
import sys
from datetime import datetime, timezone

import hedwig_db

REPORTS = "reports"
PDF_DIR = os.path.join(REPORTS, "pdf")
TXT_DIR = os.path.join(REPORTS, "txt")
INDEX = os.path.join(REPORTS, "index.json")
DATA_DIR = "data"

if not hedwig_db.is_configured():
    sys.exit("SUPABASE_URL / SUPABASE_SERVICE_KEY are not set -- add them as repo secrets first.")

with open(INDEX, "r", encoding="utf-8") as f:
    entries = json.load(f)

ok, failed, skipped = 0, 0, 0
for e in sorted(entries, key=lambda x: x.get("date", "")):
    date = e.get("date", "")
    pdf_file = os.path.join(PDF_DIR, e.get("pdf", ""))
    txt_file = os.path.join(TXT_DIR, e.get("txt", ""))
    raw_file = os.path.join(DATA_DIR, f"hedwig_data_archive_{date}.jsonl")

    if not os.path.exists(pdf_file):
        print(f"SKIP {date}: PDF not found ({pdf_file})")
        skipped += 1
        continue

    body = "(report text not available)"
    if os.path.exists(txt_file):
        with open(txt_file, "r", encoding="utf-8") as f:
            body = f.read()

    # Older entries were saved as UTC without a time zone -- mark them as UTC.
    generated = e.get("generated_at") or datetime.now(timezone.utc).isoformat()
    if datetime.fromisoformat(generated).tzinfo is None:
        generated = generated + "+00:00"

    has_raw = os.path.exists(raw_file)
    if hedwig_db.save_report(date, generated, pdf_file, body, e.get("preview"),
                             raw_file if has_raw else None):
        ok += 1
        print(f"  {date}: done" + ("" if has_raw else " (no raw data archive found for this date)"))
    else:
        failed += 1

print(f"\nFinished. Copied: {ok}   Skipped: {skipped}   Failed: {failed}")
sys.exit(1 if failed else 0)
