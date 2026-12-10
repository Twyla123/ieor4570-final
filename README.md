# Exercise Planner

A weekly weight-training plan that fits around the rest of your week. You say where you lift, how many days and how long, what else you do (tennis, running, yoga...), what equipment you have (you can also upload photos, or type your gym's name so Gemini searches the web, and Gemini marks what it finds), your goal and anything that hurts. A planner agent writes the week, a critic checks it with code and a second model and sends it back until it passes, at most twice, and nothing is saved until you click Save. Plans are saved to your account, and your next plan builds on the last one.

**Live site:** https://ieor4570-final-770026520963.us-east1.run.app (sign in with a Columbia Google account). If nobody has used it for a while, the first page can take up to about 40 seconds to load while the server starts.

## Tasks for the grader

Do them in order. A plan takes about 15 to 40 seconds to make.

### 1. A plan that works around tennis and a sore lower back

1. Open the site and click **Start**.
2. Click **Gym only**, then **Next: your week**.
3. Slide the gym days to **3**. Under "How long can each workout be?", click **45 min**. Under "What else do you do in a usual week?", click **Tennis** and slide it to **1**. Click **Next: your equipment**.
4. Optional: click **Upload photos** and add a photo of a gym. Gemini marks the equipment it spots with "In your photo" (or "Maybe in your photo" when it is not sure); nothing is selected for you, and the photo is not kept. Also optional: under "Search the web for your gym", type `Dodge Fitness Center, New York` and click **Search the web**. Gemini names the gym it found and the pages it used, and marks the equipment those pages name with "Found online" (or "Maybe online"). Then click **Dumbbells**, **Barbell and plates**, **Flat bench**, **Lat pulldown machine** and **Leg press**. Click **Next: about you**.
5. Click **Build muscle** and **Lift occasionally**. Click **Next: pain or injury**.
6. Click **Lower back** and type `my lower back aches after deadlifts`. Click **Make my plan**.

**You should see:** seven day tiles with 3 lifting days and 1 tennis day. There are no deadlifts, and "Why your week looks like this" gives a caution about the lower back. Leg exercises are kept off the tennis day and the day before it; if the plan could not manage that, an amber mark on that day says so. Each lifting day opens to numbered exercises that use only the equipment you picked, with sets × reps and about how many minutes it takes (45 or less). "How this plan was made" names the guides the planner read, the Liftosaur program it started from and what it changed, and how many times the critic sent the draft back.

### 2. Ask for a change, then save

1. Under **Ask for a change**, ask to rest on the first lifting day of the week: if it is Monday, type `Make Monday a rest day`. Click **Ask for this change**.
2. When the new week shows, click **Save this plan**.
3. Reload the page.

**You should see:** that day becomes a rest day and its workout moves to another day, so the week still has 3 lifting days. The new week is checked again before it is shown. After Save: "Saved to your account. It is the first thing you will see next time." After the reload, the saved plan opens first, with the time it was saved and no Save button.

### 3. Come back and build on the saved plan

1. On the saved plan, click **Make a new plan**.
2. Answer as in task 1, but under "How long can each workout be?" click **60 min**. Click **Make my plan**, then **Save this plan**.
3. Reload the page, then click **Delete my saved plans** and confirm.

**You should see:** the new week keeps the exercises from the saved plan that still fit, and a note under "Why your week looks like this" says what it kept or changed. After the reload, "Your saved plans" lists both plans, newest first. Deleting asks to confirm, removes both plans and returns to the welcome page.

## Concepts used

| Concept | Where it lives |
|---|---|
| Structured output | `plan.py`: the planner returns a `WeekPlan` and the critic a `Verdict`; `photos.py`: the photo reader returns `Spotted`; `gym_search.py`: the equipment matcher returns `FoundOnline`; all typed models |
| Dynamic instructions | `planner.py`, `planner_instructions`: each run adds the user's answers and their last saved plan to the planner's instructions |
| RunContext / State | `plan.py`, `PlanContext`: the answers, the current draft, the check results and the guides and programs read travel through the run, and the tools read them |
| Human-in-the-loop approval | `planner.py`, `save_plan` (`needs_approval=True`): the run pauses before saving; `app.py`, `/api/decision`, resumes it only when the user clicks Save |
| Generator/Critic pattern | `planner.py`, `write_and_check` and `review`: the planner writes a draft, 9 code checks in `checks.py` and a critic model judge it, and the problems go back to the planner up to 2 times |
| Filesystem RAG | `tools.py`, `list_guides` and `read_guide`: the planner looks up the 18 guides in `guides/` and reads the ones it needs |
| Memory across sessions | `accounts.py` saves each approved plan in Firestore under the user's account; `planner.py`, `describe_last_plan`, gives the last saved plan to the planner |
| Permissions on your data access | `accounts.py`: Columbia sign-in through IAP, and each account reads and deletes only its own plans; `app.py` lets only the user who asked for a plan save or change it |

## Files

| File | What it does |
|---|---|
| `app.py` | The web server: serves the page; makes, changes and saves plans; reads photos of a place; searches the web for a gym; lists and deletes saved plans |
| `planner.py` | The planner and critic agents, the check-and-revise loop, and the save step that waits for approval |
| `photos.py` | Photo reading: Gemini says which equipment from the page's list it sees in the user's photos of a place |
| `gym_search.py` | Gym search: Gemini searches Google for the gym the user names, and a second step says which equipment from the page's list those pages name |
| `checks.py` | The code checks on each draft: exercises from the guide, equipment at each place, days and places, activity days, time, repeats, start weights, and leg days near leg-heavy sports |
| `plan.py` | The shapes of the answers, the plan and the run's state |
| `tools.py` | The planner's tools: list and read the guides; find the Liftosaur programs that fit the user and read one |
| `accounts.py` | Sign-in, and saved plans in Firestore |
| `index.html` | The one-page site |
| `guides/` | 18 short guides the planner reads: plan basics, equipment and exercises, limitations, 5 goals and 10 activities |
| `liftosaur_index.json`, `build_liftosaur_index.py` | An index of [Liftosaur](https://github.com/astashov/liftosaur)'s free program library, and the script that builds it |
| `DESIGN.md` | The design doc |

## How it runs

FastAPI on Cloud Run (us-east1, one instance, deployed from this repository's `main` branch). The agents use the OpenAI Agents SDK with Gemini 3.5 Flash-Lite on Vertex AI through LiteLLM. Saved plans live in Firestore, and IAP handles the Columbia sign-in.

To run it on your own computer, with Google Cloud application default credentials that can use Vertex AI and Firestore in the project:

```bash
uv sync
uv run python app.py
```

Then open http://localhost:8000. Without IAP there is no sign-in, so plans are saved under one local user.
