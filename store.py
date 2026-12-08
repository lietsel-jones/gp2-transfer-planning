"""
Where cohort records live between screens, apps and sessions.

Two kinds of record, both keyed by the GP2 study code issued when the site
interest form (Stage 1) is first submitted:

  submissions/<code>.json   the site interest form — Stage 2 loads it by code
  plans/<code>.json         the transfer plan submitted from Stage 2

The code is the only thing that unlocks a record — PIs do not have accounts —
so it is random, never derived from the study name, and there is deliberately
no way to list records.

Backend, chosen by environment variable:
  GP2_SIF_BUCKET=<name>   Google Cloud Storage, objects at the paths above
                          (GP2_GCP_SA_KEY: service-account key as JSON text,
                          for hosts without default Google credentials)
  (unset)                 local folder with the same layout, GP2_SIF_LOCAL_DIR
                          or ./local_store — for a laptop without cloud
                          credentials

Everything storage-specific is in this file, so moving to Firestore later means
changing these functions and nothing in either app.
"""

import json
import os
import re
import secrets
from pathlib import Path

# No 0/O, 1/I/L: the code is read off a screen and typed back in.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_RE = re.compile(r"^GP2-[%s]{4}-[%s]{4}$" % (ALPHABET, ALPHABET))
SUBMISSION, PLAN = "submissions", "plans"
KINDS = (SUBMISSION, PLAN)


def new_code() -> str:
    part = lambda: "".join(secrets.choice(ALPHABET) for _ in range(4))
    return f"GP2-{part()}-{part()}"


def normalise(code: str) -> str | None:
    """Forgive case, spaces and a missing prefix; None if it cannot be a code."""
    c = re.sub(r"[\s-]", "", (code or "").upper())
    if len(c) == 11 and c.startswith("GP2"):
        c = c[3:]
    c = f"GP2-{c[:4]}-{c[4:]}"
    return c if CODE_RE.match(c) else None


def _bucket():
    name = os.environ.get("GP2_SIF_BUCKET", "").strip()
    if not name:
        return None
    from google.cloud import storage    # only needed when a bucket is set
    # Hosts with no Google identity of their own (Streamlit Community Cloud)
    # pass a service-account key as JSON text. Elsewhere — Cloud Run, or a
    # laptop after `gcloud auth application-default login` — the default
    # credentials are used.
    key = os.environ.get("GP2_GCP_SA_KEY", "").strip()
    if key:
        info = json.loads(key)
        client = storage.Client.from_service_account_info(
            info, project=info.get("project_id"))
    else:
        client = storage.Client()
    return client.bucket(name)


def _local_path(kind: str, code: str) -> Path:
    root = Path(os.environ.get("GP2_SIF_LOCAL_DIR")
                or Path(__file__).parent / "local_store")
    d = root / kind
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{code}.json"


def _exists(code: str, kind: str) -> bool:
    b = _bucket()
    if b is not None:
        return b.blob(f"{kind}/{code}.json").exists()
    return _local_path(kind, code).exists()


def save(record: dict, code: str | None = None, kind: str = SUBMISSION) -> str:
    """Save a record and return its code.

    Pass the code from an earlier save to overwrite it — a PI fixing a typo
    keeps the same code, and a plan is filed under its site interest form's
    code. Without one, a fresh code is issued.
    """
    assert kind in KINDS, kind
    if code is None:
        code = new_code()
        while any(_exists(code, k) for k in KINDS):
            code = new_code()
    record = {**record, "code": code}
    body = json.dumps(record, indent=2, default=str)
    b = _bucket()
    if b is not None:
        b.blob(f"{kind}/{code}.json").upload_from_string(
            body, content_type="application/json")
    else:
        _local_path(kind, code).write_text(body)
    return code


def load(code: str, kind: str = SUBMISSION) -> dict | None:
    """The record for this code, or None if there is none."""
    assert kind in KINDS, kind
    code = normalise(code)
    if code is None:
        return None
    b = _bucket()
    if b is not None:
        blob = b.blob(f"{kind}/{code}.json")
        return json.loads(blob.download_as_text()) if blob.exists() else None
    f = _local_path(kind, code)
    return json.loads(f.read_text()) if f.exists() else None
