"""The critic's code checks: the rules about a plan that code can check exactly.

Must-fix checks block saving until the plan passes them. Warnings are shown to the user but do not block.
While the critic still has revisions left, both kinds go back to the planner to fix.
The exercise table and the activities that are hard on the legs are read from the guides,
so the planner and the checks work from the same facts.
"""

# ---------- Setup ----------
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from plan import Answers, WeekPlan, Workout

GUIDES_DIR = Path(__file__).parent / "guides"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAY_NAMES = dict(zip(DAYS, ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]))

# Settings, from plan-basics.md: a 5-minute warm-up, then about 3 minutes per set with its rest.
WARM_UP_MINUTES = 5
MINUTES_PER_SET = 3

# Muscle words that make an exercise leg work. Cardio machines are not counted as leg work.
LEG_WORDS = ["thigh", "hamstring", "glute", "calf", "calves", "legs", "leg ", "hip", "lower body", "shin"]

# An exercise named after a free weight needs that weight, even where the guide lists it under a rack or bench.
NAMED_WEIGHTS = {"barbell": "Barbell and plates", "dumbbell": "Dumbbells", "kettlebell": "Kettlebell"}


# ---------- The exercise table, read from equipment.md ----------


@dataclass
class ExerciseRow:
    name: str  # as written in equipment.md, for example "Lat pull-down"
    needs: list[str]  # the equipment it needs, named as on the page; empty for bodyweight exercises
    is_leg: bool  # True when the muscles it works include the legs


