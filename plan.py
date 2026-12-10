"""The plan's fixed fields and the run context every agent, tool and check shares.

The fields are the structured output: Gemini must fill them, so code can read and check every entry.
The context holds the user's answers and what happened during the run; the model never sees it directly.
"""

# ---------- Setup ----------
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel

DayName = Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
PlaceName = Literal["Gym", "Home"]


# ---------- The user's answers, as the page sends them ----------


class WeekDay(BaseModel):
    place: PlaceName | None  # the place for weight training on this day, if any
    activities: list[str]


class About(BaseModel):
    goal: str
    experience: str | None = None
    pastSports: str = ""
    recentWeights: str = ""
    age: str = ""
    heightCm: str = ""
    weightKg: str = ""


class Pain(BaseModel):
    nothingHurts: bool = False
    places: list[str] = []  # for example ["Knee", "Lower back"], or ["Somewhere else"] with the note saying where
    note: str = ""  # optional, in the user's words


class Answers(BaseModel):
    places: list[PlaceName]
    daysAtPlace: dict[PlaceName, int]
    minutes: int
    activities: list[str]
    daysForActivity: dict[str, int]
    usesDayPlan: bool
    week: dict[DayName, WeekDay]
    equipment: dict[PlaceName, list[str]]
    bodyweightOnly: dict[PlaceName, bool]
    about: About
    pain: Pain = Pain()


# ---------- The plan's fixed fields ----------


class Exercise(BaseModel):
    exercise: str  # named exactly as in equipment.md, for example "Lat pull-down"; code looks up its equipment
    sets_reps: str  # sets × reps, for example "3 × 10" or "3 × 8-12"
    start_weight: str  # "" unless the user typed a weight for this exercise, for example "20 kg"
    weight_from: str  # the user's own words that weight came from, or ""


class Workout(BaseModel):
    place: PlaceName
    focus: str  # for example "Upper body"
    exercises: list[Exercise]  # in the order to do them


class Day(BaseModel):
    day: DayName
    activities: list[str]  # the user's other activities on this day, for example ["Tennis"]
    workout: Workout | None  # None on a day without weight training


class WeekPlan(BaseModel):
    days: list[Day]  # Monday to Sunday
    program_used: str  # the Liftosaur program file the plan started from, or "" when it was built from the guides
    program_changes: list[str]  # each change made to that program for this user, with its reason
    notes: list[str]  # 2 to 4 reasons for how the week looks, each tied to the user's answers
    cautions: list[str]  # warning signs to stop and get help, for the user's pain; empty when nothing hurts


class Verdict(BaseModel):
    passes: bool
    problems: list[str]  # each one names the day and the entry, and says what to change


# ---------- The run context ----------


@dataclass
class PlanContext:
    """One user's planning run: their answers, the latest draft, and what the checks found."""

    answers: Answers  # the page's answers, exactly as sent
    user_id: str = ""  # the signed-in user, whose account a saved plan goes to
    last_saved: dict | None = None  # the user's last saved plan, which the new plan builds on
    plan: WeekPlan | None = None  # the latest draft
    change: str = ""  # the change the user last asked for, which the critic checks each new draft makes
    must_fix: list[str] = field(default_factory=list)  # what the code checks found that blocks saving
    warnings: list[str] = field(default_factory=list)  # what the code warnings and the critic's judgment found
    critic_note: str = ""  # what the critic did, in one line for the page
    revisions: int = 0  # how many times the critic sent the plan back
    guides_read: list[str] = field(default_factory=list)  # guide files the planner opened
    programs_found: list[str] = field(default_factory=list)  # Liftosaur programs that fit this user
    programs_read: list[str] = field(default_factory=list)  # Liftosaur programs the planner opened
    saved_plan: WeekPlan | None = None  # set only after the user approves
