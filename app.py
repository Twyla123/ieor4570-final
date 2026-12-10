"""The web server: shows the page, runs the planner and the critic, and saves a plan after approval.

POST /api/plan      the page's answers in; a checked plan out, waiting for the user's decision
POST /api/decision  "save" approves the waiting save step; a typed change makes the planner rewrite
POST /api/photos    photos of a place in; the listed equipment Gemini spots in them out
POST /api/gym-search  a gym's name in; the listed equipment web pages say it has, and the pages, out
GET /api/me         who is signed in
GET /api/leg-heavy  the activities whose guide says they are hard on the legs
GET /api/plans      the signed-in user's saved plans, newest first
DELETE /api/plans   delete them
"""

# ---------- Setup ----------
import os
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated

import uvicorn
from agents import RunResult
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import accounts
import checks
import gym_search
import photos
import planner
from plan import Answers, PlanContext

# Settings
PENDING_MINUTES = 60  # how long a plan waits for the user's decision before it is forgotten
FIRST_REQUEST = "Write my plan for this week."
MAX_PHOTOS = 6  # photos read in one request; the page allows this many for each place
MAX_PHOTO_CHARACTERS = 1_000_000  # one photo as a data URL; the page's 1024-pixel copy fits well under this
MAX_GYM_CHARACTERS = 120  # a gym's name and city as typed on the page

app = FastAPI()


@dataclass
class Pending:
    """A checked plan waiting for the user: the run context and the paused save step."""

    ctx: PlanContext
    paused: RunResult | None  # None when code checks still fail, so there is nothing to approve
    created: float


# Plans waiting for a decision, by run id. They live in this server's memory, so Cloud Run runs one instance.
pending: dict[str, Pending] = {}


class PlanRequest(BaseModel):
    answers: Answers


class DecisionRequest(BaseModel):
    run_id: str
    save: bool  # true for "Save this plan", false for a typed change
    change: str = ""


class PhotosRequest(BaseModel):
    photos: list[Annotated[str, Field(max_length=MAX_PHOTO_CHARACTERS)]] = Field(min_length=1, max_length=MAX_PHOTOS)
    names: list[str] = Field(min_length=1, max_length=60)  # the equipment list on the page


class GymSearchRequest(BaseModel):
    gym: str = Field(max_length=MAX_GYM_CHARACTERS)
    names: list[str] = Field(min_length=1, max_length=60)  # the equipment list on the page


# ---------- Helpers ----------


def forget_old_plans() -> None:
    """Drop plans that waited longer than PENDING_MINUTES."""
    cutoff = time.time() - PENDING_MINUTES * 60
    for run_id in [rid for rid, entry in pending.items() if entry.created < cutoff]:
        del pending[run_id]


async def check_and_pause(ctx: PlanContext) -> RunResult | None:
    """Pause at the save step when nothing must be fixed; otherwise there is nothing to approve yet."""
    if ctx.must_fix:
        return None
    return await planner.ask_to_save(ctx)


def plan_reply(run_id: str, entry: Pending) -> dict:
    """What the page needs to show a checked plan and the user's choices."""
    status = "awaiting_approval" if entry.paused else "needs_changes"
    return {"status": status, "run_id": run_id, **planner.page_view(entry.ctx)}


def last_saved_or_none(user_id: str) -> dict | None:
    """The user's last saved plan; None when there is none or the database cannot be read, so planning goes on."""
    try:
        return accounts.last_saved_plan(user_id)
    except Exception as error:
        print(f"Could not read the last saved plan: {type(error).__name__}: {error}")
        return None


def error_reply(error: Exception) -> dict:
    """Show a failed model call on the page instead of a server error."""
    return {"status": "error", "message": f"{type(error).__name__}: {str(error)[:300]}"}

async def save(run_id: str, entry: Pending) -> dict:
    """Save a waiting plan once. It leaves the waiting list before the save starts, so a second click
    finds nothing to save; it goes back only if the save failed before anything was written."""
    if entry.paused is None:
        return {"status": "needs_changes", "message": "This plan still fails a check. Ask for a change first."}
    del pending[run_id]
    try:
        saved = await planner.save_after_approval(entry.ctx, entry.paused)
    except Exception as error:
        if entry.ctx.saved_plan is not None:
            return {"status": "saved"}  # the plan was written; only the model's closing sentence failed
        pending[run_id] = entry
        return error_reply(error)
    return {"status": "saved" if saved else "not_saved"}


