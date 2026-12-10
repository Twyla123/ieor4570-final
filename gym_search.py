"""What web pages say about the equipment at a gym the user names.

Gemini searches Google for the gym and writes down the equipment the pages name, and Google returns the
pages it used. A second Gemini step matches that text to the names on the page's equipment list, the same
way the photo reader does. The page marks those cards and the user still clicks to select. Nothing is kept.
"""

# ---------- Setup ----------
import litellm
from agents import Agent, ModelSettings, Runner
from agents.extensions.models.litellm_model import LitellmModel
from pydantic import BaseModel

import planner
from photos import only_listed

# Settings
SEARCH_MODEL = "vertex_ai/gemini-3.5-flash-lite"
MAX_PAGES = 5  # pages listed under the search result


class FoundOnline(BaseModel):
    """The gym the pages are about and the listed equipment they say it has, by name."""

    gym: str  # its name and address as the pages give them; empty when no page is about this gym
    sure: list[str]
    not_sure: list[str]


# ---------- Step 1: search the web ----------

SEARCH_REQUEST = """\
Search the web for the workout equipment at this gym: {gym}
On the first line, write the gym's name and address as the pages give them, or "Not found" when no page is
about this gym. Then list the equipment the pages say this gym has, one item per line, in the pages' words.
Use only pages about this gym, including its own website."""


def pages_used(message) -> list[dict]:
    """The pages Google says the answer came from, as {"title", "url"}, one per site. A page's title is its
    site's name, such as columbia.edu. Google can also cite a fact of its own, such as the time, with a
    sentence for a title; those are left out. Only https links are kept, so the page shows no other kind."""
    pages = []
    for note in getattr(message, "annotations", None) or []:
        citation = note.get("url_citation", {})
        title, url = citation.get("title", ""), citation.get("url", "")
        is_site = title != "" and " " not in title
        if is_site and url.startswith("https://") and title not in [page["title"] for page in pages]:
            pages.append({"title": title, "url": url})
    return pages[:MAX_PAGES]


async def search_web(gym: str) -> tuple[str, list[dict]]:
    """One Gemini call with Google Search turned on. Returns its answer and the pages it came from."""
    response = await litellm.acompletion(
        model=SEARCH_MODEL,
        messages=[{"role": "user", "content": SEARCH_REQUEST.format(gym=gym)}],
        tools=[{"googleSearch": {}}],
        **planner.VERTEX,
    )
    message = response.choices[0].message
    return message.content or "", pages_used(message)


# ---------- Step 2: match the answer to the equipment list ----------

MATCH_RULES = """\
You read what web pages say about the equipment at one gym and say which equipment from a fixed list it has.
Use only names from the list, written exactly as in the list.
Put an item under sure when the text names it or another common name for it, for example "rowers" for
Rowing machine or "cable towers" for Cable machine. Put it under not_sure when the text names only a small
group it belongs to, for example "free weights" for Dumbbells. Broad words such as "strength equipment",
"weight machines" or "cardio machines" are not enough for either list. Use only the text, not what gyms usually have. List each item once.
For gym, copy the gym's name and address from the first line of the text; leave it empty when the first line
says Not found."""

matcher = Agent(
    name="Equipment matcher",
    instructions=MATCH_RULES,
    model=LitellmModel(model=SEARCH_MODEL, api_key="unused"),
    model_settings=ModelSettings(extra_args=planner.VERTEX),
    output_type=FoundOnline,
)


async def search_equipment(gym: str, names: list[str]) -> dict:
    """Search the web for the gym, then match what the pages say to the listed names. Nothing is marked
    when Google returned no pages, since then the answer has no page behind it, or when the answer does
    not name the gym, since then the pages may be about another one. An item the pages name is not also
    listed as not sure. Returns the gym found, the names and the pages."""
    nothing = {"gym": "", "sure": [], "not_sure": [], "pages": []}
    text, pages = await search_web(gym)
    first_line = (text.strip().splitlines() or [""])[0]
    if not pages or "not found" in first_line.lower():
        return nothing
    request = "The list:\n" + "\n".join(names) + "\n\nWhat the pages say:\n" + text
    found = (await Runner.run(matcher, request)).final_output
    if not found.gym.strip():
        return nothing
    sure = only_listed(found.sure, names)
    not_sure = [name for name in only_listed(found.not_sure, names) if name not in sure]
    return {"gym": found.gym, "sure": sure, "not_sure": not_sure, "pages": pages}
