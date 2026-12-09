"""Tools the planner calls: the guides folder (Filesystem RAG) and Liftosaur's free program library.

Each tool records what the planner opened in the run context, so the critic's code can check it later.
"""

# ---------- Setup ----------
import json
import re
from pathlib import Path

import requests
from agents import RunContextWrapper, function_tool

from plan import Answers, PlanContext

GUIDES_DIR = Path(__file__).parent / "guides"
LIFTOSAUR_INDEX = Path(__file__).parent / "liftosaur_index.json"

# Settings
LIFTOSAUR_COMMIT = "1acd5e83ea7509a5dcfeb4ece850ad6cd4633663"  # the library version the index was built from
GITHUB_TIMEOUT_SECONDS = 2  # a program fetch gives up after this long, and the plan goes on without it
PROGRAM_WORD_LIMIT = 600  # the most words of one program the planner reads
MAX_PROGRAMS_LISTED = 5  # the most fitting programs find_programs shows the planner

# How the page's answers match the library's labels.
PROGRAM_GOALS = {  # the page's goal: the library goals that serve it. Other goals have no programs.
    "Get stronger": {"strength", "strength_and_hypertrophy"},
    "Build muscle": {"hypertrophy", "strength_and_hypertrophy"},
}
EXPERIENCE_LEVELS = ["less_than_3_months", "3_to_12_months", "more_than_year"]  # the library's levels, easiest first
HARDEST_LEVEL = {  # the page's experience answer: the hardest library level that user may get
    "New to lifting": "less_than_3_months",
    "Returning after a break": "3_to_12_months",
    "Lift occasionally": "3_to_12_months",
    "Lift regularly": "more_than_year",
}
LEVEL_TEXT = {"less_than_3_months": "under 3 months", "3_to_12_months": "3 to 12 months", "more_than_year": "over a year"}
# The only parts of a program write-up the planner may read. Starting weights and the program code are left out.
PROGRAM_SECTIONS = [
    "Who It's For",
    "Program Structure",
    "Set & Rep Scheme",
    "Progressive Overload",
    "Rest Times",
    "Equipment Needed",
]

LIFTOSAUR_RAW = f"https://raw.githubusercontent.com/astashov/liftosaur/{LIFTOSAUR_COMMIT}/programs/builtin/"


# ---------- Helpers ----------


def when_to_use(path: Path) -> str:
    """Return a guide's "When to use it" line, or a note that it has none."""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("When to use it:"):
            return line.removeprefix("When to use it:").strip()
    return "(no 'When to use it' line)"


def load_program_index() -> dict[str, dict]:
    """Return the Liftosaur index (facts only: name, author, link, days, experience, minutes, goal), keyed by file."""
    rows = json.loads(LIFTOSAUR_INDEX.read_text(encoding="utf-8"))
    return {row["file"]: row for row in rows}


def keep_sections(markdown: str, wanted: list[str]) -> str:
    """Keep only the "## " sections whose heading is in wanted, in the order they appear."""
    without_code = re.sub(r"```.*?```", "", markdown, flags=re.S)
    pieces = re.split(r"^## ", without_code, flags=re.M)
    kept = [piece for piece in pieces[1:] if piece.split("\n", 1)[0].strip() in wanted]
    return "\n".join("## " + piece.strip() for piece in kept)


def first_words(text: str, limit: int) -> str:
    """Cut text to its first limit words."""
    words = text.split()
    if len(words) <= limit:
        return text
    return " ".join(words[:limit]) + " [cut here]"


def shortest_session(minutes: str) -> int:
    """The short end of a session-length label: "45-60" gives 45, "90+" gives 90."""
    return int(re.match(r"\d+", minutes).group())


