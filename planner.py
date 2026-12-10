"""How one weekly plan is written, checked and saved.

1. The planner (Gemini) reads the guides it needs, looks for a fitting program in Liftosaur's free
   library, and writes the week in fixed fields.
2. The critic checks the draft: 9 code checks first, then a Gemini judgment of the goal, the pain, and
   any change the user asked for. A draft with problems goes back to the planner with the reasons, at most
   MAX_REVISIONS times.
3. The plan is saved only when the user approves: save_plan waits for that approval.
"""

# ---------- Setup ----------
from agents import Agent, ModelSettings, RunContextWrapper, Runner, RunResult, function_tool, set_tracing_disabled
from agents.extensions.models.litellm_model import LitellmModel

import accounts
import checks
import tools
from plan import Answers, PlanContext, Verdict, WeekPlan

set_tracing_disabled(True)  # traces would upload to OpenAI, which needs an OpenAI key

# Settings
PLANNER_MODEL = "vertex_ai/gemini-3.5-flash-lite"
CRITIC_MODEL = "vertex_ai/gemini-3.5-flash-lite"
MAX_REVISIONS = 2  # how many times the critic may send a draft back before the user sees it
MODEL_TIMEOUT_SECONDS = 90  # one model call gives up after this long
MODEL_RETRIES = 2  # and is tried again this many times

# LiteLLM routes each call to Gemini on Vertex AI; api_key is unused because Vertex uses Google credentials.
VERTEX = {"vertex_location": "global", "timeout": MODEL_TIMEOUT_SECONDS, "num_retries": MODEL_RETRIES}


# ---------- The user's answers in plain words ----------


def describe_answers(answers: Answers) -> str:
    """Write the user's answers as plain lines, the way the planner and the critic read them."""
    lines = []
    for place in answers.places:
        days = answers.daysAtPlace.get(place, 0)
        if answers.bodyweightOnly.get(place):
            equipment = "bodyweight only"
        else:
            equipment = ", ".join(answers.equipment.get(place, [])) or "none selected"
        lines.append(f"{place}: {days} weight-training days a week. Equipment at {place}: {equipment}.")
    lines.append(
        f"Workout length: {answers.minutes} minutes, so at most {checks.most_sets(answers.minutes)} sets per workout "
        f"(a {checks.WARM_UP_MINUTES}-minute warm-up, then about {checks.MINUTES_PER_SET} minutes per set)."
    )
    for activity, days in answers.daysForActivity.items():
        lines.append(f"{activity}: {days} days a week.")
    leg_heavy = [activity for activity in answers.daysForActivity if checks.simple_name(activity) in checks.LEG_HEAVY]
    if leg_heavy:
        lines.append(f"Hard on the legs, by the activity guides: {', '.join(leg_heavy)}.")
    if answers.usesDayPlan:
        lines.append("The user fixed the days in a weekly planner:")
        for day, entry in answers.week.items():
            parts = [f"weight training at {entry.place}" if entry.place else "", ", ".join(entry.activities)]
            lines.append(f"  {day}: {'; '.join(p for p in parts if p) or 'rest'}")
    about = answers.about
    lines.append(f"Goal: {about.goal}.")
    if about.experience:
        lines.append(f"Lifting experience: {about.experience}.")
    pain = answers.pain
    if pain.places:
        lines.append(f"Pain or injury at: {', '.join(pain.places)}.")
    if pain.note:
        # With nothing hurting, the note is about something else, so it is not called a note about pain.
        label = "About the pain, in the user's words" if pain.places else "A note from the user"
        lines.append(f"{label}: {pain.note}")
    if about.pastSports:
        lines.append(f"Sports played before: {about.pastSports}")
    if about.recentWeights:
        lines.append(f"Recent weights, in the user's words: {about.recentWeights}")
    for label, value, unit in [("Age", about.age, "years"), ("Height", about.heightCm, "cm"), ("Weight", about.weightKg, "kg")]:
        if value:
            lines.append(f"{label}: {value} {unit}.")
    return "\n".join(lines)


# ---------- The planner ----------

