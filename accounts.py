"""Who the user is, and the plans they saved.

On Cloud Run the site sits behind Google sign-in for Columbia accounts (IAP, Identity-Aware Proxy).
IAP adds a signed note to every request saying who the user is; this file checks Google's signature
before trusting it. On this computer there is no sign-in, so every request comes from one stand-in user.

Saved plans live in Firestore, in the project's database, one folder per user: users/{user id}/plans/{plan id}.
Only the server reads and writes them, always inside the signed-in user's own folder.
"""

# ---------- Setup ----------
import os
from datetime import datetime, timezone
from functools import cache

from fastapi import HTTPException, Request
from google.auth.transport import requests as google_requests
from google.cloud import firestore
from google.oauth2 import id_token

# Settings
PROJECT_ID = "ieor-4570-f26-xz2843"
IAP_ISSUER = "https://cloud.google.com/iap"
IAP_KEYS_URL = "https://www.gstatic.com/iap/verify/public_key"  # Google's public keys for IAP's signed notes
# Who the note must be written for: "/projects/NUMBER/locations/REGION/services/NAME", set on Cloud Run.
IAP_AUDIENCE = os.environ.get("IAP_AUDIENCE") or None
STAND_IN_USER = {"id": "stand-in-user", "email": "stand-in user on this computer"}  # everyone, on this computer
MAX_PLANS_LISTED = 20  # the most saved plans the page lists, newest first

ON_CLOUD_RUN = "K_SERVICE" in os.environ  # Cloud Run sets K_SERVICE; this computer does not


@cache
def database() -> firestore.Client:
    """The project's Firestore database, opened on first use."""
    return firestore.Client(project=PROJECT_ID)


# ---------- Who the user is ----------


def current_user(request: Request) -> dict:
    """The signed-in user as {"id", "email"}: from IAP's signed note on Cloud Run, the stand-in user here."""
    if not ON_CLOUD_RUN:
        return STAND_IN_USER
    note = request.headers.get("x-goog-iap-jwt-assertion")
    if not note:
        raise HTTPException(status_code=401, detail="Sign in with your Columbia account to use this site.")
    try:
        claims = id_token.verify_token(note, google_requests.Request(), audience=IAP_AUDIENCE, certs_url=IAP_KEYS_URL)
    except ValueError:
        raise HTTPException(status_code=401, detail="Your sign-in could not be checked. Reload the page.")
    if claims.get("iss") != IAP_ISSUER:
        raise HTTPException(status_code=401, detail="Your sign-in could not be checked. Reload the page.")
    return {"id": claims["sub"], "email": claims.get("email", "")}


# ---------- Saved plans ----------


def plans_folder(user_id: str) -> firestore.CollectionReference:
    """The folder that holds one user's saved plans."""
    return database().collection("users").document(user_id).collection("plans")


def save_plan(user_id: str, answers: dict, view: dict) -> str:
    """Save one approved plan under the user: their answers and the plan as the page shows it. Returns its id."""
    record = {"saved_at": datetime.now(timezone.utc), "answers": answers, "view": view}
    _, saved = plans_folder(user_id).add(record)
    return saved.id


def saved_plans(user_id: str, limit: int = MAX_PLANS_LISTED) -> list[dict]:
    """The user's saved plans, newest first, each with its id and when it was saved."""
    newest_first = plans_folder(user_id).order_by("saved_at", direction=firestore.Query.DESCENDING).limit(limit)
    plans = []
    for document in newest_first.stream():
        record = document.to_dict()
        record["id"] = document.id
        record["saved_at"] = record["saved_at"].isoformat()
        plans.append(record)
    return plans


def last_saved_plan(user_id: str) -> dict | None:
    """The user's most recent saved plan, or None."""
    plans = saved_plans(user_id, limit=1)
    return plans[0] if plans else None


def delete_saved_plans(user_id: str) -> int:
    """Delete every plan the user saved. Returns how many were deleted."""
    deleted = 0
    for document in plans_folder(user_id).stream():
        document.reference.delete()
        deleted += 1
    return deleted
