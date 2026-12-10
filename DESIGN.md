## User story

The motivation of this project comes from a need I have noticed since I started exercising. When I first started, I took a weight training class in college, and the coach gave me a plan after I finished the class. But her plan was too hard for me, and sometimes, when I have other activities or do not feel well on a training day, I need to adjust my plan accordingly, but I do not know how. Around the same time that AI came out, I started asking AI to help me plan. But whenever I need to revise my plan, I have to explain again, from the beginning, my conditions, why I need to revise, what my schedule is and so on. Repeatedly talking to AI like this becomes frustrating, especially after I move and have access to different equipment, which changes the workout plan again.

Therefore, when I saw this project, I figured it would be a good chance to develop something that fits my need, which other people might also have: a platform that keeps track of my health records and daily activities, and adapts to the equipment I have access to.

## Design

I designed this platform based on what I think AI needs to know to make a personalized plan.

The first step asks whether users want to lift weights at home, at a gym, or both.

The second most important question is what equipment users have access to, because that decides what kind of workout they can do. Sometimes I'm too lazy to tell AI everything I have, so I also added an option to upload photos of the gym, so AI can identify what equipment is there.

I also added a section for users to enter their other activities, so that the agent knows what they are doing and makes better workout recommendations.

I also included a section for pain and injury: if my back hurts or I once sprained my ankle, I want the agent to take that into account when making the plan.

I also wanted the platform to keep a history of each user's plans, so that the longer they use it, the more information the AI can build on. When a user clicks Save, the plan is stored under their account, and they sign in with their Google account.

As for the agent design, a planner uses the user's answers to write a full week of workouts. To give the planner deeper knowledge of this field, I have guides written for it to read. For example, they include descriptions of different equipment and basics of sports science. Next, code checks some facts. Checking these by code saves tokens. A second agent acts as a critic and judges the plan from a general perspective: is it really helping the user achieve their goal? If there's a problem, it asks the planner to redo it, and they go back and forth at most twice. In addition to these two main agents, other agents do side jobs. For example, one reads the photos, and another matches what Google search found about a gym to the equipment list.

## Evaluation

Every plan is double checked. The first check is code, which checks hard rules. For example, every exercise has to come from the exercise guide, it only uses the equipment the user listed, and it only falls on the days the user gave. The code also accommodates the user's activities. For example, if a plan has leg days two days in a row, it gives a warning. The second check is an AI critic, which checks whether the plan helps the user achieve their goals. In one of our runs, the critic sent back the plan because Thursday had a prone row, which bends forward and could hurt the lower back, since we had selected lower back pain. So the critic is working. Overall, I think the code check is a good tool to have, but our current one is conservative and might be rigid: if the planner gives a good exercise but it doesn't come from the exercise guide, it might get rejected. I think a better solution is to expand the exercise guide to make it less rigid, because this guide is a good way to control the AI, a guardrail that keeps it from making things up. I think this is important to have.

## Token cost

One real plan costs about 1.6 cents with Gemini 3.5 Flash-Lite, and this is the cost of one run.

## Metrics

If I were to scale this up to many users, the first thing I would track is cost and time per plan. I would also track whether most users have other activities and how they want to arrange their plans. If we see that most of them arrange their workouts after work or on weekends, then we can see that most of our users are working professionals, and we can make some adjustments for that. We also want to see how often users update their plans.

## Risks

The ideal case is that the more details I give, the better Gemini will understand my physical condition and therefore give me a better plan. For example, if I tell it I play tennis, it can reason that I need to work on my core, or that playing this sport makes certain parts of my body stronger, so it can accommodate all of those and make a better plan. But I can tell it is not doing a good job on this part. Some examples of mistakes that Gemini made include writing that Tuesday is "two days before" Wednesday's tennis and including a dumbbell bent-over row despite the sore lower back. I'm also not sure if the rules I gave it are good or useful. So the most uncertain part is the AI. Does it follow every instruction, and can it reason the way I want it to?
