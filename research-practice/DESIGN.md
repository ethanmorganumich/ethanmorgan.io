# Research practice

**Purpose.** Build the kind of research intuition Ethan can use in a conversation, at a whiteboard, or when a training run surprises him. A completed lesson should answer a concrete question about what he can predict, derive, implement, or explain. Delayed practice tests whether that ability stuck.

## The first release

Open [Research practice](https://ethanmorgan.io/research-practice). Today offers a new skill and any due review. Pick one, inspect a small experiment, commit to a prediction, and see the measured answer. The explanation, example, and question share one page. Past practice reopens the lesson as it appeared at submission. The inbox accepts a link or short piece of text from either device.

| Component | First release | What can grow |
| --- | --- | --- |
| Curriculum | CS312 → Unit 1 → three skills, each with a stable ID, version, objective, and source | Prerequisites, neighboring concepts, other units, then CS336, CS224R and CS224N |
| Scheduler | Reads completed attempts, current lesson versions, and the time. Returns one reason per recommendation | Prior work, specific gaps, choice of effort and current research focus |
| Schedule | Today shows the earliest due review and next unattempted or revised lesson. Curriculum lets Ethan choose any lesson directly | Saved focus, deferrals, and a queue that can be rearranged |
| Lesson selection | A topic selects a reviewed, authored lesson with a reproducible toy experiment | Multiple held-out variants per skill, then reviewed model-assisted generation |
| Practice and grading | Reveal measured runs, choose a prediction, optionally write reasoning and lesson feedback. The server grades the selected answer | Diagrams to manipulate, derivations, tested code, and a contextual tutor with access to prior attempts |
| History | SQLite stores a UTC timestamp, full lesson snapshot, answer, reasoning, feedback, result, and next review. A retry creates a new attempt. Network retries reuse the same submission ID | Search by skill and distinguish independent recall from assisted performance |
| Inbox | SQLite stores the original note or URL and capture time. Entries appear on both devices | Review an entry, map it to existing skills, and propose lesson material |

## What gets tested

| Unit 1 skill | Decision the learner makes | Evidence shown after answering |
| --- | --- | --- |
| Batch sampling | With frozen weights, predict the spread of the batch-mean loss after quadrupling batch size | Held-out spread and the distinction between variance and standard deviation |
| Optimizer comparison | Rank two methods after giving each the same learning-rate search budget | The best measured loss for each method and the limits of that ranking |
| Scaling | Forecast test error at an unseen training size when there is a known loss floor | Held-out error and the portion that scales with sample size |

These original exercises adapt the course's emphasis on prediction. Their small experiments run from a fixed seed where sampling is involved. Lesson links point to the course material and lecture. [Stanford CS312](https://deep-learning-alchemy.github.io/)

An independent correct answer schedules review in 3 days. Subsequent successful due reviews use 9, 21, and then 45 days. A miss comes back after one day. An early correct repeat keeps the existing due date. The UI currently checks the selected answer and records written reasoning for later inspection. Repeating an identical item can measure answer memory, so the next content iteration should use a fresh example of the same skill.

## Deployment and data

The personal site's existing build ships three static assets at `/research-practice/`. Hal runs a loopback Python API and SQLite under the user services `research-practice-api` and `research-practice-tunnel`. The website repository contains the app, lesson data, reproducer, tests, and service definitions in `research-practice/`. On Hal, the application lives at `~/research-practice` and the database at `~/.local/share/research-practice/practice.sqlite3`.

The tunnel publishes its healthy HTTPS address into a dedicated GitHub route manifest. The frontend discovers that address and can retry a submission with the same ID after a reconnection. Only route metadata goes to that repository. Hal and the tunnel must be online to use the application. A tunnel rotation can briefly interrupt access. A stable named backend hostname can replace this mechanism later.

The POC uses one shared, password-free workspace. Anyone who knows the URL can read and add entries, and their attempts influence the same schedule. Submitted records persist between devices and API restarts. An answer being drafted stays on the page until submitted. For a consistent SQLite backup while the service is running, use the SQLite online backup API or the sqlite3 shell's .backup command.

## How to evaluate the next iteration

1. Compare a first prediction with a delayed prediction on a fresh example. Keep timestamps, lesson versions, and assistance so both attempts are interpretable.
2. When an item misses the mark, distinguish a scheduling issue (“I already know this”) from a content issue (“I couldn't tell what quantity I was predicting”). Tune the relevant component.
3. Extend a topic in depth before broadening coverage. Add a small derivation or from-scratch implementation, a paper that uses the idea, and an experiment whose outcome depends on it. Keep larger assignments optional.
4. Introduce the tutor where the learner gets stuck. Ground explanations in the current symbol, plot, or paragraph and relevant past attempts. Retain a way to make and record an independent prediction afterward.