PLANNER_RULES = """\
You write a one-week weight-training plan that fits this user's week, places, equipment and body.

Before writing:
1. Call list_guides. Read plan-basics.md and equipment.md, the file for the user's goal, the file for
   each of the user's activities, and limitations.md when the user reports pain or an injury.
2. Call find_programs. If it lists programs, read the best fit with read_program.

Rules for the plan:
- Fill all seven days, Mon to Sun. Put each of the user's activities on as many days as the user gave.
- Plan exactly the number of weight-training days the user gave for each place. If the user fixed the
  days in a weekly planner, use exactly those days, places and activities.
- Use only exercises from equipment.md, named exactly as written there, whose equipment the user has
  at that workout's place. Use each exercise once per workout.
- Write sets_reps as sets × reps, for example "3 × 10" or "3 × 8-12", with at least 2 sets per
  exercise. Use close to the most sets per workout given below, without going over. Order each workout
  as plan-basics.md says.
- Each week, cover upper-body push, upper-body pull and lower body. Put the leg exercises on lifting
  days that are not the day of, or the day before, an activity listed below as hard on the legs, and
  not on two days in a row. Leave legs out only when no lifting day allows them.
- Pain or injury: for each place that hurts, leave out the exercises limitations.md says make it worse,
  and put its warning signs in cautions, once. For "Somewhere else", work from the user's note. When
  nothing hurts, leave cautions empty.
- Start weight: leave start_weight and weight_from empty unless the user typed a weight for that
  exercise. Then use that weight or less, in the user's unit, and less if the user's words say it was
  long ago or at another gym; copy the user's words into weight_from.
- Program: a program from find_programs is only a starting point, never a plan to copy. Keep what fits
  this user and change what does not fit their days, activities, equipment, time or pain. Put its file
  name in program_used and each change, with its reason, in program_changes. If it cannot be adapted,
  leave both empty and build the plan from the guides.
- If the user has a last saved plan (shown after the answers), build on it: keep the exercises that
  still fit the new answers, so the user can keep progressing on them, and say in notes what changed.
- In notes, write 2 to 4 reasons for how the week looks, each tied to the user's answers, for example
  "No deadlifts, because your lower back aches after them."
- Write focus in sentence case, for example "Full body" or "Upper body".
- Write everything in your own words."""


def describe_last_plan(last: dict) -> str:
    """The user's last saved plan in plain lines, so the new plan can build on it (memory across visits)."""
    lines = [f"The user's last saved plan, saved {last['saved_at'][:10]}:"]
    for day in last["view"]["plan"]["days"]:
        workout = day["workout"]
        if workout:
            exercises = ", ".join(f"{row['exercise']} {row['sets_reps']}" for row in workout["exercises"])
            lines.append(f"  {day['day']}: {workout['focus']}: {exercises}")
    return "\n".join(lines)


def planner_instructions(ctx: RunContextWrapper[PlanContext], agent: Agent) -> str:
    """The planner's rules, this user's answers, and their last saved plan if they have one
    (dynamic instructions, read from the run context)."""
    instructions = PLANNER_RULES + "\n\nThe user's answers:\n" + describe_answers(ctx.context.answers)
    if ctx.context.last_saved:
        instructions += "\n\n" + describe_last_plan(ctx.context.last_saved)
    return instructions


planner = Agent[PlanContext](
    name="Planner",
    instructions=planner_instructions,
    model=LitellmModel(model=PLANNER_MODEL, api_key="unused"),
    model_settings=ModelSettings(extra_args=VERTEX),
    tools=[tools.list_guides, tools.read_guide, tools.find_programs, tools.read_program],
    output_type=WeekPlan,
)


# ---------- The critic ----------

CRITIC_RULES = """\
You review a one-week weight-training plan for one user. Code has already checked the exercises,
equipment, days, activities, time, leg placement and weights. You judge only these things:
1. The plan serves the user's goal.
2. It respects the user's pain or injury, and the user's note about it if there is one.
3. If the user asked for a change, the plan makes that change.
A plan fails an item only if you can name the day and the exercise. Write each problem as one sentence
that names the day and the exercise and says what to change. If nothing clearly fails, it passes."""

critic = Agent[PlanContext](
    name="Critic",
    instructions=CRITIC_RULES,
    model=LitellmModel(model=CRITIC_MODEL, api_key="unused"),
    model_settings=ModelSettings(extra_args=VERTEX),
    output_type=Verdict,
)


async def review(ctx: PlanContext) -> None:
    """Check the latest draft: the code checks first, then the critic's judgment. Store what it finds in ctx."""
    ctx.must_fix, code_warnings = checks.run_checks(ctx.plan, ctx.answers)
    request = "The user's answers:\n" + describe_answers(ctx.answers)
    if ctx.change:
        request += f"\n\nThe user asked for this change: {ctx.change}"
    request += "\n\nThe plan:\n" + ctx.plan.model_dump_json(indent=1)
    verdict = (await Runner.run(critic, request, context=ctx)).final_output
    ctx.warnings = code_warnings + ([] if verdict.passes else verdict.problems)


def critic_note(revisions: int, first_reasons: list[str]) -> str:
    """One line for the page saying what the critic did."""
    if revisions == 0:
        return "The critic (code checks and a second AI) passed the first draft."
    times = "once" if revisions == 1 else f"{revisions} times"
    return f"The critic (code checks and a second AI) sent the plan back {times}. First reason: {first_reasons[0]}"


async def write_and_check(ctx: PlanContext, request: str) -> None:
    """Write a draft, check it, and send it back with the reasons at most MAX_REVISIONS times."""
    conversation = [{"role": "user", "content": request}]
    first_reasons = []
    for attempt in range(MAX_REVISIONS + 1):
        draft = await Runner.run(planner, conversation, context=ctx)
        ctx.plan = draft.final_output
        await review(ctx)
        reasons = ctx.must_fix + ctx.warnings
        if not reasons or attempt == MAX_REVISIONS:
            break
        ctx.revisions += 1
        first_reasons = first_reasons or reasons
        feedback = "The critic sent the plan back. Fix these problems and keep the rest:\n- " + "\n- ".join(reasons)
        if ctx.change:
            feedback += f"\nKeep the change the user asked for: {ctx.change}"
        conversation = draft.to_input_list() + [{"role": "user", "content": feedback}]
    ctx.critic_note = critic_note(ctx.revisions, first_reasons)