def fitting_programs(answers: Answers) -> list[dict]:
    """The programs that fit this user, closest experience level first.

    A program fits when it has the same number of lifting days a week, the same goal,
    the user's experience level or an easier one, and sessions that fit the user's workout length.
    """
    goals = PROGRAM_GOALS.get(answers.about.goal, set())
    lifting_days = sum(answers.daysAtPlace.get(place, 0) for place in answers.places)
    # An unanswered experience question counts as new to lifting, the safest level.
    hardest = EXPERIENCE_LEVELS.index(HARDEST_LEVEL.get(answers.about.experience, "less_than_3_months"))
    fits = [
        program for program in PROGRAM_INDEX.values()
        if program["standard_sections"]
        and program["days"] == lifting_days
        and program["goal"] in goals
        and EXPERIENCE_LEVELS.index(program["experience"]) <= hardest
        and shortest_session(program["minutes"]) <= answers.minutes
    ]
    return sorted(fits, key=lambda program: EXPERIENCE_LEVELS.index(program["experience"]), reverse=True)


PROGRAM_INDEX = load_program_index() if LIFTOSAUR_INDEX.exists() else {}


# ---------- Tools ----------


@function_tool
def list_guides() -> str:
    """List every guide file, each with the one line that says when to read it."""
    lines = []
    for path in sorted(GUIDES_DIR.rglob("*.md")):
        lines.append(f"{path.relative_to(GUIDES_DIR)}: {when_to_use(path)}")
    return "\n".join(lines)


@function_tool
def read_guide(ctx: RunContextWrapper[PlanContext], path: str) -> str:
    """Read one guide file.

    Args:
        path: The file's path exactly as list_guides shows it, for example "goals/build-muscle.md".
    """
    file = (GUIDES_DIR / path).resolve()
    # Only files inside the guides folder can be read.
    if GUIDES_DIR.resolve() not in file.parents or not file.is_file():
        return f"There is no guide called {path!r}. Call list_guides to see the files."
    if path not in ctx.context.guides_read:
        ctx.context.guides_read.append(path)
    return file.read_text(encoding="utf-8")


@function_tool
def find_programs(ctx: RunContextWrapper[PlanContext]) -> str:
    """List the programs in Liftosaur's free library that fit this user: the same number of lifting
    days a week, the same goal, the user's experience level or an easier one, and sessions that fit
    the workout length."""
    programs = fitting_programs(ctx.context.answers)[:MAX_PROGRAMS_LISTED]
    ctx.context.programs_found = [program["file"] for program in programs]
    if not programs:
        return "No program in the library fits this user. Build the plan from the guides."
    lines = [
        f"{p['file']}: {p['name']} by {p['author']}; {p['days']} days a week, {p['minutes']} minutes a session, "
        f"for lifters with {LEVEL_TEXT[p['experience']]} of training; goal: {p['goal'].replace('_', ' ')}"
        for p in programs
    ]
    return "Programs that fit this user. Read the best fit with read_program:\n" + "\n".join(lines)


@function_tool
def read_program(ctx: RunContextWrapper[PlanContext], file: str) -> str:
    """Read the structure of one program from Liftosaur's free library: who it is for, the weekly
    structure, sets and reps, how to progress, rest times and the equipment it needs.

    Args:
        file: The program's file name exactly as find_programs shows it, for example "basicBeginner.md".
    """
    program = PROGRAM_INDEX.get(file)
    if program is None or file not in ctx.context.programs_found:
        return f"{file!r} is not one of the programs find_programs listed. Read one of those, or none."
    try:
        response = requests.get(LIFTOSAUR_RAW + file, timeout=GITHUB_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException:
        # The model cannot see an exception. Tell it plainly to go on without the program.
        return "The program library did not answer in time. Write the plan from the guides alone."
    sections = keep_sections(response.text, PROGRAM_SECTIONS)
    if file not in ctx.context.programs_read:
        ctx.context.programs_read.append(file)
    header = f"{program['name']} by {program['author']} ({program['source_url']})"
    return header + "\n\n" + first_words(sections, PROGRAM_WORD_LIMIT)
