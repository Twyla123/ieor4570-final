"""Which equipment Gemini spots in the user's photos of a place.

The page sends the photos with the names on its equipment list. Gemini answers with names from that list,
split into the ones it is sure of and the ones it is not. The page marks those cards and the user still
clicks to select. The photos are read once and not kept.
"""

# ---------- Setup ----------
from agents import Agent, ModelSettings, Runner
from agents.extensions.models.litellm_model import LitellmModel
from pydantic import BaseModel

import checks
import planner

# Settings
PHOTO_MODEL = "vertex_ai/gemini-3.5-flash-lite"


class Spotted(BaseModel):
    """The listed equipment seen in the photos, by name."""

    sure: list[str]
    not_sure: list[str]


# ---------- The photo reader ----------

PHOTO_RULES = """\
You look at photos of a place where someone works out and say which equipment from a fixed list you can see.
Use only names from the list, written exactly as in the list.
Put an item under sure when you can clearly see it in a photo. Put it under not_sure when only part of it
shows, or it could be a similar machine. Leave out everything else. List each item once."""

photo_reader = Agent(
    name="Photo reader",
    instructions=PHOTO_RULES,
    model=LitellmModel(model=PHOTO_MODEL, api_key="unused"),
    model_settings=ModelSettings(extra_args=planner.VERTEX),
    output_type=Spotted,
)


def only_listed(found: list[str], names: list[str]) -> list[str]:
    """The found names that are on the list, each once, written as on the list."""
    by_simple_name = {checks.simple_name(name): name for name in names}
    kept = []
    for name in found:
        listed = by_simple_name.get(checks.simple_name(name))
        if listed and listed not in kept:
            kept.append(listed)
    return kept


async def spot_equipment(photos: list[str], names: list[str]) -> Spotted:
    """Ask Gemini which listed equipment it sees in the photos (data URLs). An item it is sure of in any
    photo is not also listed as not sure."""
    content = [{"type": "input_text", "text": "The list:\n" + "\n".join(names)}]
    content += [{"type": "input_image", "image_url": photo, "detail": "auto"} for photo in photos]
    found = (await Runner.run(photo_reader, [{"role": "user", "content": content}])).final_output
    sure = only_listed(found.sure, names)
    not_sure = [name for name in only_listed(found.not_sure, names) if name not in sure]
    return Spotted(sure=sure, not_sure=not_sure)