def change_request(ctx: PlanContext, change: str) -> str:
    """The message that asks the planner to rewrite the current plan with the user's change."""
    return (
        "Here is the user's current plan:\n" + ctx.plan.model_dump_json(indent=1)
        + f"\n\nThe user asked for this change: {change}\nRewrite the plan with this change and keep the rest."
    )


# ---------- What the user sees ----------


def plan_for_page(plan: WeekPlan) -> dict:
    """The plan as the page shows it, with each workout's length and each exercise's equipment from the guide."""
    shown = plan.model_dump()
    for day, entry in zip(plan.days, shown["days"]):
        if day.workout is None:
            continue
        entry["workout"]["minutes"] = checks.workout_minutes(day.workout)
        for row in entry["workout"]["exercises"]:
            row["equipment"] = checks.equipment_for(row["exercise"])
    return shown


def program_used(ctx: PlanContext) -> dict | None:
    """The Liftosaur program the plan started from, with the changes made for this user."""
    file = ctx.plan.program_used
    if file not in ctx.programs_read:
        return None  # only a program the planner actually read counts
    program = tools.PROGRAM_INDEX[file]
    return {"name": program["name"], "author": program["author"], "link": program["source_url"],
            "changes": ctx.plan.program_changes}


def exercise_names(days: list[dict]) -> list[str]:
    """Each exercise named in a plan's days, once, in the order it first appears."""
    names = []
    for day in days:
        for row in (day["workout"] or {}).get("exercises", []):
            if row["exercise"] not in names:
                names.append(row["exercise"])
    return names


def saved_plan_note(plan: WeekPlan, last_saved: dict | None) -> str | None:
    """Which exercises the new plan kept from the user's last saved plan and which it dropped
    (memory across visits). Written by code, so it is there every time a saved plan exists."""
    if not last_saved:
        return None
    new = exercise_names(plan.model_dump()["days"])
    saved = exercise_names(last_saved["view"]["plan"]["days"])
    kept = [name for name in new if name in saved]
    dropped = [name for name in saved if name not in new]
    if not kept:
        return "This plan uses none of the exercises from your saved plan."
    note = "Kept from your saved plan: " + ", ".join(kept) + "."
    if dropped:
        note += " Not kept: " + ", ".join(dropped) + "."
    return note


def page_view(ctx: PlanContext) -> dict:
    """Everything the page shows about a checked plan. The same view is what a save stores."""
    shown = plan_for_page(ctx.plan)
    note = saved_plan_note(ctx.plan, ctx.last_saved)
    if note:
        shown["notes"].insert(0, note)  # first, so a returning user sees what carried over
    return {
        "plan": shown,
        "must_fix": ctx.must_fix,
        "warnings": ctx.warnings,
        "critic_note": ctx.critic_note,
        "guides_read": ctx.guides_read,
        "programs_found": [tools.PROGRAM_INDEX[file]["name"] for file in ctx.programs_found],
        "program": program_used(ctx),
    }


# ---------- Saving, only after the user approves ----------


# failure_error_function=None: a failed database write stops the run with an error instead of being passed
# to the model as text, so the server keeps the plan waiting and the user can click Save again.
@function_tool(needs_approval=True, failure_error_function=None)
def save_plan(ctx: RunContextWrapper[PlanContext]) -> str:
    """Save the checked plan to the user's account. The run pauses here until the user approves."""
    run = ctx.context
    accounts.save_plan(run.user_id, run.answers.model_dump(), page_view(run))
    run.saved_plan = run.plan  # set only after the database write succeeded
    return "Saved."


saver = Agent[PlanContext](
    name="Saver",
    instructions="Call save_plan once. Then reply with one short sentence.",
    model=LitellmModel(model=PLANNER_MODEL, api_key="unused"),
    model_settings=ModelSettings(extra_args=VERTEX, tool_choice="save_plan"),
    tools=[save_plan],
    reset_tool_choice=True,
)


async def ask_to_save(ctx: PlanContext) -> RunResult:
    """Start the save step. It stops at save_plan and waits for the user's approval."""
    return await Runner.run(saver, "The critic passed the plan. Save it.", context=ctx)


async def save_after_approval(ctx: PlanContext, paused: RunResult) -> bool:
    """Approve the waiting save_plan call and finish the run. True when the plan is now saved."""
    state = paused.to_state()
    state.approve(paused.interruptions[0])
    await Runner.run(saver, state, context=ctx)
    # Trust the context, not the model's sentence: the model can claim a save that did not happen.
    return ctx.saved_plan is not None