# ---------- Routes ----------


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "index.html")


@app.get("/api/me")
def who_is_signed_in(request: Request):
    user = accounts.current_user(request)
    return {"email": user["email"], "signed_in": accounts.ON_CLOUD_RUN}


@app.get("/api/leg-heavy")
def activities_hard_on_the_legs():
    """The activities whose guide says "Leg load: high", by simple name: the list the leg check uses."""
    return {"activities": sorted(checks.LEG_HEAVY)}


@app.get("/api/plans")
def list_saved_plans(request: Request):
    user = accounts.current_user(request)
    return {"plans": accounts.saved_plans(user["id"])}


@app.delete("/api/plans")
def delete_saved_plans(request: Request):
    user = accounts.current_user(request)
    return {"deleted": accounts.delete_saved_plans(user["id"])}


@app.post("/api/plan")
async def make_plan(body: PlanRequest, request: Request):
    forget_old_plans()
    user = accounts.current_user(request)
    ctx = PlanContext(answers=body.answers, user_id=user["id"], last_saved=last_saved_or_none(user["id"]))
    try:
        await planner.write_and_check(ctx, FIRST_REQUEST)
        paused = await check_and_pause(ctx)
    except Exception as error:
        return error_reply(error)
    run_id = str(uuid.uuid4())
    pending[run_id] = Pending(ctx=ctx, paused=paused, created=time.time())
    return plan_reply(run_id, pending[run_id])


@app.post("/api/decision")
async def decide(body: DecisionRequest, request: Request):
    user = accounts.current_user(request)
    entry = pending.get(body.run_id)
    if entry is None or entry.ctx.user_id != user["id"]:  # a plan can be decided only by the user who asked for it
        return {"status": "expired", "message": "This plan is no longer waiting. Make a new plan."}
    if body.save:
        return await save(body.run_id, entry)
    # While the plan is rewritten, the plan on screen cannot be saved. The rewrite works on a copy of the run:
    # if it fails, the plan on screen and its approval stay as they were, so "Try again" starts from that plan.
    approved, entry.paused = entry.paused, None
    # The guides and programs the rewrite reads go on new lists, so a failed rewrite adds nothing to the plan kept.
    ctx = replace(entry.ctx, change=body.change.strip(), revisions=0,
                  guides_read=list(entry.ctx.guides_read), programs_read=list(entry.ctx.programs_read))
    try:
        await planner.write_and_check(ctx, planner.change_request(ctx, ctx.change))
        paused = await check_and_pause(ctx)
    except Exception as error:
        entry.paused = approved
        return error_reply(error)
    entry.ctx, entry.paused = ctx, paused
    return plan_reply(body.run_id, entry)


@app.post("/api/photos")
async def read_photos(body: PhotosRequest):
    """Which listed equipment Gemini spots in photos of a place. The photos are not kept."""
    if not all(photo.startswith("data:image/") for photo in body.photos):
        return {"status": "error", "message": "Only photos can be read."}
    try:
        spotted = await photos.spot_equipment(body.photos, body.names)
    except Exception as error:
        return error_reply(error)
    return {"status": "ok", **spotted.model_dump()}


@app.post("/api/gym-search")
async def search_gym(body: GymSearchRequest):
    """Which listed equipment web pages say a gym has, and the pages. Nothing is kept."""
    gym = body.gym.strip()
    if not gym:
        return {"status": "error", "message": "Type the gym's name and city."}
    try:
        found = await gym_search.search_equipment(gym, body.names)
    except Exception as error:
        return error_reply(error)
    return {"status": "ok", **found}


if __name__ == "__main__":
    # Cloud Run sets PORT and needs 0.0.0.0. Anywhere else the server answers only this computer.
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0" if accounts.ON_CLOUD_RUN else "127.0.0.1", port=port)