def simple_name(name: str) -> str:
    """Lowercase letters and digits only, so "Lat pull-down" and "lat pulldown" are the same name."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def read_exercise_table(guide: Path) -> dict[str, ExerciseRow]:
    """Read every exercise in the guide's Rules section, keyed by its simple name.

    Each equipment item is a line like "  - Dumbbells. Trains back... Dumbbell heel raise: lower legs; ...",
    so the exercises are the "name: muscles" pieces after the item's name.
    """
    table = {}
    group = None
    in_rules = False
    previous_muscles = ""  # "same muscles as ..." means the exercise listed just before, even on the line above
    for line in guide.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            in_rules = line == "## Rules"
            continue
        if not in_rules:
            continue
        if line.startswith("- "):
            group = line[2:].split(":")[0]  # for example "Machines" or "Bodyweight"
            continue
        if not line.startswith("  - "):
            continue
        text = re.sub(r"\s*\[\d+\]", "", line[4:]).split("Stand-in:")[0].strip()
        if group == "Bodyweight":
            item, rest = None, text
        else:
            item, rest = text.split(". ", 1)
        for piece in re.split(r"; |\. ", rest.rstrip(".")):
            if ":" not in piece or piece.startswith("Trains"):
                continue
            name, muscles = piece.split(":", 1)
            muscles = previous_muscles if muscles.strip().startswith("same") else muscles.strip()
            previous_muscles = muscles
            needs = ([item] if item else []) + re.findall(r"\(with ([^)]+)\)", name)
            name = re.sub(r"\s*\([^)]*\)", "", name).strip()
            for word, weight in NAMED_WEIGHTS.items():
                if word in name.lower() and weight not in needs:
                    needs.append(weight)
            is_leg = group != "Cardio" and any(word in f" {muscles.lower()} " for word in LEG_WORDS)
            table[simple_name(name)] = ExerciseRow(name=name, needs=needs, is_leg=is_leg)
    return table


def read_leg_heavy_activities(folder: Path) -> set[str]:
    """The activities whose guide says "Leg load: high", by simple name, for example {"tennis", "running"}."""
    return {path.stem for path in folder.glob("*.md") if "- Leg load: high" in path.read_text(encoding="utf-8")}


EXERCISES = read_exercise_table(GUIDES_DIR / "equipment.md")
LEG_HEAVY = read_leg_heavy_activities(GUIDES_DIR / "activities")


# ---------- Helpers ----------


def at_place(place: str) -> str:
    """How a place reads in a sentence: "the gym" or "home"."""
    return "home" if place == "Home" else "the gym"


def workouts(plan: WeekPlan) -> list[tuple[str, Workout]]:
    """Each day that has weight training, with its workout."""
    return [(entry.day, entry.workout) for entry in plan.days if entry.workout is not None]


def sets_in(sets_reps: str) -> int | None:
    """The number of sets in "3 × 10", or None when the text does not start that way,
    has 0 sets, or says nothing after the × (no reps)."""
    match = re.match(r"\s*(\d+)\s*[×xX]\s*\S", sets_reps)
    if match is None or int(match.group(1)) == 0:
        return None
    return int(match.group(1))


def workout_minutes(workout: Workout) -> int:
    """About how long a workout takes: the warm-up plus about 3 minutes per set."""
    sets = sum(sets_in(row.sets_reps) or 0 for row in workout.exercises)
    return WARM_UP_MINUTES + MINUTES_PER_SET * sets


def most_sets(minutes: int) -> int:
    """The most sets that fit in a workout of this many minutes."""
    return (minutes - WARM_UP_MINUTES) // MINUTES_PER_SET


def equipment_for(exercise: str) -> str:
    """The equipment an exercise needs, by the guide: "Flat bench, Dumbbells", "Bodyweight", or "" if unknown."""
    row = EXERCISES.get(simple_name(exercise))
    if row is None:
        return ""
    return ", ".join(row.needs) or "Bodyweight"


def leg_exercises(plan: WeekPlan, day: str) -> list[str]:
    """The exercises on this day that work the legs, by the exercise table."""
    for entry in plan.days:
        if entry.day == day and entry.workout is not None:
            rows = [EXERCISES.get(simple_name(row.exercise)) for row in entry.workout.exercises]
            return [row.name for row in rows if row is not None and row.is_leg]
    return []


def weight_and_unit(text: str) -> tuple[float, str] | None:
    """The first weight written with a unit, for example "25 kg x 10" gives (25.0, "kg")."""
    match = re.search(r"(\d+(?:\.\d+)?)\s*(kgs?|lbs?|pounds?)\b", text.lower())
    if match is None:
        return None
    unit = "kg" if match.group(2).startswith("kg") else "lb"
    return float(match.group(1)), unit


# ---------- Must-fix checks ----------


def exercises_from_the_guide(plan: WeekPlan, answers: Answers) -> list[str]:
    """Every workout has exercises, and every exercise is one of the exercises in equipment.md."""
    problems = []
    for day, workout in workouts(plan):
        if not workout.exercises:
            problems.append(f"{DAY_NAMES[day]}: the workout has no exercises.")
        for row in workout.exercises:
            if simple_name(row.exercise) not in EXERCISES:
                problems.append(
                    f"{DAY_NAMES[day]}: \"{row.exercise}\" is not an exercise in equipment.md. "
                    "Use one of its exercises, named as written there."
                )
    return problems


def equipment_at_place(plan: WeekPlan, answers: Answers) -> list[str]:
    """Everything an exercise needs, by the exercise table, is on the user's list at that workout's place."""
    problems = []
    for day, workout in workouts(plan):
        selected = [] if answers.bodyweightOnly.get(workout.place) else answers.equipment.get(workout.place, [])
        have = {simple_name(item) for item in selected}
        for row in workout.exercises:
            known = EXERCISES.get(simple_name(row.exercise))
            if known is None:
                continue  # exercises_from_the_guide reports it
            missing = [item for item in known.needs if simple_name(item) not in have]
            if missing:
                problems.append(
                    f"{DAY_NAMES[day]}: {known.name} needs {' and '.join(missing)}, "
                    f"which the user does not have at {at_place(workout.place)}."
                )
    return problems


def days_and_places(plan: WeekPlan, answers: Answers) -> list[str]:
    """Seven days, Monday to Sunday, and as many weight-training days at each place as the user gave."""
    problems = []
    if [entry.day for entry in plan.days] != DAYS:
        problems.append("The plan must list the seven days once each, Monday to Sunday.")
    counts = Counter(workout.place for _, workout in workouts(plan))
    for place in sorted(set(counts) - set(answers.places)):
        problems.append(f"The plan has workouts at {at_place(place)}, but the user does not lift there.")
    for place in answers.places:
        wanted = answers.daysAtPlace.get(place, 0)
        if counts[place] != wanted:
            problems.append(
                f"The plan has {counts[place]} weight-training days at {at_place(place)}; the user asked for {wanted}."
            )
    if answers.usesDayPlan:
        for entry in plan.days:
            fixed = answers.week.get(entry.day)
            planned = entry.workout.place if entry.workout else None
            if fixed is not None and planned != fixed.place:
                wanted = f"weight training at {at_place(fixed.place)}" if fixed.place else "no weight training"
                problems.append(f"{DAY_NAMES[entry.day]}: the user's weekly planner has {wanted} on this day.")
    return problems


def activity_days(plan: WeekPlan, answers: Answers) -> list[str]:
    """Each of the user's activities is on as many days as the user gave, on the user's days if fixed."""
    problems = []
    planned = [activity for entry in plan.days for activity in entry.activities]
    # An activity listed twice on one day is still one day of it.
    counts = Counter(name for entry in plan.days for name in {simple_name(a) for a in entry.activities})
    chosen = {simple_name(activity) for activity in answers.daysForActivity}
    for activity, wanted in answers.daysForActivity.items():
        if counts[simple_name(activity)] != wanted:
            problems.append(f"{activity} is on {counts[simple_name(activity)]} days in the plan; the user does it {wanted}.")
    for activity in sorted({a for a in planned if simple_name(a) not in chosen}):
        problems.append(f"The plan adds {activity}, which the user did not choose. Use only the user's activities.")
    if answers.usesDayPlan:
        for entry in plan.days:
            fixed = answers.week.get(entry.day)
            if fixed is None:
                continue
            if {simple_name(a) for a in entry.activities} != {simple_name(a) for a in fixed.activities}:
                wanted = ", ".join(fixed.activities) or "no activity"
                problems.append(f"{DAY_NAMES[entry.day]}: the user's weekly planner has {wanted} on this day.")
    return problems


def fits_the_time(plan: WeekPlan, answers: Answers) -> list[str]:
    """Each workout fits the workout length: a 5-minute warm-up plus about 3 minutes per set."""
    problems = []
    limit = most_sets(answers.minutes)
    for day, workout in workouts(plan):
        unreadable = [row.exercise for row in workout.exercises if sets_in(row.sets_reps) is None]
        if unreadable:
            problems.append(
                f"{DAY_NAMES[day]}: write the sets of {', '.join(unreadable)} as sets × reps, for example \"3 × 10\"."
            )
            continue
        sets = sum(sets_in(row.sets_reps) for row in workout.exercises)
        if sets > limit:
            problems.append(
                f"{DAY_NAMES[day]}: {sets} sets take about {workout_minutes(workout)} minutes, but the user has "
                f"{answers.minutes}. Use at most {limit} sets."
            )
    return problems


def no_repeats(plan: WeekPlan, answers: Answers) -> list[str]:
    """No exercise appears twice in one workout."""
    problems = []
    for day, workout in workouts(plan):
        counts = Counter(simple_name(row.exercise) for row in workout.exercises)
        repeated = [row.exercise for row in workout.exercises if counts[simple_name(row.exercise)] > 1]
        if repeated:
            problems.append(f"{DAY_NAMES[day]}: {repeated[0]} appears twice. Use each exercise once per workout.")
    return problems


def weight_rule(plan: WeekPlan, answers: Answers) -> list[str]:
    """A start weight appears only for a weight the user typed, quoted in weight_from, never heavier, same unit."""
    problems = []
    typed = answers.about.recentWeights.strip()
    for day, workout in workouts(plan):
        for row in workout.exercises:
            if not row.start_weight.strip():
                continue
            where = f"{DAY_NAMES[day]}: {row.exercise}"
            source = row.weight_from.strip()
            if not typed:
                problems.append(f"{where} has a start weight, but the user typed no weights. Leave it empty.")
                continue
            if not source or source.lower() not in typed.lower():
                problems.append(f"{where} has a start weight, but weight_from does not quote the user's words.")
                continue
            planned, said = weight_and_unit(row.start_weight), weight_and_unit(source)
            if planned is None or said is None:
                problems.append(f"{where} has a start weight without a unit. Write it as the user did, for example \"20 kg\".")
            elif planned[1] != said[1]:
                problems.append(f"{where} has a start weight in {planned[1]}, but the user wrote {said[1]}.")
            elif planned[0] > said[0]:
                problems.append(f"{where} has a start weight of {row.start_weight}, heavier than the user's \"{source}\".")
    return problems


# ---------- Warnings ----------


def legs_near_leg_heavy_activities(plan: WeekPlan, answers: Answers) -> list[str]:
    """No leg exercises on the day of, or the day before, an activity that is hard on the legs."""
    warnings = []
    for entry in plan.days:
        heavy = [activity for activity in entry.activities if simple_name(activity) in LEG_HEAVY]
        if not heavy or entry.day not in DAYS:
            continue
        day_before = DAYS[DAYS.index(entry.day) - 1]  # Monday's day before is Sunday: the week repeats
        for day, when in [(entry.day, "the same day as"), (day_before, "the day before")]:
            legs = leg_exercises(plan, day)
            if legs:
                warnings.append(
                    f"{DAY_NAMES[day]} has leg work ({', '.join(legs)}) {when} {heavy[0]}, which is hard on the legs."
                )
    return warnings


def legs_two_days_in_a_row(plan: WeekPlan, answers: Answers) -> list[str]:
    """No leg exercises on two days in a row."""
    warnings = []
    for index, day in enumerate(DAYS):
        day_before = DAYS[index - 1]
        if leg_exercises(plan, day_before) and leg_exercises(plan, day):
            warnings.append(
                f"{DAY_NAMES[day_before]} and {DAY_NAMES[day]} both have leg work. "
                "Training the same muscles two days in a row leaves no day to recover."
            )
    return warnings


# The checks run on every draft, in order.
MUST_FIX = [exercises_from_the_guide, equipment_at_place, days_and_places, activity_days, fits_the_time, no_repeats, weight_rule]
WARNINGS = [legs_near_leg_heavy_activities, legs_two_days_in_a_row]


def run_checks(plan: WeekPlan, answers: Answers) -> tuple[list[str], list[str]]:
    """Run every code check. Return what must be fixed and what is only a warning."""
    must_fix = [problem for check in MUST_FIX for problem in check(plan, answers)]
    warnings = [warning for check in WARNINGS for warning in check(plan, answers)]
    return must_fix, warnings
