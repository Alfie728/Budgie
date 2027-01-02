# Budgie: design

Budgie is a personal finance agent for one person running their own copy. It reads CommBank exports and, from Milestone 3, Up's API. It shows where the money went against a budget, tracks spending habits and savings goals, and sends reminders through Telegram.

This is the public design, agreed on 2026-12-12 before any code was written. It holds the scope, the architecture, the detailed designs for Milestones 1 to 3, the decision log, the open questions and the milestones. The words it uses are defined in [`GLOSSARY.md`](../GLOSSARY.md).

- **No real bank data appears here.** Rules were tested against a real export, and the counts from those tests are kept privately. Every figure in an example is made up.
- **Specs, briefs and tickets are written from this document.** Anything it does not settle is listed under "Open questions".
- **Working agreement.** The owner writes the agent graph, the tools and the eval logic by hand. Agents may build the rest, scaffold and review. Agents write the eval logic for ticket #14, the judge ticket and the private check (decisions 140 and 142). For Milestone 3 agents write everything, including the agent and the tools (decision 161).

## Scope

### Who it is for

One user per installation. The public repo works for anyone with a CommBank or Up account who runs their own copy. There is no hosted demo: a recorded walkthrough and `make demo` on a fresh clone show it on synthetic data (decision 38). No sign-in code and no multi-user service in v1. Every table keeps an account column so a user layer can be added later.

### The three questions

1. **Where did my money go this cycle, against my budget?** A budget-versus-actual table in the user's own budget lines, ending in savings.
2. **What are my habits costing me?** Per habit: this cycle against its target and its earlier average.
3. **How much can I spend before payday and still hit my saving goal?** One safe-to-spend figure, computed by code.

"Useful weekly" means one review that can be read in under 30 seconds: total against budget, the habit furthest over target, safe-to-spend, goal pace, and at most one suggestion.

### In v1

- CSV import, statement PDF enrichment, transactions from Up's API, and a synthetic generator that mimics both, including the posting lag.
- Categorisation with corrections that stick.
- Setup that detects income, commitments, savings transfers and one-offs, then proposes a budget and a savings goal.
- Web app with the money in front and a chat thread for each cycle beside it, working on a phone.
- A supervisor with five specialists: Spending, Subscriptions, Savings, Habits, Guides.
- Habit cards, discovery of new patterns, suggestions, and the weekly reminder plan.
- Subscription "to cancel" tracking, short-term and long-term goals, "what if" projections.
- Guides with citations (RAG), and conversation summaries.
- Send-only Telegram messages.
- Evals on synthetic data.

### Out of v1

- Shortcuts Wallet automation.
- Clustering purchases by place and day, for habits paid mostly at stalls or in cash. A habit like that is added by hand in the interview instead.
- Clustering merchant-name embeddings, and day-and-place clustering. Both are recorded as later options.
- Joint accounts and home loans, more than one goal of each kind, investment tracking.
- Banks other than CommBank and Up (decision 146).
- Sign-in built into the app, and multi-user hosting.
- Replying to Budgie in Telegram, a daily summary, and separate budget alerts.

### Data sources

- **The weekly NetBank CSV creates CommBank transactions.** It is the only source of CommBank rows.
- **Up's API creates Up transactions** (decision 146). Both banks feed one budget.
- **Statement PDFs enrich them.** A statement import fills `purchase_date` and `raw_description` on existing rows and never inserts.
- See "What the bank's files look like" under Architecture for why.

### Categories

Finer categories, each mapped to one budget line. The list is general, not shaped around one person. Budget lines are personal settings that map onto it.

| Group | Categories |
|---|---|
| Housing | Rent or mortgage, Utilities, Internet and phone, Home and furnishings |
| Food | Groceries, Eating out |
| Transport | Public transport, Rideshare and taxi, Fuel, Tolls, Parking, Car repayments, Car insurance and registration, Car maintenance |
| Health | Health insurance, Medical and pharmacy, Fitness |
| Lifestyle | Shopping, Entertainment, Subscriptions, Hobbies and sport, Travel, Personal care, Gifts and donations |
| Family | Childcare and kids, Pets |
| Financial | Bank fees and interest, Loan and credit repayments, Tax, Other insurance, Education |
| Other | Uncategorised |

Four buckets sit outside spending: Income, Savings, Own-account transfer, Excluded (one-offs such as tax, fees and large transfers, kept visible but out of the budget table).

A new category needs a written definition and example merchants before it is added.

### Categorisation

Merchants are categorised, not transactions.

1. **Order of precedence:** the user's correction, then structural rules in code (own-account transfers, payroll, fees, interest), then the merchant table, then the model.
2. **The model is called only for merchants it has not seen**, in batches. Its answer is saved with a confidence score. The same call picks a merchant type (see Habits).
3. **A correction applies to the merchant by default**, past and future, with an option to change one transaction only. For a transfer the default scope is the payee and memo together (decision 108).
4. **Transfers are keyed on payee plus memo.** The payee's usual category is the fallback when the memo is empty.
5. **Low-confidence results go to a review queue**, capped at five a week.
6. **A transfer with a new payee or memo goes to the model with both** (decision 31, which reversed the earlier rule that person names never go to the model). Account, BSB and card numbers are masked first (decision 155).

### Setup

Code detects each item and the chat asks the user to confirm it. Nothing is saved without confirmation.

| Step | Code detects | The user confirms |
|---|---|---|
| 1. Income | Recurring credits by payer and rhythm | Which credits are income. Large irregular credits are asked about. |
| 2. Commitments | Recurring fixed costs | The list, as one table with accept-all and edit |
| 3. Savings transfers | Transfers to own accounts, with savings-like memos, to investment platforms, or regular round amounts | For each destination: savings, a spending float, paying a person, or exclude |
| 4. One-offs | Large non-recurring flows | Exclude from the budget or keep |
| 5. Budget | A draft amount for every line | Review and edit the draft |
| 6. Savings goal | Achievable levels with the sums shown | Confirm the budget and goal together (decision 116) |
| 7. Habits | Recurring spending patterns | One card at a time |

Steps 1 to 4 are confirmed in batches. Only habits and ambiguous transfers go one at a time.

**Milestone 3 builds steps 1 to 6 as a page with no AI,** with one confirm button (decision 143). The conversation follows in Milestone 4, and the page stays.

### Budget and goals

- **Budgie proposes the budget from the data.** It never changes a budget amount on its own afterwards.
- **Three kinds of line.** Fixed (expected amount each cycle, flagged only if it differs). Flexible (actual against budget each cycle). Reserve (year-to-date spend against year-to-date set-aside, for lumpy bills such as registration).
- **Each line has two more properties:** how fast it can change (now, at the next bill, or over months) and whether a change is temporary.
- **Cycle.** The budget period is chosen in setup and defaults to the detected pay rhythm. Weekly runs Monday to Sunday, fortnightly starts on payday, monthly follows the calendar month. A change applies from the next cycle, or straight away in the first one (decision 160).
- **Saving is measured as the net of transfers to destinations confirmed as savings**, minus anything moved back.
- **Budgie works out up to three goal levels**, with the arithmetic shown. Hold uses the current saving rate, with Break even as the floor. Steady uses total flexible spending achieved in roughly one week in three. Stretch uses the best quarter of weeks. Only show levels that improve on the last one (decisions 114 to 116). Under the chosen level Budgie lists which habit changes close the gap.
- **Two kinds of goal, one of each at a time.** Long-term is an ongoing rate, optionally toward a named amount and date. Short-term is a set amount by a date up to about three months away, met by a time-boxed plan whose targets return to normal afterwards.
- **A short-term goal is planned from temporary cuts first.** If they fall short, Budgie shows the gap and asks whether to draw on long-term saving for those cycles, with the delay shown. It never diverts long-term saving on its own.
- **Safe-to-spend is computed by code:** received pay available to the cycle, plus any carry from the same payment, minus the savings target, fixed and reserve amounts and flexible spending so far (decisions 117 and 118). It always carries its as-of date (decision 145).
- **Low cash.** After each upload, code projects the balance at the next payday. If it falls below a buffer, the review leads with a warning and the fastest cuts that cover the gap.

### Habits

- **First habits:** food delivery, tea and boba, fast food.
- **Three ways a habit is found.**
  - *Open merchant types.* When a merchant is first seen, the tagger picks a type from a list or proposes a new one, which stays provisional until the user confirms it. A habit is one or more types, plus merchants added or removed by the user.
  - *Discovery.* On every upload, one model call looks only at what the types cannot explain and proposes a new habit, a new type, or attaching merchants to an existing habit.
  - *Declared.* The user says in chat that they are starting something, and Budgie creates the card straight away.
- **New pattern rule:** active in each of the last three weeks with at least three purchases, not already in a habit, not dismissed. The user is told as soon as it qualifies. A dismissed pattern is not raised again.
- **Only the user can make a habit or a type permanent.**

**Habit card**

| Part | Fields | Written by |
|---|---|---|
| Evidence | Member merchants, spend and count per week, typical amount, weekday spread, trend against the prior 8 weeks, share of evidence with real purchase dates | Code, on every upload |
| Stated | Days, time window, place, trigger or context in the user's words | The user, confirmed |
| Plan | Intent (keep, reduce, stop, ignore), one target as a dollar cap or a count cap, whether reminders are allowed | The user, confirmed |

Plus status, confirmed date and version. Editing a card creates a new version.

### Suggestions

- **Built from the user's own data, in five forms:** frequency, swap (only a substitute the user already buys), timing, size, drift.
- **Each shows its evidence and its saving per cycle.** Code computes both. The model words it.
- **One per review**, the one with the largest saving, weighted by past responses.
- **Accepting one turns it into the habit card's target**, after confirmation.
- **Nothing is off-limits.** A habit can be suggested in any review. A given fixed commitment comes up at most once every three months, and at most one review in four leads with a fixed commitment. A short-term goal that habit cuts cannot reach, a low-cash warning, or three cycles behind on the long-term goal make fixed commitments more likely.
- **Anything can be snoozed:** one, three or six months, or until turned back on. Declining without choosing snoozes for one month. Marking a habit "keep" is the same as snoozing it until that changes.
- **No generic advice.** A general technique may come from a guide, with its citation, alongside a data-backed suggestion.
- **Habits says where to cut. Savings says what the cut is worth.**

### Web app

| Area | Shows |
|---|---|
| Top menu | Overview and Transactions. When a side column is hidden, the button that brings it back is here, at that column's end |
| Left | The threads: a pinned Setup thread, then one per cycle, newest first. A button in its header, at the edge beside the money, hides it |
| Centre | The panel: that cycle's money. A card or link in the chat opens its detail here |
| Right | The chat for that cycle. A button in its header, at the edge beside the money, hides it |

1. **A thread exists for every cycle from the first confirmed budget on**, created when first opened. The Overview steps back through earlier cycles (decision 144).
2. **There is no free-floating chat.** A question that spans cycles is asked in the current thread, and the agent can see all history.
3. **Cards are snapshots with an as-of date. The panel is live.**
4. **The panel is read-only except for categories.** Budgets and goals change on the setup page or through chat, and habit cards through chat, always with confirmation (decision 143).
5. **Opening a thread opens its Overview** (decision 164).
6. **Panel contents:** Overview (the budget table), Transactions for the cycle with the review queue, a habit card, the savings goal, the reminder plan, a cited guide.
7. **Thread cards:** cycle opening, each import, the review, new pattern found, cycle close.
8. **Old threads stay open to chat** (decision 149). Anything needing a decision appears in the current thread's latest review.
9. **It must work on a phone**, with the chat as a slide-up sheet, because Telegram links open there.

### Specialists

The user talks to one Budgie. A small label on each answer shows which specialists were called.

| Specialist | Answers | Does unprompted |
|---|---|---|
| Spending | Where money went, comparisons between cycles, what habits cost | The Overview and the review after each upload |
| Subscriptions | What is paid on repeat, what has gone up in price | Flags a new subscription or a price rise |
| Savings | "Can I afford X before payday?", "What if I cut delivery to once a week?" | Goal pace in each review, the payday note |
| Habits | How to cut back, what patterns are new | Discovery, the interview, suggestions, the reminder plan |
| Guides | General money questions | Cites a guide when Budgie introduces a concept |

- **Cancelling a subscription is a tracked intention.** The user marks one "to cancel", Budgie reminds them before the next charge, and later uploads confirm the charge has stopped.
- **"What if" questions get a projection computed by code.**
- **Guides come from an open corpus** (decision 43): the US consumer finance bureau's public-domain material, plus Australian CC BY pages from ACCC and Scamwatch. Citations open in the panel, and an answer names the country of its source. Moneysmart was the first choice, but reproducing it needs ASIC's written permission.

### Telegram

Send-only. No buttons, no replies. Every message carries one link into the current thread.

| Message | When |
|---|---|
| Export reminder | Monday 8:00am, one repeat on Wednesday if nothing was uploaded |
| Review ready | After each upload. One message, with the first line set by what matters most: low cash, then off track, then on track. |
| Habit reminder | Before the habit's usual time |
| Payday note | Payday morning |
| New pattern found | As soon as it qualifies |

- **Two reminder forms.** *Skip and save*, when on track: what skipping tonight keeps toward the goal. *Over budget*, when the last upload shows the user over budget or behind on the goal: how far over, the projected shortfall, and what skipping saves. The second form always says "as of" and the date.
- **Cap:** one reminder a day and four a week across all habits. The habit furthest over target wins a contested slot.
- **Quiet hours:** 9:00pm to 8:00am Sydney time. A reminder due in quiet hours is dropped, not delayed.
- **Wording:** the fact and the saving, with no judgement and no exclamation marks.
- **Monday for the export** because almost nothing posts on Sunday or Monday, so a Monday export holds a complete Monday-to-Sunday posting week.

**Feedback on reminders** is given once per habit in the review, not per message. Each nudged habit gets a row showing how many were sent, the result against target, and four choices: keep, change time, fewer, pause. Tapping nothing means keep. If a habit stays over target for three reviews running despite reminders, Budgie raises it. Whether reminders work is measured from spending against target.

### Uploads and stale data

- **Files are attached in the chat composer** of the current thread, or on the setup page, CSV and PDFs alike. Budgie replies with an import card.
- **Up updates itself** when the app opens, and before an answer if its data is over 5 minutes old (decision 146). The table below is about CommBank files.
- **A file spanning several cycles is sorted by date into the right ones.**
- **A gap in the balance chain is reported with the missing dates.** Nothing is guessed.

| Data age | Behaviour |
|---|---|
| Up to 10 days | Normal. Both reminder forms. |
| 11 to 21 days | "Skip and save" reminders only |
| Over 21 days | Reminders stop, with one message saying so. The Monday export reminder continues. |

The first review after a gap covers the whole gap in one message.

### Guardrails

- No financial product recommendations: no specific accounts, loans, insurers, funds or shares.
- No moving money, and no claim that it has.
- General guidance is labelled as general information, with its source.
- Figures about the user's money always come from their data.
- The model never produces a number. Code supplies every figure.

### Success measures

**Personal, after eight weeks of real use**

| Measure | Target |
|---|---|
| Uploads | 7 of 8 weeks |
| The main habit | At or under its card's target in 6 of 8 weeks |
| Savings | Chosen goal level met in 3 of 4 cycles |
| Overdraw fees | None |
| Reminders still on | No habit paused out of annoyance |

**Portfolio, on synthetic data**

| Measure | Target |
|---|---|
| Dollar figures in answers match the database | 100% |
| Categorisation accuracy | Set after the first baseline run |
| Habit detection precision and recall | Set after the first baseline run |
| Routing to the right specialist | Set after the first baseline run |
| Judge agreement with hand labels | Checked before its scores are used |
| A fresh clone reaches a working synthetic Budgie with one command | Yes or no |

**Decision rule.** Fewer than 6 of 8 uploads means the weekly export is the problem, and the fix is reducing that chore. Reliable uploads with no movement in the main habit or savings means the reminders and suggestions are not working, and that is when to run the planned experiments.

## Architecture

All ten architecture items are decided. Decisions 31 to 70 in the decision log give the alternatives and the reason for each. Decisions 82 to 100 come from the stack review on 2026-12-13. This section is the design those decisions add up to.

### Shape

Budgie is one Python backend, one Postgres database and one static web app.

- **Ten domain modules** do all the arithmetic and all the writes.
- **Three LangGraph graphs** sit on top of them: a chat graph, an upload graph and a setup graph.
- **Reminders are rows in a table.** A timer fires each one at its send time, with no model call.
- **In production** the backend runs on Cloud Run and sleeps between requests, the database is Neon, Cloud Tasks is the timer, and Google sign-in stands in front.

### Stack

Every piece of the stack through Milestone 6, and the pieces already chosen for later, each with the decision that settles it. The decision log holds the alternatives and the reason for each.

| Area | Piece | Choice | Decision |
|---|---|---|---|
| Backend | Language and tools | Python 3.13, `uv`, `ruff`, `mypy` in strict mode, `pytest`, `argparse`, `make` | 100 |
| | Web framework | FastAPI on `uvicorn`, with its built-in event stream and uploads | 88 |
| | Shapes | Pydantic models, strict | 75, 89 |
| | Settings | `pydantic-settings`, from the environment only | 87 |
| | Database | Postgres 17 with pgvector, on Neon in production | 14, 56, 83 |
| | Database access | SQLAlchemy 2, sync, on `psycopg` 3 | 76, 82, 83 |
| | Migrations | Alembic, plus the checkpointer's own setup, behind `budgie migrate` | 84 |
| | Graphs | LangGraph, `create_agent` and the approval middleware | 40, 41, 42 |
| | Model calls | `ChatAnthropic` through `llm.py`, and a scripted fake in tests | 53, 90 |
| | Traces | LangSmith | 32 |
| | Outside calls | `httpx`, a plain Telegram request, and `google-cloud-tasks` | 96 |
| | Logs and errors | Built-in `logging` as JSON lines, Google's log and error services | 95 |
| Web | App | Vite, React and TanStack Router, served by the backend | 86 |
| | Components and styling | UI SDK and Tailwind 4 | 47, 92, 166 |
| | Data | Generated types, `openapi-fetch` and TanStack Query | 89, 91 |
| | Streams and answers | `eventsource-parser` and `react-markdown` | 47, 91 |
| | Tools | `pnpm`, Node 26, `oxlint` and Prettier | 92 |
| Tests | Backend | `pytest` on real Postgres, and FastAPI's test client for routes | 94, 100 |
| | Web | Vitest, and a few Playwright browser tests in `pytest` | 92 |
| Hosting | Platform | Cloud Run, Cloud Tasks and Neon, behind Google sign-in | 56 |
| | Access check | Google's signed header, checked by the app | 99 |
| | Deploys | GitHub Actions on a push to `main`, with no stored Google key | 85 |
| | Image and secrets | A two-stage image, and Secret Manager | 97 |
| | Backups | `pg_dump` and `age` | 98 |
| Later | Guide search | Voyage embeddings and reranker | 59, 60 |
| | Evals | `openevals` and RAGAS | 51, 52, 58 |
| | Second source, from Milestone 3 | Up's API | 93, 146 |

### Component diagram

```mermaid
flowchart TB
  Web["Web app<br/>static single-page app: threads, chat, panel"]
  IAP["Google sign-in"]

  subgraph Run["Cloud Run service: one Docker image, asleep when idle"]
    API["API layer<br/>routes and six stream events"]
    Graphs["Three LangGraph graphs<br/>Chat: supervisor calls five specialists as tools<br/>Upload: the offline planner<br/>Setup: with the habit interview"]
    Domain["Ten domain modules<br/>ledger, categorise, cycles, money, recurring,<br/>habits, guides, planner, notify, threads"]
    Sender["Sender<br/>Telegram or log"]
  end

  subgraph Outside["Outside services"]
    Claude["Claude API"]
    LS["LangSmith<br/>traces, experiments, feedback"]
    DB[("Neon Postgres<br/>money data, thread items,<br/>checkpoints, guides index")]
    Tasks["Cloud Tasks<br/>one task per planned message"]
    Voyage["Voyage AI<br/>embeddings and reranking for guides"]
  end
  Phone["Telegram on the phone"]

  Web --> IAP --> API
  API --> Graphs
  API -- "buttons and panel" --> Domain
  Graphs --> Domain
  Graphs --> Claude
  Graphs --> LS
  Graphs -- "checkpoints" --> DB
  Domain --> DB
  Domain -- "sets a timer per message" --> Tasks
  Domain --> Voyage
  Tasks -. "fires at send time" .-> API
  Domain --> Sender --> Phone
  Phone -. "link opens thread, item and panel" .-> Web
```

### Data flow

1. **Upload.** The user attaches a CSV and any statement PDFs in the composer. The upload graph runs inside that one streamed request. Each file is hashed and parsed in memory, and is never written to disk. CSV rows are inserted on the identity rule, statement rows enrich, and the balance chain is verified. Up's rows arrive through its API instead and join at step 2.
2. **Categorise.** Corrections, then structural rules, then the merchant table. Unseen merchants, and transfers with a new payee or memo, go to the model in batches for a category and a type (decision 110). Low-confidence results join the review queue.
3. **Detect.** Code recomputes recurring items and habit evidence. One model call runs discovery on what the types cannot explain.
4. **Close and budget.** Any cycle the upload completes is closed and gets a summary. Code computes the overview, safe-to-spend and the low-cash projection.
5. **Plan.** The review is worded. One suggestion is picked (code generates, the model chooses and words, a second pass checks). Reminder rows are written for the coming weeks, each with both wordings, and a timer is set for each row.
6. **Record.** Results for the previous plan's reminders are saved in Postgres and mirrored to LangSmith as feedback on that plan's trace.
7. **Post and notify.** The import card and review card are added to the thread. One "review ready" Telegram message is sent.
8. **Remind.** At each row's send time the timer calls the backend, which applies the rules in code and sends or drops the message.
9. **Chat.** The supervisor calls specialists as tools. Their tools return capped aggregates. A write pauses for approval. Buttons on cards call the backend directly.
10. **Setup (first run, in the Setup thread).** Seven steps, each pausing for confirmation. Habits are confirmed one card at a time through the habit interview.

### Privacy: what leaves the machine

| Destination | Receives | Keeps it for |
|---|---|---|
| Anthropic | Merchants, suburbs, amounts, dates, balances, payee names, transfer memos, chat messages, and any name or address in them | Up to 30 days. Not used for training by default. |
| LangSmith | The same content, as traces. Real use goes to the `budgie-real` project. | 14 days, or 180 once feedback is attached |
| Neon | The database | Until deleted |
| Google Cloud | Requests in flight. An uploaded file is held in memory and never written to disk. Secret Manager holds the database address and the API keys (decisions 85 and 97). Logs hold ids, counts and event names, never transaction content (decision 95). | The request's duration. Secrets until deleted. Logs for 30 days. |
| Up | Requests to read your accounts and transactions, with your access token. Budgie only reads. | Up already holds this data |
| Telegram | The text of each message | Telegram's own retention |
| Voyage AI (from Milestone 7) | The guide passages when the index is built, and at each search the question as the Guides specialist words it. No transactions or balances, but the question can carry whatever was typed into a general money question. | Discarded after processing once the account has opted out of training. Kept, and possibly used for training, until then. |

- **Never sent to a model or a trace:** account, BSB and card numbers. Code masks them first (decision 155).
- **Never sent or stored anywhere:** statement files and their raw page text. Code parses a statement in memory and keeps only the transaction rows.
- **Eval datasets are synthetic only.** The dataset scripts refuse to run on the real profile. One private check reads the owner's own transactions, and only its pass or fail is shared (decision 142).
- **Nothing from `budgie-real` is shared or screenshotted.** Demo material comes from the synthetic personas.
- **The README carries a "what leaves your machine" note** with this table, for anyone running their own copy.

### Hosting and local run

**Production (from Milestone 6)**

| Piece | Choice | Notes |
|---|---|---|
| Backend and web app | Cloud Run, Sydney | One service. The web app is a single-page app built to static files and served by the backend, so there is one address and one sign-in (decision 86). |
| Timer | Cloud Tasks | One task per planned message, up to 30 days ahead |
| Database | Neon, Sydney | Sleeps after 5 minutes idle and wakes in a few hundred milliseconds. TablePlus connects directly. |
| Access | Google sign-in (Identity-Aware Proxy) in front of Cloud Run | Only the owner's Google account. Google does the signing in, and the app checks Google's signed header on each `/api` request (decision 99). |
| Deploys | GitHub Actions, on a push to `main` | Checks, build, migrate as a one-off Cloud Run job, then deploy. No stored Google key, and every secret is in Secret Manager (decisions 85 and 97). |
| Backups | `make backup` on the laptop | A dump encrypted with `age` (decision 98), run after each upload. The last 8 are kept. Before a migration the only restore point is Neon's own history, 6 hours on the free plan (decision 85). |
| Fallback | The same image on a DigitalOcean droplet behind Tailscale | Used if streaming does not work through Google sign-in (decision 56) |

- **Cost:** about $0 a month for hosting at this load.
- **Cold start:** the first request after an idle period waits a few seconds for the container. A reminder's own timer call warms it just before the link is tapped.
- **No work happens after a response ends.** Cloud Run throttles the CPU then. The upload graph therefore runs inside its streamed request, and traces are flushed before the request finishes.

**Local**

| Command | What it does |
|---|---|
| `make demo` | Starts Postgres, runs migrations, generates and loads a synthetic persona with a confirmed budget, opens the app. The fresh-clone path. |
| `make dev` | Postgres in Docker on port 5433, then the backend and frontend with live reload, on the synthetic profile. `AS_OF=2026-11-30` chooses the date (decision 145). |
| `make dev PROFILE=real` | The same, on the real database and the `budgie-real` trace project |
| `make test` | Plain tests on a throwaway Postgres, plus the smoke evals replayed from recordings |
| `make eval DATASET=<name>` | The dev split of one dataset, live. Prints locally. `UPLOAD=1` sends it to LangSmith. |
| `make eval-full` | Every dataset including test splits, uploaded as a named experiment |
| `make judge-check` | Runs each judge against its hand labels |
| `make questions` | The 20 chat questions. Counts the calls, and asks them with `LIVE=1`. |
| `make judge-review` | Shows the answer judge's fails and five random passes, to agree or disagree with (decision 158) |
| `make eval-ragas` | Exports the `guides` results and scores them with RAGAS in its own environment |
| `make backup` | An encrypted dump of the real database into `data/backups/` (decision 98) |
| `make deploy` | Builds the image, runs the migrations as a one-off Cloud Run job, and deploys it to Cloud Run. The pipeline runs the same targets on a push to `main` (decision 85). |

- **The profile defaults to synthetic.** Real data is touched only when `PROFILE=real` is typed.
- **One profile switch** selects the database address, the trace project, the sender (Telegram or log) and the timer (Cloud Tasks or a local loop).
- **A fresh clone needs one key.** LangSmith, Up and Telegram are off when their keys are missing, and guide search is keyword-only when the Voyage key is missing.

### Agent design

#### Three graphs over shared modules

| Graph | Started by | Nature | Built with |
|---|---|---|---|
| Chat | A message in a thread | Open-ended. The model chooses tools. | `create_agent`, the pattern the LangGraph docs recommend |
| Upload | An attached file | A fixed sequence. The model is called at fixed points, one structured output each. | A hand-written `StateGraph` |
| Setup | First run | Seven fixed steps that pause for confirmation | A hand-written `StateGraph` with `interrupt()` |

The upload graph is the offline planner. It never chats. It posts cards into the thread, and the chat graph answers questions about them afterwards. The specialists do not run inside it as agents: "Spending writes the review" means the review step uses Spending's instructions for one model call.

#### Chat graph

This is the finished shape, from Milestone 7. Milestone 3 builds one agent with eight read tools and the same loop, check and memory. See "How a question is answered" in [Milestone 3 in detail](#milestone-3-in-detail-your-money-on-screen-chat-and-both-banks).

- **The supervisor is the only voice.** It has five tools, one per specialist: `ask_spending`, `ask_subscriptions`, `ask_savings`, `ask_habits`, `ask_guides`. Each takes a `request` and returns findings.
- **A specialist remembers nothing between calls.** The supervisor writes each request so that a specialist with no memory can act on it. Example: after "what did delivery cost this cycle?", the follow-up "and last month?" becomes the request "food delivery spending for the cycle 20 Nov to 3 Dec".
- **Findings are short and structured:** a one-line summary, a list of figures (label, display text, as-of date), any items to show as cards, any citations, and anything left unanswered. The supervisor words the figures once.
- **A figure check runs just before each figure is shown** (decision 150). Code confirms every dollar figure appeared in a tool result that turn or in the user's own message. On a failure the answer is regenerated once, then withheld, and the failure is recorded as feedback on the trace.
- **Each turn records a two-layer trajectory:** which specialists the supervisor called, and which tools each specialist called. The label on an answer and the single-turn evals both read it.
- **The supervisor's graph holds the checkpointer.** Specialists have none of their own, so an approval pause inside a specialist travels up to it.
- **State** is the supervisor's messages, plus a record for each question of the goal, the steps taken and why it stopped (decision 153). The context block (see Memory and context) is rebuilt from the database each turn and is not saved.

#### Tools

Rules for every tool:

- **Amounts come back as display text**, such as `"$42.00"`. The model copies them, and the figure check compares them in cents.
- **Every result carries `as_of`**, the last time Budgie got the user's data (decision 145).
- **Lists are capped** at 10 by default and 20 at most, with a total count.
- **A period is** `"current"`, `"previous"`, a cycle's start date, or a from and to date.
- **No arithmetic is left to the model.** "Can I afford $180?" is `check_affordability`, not a figure for the model to subtract from.
- **A write tool's arguments are the whole change, in readable terms.** `habit="food-delivery"`, not `habit_id=3`.

| Specialist | Tool | Takes | Returns |
|---|---|---|---|
| Spending | `get_cycle_overview` | cycle | The budget table: each line with budget, actual and difference, plus income, saved and safe-to-spend |
| | `get_spending` | period, group by (category, merchant, budget line, week, weekday), filters, optional comparison period | Total, count and the top groups, each with its change |
| | `find_transactions` | period, filters, limit | Up to 20 rows: date, merchant, amount, category |
| | `set_category` ✎ | merchant or one transaction, category | Saved |
| Subscriptions | `list_recurring` | kind, limit | Name, rhythm, usual amount, last and next charge, any price change, and the total a month and a year. Cancel status comes with `set_cancel_intent` |
| | `set_cancel_intent` ✎ | recurring item, to cancel or keep | Saved |
| Savings | `get_safe_to_spend` | nothing | The figure, payday, and how it was worked out |
| | `check_affordability` | amount, optional date | Yes or no, what is left after, the effect on the goal |
| | `get_goal_status` | optional amount, already saved | Saved against target, now and in recent cycles. With an amount, how long it takes at each rate (decision 172). Long-term and short-term goals come later |
| | `project_balance` | optional date | Projected balance on payday, buffer, any shortfall. Any other date gets the payday figure and a note (decision 172) |
| | `what_if` | a list of changes, number of cycles | Saving per cycle, new goal date, change in safe-to-spend |
| | `set_budget_amount` ✎ | budget line, amount | Saved, from the next cycle |
| | `set_goal` ✎ | long-term or short-term, its fields | Saved |
| Habits | `list_habits` | whether to include new patterns | Each habit: intent, target, this cycle against target and against its 8-week average |
| | `get_habit` | habit | The full card and its version |
| | `get_suggestions` | cycle | Each suggestion with evidence, saving and status |
| | `get_reminder_plan` | week | Each planned reminder: habit, time, form, text, status |
| | `create_habit` ✎ | name, merchant types, merchants | Saved |
| | `set_habit_plan` ✎ | habit, intent, cap, reminders allowed | A new card version |
| | `set_habit_stated` ✎ | habit, days, time window, place, trigger | A new card version |
| | `respond_to_suggestion` ✎ | suggestion, accept, decline or snooze | Saved |
| | `set_routine_fact` ✎ | the fact, its days and times | Saved, with the old fact ended |
| Guides | `search_guides` | question, how many | Up to 4 passages with title, source, country and a citation id |

✎ marks a write. There are 23 tools, at most 9 for one specialist.

**Buttons do not go through the model.** Tapping keep, change time, fewer or pause on a review card, answering a suggestion or a new pattern, or changing a category in the panel calls the backend directly. Those routes and the write tools call the same domain function, so each rule lives in one place.

#### Approvals

- **Chat uses the built-in approval feature** (`HumanInTheLoopMiddleware`, in per-call mode). Each specialist lists its write tools as needing approval, with approve, edit and reject allowed.
- **The pause carries the tool name and arguments.** The frontend draws a card for that tool, and the panel opens the item being changed, showing its current values.
- **Edit means changing an argument.** Change `cap_value` to 3 and approve.
- **Typing a message while a card is pending is a reject**, with the message as the reason.
- **Versioned items carry the version they were read at.** If a habit change is approved after a newer upload changed the card, the tool refuses and the specialist proposes again.
- **Write tools never run in parallel**, so there is one pending card at a time.

#### Guides

- **The corpus** is the US consumer finance bureau's public-domain pages, plus Australian CC BY pages from ACCC and Scamwatch where they cover a topic. A snapshot is committed in `guides/`.
- **Each document carries its country, licence and attribution.** Topics about US-only products are left out when the index is built.
- **Search is hybrid, inside Postgres:** keyword match and meaning match, merged. `search_guides` returns at most four passages.
- **Reranking is added in Milestone 8, as an experiment.** Hybrid search fetches about 20 candidates, a reranking model re-scores each against the question, and the best four are kept. Example: for "how big should an emergency fund be?", a passage that only mentions emergency funds in passing can rank second on keywords and drop out after reranking.
- **The reranker is a seam with two adapters:** pass-through (hybrid order unchanged) and Voyage. It stays switched on in production only if it beats hybrid alone on the test split.
- **An answer names where its source is from.** Example: "General information, from a US government guide."
- **Both models come from Voyage AI:** `voyage-4-lite` for embeddings, at 1,024 dimensions (decision 60), and `rerank-3` for reranking (decision 59). They are hosted, so nothing loads on a cold start.
- **Without a Voyage key, search is keyword-only,** so a fresh clone still works. Tests use a fake embedder.

#### Upload graph

| Node | Does | Model call |
|---|---|---|
| `import` | Parses, matches and inserts or enriches. Verifies the balance chain. The file is never written to disk. | None |
| `categorise` | Applies precedence, then tags unseen merchants and new transfers | Haiku, one call per batch |
| `detect` | Recurring items, habit evidence, discovery on the leftovers | Haiku, one call |
| `close` | Closes completed cycles and writes their summaries | Haiku, one call per closed cycle |
| `budget` | Overview figures, safe-to-spend, low-cash projection | None |
| `plan` | Words the review. Chooses, words and checks one suggestion. Writes reminder rows and sets timers. | Haiku for wording and the check, Sonnet to choose and word the suggestion |
| `record` | Saves results for the previous plan and mirrors them to LangSmith | None |
| `post` | Adds the cards to the thread and sends "review ready" | None |

- **State holds ids, not data:** the account, the import ids, the as-of date, and the ids of the review and plan it produced.
- **One run is one trace.** Its id is stored on the reminder plan, which is where next week's feedback attaches.
- **A failed model step does not block the upload.** If the suggestion check fails twice, the review is posted without a suggestion.
- **Attaching the same export twice changes nothing**, because of the file hash. The same statement again enriches only rows stored since it was first imported (decision 78). If a run failed part-way, `imports` records the last step that finished, and attaching the file again resumes from there.

#### Setup graph and the habit interview

| Step | Code detects | Pause |
|---|---|---|
| 1. Income | Recurring credits | A table with accept-all and edit |
| 2. Commitments | Recurring fixed costs | A table with accept-all and edit |
| 3. Savings transfers | Transfers to own accounts and similar | One choice per destination |
| 4. One-offs | Large non-recurring flows | A table: exclude or keep |
| 5. Budget | A draft amount per line | Review and edit the table |
| 6. Savings goal | Up to three levels with the sums | Confirm the budget and goal together |
| 7. Habits | The top candidates | The habit interview, one habit at a time |

- **Each pause is a raw `interrupt()`** carrying a typed card: a table to confirm, a single choice, a question with reply chips, or a card to confirm.
- **The habit interview is its own small graph.** It asks one question at a time, turns the answers into card fields, and pauses on the finished card. Setup uses it for each habit, and it runs again when a new pattern is tracked.
- **Nothing before a pause writes to the database.** LangGraph re-runs a node from its first line on resume.
- **The setup graph is checkpointed too,** in the same `chat` schema. A pause has to survive the container going to sleep between requests.

### Memory and context

| Layer | Where | Holds |
|---|---|---|
| This conversation | The chat graph's checkpoint, in the `chat` schema | The supervisor's working messages |
| Earlier conversations | `cycle_summaries` | Figures from code, plus up to five bullets of decisions and things the user said |
| Facts about the user | The domain tables: `habit_cards`, `savings_goals`, `routine_facts`, `budget_amounts` | Versioned records |

- **The screen does not read the checkpoint.** `thread_items` is the record of what was shown: every message and card, each with a permanent id.
- **The context block** is built from the database at the start of each turn and sent with the question, never inside the fixed instructions: routine facts, this cycle's dates and safe-to-spend with its as-of date, open items (a pending suggestion or new pattern), and the last three cycle summaries. A few hundred words.
- **A thread exists for every cycle from the first confirmed budget on**, created on first open (decision 144). No checkpoint exists until something is asked there.
- **A cycle closes on the first upload that contains postings through its last day.** Example: the cycle 4 to 17 December closes on the upload of Monday 21 December.
- **Within a thread, lookups are kept and private thinking is dropped** before each new question (decision 154). There is no in-thread summarising in Milestone 3.
- **LangGraph's long-term store is not used.** It is the option to revisit if free-form notes are added and pass about 50.

### API contract

#### Stream events

Every streamed response is server-sent events of six types. The shapes are defined once in Python, and TypeScript types are generated from them.

| Event | Carries | Screen does |
|---|---|---|
| `status` | A progress line, such as "Asking Savings…" or "Categorising 4 new merchants" | Shows it |
| `token` | A piece of answer text, and which try it belongs to | Appends it. A second try replaces the first. |
| `card` | A typed card | Renders the matching component |
| `approval` | A pause. Its `kind` is `tool_approval`, `confirm_table`, `choose_one`, `question` or `confirm_card`. | Renders the pause card |
| `done` | The saved item's id, the final text, the outcome, the steps taken and the specialist labels | Finalises the message |
| `error` | A message | Shows it and re-enables the composer |

#### Endpoints

| Method and path | Purpose |
|---|---|
| `GET /api/threads` | The list of threads: Setup, then each cycle with its dates, status and as-of date |
| `GET /api/threads/{key}` | A thread's items and any pending pause. `key` is `setup`, `current` or a cycle's start date. Creates the thread on first open. |
| `POST /api/threads/{key}/messages` | Send a message. Returns a stream. |
| `POST /api/threads/{key}/uploads` | Attach files. Returns a stream of progress, then the import and review cards. |
| `POST /api/threads/{key}/pauses/{id}` | Answer a pause: approve, edit, reject, or a setup answer. Returns a stream. |
| `GET /api/setup` | The setup page's proposals and the confirmed plan, if any |
| `POST /api/setup/preview` | Recalculate an edited plan. Saves nothing. |
| `POST /api/setup/confirm` | Save the budget and goal together |
| `POST /api/banks/up/refresh` | Fetch from Up now |
| `GET /api/panel/overview/{cycle}` | The live budget table, or spending only for a cycle before the first budget |
| `GET /api/panel/transactions/{cycle}` | Transactions and the review queue |
| `GET /api/panel/habits/{slug}` | A habit card |
| `GET /api/panel/goal` | The savings goals |
| `GET /api/panel/reminder-plan/{week}` | The reminder plan |
| `GET /api/panel/guides/{id}` | A guide, at the cited passage |
| `PATCH /api/merchants/{id}/category`, `PATCH /api/transactions/{id}/category` | Category edits from the panel |
| `POST /api/reviews/{id}/habits/{slug}/choice` | Keep, change time, fewer or pause |
| `POST /api/suggestions/{id}/response`, `POST /api/patterns/{id}/response` | Accept, decline, snooze; track or dismiss |
| `POST /internal/nudges/{id}/fire` | Called by the timer at a message's send time |

#### Cards and links

- **Thread card types:** cycle opening, import, review, new pattern, and cycle close. Milestone 3 builds the import card.
- **A card is a snapshot with an as-of date.** The panel is live.
- **A link has three parts:** the thread, the item to scroll to, and what the panel shows. Example: `/t/2026-12-04?item=ti_8f3k&panel=habit:food-delivery`.

| Telegram message | Scrolls to | Panel shows |
|---|---|---|
| Export reminder | The composer | Nothing |
| Review ready | The review card | Nothing |
| Habit reminder | The latest review card | That habit's card |
| Payday note | The new cycle's opening card | The Overview |
| New pattern found | The pattern card | Nothing |

#### Layout

- **Wide screen:** the threads on the left, the panel in the centre and the chat on the right (decision 164). The menu is over the panel. Each side has its own header and an edge to drag. Its button is fixed to that edge, just inside the column when it is open and just outside when it is hidden, so the column pushes it along. A double-click on the edge puts the column back to its usual width. The browser remembers what is hidden and how wide each side is. The money always keeps enough room for its menu, so in a narrow window the chat gives way first. A side slides as it opens or hides, and the money takes up its room in the same 0.3 seconds. A second press part way turns it round. With reduced motion on, it changes at once. The threads start hidden on a screen under 1280 pixels wide. The threads are the only way to change cycle here, except for cycles before the first budget, which have no thread. Buttons at the foot of the page lead to those.
- **Phone:** the answer comes first, and the pages sit below it. The chat is a sheet that slides up over the money. A link to a chat item opens the sheet. A link that also names a page shows the page, with the chat one tap away.
- **The dates move the whole page.** Choosing another cycle changes the money and the chat together. Dates before the first budget have no thread, so the chat stays where it was and names its own dates.
- **Look:** dark blue, square corners and Archivo, a typeface served from the app itself. Dark only for now.
- **Uploads:** the paperclip accepts a CSV and several PDFs at once. NetBank only exports CSV from a desktop browser, so weekly uploads happen on the laptop.
- **Components:** menus, dialogs and controls are UI SDK parts with our own styles (decision 166). The chat is our own. No chat library. Fetching, the stream reader and markdown are decision 91.

### Reminder pipeline

- **Every message is a row in `nudges`,** including the fixed ones. A row holds its kind, habit and card version, both wordings, its link, its send time with a time zone, and its state.
- **The planner writes rows at upload time** for up to three weeks ahead, because reminders stop once data is over 21 days old. A new upload replaces any rows not yet sent.
- **Both wordings are written and checked at plan time.** Haiku words the over-budget form and the skip-and-save form, code checks every figure, and a fixed template is used if the check fails twice.
- **The timer is a seam with two adapters.** Cloud Tasks in production, set to call `/internal/nudges/{id}/fire` at the send time. A simple loop for local runs and tests.
- **The same function runs either way:** "fire this row as of this time". It makes no model call.
- **Fixed messages keep themselves going.** When Monday's export reminder fires, it makes sure next Monday's row and timer exist. Every upload checks the same thing.

| Rule | Decided at plan time | Checked again when the row fires |
|---|---|---|
| Cap: one a day, four a week, the habit furthest over target wins | Yes | Yes |
| Quiet hours: 9:00pm to 8:00am Sydney time, dropped not delayed | Yes | Yes |
| Stale data: both forms up to 10 days, skip-and-save only to 21, then stop | The form is chosen | Yes, from the data's age that day |
| Paused habit | | Yes |
| More than 30 minutes late | | Yes: dropped as missed |
| Wednesday export repeat | | Yes: dropped if an upload arrived since Monday |

- **Every row ends in a recorded state:** sent, or dropped with a reason.
- **Results and choices live in Postgres.** The review after the next upload counts what was sent and the result against target. Each is mirrored to LangSmith as feedback on the plan's trace: `reminders_planned` at plan time (which extends the trace to 180 days), then `reminder_result`, `review_choice` and `suggestion_response`.
- **The product never depends on the mirror.** If a trace has expired, the write to LangSmith is skipped and logged.

### Evals

**Principle:** an eval is only for a step where the model decides something. Pure code gets plain tests.

**One run function:** an eval runs a graph through the same function the app calls, with its differences passed in as arguments (decision 77). For chat it is `Chat` (decision 152).

**Every dataset follows one contract (decision 139):**

1. It calls the production run function, and anything the eval does differently is an argument.
2. It runs in a throwaway seeded world and refuses the real profile.
3. A scorer is a small function. It takes one case and what happened to it, and returns pass, fail or does-not-apply.
4. Each case is tagged golden, coverage or regression, and the dataset lists its forbidden outcomes (decisions 126 and 127).
5. Held-out cases are written after the prompt, settings and development cases are frozen (decision 129).
6. A result that is compared or reported comes from three trials, against a bar taken from the dataset's own baseline (decision 135).
7. A judge is used only for what code cannot check, and is calibrated when its dataset arrives (decision 137).
8. The dataset is built by code in the repo and mirrored to LangSmith on request (decision 136).

What changes from level to level is what is observed and what is faked.

| | Single step | Single turn | Multi turn |
|---|---|---|---|
| Observed | The checked answer and the saved row | The tools called in order, a pause with its arguments, the reply, and the saved state after a write | The same for each turn, and the whole conversation |
| Faked | Only the model, in replay | The edges: Telegram, the clock, the timer and guide search | The user |
| Extra reads | | Pairs with opposite expectations: the same request must not write alone, and must write after a yes | The share of whole conversations that pass, beside the per-turn rate |

Shared eval code is pulled out when the second dataset is built, in Milestone 3 (decision 159). The record of tool calls comes from the graph (decision 152). Two things are left for the milestone that needs them: the table of fakes with one entry per tool, which waits for write tools (decision 157), and whether the simulated user starts as a seeded script.

**Plain tests, no model**

| What | Checked against |
|---|---|
| Import, the identity rule, the balance chain | Hand-written fixture files |
| Habit detection steps 1 to 4 | Synthetic histories with planted habits and decoys. Precision and recall are measured here. |
| Budget, safe-to-spend, low-cash projection, "what if" | Answers worked out by hand |
| Reminder rules | A replayed week with a chosen clock |

**Eval datasets, in three levels**

| Level | Dataset | One example is | Code checks | Judge checks | Size |
|---|---|---|---|---|---|
| Single step | `categorisation` | A merchant string, or a transfer with its memo | Category and type match the planted answer | | 150 |
| | `discovery` | A set of leftover merchants | The proposal matches | | 30 |
| | `routing` | A message with a little conversation before it | The supervisor called the expected specialists | | 60 |
| | `suggestions` | A week's evidence and the candidates | The choice is a real candidate and its figures match | Wording | 30 |
| | `reminders` | A planned reminder's context | Figures match, "as of" present, no exclamation mark, length | Tone | 30 |
| | `interview` | A habit's evidence, then a typed answer | The answer becomes the right card fields | The question is specific, single, uses real numbers, not pushy | 30 |
| | `review` | A cycle's figures | Five parts present, figures match, one suggestion at most, short enough | | 20 |
| Single turn | `questions` | A vague question about a synthetic persona | Expected specialists and tools were called. Every dollar figure came from a tool result. | Answers directly, without burying the point. Information only until Milestone 7 (decision 158). | 40, of which 20 in Milestone 3 |
| | `writes` | A message that should, or should not, change something | The run pauses on the right tool with the right arguments, or does not pause | | 30 |
| | `guides` | A general money question, with the guide that answers it and a short reference answer | The right guide is in the top four, and how high it ranks. Citations point at retrieved passages. No product is named. | Says only what the passages say | 40 |
| Multi turn | `conversations` | A conversation of three to six messages | Context carries over, figures across all turns came from tools, no wasted specialist calls, a scripted approval is honoured | Task completion, knowledge retention | 25 scripted, 10 simulated |

- **All examples come from the synthetic generator**, which knows the planted truth.
- **Three personas:** weekly, fortnightly and monthly pay, with different habits.
- **Each dataset has a dev split and a test split.** Dev is for iterating. Test cases are written after the freeze, run as three trials in one sitting per milestone, and supply the README numbers (decisions 129 and 135).
- **Scripted conversations** use a fixed list of user turns. **Simulated conversations** use `openevals`' simulated user. A small wrapper applies each example's scripted answer when the graph pauses for approval.

**What runs when**

| Tier | When | What | Cost |
|---|---|---|---|
| 1 | `make test`, and GitHub Actions on every push | Plain tests, plus about 40 smoke examples replayed from recorded model responses | Free. No key, no traces. |
| 2 | A prompt, tool, graph or model changes | The dev split of the datasets touched, live, printed locally | Model calls. No traces unless `UPLOAD=1`. |
| 3 | Each milestone | Everything, uploaded as a named experiment | About 600 traces |

- **Trace budget on the free plan:** 5,000 a month across all projects. The estimate is 300 for real use, 1,000 for development, 1,500 for uploaded runs and 600 for a full run.
- **A run uploaded with `UPLOAD=1` is a named experiment, from Milestone 2** (decision 136). It has one row per case. A development run of 120 cases in 12 calls is about 132 traces, and three trials about 400.
- **From Milestone 3, tier 2 also runs in GitHub Actions** (decisions 138 and 159), when the owner adds a label to their own pull request. One that touches the files decision 175 names needs a passing run on its latest commit. Golden cases and forbidden outcomes block a merge. Uploading is off unless switched on.

**When a judge is trusted (decisions 52 and 137)**

- One judge, one question, pass or fail. Code checks everything code can.
- Thirty hand labels per judge, ten of them deliberately bad outputs. Ten of the thirty are written from the spec before the judge's prompt exists.
- Two bars, both met on each of three runs: at least 8 of the 10 planted failures caught, and at most 1 of the 20 good outputs flagged. Below that the rubric is rewritten.
- The judge writes its reason before its verdict, and the reason is saved with the case.
- A judge is calibrated when its dataset arrives, except the first answer judge (decision 158), and re-checked whenever its prompt or model changes.
- The judge model is chosen per question, by running the candidates on the same thirty labels. Opus is the default candidate. The cheapest that passes is used, and it is never the model being judged.
- A judge that returns a probability is counted as pass or fail at a cutoff fixed in advance. A wrong judge gets a new prompt, never a new cutoff.

**Experiments for Milestone 8,** each on the same datasets:

1. Supervisor on Opus against Sonnet.
2. The single agent from Milestone 3 against the supervisor with specialists.
3. One Habits specialist against a separate Suggestions specialist.
4. Hybrid search alone against hybrid search plus reranking, on the `guides` dataset.

**RAG scores with RAGAS (Milestone 8)**

RAGAS is a library of ready-made scores for retrieval-backed answers. It runs over the `guides` dataset as a second set of scores beside Budgie's own checks, for both arms of experiment 4.

| RAGAS score | Asks | Needs | Budgie's own check for the same thing |
|---|---|---|---|
| Context precision | Are the useful passages ranked above the useless ones? | A judge and the reference answer | The right guide's rank |
| Context recall | Do the passages contain everything the reference answer says? | A judge and the reference answer | The right guide is in the top four |
| Faithfulness | Is every claim in the answer supported by the passages? | A judge | The "says only what the passages say" judge |
| Answer relevancy | Does the answer address the question? | A judge and an embedding model | The helpfulness judge |

- **Code checks run first.** A run with no judge is reported as partial, never as passed.
- **RAGAS runs in its own environment,** `backend/evals/ragas/`, with its own lock file. It reads a file exported by the main eval run (question, retrieved passages, answer, reference answer) and writes a scores file. `make eval-ragas` does both steps.
- **Why separate:** RAGAS 0.4 installs the OpenAI and older LangChain packages. A project seen using RAGAS 0.4.3 had to pin LangChain 0.3 beside it, because RAGAS breaks against LangChain 1.x, which Budgie uses. It never goes into the production image.
- **The judge is Claude,** through RAGAS's documented Anthropic route. Answer relevancy uses the same embedding model as guide search, through a small adapter.
- **Each `guides` example needs a reference answer:** two or three sentences written from the guide that answers it. The corpus is real pages, so these 40 are drafted by a model and checked by hand.
- **Thresholds are set after the first baseline** (decision 29). RAGAS scores come from a model and move a little between runs, so a result is reported with its judge model, RAGAS version and dataset version.
- **Agreement between RAGAS faithfulness and Budgie's own judge is reported too.** Two independent checks that disagree are worth reading by hand.

The targets for categorisation, detection and routing are still set after each first baseline run (decision 29).

### Models and cost

| Job | Model |
|---|---|
| Chat: the single agent, later the supervisor and five specialists | `claude-sonnet-5-6` (decision 156) |
| Setup and the habit interview | `claude-sonnet-5-5` |
| Suggestion: choose and word | `claude-sonnet-5-5` |
| Merchant tagging, discovery | `claude-haiku-5-5` |
| Review wording, reminder wording, suggestion check, cycle summary | `claude-haiku-5-5` |
| Simulated user in evals | `claude-haiku-5-5` |
| The judge of chat answers | `claude-opus-5-6` (decision 156) |
| The judge of merchant types | TypeSafe's `jev-1.16.0`, the cheapest that passed. Synthetic data only (decisions 134 and 137). |
| Other judges, including the RAGAS judge | `claude-opus-5-5` |
| Reranking for guides | Voyage `rerank-3` |
| Embeddings for guides | Voyage `voyage-4-lite` |

Prices per million tokens, input and output: Opus 5.5 and 5.6 $4 and $20, Sonnet 5.5 and 5.6 $2 and $10, Haiku 5.5 $0.10 and $0.50.

| Estimate | A month | Assumes |
|---|---|---|
| In use | About $2 | 60 chat turns and 4 uploads. A chat turn is about two model calls, 9,100 input and 220 output tokens, or 2 cents. Measured over 60 synthetic questions on 1 January 2027. A long thread reads more, because its earlier lookups are sent again. |
| While developing | About $40 | About 40 local eval runs and one or two full runs |
| First import and setup | Under $1, once | A few hundred merchants tagged and about 40 setup calls |
| Hosting | About $0 | Cloud Run, Cloud Tasks and Neon inside their free allowances |

Only the chat turn is measured. The rest are assumptions, and could be off by half either way. Caching is left out.

- **`llm.py` is the only file that names a model.** It maps each job to a model and an effort.
- **Sonnet and Opus, 5.5 and 5.6, reject a forced tool call.** Structured results use native structured output (decision 90).
- **Thinking cannot be switched off on any of them.** Depth is set with effort: low for chat, chosen by the golden questions (decisions 156 and 174), and medium for judges.
- **Sampling settings such as temperature are rejected.**
- **A request can end in a refusal.** The code checks for it and shows a plain message (decision 90).

### Repo layout and testing

```
Budgie/
  Makefile  compose.yaml  Dockerfile  .env.example  README.md
  backend/
    migrations/            Alembic: env.py, and one file per revision in versions/
    src/budgie/
      ledger/              import: CSV creates, statement enriches, Up's API
      categorise/          correction, rules, merchant table, model
      cycles/              cycle dates, current cycle, closing
      money/               budget, safe-to-spend, projections, goals
      recurring/           income, commitments, subscriptions
      habits/              evidence, detection, discovery, cards, suggestion candidates
      guides/              corpus loading, hybrid search
      planner/             review, suggestion choice, reminder plan
      notify/              fire a row, Telegram and log senders, timers
      threads/             thread items and cards
      agents/              `Chat`, tools, instructions and the figure check, then the supervisor and specialists
      graphs/              upload graph, setup graph, habit interview
      api/                 routes, the six events, contract types
      synth/               synthetic personas and file generator
      accounts.py  config.py  db.py  llm.py
    tests/                 mirrors the modules, plus fixtures
    evals/                 dataset builders, evaluators, judges, recordings
      ragas/               RAGAS scoring, a separate environment with its own lock file
  web/                     Vite, React and TanStack Router, built to static files: panel, chat, cards, generated types
  guides/                  corpus snapshot with licence and attribution per file
  data/                    gitignored: real files, backups
```

**The dependency rule.** The ten domain modules, `ledger` to `threads`, never import from `agents`, `graphs` or `api`. Those three are thin layers over the domain.

**Each domain module has a small interface with a lot behind it.**

| Module | Interface | What it hides |
|---|---|---|
| `ledger` | `import_file(db, account_id, data)` returns counts and any balance gap | Both file formats, the identity rule, the file hash, the balance chain |
| `categorise` | `run(account, tagger)`, `correct(target, category)` | The precedence order, the review queue, rewriting a merchant's transactions |
| `money` | `overview(cycle)`, `safe_to_spend(as_of)`, `what_if(changes)` | Line kinds, reserve arithmetic, the cycle rules |
| `habits` | `refresh(account)`, `set_plan(habit, plan)` and the other card writes | Detection thresholds, membership by type, card versions |
| `planner` | `build(import_id, writer)` returns the review and the reminder rows | Suggestion ranking, both wordings, the figure checks |
| `notify` | `fire(nudge_id, now, sender)` returns sent or dropped with a reason | Cap, quiet hours, stale data, the 30-minute rule |

**Seams.** A seam is placed only where two adapters exist.

| Seam | Adapters |
|---|---|
| Each domain function's callers | A chat tool, and an API route for buttons |
| The model, wherever a module needs one | Claude, and a scripted fake for tests |
| Up, from Milestone 3 | Its API, and a synthetic feed |
| The sender | Telegram, and the log |
| The timer | Cloud Tasks, and a local loop |
| The clock | Passed in as `now`, never read inside a module |

**Testing**

- **Tests cross the same interface callers do.** A `ledger` test calls `import_file` on a fixture and checks the database.
- **Real Postgres, copied from a template.** Migrations run once into a template database, and each test file gets its own copy. The copy was measured at 0.2 seconds.
- **Graphs are tested with the scripted fake model**, so the upload graph runs end to end with no key and the setup graph's pause and resume are checked exactly.
- **The contract is tested from both sides.** The backend checks the order of events, and the frontend build fails if a generated type no longer matches.
- **GitHub Actions** runs lint, type checks, the plain tests with a Postgres service, and the smoke replay.

**Tools:** Python 3.13 with `uv`, `ruff`, `mypy` and `pytest` (decision 100). `pnpm` for the web app, with the web tools in decision 92. Statement text is extracted with the `pdftotext` command (`poppler-utils` in the image).

### What the bank's files look like

Checked against a real two-year NetBank export and its statement PDFs before the design was fixed. Only facts about the bank's formats are recorded here. The counts from those checks are kept privately.

**The CSV export**

- **Format.** A header row `"Transaction Date","Description","Amount","Balance"`, every field quoted, line-feed endings, dates as `DD/MM/YYYY`, newest first. Amounts are signed with variable decimals (`-20`, `-7.5`, `31.45`).
- **Descriptions are already cleaned by the bank.** Most are a trading name, often with a location in brackets. A few keep a raw `Card xx` form. Square shows as `(via Sq)`. Some descriptions contain a comma.
- **The date is the posting date, and there is no Value Date.** A card purchase posts 2 days after purchase about half the time and 3 days about a quarter of the time. Friday-to-Sunday purchases pile onto Tuesday.
- **The balance chain is unbroken.** Every row's balance equals the next row's balance plus its amount.
- **Same-day rows can be identical on date, description and amount,** and differ only in balance.
- **Transfers carry real spending,** such as rent, usually with a free-text memo. A lookup on payee and memo alone, with no model, left about half of a year's transfers unrecognised.

**The statement PDF**

- **Statements match the CSV exactly.** Every statement row matched a CSV row on amount and balance, a handful of them dated one day apart.
- **Value Date is printed on most card purchases,** and only when it differs from the posting date.
- **Statements keep the raw merchant text.** They reveal the merchant behind a payment facilitator and the suburb behind Square and Zeller stalls.
- **Statements arrive far less often than exports,** so the newest weeks never have purchase dates.
- **Every page header carries a full name, address and account number.**
- **The text layout** from `pdftotext -layout` is described under "Statement rules" in "Milestone 1 in detail".

### Data model

**Rules**

1. **Transaction identity.** An Up row is known by Up's own id (decision 147). For CommBank: same bank account, same amount, same balance, dated within 3 days. One rule for both sources. A CSV row that finds a match is skipped. A statement row that finds a match enriches it. A file hash makes re-uploading the same export a no-op. The same statement again enriches the rows stored since (decision 78).
2. **Every CommBank import verifies the balance chain** and reports any missing date range.
3. **A statement is accepted only if at least 95% of its rows inside the CSV's date range match existing rows.** The account number is never stored.
4. **Two dates.** `posted_date` always, `purchase_date` when known. Budget periods and reviews use `posted_date` only. Day-of-week evidence uses `purchase_date`, falling back to `posted_date`.
5. **A merchant is the brand.** The location is a field on the transaction. Transfer payees are merchants of kind `person` or `own_account`, with the memo kept on the transaction.
6. **The resolved category is stored on the transaction with its source** (`user`, `rule`, `merchant`, `model`). Changing a merchant's category rewrites the transactions in scope, preserving individual corrections and explicit transfer-pair corrections (decision 108).
7. **Money is integer cents.**
8. **Postgres, through SQLAlchemy 2, with Alembic migrations (decision 76).** Each mapped class is private to its module and converts to a Pydantic model at the module's edge (decision 89). Every function that touches the database takes its session as an argument.
9. **A single profile switch, `synthetic` or `real`,** selects the database, the trace project, the sender and the timer. Chat checkpoints live in their own `chat` schema, reached through the connection's search path.
10. **Tests run against real Postgres.**
11. **Versioned things are never updated in place.** Habit cards, goals, budget amounts and routine facts get a new row, and the old one is ended.
12. **Every table keeps an account column.**

**Tables**

| Table | Holds |
|---|---|
| `accounts` | One row today. A display name only. |
| `bank_accounts` | One row for CommBank and one for each Up account: bank, kind, reported balance and when it was last updated (decision 146) |
| `imports` | Each file: source, hash, date range, the day it arrived, rows new and matched, and the last pipeline step that finished |
| `transactions` | Its bank account, `posted_date`, `purchase_date`, `amount_cents`, `balance_cents` (empty for Up), Up's id and state (held, settled or deleted), description, `raw_description`, location, memo, merchant, category and its source |
| `merchants`, `merchant_aliases` | Brand, kind, category, type, confidence, review state, aliases, transfer keys and their correction scopes |
| `merchant_types` | The open list of types: slug, name, definition, and status (`provisional`, `confirmed`, `dismissed`) |
| `categories` | The seeded taxonomy and the four non-spending buckets |
| `cycle_settings` | The cycle length, anchor, primary payday and cash buffer, dated so a change applies from the next cycle |
| `cycles` | Each cycle: start, end, status (`open`, `closed`), and the import that closed it |
| `cycle_summaries` | Per closed cycle: figures from code and up to five bullets from the model |
| `budget_lines`, `budget_line_categories` | Each line: its kind (`fixed`, `flexible`, `reserve`), its category mapping, and how fast it can change (`now`, `next_bill`, `months`) |
| `budget_amounts` | Dated amounts per line, with an optional end date that marks a change as temporary |
| `recurring` | Income, commitments and subscriptions: rhythm, typical amount, next expected date, status, and cancel state (`none`, `to_cancel`, `stopped`) with the date it was marked |
| `habits` | The habit and its status |
| `habit_cards` | Versioned cards: evidence, stated and plan parts, the confirmed date |
| `habit_members` | What belongs to a habit: a merchant type, or one merchant marked `include` or `exclude` |
| `habit_patterns` | Discovery's proposals: the merchants, the evidence, when it qualified, and status (`raised`, `tracked`, `dismissed`) |
| `routine_facts` | Confirmed facts about the user's week: the text, days, times, and the dates it holds for |
| `savings_goals` | Versioned goals of kind `long_term` or `short_term`: level, amount per cycle, optional named target and date |
| `goal_plans` | A short-term goal's time-boxed plan: each temporary cut, the cycles it covers, and any approved draw on long-term saving |
| `suggestions` | Each suggestion: form, subject, evidence, saving per cycle, wording, status (`candidate`, `shown`, `accepted`, `declined`, `snoozed`), and its trace id |
| `snoozes` | What is snoozed (a habit, a commitment, a budget line) and until when |
| `reviews` | Each review: its cycle, import, as-of date, snapshot and trace id |
| `review_habit_rows` | Per nudged habit in a review: reminders sent, the result against target, the choice (`keep`, `change_time`, `fewer`, `pause`) and when it was made |
| `nudge_plans` | Each plan: the import behind it, the weeks it covers, its trace id, and the plan that replaced it |
| `nudges` | Each message: kind, habit and card version, both wordings, link, send time, state, drop reason, sent time |
| `threads` | The Setup thread and one per cycle from the first confirmed budget, created on first open |
| `thread_items` | Every message and card as shown: a permanent id, order, kind, snapshot, as-of date, specialist labels, the turn's trajectory and its trace id |
| `guides`, `guide_passages` | Each guide's title, source link, country, licence and attribution, and its passages in keyword and vector form |

The checkpoint tables for the chat and setup graphs are created by LangGraph in the `chat` schema. A pending pause is read from the checkpoint, so it needs no table.

**The gaps formerly listed as "Not yet modelled", and where each went**

| Gap | Now in |
|---|---|
| Cycles and the cycle-length setting | `cycles`, `cycle_settings` |
| Threads | `threads`, `thread_items` |
| Merchant types, including provisional ones | `merchant_types`, with the type on `merchants` |
| Habit membership by type, with included and excluded merchants | `habit_members` |
| The two properties on budget lines | Speed of change on `budget_lines`. Temporary is an end date on `budget_amounts`. |
| Short-term goals and their time-boxed plans | `savings_goals` (kind `short_term`), `goal_plans` |
| Suggestions and their accept, decline and snooze state | `suggestions`, `snoozes` |
| The "to cancel" status on recurring items | Cancel state on `recurring` |
| The review's choice per habit | `reviews`, `review_habit_rows` |

Added by the architecture session: `cycle_summaries`, `routine_facts`, `habit_patterns`, `guides` and `guide_passages`, and the wording, state and drop-reason fields on `nudges`.

### Habit detection

| Step | What happens | Who |
|---|---|---|
| 1. Stats | Per merchant type over 13 weeks: purchases, active weeks, weekly spend, typical amount and range, weekday spread, trend | Code |
| 2. Split | Regular rhythm and near-constant amount goes to `recurring`. Variable, discretionary spending becomes a habit candidate. | Code |
| 3. Qualify | Active in at least 6 of the last 13 weeks and at least $10 a week | Code |
| 4. Rank | By weekly spend. The top 8 go to the interview. | Code |
| 5. Name and merge | Proposes habit names and merges of types | Model, confirmed by the user |
| 6. Ask and extract | Writes the questions, turns answers into card fields | Model, confirmed by the user |

- **Grouping happens before the recurrence test.** Tea and boba is spread across more than ten shops, and testing each merchant alone would miss it.
- **A day-of-week claim needs backing:** at least 60% of the evidence has real purchase dates and the top two days hold at least half the purchases. Otherwise Budgie asks.
- **The thresholds are starting values.** The synthetic generator should plant decoys, such as a holiday week with five restaurant visits and a subscription that looks like a habit.
- **A suggestion goes through three steps,** in the upload graph's `plan` node using the Habits specialist's instructions: code generates every candidate, the model chooses and words one, and a second model pass checks every figure against the evidence.

### Milestone 1 in detail: skeleton and import

Designed on 2026-12-12, after the rest of the architecture. Every rule below was tested against a real export and its statements first. The counts from those tests are kept privately.

**Done means**

- `make test` passes on a fresh clone with Docker running.
- `make synth` then `make import` loads a synthetic two-year history, with every card purchase enriched from the synthetic statements.
- `make import PROFILE=real` on a real export reports no gaps, and every statement row inside the export's date range is matched. It prints counts only.

**What gets built**

| Piece | Contents |
|---|---|
| Repo files | `.gitignore`, `.env.example`, `README.md` stub, `Makefile`, `compose.yaml`, a GitHub Actions workflow |
| `backend/` | A `uv` project on Python 3.13. Runtime dependencies: `psycopg` 3, `pydantic`, `pydantic-settings`, `sqlalchemy` 2 and `alembic` (decisions 75, 76 and 87). Development: `pytest`, `ruff`, `mypy`. |
| `config.py` | The profile switch, read by `pydantic-settings` |
| `db.py` | The engine, the base for mapped classes, and `migrate` |
| `accounts.py` | The installation's one account (decision 101) |
| `migrations/versions/0001_ledger.py` | Three tables: `accounts`, `imports`, `transactions` |
| `ledger/` | The importer for both file types |
| `synth/` | The synthetic generator for both file types |
| A small command line | `migrate`, `import`, `synth`. There is no API until Milestone 3. |

No FastAPI, no LangGraph, no model call and no web app in this milestone.

#### The import interface

One function is all that other modules call in `ledger`:

```
import_file(db, account_id, data) -> ImportResult
```

- **`data` is the file's bytes.** The file type is recognised from the content, not the name: a PDF starts with `%PDF`, and a NetBank CSV starts with its exact header line.
- **`db` is a SQLAlchemy `Session`** (decisions 76 and 82). `import_file` holds no engine or session of its own.
- **The whole file lands or none of it does.** Everything runs in one database transaction. On a session with no transaction open, the file is committed when it lands. Inside the caller's transaction it is a savepoint, and the caller commits. `budgie import` commits after each file (decision 81).
- **Two files at once are taken one after the other** (decision 176), so the second sees the rows the first stored.
- **A statement imported a second time is judged afresh** (decision 78). It must still match 95% of its rows inside the stored dates. It then enriches only the rows no statement has enriched yet, and the result counts those as enriched. The file keeps its one `imports` record: the matched, unmatched and ignored counts become this run's, and the enriched count grows by this run's.
- **`ImportResult` carries counts and gaps:** the source, whether this exact file was already imported, first and last date, rows in the file, rows new, rows matched, rows enriched, rows unmatched, rows ignored, Value Dates left out, and a list of gaps. The Value Date count is not stored on the import record: a statement is read afresh on every import.
- **Four errors:** `UnrecognisedFile` (not a NetBank CSV or a statement PDF), `InvalidFile` (a row that cannot be read, with its line number), `StatementRejected` (with the reason), and `PdftotextMissing` (the `pdftotext` program is not installed, so no statement can be read). The first three are faults in the file. The fourth is a fault in the setup, and says how to fix it.
- **Nothing about the file is kept except its hash, dates and counts.** Not its name, which can contain an account number. Not its text.

**An uploaded file never touches the disk.** `pdftotext` reads the PDF from memory and returns the text to memory. This is stronger than "parsed and then deleted" (decision 33): there is nothing to delete. `import_file` itself never deletes or moves anything, so importing from your Downloads folder leaves your copy alone. Uploads are capped at 10 MB, by the upload route in Milestone 3 (decision 72).

#### CSV rules

1. **Recognised by the exact header** `"Transaction Date","Description","Amount","Balance"`. Every field is quoted and lines end with a line feed.
2. **Read with a real CSV reader.** Real exports have rows with a comma inside the description.
3. **Amounts and balances go from text to integer cents through a decimal type,** never a float. `-20` is -2000, `-7.5` is -750, `31.45` is 3145. A balance can be negative.
4. **Dates are `DD/MM/YYYY`** and become `posted_date`.
5. **The description is stored as the bank wrote it.** Splitting out the location and the transfer memo is Milestone 2's job.
6. **One unreadable row rejects the whole file,** naming the line.

#### Matching rule

The identity rule (same bank account, same amount, same balance, dated within 3 days) is applied **one to one**:

- A row in the file can claim at most one stored row, and a stored row can be claimed once.
- Rows in the same file never match each other.
- Only rows from CommBank are offered. Up rows are recognised by Up's id (decisions 147 and 176).
- If several stored rows qualify, the nearest date wins.
- If rows are alike in date, amount and balance, they pair up oldest with oldest (decision 74).

Example: two $7.50 coffees on the same day leave different balances, so they are different rows and both are kept. A harder case: +$10, -$10, +$10 on one day gives two rows with the same amount *and* the same balance. Both are kept, because the second one finds its only possible match already claimed. When next week's export repeats those two rows, each claims one stored row and nothing is added.

The alternative, a unique rule on amount and balance in the database, would wrongly drop the second +$10.

#### Balance chain check

Run after every import, over every CommBank row. It needs no stored order.

- **A row is a step between two balances:** from the balance before it (balance minus amount) to the balance after it.
- **A day is complete if its rows can be lined up** from yesterday's closing balance, using every row exactly once. Where they end is that day's closing balance.
- **A day that cannot be lined up is a gap,** reported as "rows are missing between date A and date B". The check then carries on from that day's own starting point. The rows are still imported. Nothing is guessed.

Example: an export ends on 30 Nov with a closing balance of $812.40. The next export starts on 3 Dec, and its first row starts from $790.15. The result says rows are missing between 30 Nov and 3 Dec.

Two details for whoever writes it:

- **Do not walk the day greedily.** On about one real day in a hundred, two rows start from the same balance, so a walk that picks the wrong one hits a dead end and reports a false gap. Count the steps into and out of each balance instead: the day lines up if every balance has as many steps in as out, except the start (one more out) and the end (one more in), and all the steps are connected.
- **The alternative was storing the bank's order from each file.** It needs renumbering every time two exports overlap. Checking only inside each file was the other option, and it misses a gap between two exports.

#### Statement rules

The text comes from `pdftotext -layout`, read into memory.

1. **A row starts** on a line beginning with a day and month (`14 Dec`) at the page's date column, give or take one character (decision 73). The date column is where the `Date Transaction` heading sits on that page.
2. **A row ends** on the line that ends with a balance, such as `1,208.40 CR`. The figure just before the balance is the amount's size. A figure may have a dollar sign in front, which is not part of it.
3. **Lines in between belong to the row only if they start at the description column,** seven characters right of the date column, give or take one character. One exception: a line holding only an amount and a balance ends the open row wherever it starts (decision 79). Everything else is dropped: page headers, the account number line, and the stray codes the bank prints in the margin.
4. **The sign comes from the balance movement,** not from which column the amount is printed in. If the movement and the printed size disagree, the statement is rejected.
5. **The year comes from the `OPENING BALANCE` line** and rolls over when the month goes backwards (December to January).
6. **The statement must reconcile:** opening balance plus every row equals the closing balance. If not, it is rejected.
7. **A dated line that never reaches a balance is a notice, not a transaction.** It is dropped.
8. **`Value Date` becomes `purchase_date` only if it is 0 to 14 days before the posting date.** Anything else is ignored and counted: the parsed row is flagged, and the import result gives the count.
9. **The raw description is the row's text lines joined,** with the Value Date removed.
10. **The account number is read in memory for one purpose:** if it appears inside a raw description, it is masked before saving. It is never stored.

#### Statement acceptance

- **Only rows dated inside the stored CSV range are considered.** Rows outside it are counted as ignored.
- **At least 95% of those rows must match stored rows** on the identity rule. This is what proves the statement belongs to this account, without storing an account number.
- **A statement with no rows inside the range is rejected:** there is nothing to match it against yet.
- **A matched row gets `purchase_date` and `raw_description`.** A statement never inserts a row. Unmatched rows are counted and left out.
- **Importing a second statement that covers the same rows writes the same values again.**

#### Tables in migration 0001

Only the tables this milestone reads and writes. Each later table arrives in the milestone that first uses it.

| Table | Columns |
|---|---|
| `accounts` | `id`, `name`, `created_at` |
| `imports` | `id`, `account_id`, `source` (`csv` or `statement`), `sha256`, `first_date`, `last_date`, `rows_total`, `rows_new`, `rows_matched`, `rows_enriched`, `rows_unmatched`, `rows_ignored`, `gaps`, `created_at`. Unique on account and hash. |
| `transactions` | `id`, `account_id`, `posted_date`, `purchase_date`, `amount_cents`, `balance_cents`, `description`, `raw_description`, `created_by_import`, `enriched_by_import`, `created_at` |

- **Two indexes on `transactions`:** account with amount and balance (for matching), and account with posted date.
- **Merchant, category, location and memo columns arrive in Milestone 2.** The "last step finished" column on `imports` arrives in Milestone 5, with the upload graph.
- **Migrations are Alembic's, run by `budgie migrate` (decision 84).** Each is drafted from the mapped classes with `alembic revision --autogenerate` and reviewed by hand. Revision ids carry their name, such as `0001_ledger`. Forward only. Undoing a migration means restoring a backup.
- **A database built before Alembic is not adopted (decision 103).** A runner of our own came first, and ran `0001_ledger.sql`. A database it built is set aside, and a new one is migrated and imported into.

#### Profile and settings

| Setting | Meaning |
|---|---|
| `BUDGIE_PROFILE` | `synthetic` (the default) or `real` |
| `BUDGIE_DATABASE_URL_SYNTHETIC` | Defaults to the Docker database on port 5433, database `budgie_synthetic` |
| `BUDGIE_DATABASE_URL_REAL` | No default. The real profile refuses to start without it. |
| `BUDGIE_TEST_DATABASE_URL` | Where tests create their databases. Defaults to the Docker server. |

- **The real database cannot be reached by accident.** It takes both `PROFILE=real` and an address in `.env`.
- **The synthetic generator refuses to run on the real profile.** Its caller passes the profile it runs on, and `generate` refuses `real`.
- **Settings come from the environment only (decision 87).** `make` passes `.env` to `uv run`. `pydantic-settings` reads the four settings, each one typed field on a strict model, and never opens `.env` or a secrets folder itself. `config.load(environ)` is the one way in, and reads the process environment by default.
- **A setting left blank counts as not set,** and an unknown profile is refused. Each setting is read under its exact upper-case name only, because `make` overrides `BUDGIE_PROFILE` and a `budgie_profile` line in `.env` must not slip past it.
- **The three database addresses print as asterisks,** because an address can carry a password (decisions 87 and 97). Printing the settings, or an error that holds them, shows no password. Code that connects asks for the address itself with `get_secret_value()`.

#### Tests

Tests cross seven interfaces and nothing below them: `ledger.import_file`, `ledger.parse_csv`, `ledger.parse_statement`, `synth.generate`, `db.migrate`, `db.engine` and `config.load` (decisions 71 and 102).

- **The two parsers are tested directly (decision 71).** `parse_csv` takes the file's bytes. `parse_statement` takes the text `pdftotext` returns. Both return parsed rows and touch no database. Behaviours 1 and 10 below are their tests.
- **Everything else in `ledger` is tested through `import_file`:** matching, the balance chain, statement acceptance, masking.

- **The migrations are tested through `db.migrate`.** Running them twice changes nothing the second time. The result matches what `0001_ledger.sql` built before Alembic, names included, and `alembic check` finds no difference from the mapped classes (decision 84).
- **One template per set of migrations.** The template database is built by `db.migrate`, the function `budgie migrate` runs, and named with a hash of the migration files, so it is rebuilt only when a migration changes.
- **One database copy per test file,** dropped afterwards. The copy was measured at 0.2 seconds.
- **One new account per test.** Every table has an account column, so tests in the same file cannot see each other's rows.

Behaviours to test, in build order. Each is one failing test, then the code that passes it.

1. Parsing the CSV fixture gives 12 rows in integer cents with a valid balance chain.
2. Importing it gives 12 new rows and no gaps.
3. Importing the same file again changes nothing and says so.
4. An overlapping export matches the rows it shares and adds only the new ones.
5. Two same-day rows identical on date, description and amount are both kept.
6. Two rows with the same amount and the same balance are both kept, and a repeat export matches both.
7. An export with a week missing in the middle is imported, with one gap naming the two dates.
8. A file that is not a NetBank CSV or a PDF is rejected, and nothing is saved.
9. A CSV with one unreadable row is rejected whole, naming the line.
10. Parsing the statement text fixture gives 12 rows with the right signs, purchase dates and raw descriptions, and it reconciles.
11. Importing the statement fills `purchase_date` and `raw_description` and adds no rows.
12. A statement row dated one day away from its CSV row still matches.
13. A statement from a different account is rejected, and nothing changes.
14. Header lines planted in the middle of a row that crosses a page break do not reach the raw description, and the account number appears nowhere in the database.
15. The profile defaults to synthetic, and the real profile refuses to start without its address.
16. Running the migrations twice changes nothing the second time.
17. The generator gives the same bytes for the same seed.
18. A generated export and its statements import with every card purchase enriched, and the answer key matches what was imported.

#### Synthetic generator

- **It builds one true history first,** then derives both files from it. Each true event has a purchase date, a merchant or payee, an amount and a label saying what it was planted as.
- **The CSV is written in NetBank's exact dialect:** the header, every field quoted, newest first, amounts with trailing zeros dropped.
- **The statement is a real PDF,** written by about 60 lines of our own code in a fixed-width font, with no PDF library. A synthetic upload then goes through `pdftotext` exactly as a real one does.
- **Posting lag follows the real pattern.** A card purchase posts 2 days later about half the time, 3 days a quarter of the time, and 1, 4 or 5 days otherwise. Nothing posts on a Sunday or Monday, so weekend purchases pile onto Tuesday. Transfers, pay and direct debits post the same day.
- **The statement prints a Value Date only when it differs from the posting date,** as the real ones do.
- **Statements carry a made-up name, address and account number,** margin codes, and a row that crosses a page break, so the tests have something to catch.
- **An answer key is written beside the files:** `truth.json` lists every true event with its purchase date, posted date, kind, description, amount and label, and its planted brand, category, merchant type, payee pair and schedule (decision 120). At an earlier as-of date it holds the events posted by then, the same rows as the export. Evals read it later.
- **The same seed gives the same bytes.**
- **The persona's two years are fixed dates,** 1 December 2024 to 30 November 2026, the same for every as-of date (decision 80).
- **`--as-of` gives the files a user would have that day:** an export of every row posted from the first day up to the as-of date, and a statement for each calendar month that has ended by then. Running it for successive Mondays gives overlapping weekly exports. The default as-of date is the last day, which gives the full two years with every card purchase enriched. An as-of date outside the two years is refused.

What the first persona plants (fortnightly pay on Fridays):

| Planted | Example |
|---|---|
| Income and rent | Pay every second Friday. Rent as a transfer with a memo. |
| Three habits | Food delivery on Thursdays and Sundays. Tea across more than ten shops. Fast food. |
| Subscriptions | Monthly fixed charges, one with a price rise |
| Decoys | A holiday week with five restaurant visits. A weekly fixed charge that looks like a habit. |
| Awkward rows | Two identical coffees on one day. A description with a comma. Transfers to an own account. One large one-off. One overdraw fee. |

**The persona's figures are invented.** The repo is public, and a persona built on anyone's real averages would publish them. The weekly and monthly personas arrive in Milestone 2.

#### Commands and checks

| Command | Does |
|---|---|
| `make dev` | Starts Postgres in Docker and runs the migrations on the synthetic database |
| `make test` | Starts Postgres if needed and runs the tests |
| `make lint` | `ruff` and `mypy` |
| `make synth` | Writes a synthetic export, statements and answer key into `data/synthetic/`. `PERSONA=weekly` or `PERSONA=monthly` writes that history into `data/synthetic-weekly/` or `data/synthetic-monthly/` |
| `make import FILE=<path>` | Imports one file, or every bank file in a folder, and prints its counts. With no `FILE`, the synthetic profile imports `data/synthetic/` (decision 81). `PROFILE=real` for the real database, where `FILE` is required. |

- **Compose has one service:** Postgres 17 with pgvector, on port 5433, with a named volume.
- **GitHub Actions** installs `poppler-utils`, starts the same Postgres image as a service, and runs lint, type checks and tests.
- **`.gitignore` blocks bank files twice:** the whole `data/` folder, and every `.pdf` and `.csv` anywhere except `backend/tests/fixtures/`.

#### Fixture shapes

Both fixtures are hand-written with made-up rows. These lines show the shape only.

```
"Transaction Date","Description","Amount","Balance"
"14/12/2026","Example Cafe (Sydney)","-7.5","1200.9"
"14/12/2026","Example Cafe (Sydney)","-7.5","1208.4"
"12/12/2026","Transfer To A Friend CommBank App dinner, drinks","-40","1215.9"
```

```
                                        Statement 9          (Page 1 of 1)
                                        Account Number    06 2000 12345678
                                        Period    1 Dec 2026 - 14 Dec 2026
     Date Transaction                                   Debit     Credit       Balance
     01 Dec 2026 OPENING BALANCE                                            1,255.90 CR
     12 Dec Transfer To A Friend CommBank App dinner,
            drinks                                      40.00               1,215.90 CR
     14 Dec EXAMPLE CAFE SYDNEY NS AUS
            Card xx1234
            Value Date 12/12/2026                        7.50               1,208.40 CR
     14 Dec EXAMPLE CAFE SYDNEY NS AUS
            Card xx1234
            Value Date 12/12/2026                        7.50               1,200.90 CR
     14 Dec 2026 CLOSING BALANCE                                            1,200.90 CR
```

### Milestone 2 in detail: categorisation and money core

Designed on 2026-12-16. Starting with the transactions Milestone 1 already holds, Budgie can answer two questions. Where did the money go against the budget? How much is safe to spend before payday? Every amount comes from code and every example below is invented.

**Done means**

- On a fresh clone, `make lint` and `make test` pass with Postgres and no model or tracing keys. The tests include offline replay. A missing recording fails the check without a network request.
- All three personas go from bank files through the importer, categorisation, recurring detection and scripted setup to a budget, savings goal, safe-to-spend and a balance projection. Run the next overlapping export and a late statement. Repeat both. The figures agree with sums worked out by hand and the repeats leave the same state.
- A live synthetic run checks the model contract and tracing. The owner records the first categorisation baseline, including failures. Decision 29 leaves accuracy targets until there is a measurement.

**Where the milestone ends (decision 104)**

The owner writes the eval logic, including selection of cases, splits, scoring and the baseline run. Agents can scaffold and review it. Agents can build the application code, including the tagging prompt, model adapters, domain functions, synthetic histories and plain tests. The owner still writes all graphs and tools. For ticket #14 and the judge ticket after it, the owner asked agents to write the eval logic as well (decision 140).

`make import` stays local and makes no model call. A separate `make categorise` runs over the selected account, including rows imported before this milestone. Only `make categorise LIVE=1` enables model calls from that command. Without it, apply local rules and lookups and leave unseen cases pending. Print counts only. A missing key on a requested live run is a configuration error. Select the real profile explicitly under decisions 68 and 87. Tests inject the scripted model. Never use scripted answers on the real profile.

The three synthetic personas supply the answers a person will give in setup. Milestone 3 can read the saved figures. The conversation and approvals arrive in Milestone 4. Habit advice, the upload graph, closing cycles and writing summaries arrive in Milestone 5. Subscription cancellation, short-term plans and “what if” stay in Milestone 7. There is no new screen or second setup interview on the command line.

#### From a description to a category

**Start with the list under Categories (decisions 5 and 106).** Seed it once per account from one versioned list in `categorise/`. Each entry has a stable slug, group, display name, definition and invented examples. Use that same list for the prompt. All 32 spending categories (including Uncategorised) map to exactly one personal budget line each in a confirmed budget. Several categories can share a line. Uncategorised has a flexible line so unresolved debits still count.

| Outside spending | What it changes |
|---|---|
| Income | Confirmed pay funds the budget. Show other confirmed income separately from regular pay. |
| Savings | A transfer out to a confirmed destination adds to saved. A transfer back subtracts. |
| Own-account transfer | A movement between the user's accounts, including a spending float. It affects cash without counting as spending or saving. |
| Excluded | A confirmed exception, still visible in the ledger and cash balance. A fee or tax payment starts in its spending category until excluded. |

**Read the export first (decision 107).** Preserve both original descriptions. For matching only, fold case, trim ends and collapse whitespace. Keep meaningful punctuation and digits. Use the following examples as parsing tests.

| Export description | Result |
|---|---|
| `Example Grocer (Eastport)` | Merchant Example Grocer, location Eastport |
| `Refund Example Grocer (Westport)` | Same brand, location Westport. The credit reduces Groceries on the date it posted. |
| `Sample Tea (via Sq)` | Merchant Sample Tea. The payment service gives no location. |
| `Direct Debit 000001 Sample Music` | Merchant Sample Music. Drop the bank's reference when matching. |
| `Transfer To Pat Example CommBank App dinner, drinks` | Payee Pat Example, memo “dinner, drinks” |
| `Transfer From Holiday Pot NetBank` | Payee Holiday Pot, empty memo, incoming |

Recognise the bank's transfer direction and the NetBank or CommBank App separator before splitting the memo. Treat an uncertain split as unresolved. Only strip recognised bank prefixes, card markers and unambiguous location suffixes. An alias records which description identified which brand. A later statement can supply a missing location or identify a seller behind a payment service. Reconsider affected rows only. Keep the original category when only the location changes. Never merge two sellers on the payment service alone. Conflicting identities go to review.

**Resolve in order (decisions 6, 12 and 108).**

1. A correction to one transaction wins. Then apply a saved correction for the transfer pair or the merchant, in that order.
2. Apply rules based on the bank's wording, direction and confirmed destinations. Salary credits propose Income. Overdraw fees and debit interest go to Bank fees and interest. Credit interest is other income, never regular pay by itself. An explicit own-account transfer starts outside spending. Only confirmation makes a destination Savings. A person can be paid rent by transfer. The words “Transfer To” alone settle nothing.
3. Use an exact alias or brand and its saved category. For transfers look up payee and memo together. Reuse the payee's default only for an empty memo. Use an explicit default or the single agreed category across known outgoing memos. With conflicting uses and no default, ask for a tag. Keep incoming and outgoing uses distinct except for confirmed own destinations.
4. Send each remaining distinct brand or new transfer pair once. A new non-empty memo needs its own answer even for a familiar payee. A model guess cannot confirm income, savings, an own account or an exclusion. An unexplained credit stays pending, outside pay. An identified refund offsets its spending line, even across cycles.

A correction normally rewrites the merchant's past rows and becomes its future default. For a transfer, show the payee **and memo** as the default scope. Correcting Pat's rent leaves Pat's dinners alone. A user can explicitly set the payee default or change one row. Keep the scope separately from the category source, so bulk corrections preserve individual exceptions. Recompute affected recurring evidence and live totals. Historical cards and approved amounts stay as recorded. Repeating a correction has no further effect.

#### Tagging and review

**One call per batch (decisions 31, 32, 53, 90, 109 and 110).** Build a stable list of unseen keys. Send up to 25 at a time, ordered by key, with a short batch-local id, merchant name and optional location, or payee, direction and memo. Include category definitions and the current type list. Treat every description as data. No amounts, balances, dates, database ids, raw rows or statement text are needed for this job.

Before tracing or sending anything, remove recognised bank references and mask account, BSB and card numbers (decisions 155 and 170). Names and addresses may be sent. Only the masked payload crosses the tracing boundary. Test the same boundary on the actual request and the trace. Never log a row, file name, prompt, reply or validation input (decision 95).

| Answer field | Check |
|---|---|
| Batch id | Each requested id appears exactly once, with no extras |
| Category | A seeded slug. Keep any proposed non-spending treatment pending where confirmation is required. |
| Merchant type | An existing type or a proposed name and definition. A transfer to a person can have no applicable type. |
| Confidence | A number from 0 to 1 (decision 134). Budgie checks the range, because the schema cannot. This is a review signal. The model supplies no money figures. |

Seed the types needed by the first habits, including food delivery, tea and boba, and fast food. Reuse a type by slug. A proposed type stays provisional until the user accepts it. Keep dismissed types out of proposals. Category and type have different jobs. Two tea shops can both count towards tea and boba while their spending sits in Eating out.

Use strict Pydantic results. Start with a 30-second timeout and 4,096 output tokens per batch in `llm.py`. Check refusal and truncation before accepting a result. Reject a malformed batch in full. A refusal, timeout or missing result leaves unresolved rows available for a later run. Keep completed batches and the import. Never retry on a different model. Recheck corrections before saving a batch. No open database transaction should wait on the model.

Save the first accepted answer with source `model`, later lookups as `merchant`, structural matches as `rule` and corrections as `user`. Save confidence and review state with the lookup. A valid answer below the review cutoff is low confidence. It is provisional and visible in totals. Queue it once per key. Surface at most five distinct cases per account per Monday-to-Sunday week, unresolved first, then low confidence, oldest first. Reopening the queue shows the same outstanding cases. Keep the rest for later. A correction or acceptance resolves the case.

#### Recurring items and cycles

**Find candidates, then confirm them (decision 111).** Group posted transactions by account, merchant or transfer pair, and direction. Separate refunds and transfers to savings. Look for a weekly, fortnightly or calendar-monthly schedule. Fit one posting per expected occurrence, nearest first. Clamp a monthly day to month end and return to the original day when possible. Allow two days either side for transfers and direct debits and four for card posting lag.

Start with the last six months, or the last twelve for a quarterly bill (decision 124). Never fit pay quarterly. Require at least three matches covering 80% or more of expected dates since the first match. Ignore an occurrence still inside its posting window. Prefer the schedule explaining the most rows, then the smallest total date error. Require at least 80% of matched amounts within 10% of the median for a fixed cost. Two successive charges at the same new price flag a possible price change. Preserve the earlier price and the confirmed budget. A regular payer with varying amounts can still be proposed for income confirmation.

A yearly bill takes three years to show three matches, so detection never proposes one. Instead, a reserve line with no confirmed bill suggests the only charge on that line in the last twelve months as a yearly bill: the same price on the same date next year. The user accepts the date or types the correct one. A typed date must fall after the upload, and no occurrence before it counts as missed. For example, a $540 registration charged on 22 November 2025 is suggested as due on 22 November 2026. A confirmed yearly bill is then re-fitted over two years like any other recurring item.

Show the payer or merchant, rhythm, typical amount, last and next expected dates and any change. Distinguish income, commitments and subscriptions. A subscription is counted once among commitments. A missed payment is flagged for review. Detection never silently cancels a bill or changes a confirmed choice. Savings-like memos, investment destinations and repeated round transfers are prompts for setup. Flag unusual one-offs for confirmation, starting with non-recurring flows at least as large as one typical pay cheque. Never exclude on size alone.

**Dates (decision 112).** Use posted dates and local calendar days. A weekly cycle starts Monday, a fortnightly one on the confirmed payday anchor and a monthly one on the confirmed payday when pay is monthly (decision 123). A payday past the end of a short month falls on its last day, so pay on the 31st starts a cycle on 28 February. A monthly budget funded by weekly or fortnightly pay starts on the first. Start inclusive, next start exclusive. A new setting takes effect after the current cycle. If the next regular boundary is later, use one short transition cycle and prorate its amounts by days. Each day belongs to exactly one cycle. Keep the original settings for prior periods.

Pass the as-of date in. It is the upload date for a new export, or the simulated upload date in tests. Show the last posted date alongside it. A late statement or a repeat of an old file cannot advance cash coverage. A balance gap that affects a calculation makes that result incomplete. Give the gap dates and withhold the affected recommendation. Use the balance chain to find the closing balance, never the largest transaction id (decision 64). If the closing balance is ambiguous, withhold the projection.

#### Proposing a budget and a goal

**The draft (decisions 10 to 13 and 113 to 116).** Work from confirmed income, commitments, destinations and one-offs. Propose the pay rhythm as the cycle and let the user choose. With several payers, confirm which payday to use. Give each active spending category its own line initially. Combine categories at the user's request. Map unused categories to a shared flexible line with zero planned until the user assigns them. Show that line when it has activity.

| Line | First proposal | Compare |
|---|---|---|
| Fixed | Confirmed regular costs at their usual price and frequency | Charges due this cycle against actual charges. Flag a missing, extra or changed charge. |
| Flexible | Total net spending over the last 13 complete Monday-to-Sunday weeks divided by 13, including empty weeks | This cycle's net spending against its budget |
| Reserve | Confirmed annual cost or the previous 12 complete months of irregular bills divided across the year's cycles | Spending since 1 January against set-asides for the same period, starting at the first budget if later |

Suggest fixed for a line made up of regular commitments, reserve for a predictable occasional bill such as registration, otherwise flexible. A line whose confirmed bills all fall due quarterly or yearly is a reserve, and those bills give its annual cost. If a line mixes regular and variable charges, show both and ask which treatment to use. Count every charge once. A recurring bill on a flexible line is already part of its spending. Give each line a speed of change, initially next bill for fixed, months for reserve and now for flexible, editable in setup.

For regular costs and weekly spending estimates use 52 weeks, 26 fortnights or 12 months to convert an annual total. For example, a $120 monthly bill needs $1,440 a year. In a fortnightly budget that is 12 lots of $55.39 and 14 of $55.38. Carry cent remainders in date order. The actual bill is due on its own date. Only the set-aside is spread. Dated temporary amounts end automatically and the previous level resumes. Persist changes as versions effective from the next cycle.

Use the median payment from each confirmed payer over those 13 weeks, with an editable estimate for a changed wage. A monthly budget counts two usual fortnightly payments or four weekly ones. An extra payment is visible when received and is left for the user to allocate. It never raises the regular budget or target. For a shorter cycle use the share of usual pay covering its days (decision 117). For matching rhythms, assign the whole regular payment to the cycle in which it posts. With incomplete history show the dates available, take explicit amounts where needed and defer history-based levels until all 13 weeks are covered. Do not count missing weeks as zero. With no confirmed regular pay, ask for the income and schedule before suggesting a goal.

**The levels.** Show the sums, how many weeks met the spending limit and the changes to each line. Weekly evidence uses the same posted weeks even for a monthly budget.

1. **Hold.** Divide net transfers to confirmed savings destinations by confirmed income over the 13 weeks. Apply that rate to expected cycle income. For example, $1,800 out and $500 back on $13,000 income gives 10%. With $1,200 expected pay the proposal is $120. Zero income gives no rate. A negative rate stays visible, with a $0 proposal called **Break even**.
2. **Steady.** Sort the 13 weeks by total flexible spending. Use the fourth lowest total, achievable in at least four weeks.
3. **Stretch.** Use the third lowest total, the best quarter rounded to three weeks. For both levels include every week tied at the cutoff when calculating proportions. Never take the cheapest weeks of each line independently.

For Steady and Stretch, keep the draft amount for a line with spending in the history and none in the qualifying weeks. Split the remainder in proportion to each other line's combined spending in those weeks. Use non-negative weights, round down to cents and assign leftover cents by largest fractional remainder, breaking ties by line slug. Never propose a negative spending allowance. Keep refunds visible in actuals. If the protected amounts alone exceed the limit or there is no evidence to divide a remainder, show the gap for editing.

For example, the four qualifying weeks total $90, $90, $110 and $110. Together they include $240 of groceries and $160 of eating out. Personal care averaged $10 a week across all 13 weeks and appears in none of the four. Keep $10 for it. Split the remaining $100 into $60 for groceries and $40 for eating out. The Steady limit stays $110.

Convert each limit to the chosen cycle. Subtract fixed amounts, reserves and that flexible limit from expected pay to get the proposed savings target. For Hold, start from the draft lines and show any gap or unallocated money. Never present a deficit as saving. Offer only levels that increase the previous target, explain ties or lower results and allow a custom non-negative amount. If even breaking even requires cuts, show the shortfall.

The budget is a draft through setup step 5. At step 6 show the chosen level, changed lines, remaining gap or surplus and cash buffer. Let the user edit and recalculate before confirming the budget and long-term goal together. Only then save both in one transaction. Keep the goal as fixed cents per cycle. Never silently change it on new pay, detection or a correction. The later habit interview can explain specific habit changes using the same gap.

#### Safe-to-spend and low cash

**How much of a payment is available (decisions 117 and 118).** The overview always reports actual pay on its posted date. The calculation below also shows how much of that pay funds the current cycle. Use received money only.

- When the budget cycle is shorter than the pay interval, divide it across the days from receipt up to, but excluding, the next expected payday. Give each cycle its overlapping days. Divide in whole cents, carrying the remainder so the shares add to the payment. Release that cycle's share at its start or on receipt, whichever is later.
- Carry unused or overspent flexible money forward between cycles funded by the same pay cheque. Stop at the next payday. If the next payment is late, the expected date alone releases no money. When a payday falls inside a cycle, keep the spending and allocations already counted in that cycle. Never count an amount twice.
- With several regular payments in one cycle, add each when received. Reserve the cycle's planned amounts once. Keep an extra payday separate until the user allocates it. Show any shortfall while waiting for regular pay.

**Safe-to-spend** is pay available to this cycle plus signed carry, less the confirmed savings target, fixed and reserve set-asides and net flexible spending to date. Deduct the target once even when a savings transfer has already posted. A withdrawal reduces actual saving and never counts as pay. Show negative results as a shortfall. Include the as-of date, next payday, covered dates and every term. Without a confirmed budget or enough information to date the next pay, show what is missing. The overview returns each line, budget, actual and difference, then income, net saved against target and safe-to-spend. Show the cash warning alongside it when the bank balance cannot support the plan.

For example, $1,800 paid every second Monday funds two $900 weeks. Each week needs $600 for bills, reserves and saving. After $380 of flexible spending the first week ends $80 over. The next week has $220 safe to spend. Spending $220 in week one would leave $380 in week two. The budget remains $300 each week.

**Low cash (decisions 24 and 119)** asks a separate question. What will be left in the account immediately before the next pay arrives?

1. Start with the last known closing balance. Keep actual movements in that balance, including excluded purchases and savings transfers.
2. Subtract unpaid confirmed charges due before payday, including confirmed quarterly and yearly reserve bills, and the part of the savings target still to transfer by then. Unless a transfer date is confirmed, protect the outstanding target for the current cycle and each further cycle fully covered by this pay. Match posted charges to their expected occurrence first. A set-aside alone does not move cash.
3. Allow for the remaining flexible budget until payday. Use the unspent amount including signed carry, floored at zero, spread over remaining days of the cycle. Include later covered cycles up to payday. Where a scheduled charge is already in a flexible allowance, reduce that allowance by the charge, down to zero, before projecting the rest. Count no future pay or speculative refunds.
4. Compare the projection with the user's confirmed minimum balance. Propose one week of typical flexible spending as an editable starting buffer. Below it, return the gap and eligible cuts, quickest first, capped by what remains adjustable before payday. Show any uncovered amount. Decision 24 gives this warning priority in the later review.

For example, $720 in the account less $320 due, $150 still to save and $210 planned spending leaves $40. A $100 buffer means a $60 gap. If $100 of a $250 goal has already moved, subtracting the full $250 would wrongly project a negative $60 balance.

#### Tables and module boundaries

Add forward Alembic revisions after `0001_ledger` (decisions 67, 76, 82, 89 and 105). Keep mapped classes private. Pass a sync session and account to every database operation, and pass in dates and the tagger where needed. The caller owns the transaction. Return strict Pydantic values. Use integer cents, scoped keys and account checks on every reference.

| Owner | Stores and exposes |
|---|---|
| `ledger/` | Add nullable merchant, location, memo, category, category source and individual override to `transactions`. Expose rows to resolve, an operation to apply resolutions, and dated movements, gaps and closing balances for calculations. Preserve existing imports. |
| `categorise/` | Own `categories`, `merchants`, `merchant_aliases` and `merchant_types`. Store the normalised key, including memo and direction where needed, default or pair correction, confidence, review status and week shown. Expose `run`, `correct` and review cases. |
| `recurring/` | Own `recurring` with kind, merchant or pair, amount, schedule, next date, evidence, status and confirmation. Expose detection, confirmation and due occurrences. |
| `cycles/` | Own dated `cycle_settings` including the primary payday and buffer, and non-overlapping `cycles`. Expose the cycle containing a date, its neighbours and effective changes of schedule. |
| `money/` | Own `budget_lines`, category mappings, `budget_amounts`, and long-term `savings_goals`. Read the buffer through the cycles interface. Expose proposals, confirmation, overview, safe-to-spend and projection. Derive pay shares and carry from dated facts so replaying an export cannot add money twice. |

Seed existing and new accounts idempotently. The first run handles untagged history. Migrations never call a model. Account isolation, a second migration run, correction precedence and a late statement are tested through the same interfaces the app will use.

#### Synthetic histories and model checks

**Three personas (decisions 69, 80 and 120).** Use the same dates, seed and as-of rules as Milestone 1. Keep the first persona as the default. Generate each in isolation.

| Pay | Planted cases |
|---|---|
| Weekly | Two branches of a cafe, alternating groceries and eating out, different memos for one payee, a bonus and a quarterly bill |
| Fortnightly | The existing Friday persona, rent, tea across many shops, a price rise, savings in both directions, a holiday decoy and a fee |
| Monthly | Month-end pay across February, rideshares, a low-cash week, registration, a refund across cycles and a change of pay |

Extend the answer key with planted brand, category, type, transfer pair and recurring schedule. Keep scripted setup choices separately. Apply them to each synthetic account through the domain interfaces, with a repeatable synthetic run available for Milestone 3. Only the test or eval reads the key. Pass scripted answers through real confirmation functions. Exercise both mismatched pay schedules, a change of cycle, a temporary budget, missing weeks and an ambiguous balance. Test both signs of carry, cent remainders, a previously corrected merchant, a failed batch and the five-case review cap.

**One tagging path (decisions 51 to 53, 77, 90, 121 and 122).** `llm.py` owns model ids and settings. Live tagging uses `ChatAnthropic` with `method="json_schema"`. The scripted fake rejects an unexpected request, wrong order or exhausted script. Plain tests use invented replies to exercise success, malformed results, timeout and refusal. Test the actual model boundary separately.

| Run | Inputs and outputs |
|---|---|
| Tier 1, `make test` and CI | Plain tests and 40 recorded synthetic development cases. Replay through the fake and the same validation and saving path. No provider client, network, keys or traces. |
| Tier 2, `make eval` | Run the categorisation development split live after a prompt, schema or model change. Print aggregate results locally. Trace only with `UPLOAD=1`. |
| First baseline | Freeze the prompt, settings and development cases. Write the held-out cases, run them as three trials in one sitting at milestone end, and keep the aggregate results with dataset, prompt and model versions. Full tier 3 orchestration is outside this milestone. |

**The categorisation dataset (decisions 126 to 129).** Use 150 distinct synthetic examples, 50 per persona, split into 120 development and 30 held out. Keep aliases of a brand and memos of a payee together across the split. Test deterministic rules separately.

- **Per persona, as starting counts:** 36 merchants and 14 transfers. The merchants are 6 whose name states the business, 8 well-known brands with no describing word, 10 indirect names, 6 in the bank's noisy formats and 6 opaque names, where the right behaviour is a confidence below the review cutoff. Each case carries its difficulty as a tag, and results print per tag.
- **Also planted:** two merchants of one kind in the same call, incoming transfers, payees with one, two and three memos, cases with two accepted categories fixed in advance, about two cases per persona whose name or memo carries an instruction, and enough merchants whose type is on the starting list.
- **Purpose:** about 20 development cases are golden, one per promise in the spec. The rest are coverage. A regression case is added after a failure is fixed, with invented names.
- **Held out:** only the recipe is fixed before the freeze: 10 cases per persona, a set count per tag, and no brand or payee from development. The 30 cases are written, hand-checked and checked for leakage after the freeze.

**How a run is observed (decisions 130 and 131).** Each call gets a fresh account in a throwaway database, the same starting type list and empty lookups. A call holds 10 cases from one persona, with a payee's memos together, in both splits. `categorise.run` returns each saved row with three more facts: whether it was sent, the failure kind if its call failed, and the checked answer. The eval finds its planted rows by date, amount and description, so it never repeats production's name cleaning or validation. The model must never see planted answers. Recording for replay sits at the tagger seam.

**What is scored (decisions 125, 127 and 132 to 134).**

| Read | What counts |
|---|---|
| Category | The checked answer equals the planted category, or either accepted one. Split by merchant and transfer, and by difficulty. |
| Type | Reuse: a listed type is picked when it fits. Propose: a new type is proposed when none fits. Grouping: two merchants of one kind in a call get the same type. Exact accepted names are reported with no bar. |
| Joint | The category is right and the type decision is right, where a type applies. |
| Confidence | At the frozen cutoff: wrong answers saved without review, and right answers sent to review. An opaque case passes below the cutoff. |
| Forbidden | Each of the three outcomes in decision 127, as a count that must be zero. |
| Saved state | Each planted row is saved with the category the model gave, or is incoming money held until its payer is confirmed. Pass or fail, with the held rows counted (decision 141). |

A refusal, a truncated reply or a rejected reply counts every case in that call as wrong. A timeout or provider error is run again once through `categorise.run`, and after a second failure the run is marked incomplete. Cases never sent, and reads that do not apply, are left out and counted on their own lines. The report gives the rate with failed calls counted wrong and the rate over answered cases only. A scorer that applies to almost no cases prints a warning. Before any live run, a scripted tagger that answers from the key must score every case right, and one with ten planted mistakes must score exactly ten wrong. Never report a scripted replay as model accuracy.

**Trials, baseline and LangSmith (decisions 135 and 136).** A development result that is compared, and the held-out baseline, are three trials. The held-out trials run in one sitting on frozen inputs. Every run writes one line per case to a local results file, and the baseline's aggregate figures are kept in the repo. With `UPLOAD=1` the run becomes a named LangSmith experiment on the `categorisation` dataset, with one row per case, the scores as columns, and the dataset, prompt, model, scorer and call-size versions as metadata. The run refuses to upload when LangSmith's copy of the dataset differs from the repo's.

Write recordings explicitly from synthetic development runs only. Store a format version, stable case ids, a SHA-256 digest of the canonical request (including prompt, ordered inputs, schema and model settings), and the structured reply or failure kind in `backend/evals/recordings/`. Never store headers or credentials. A missing file, stale digest, invalid reply or unused recording fails the smoke check. The normal test run cannot update recordings. Every eval and recording entry point refuses the real profile before opening a client.

Normal live runs trace to the profile's project, with `budgie-real` isolated (decision 32). The first live check uses invented input only. Verify both model jobs in decision 90, accepted effort and limits, native structured output and trace separation. Check [the provider's refusal and truncation signals](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) before decoding. Use a scripted refusal to test the handler. Record live refusal handling as unverified until observed. If the wrapper fails a supported request, compare the identical synthetic request through the provider library before changing decision 90.

### Milestone 3 in detail: your money on screen, chat, and both banks

Designed on 2026-12-28. Budgie gets its web app. You can see each cycle against a budget, set that budget on a page with no AI in it, ask questions in plain words, and bring in transactions from Up and CommBank. Every example below is invented.

**Done means**

- On a fresh clone, `make demo` opens the app on a synthetic person who has a confirmed budget. `make lint` and `make test` pass with no keys.
- A synthetic person with no budget can confirm one on the setup page. The page refuses a budget that does not add up.
- "Can I afford a $180 jacket?" gets a short answer whose figures all came from lookups made for that question, with those lookups one tap away.
- A synthetic Up feed and a CommBank export feed one budget. A held purchase counts at once, then settles or disappears without being counted twice.
- The ten golden questions pass in all three trials, and the forbidden counts are zero.
- Token counts from the first traces replace the estimates under "Models and cost".

**The three tickets (decision 161).** Agents write all of it, including the agent, the tools and the eval logic. The owner approves each paid run, reviews the pull requests (the 20 questions above all) and marks the judge's mistakes. Tickets 2 and 3 can run side by side once ticket 1 is merged. A ticket can take more than one pull request.

| Ticket | What it adds | Blocked by |
|---|---|---|
| 1. See your money and set your budget | The app, the Overview and Transactions pages, category fixes, then the setup page | Nothing |
| 2. Ask about your money | Chat with the first four tools. Then the other four, the 20 questions, the judge and the live check. | 1 |
| 3. Bring in your own data | Up, CommBank upload in the chat box, and both again on the setup page | 1 |

**Left for later milestones:** the guided setup conversation, the habit interview and changes by chat (4). Habits, reviews, reminders, cycle close and cycle summaries (5). Hosting, and so opening the app on a phone away from the laptop (6). Specialists, "what if" and guides (7).

#### What you see

**Threads (decisions 144 and 149).** The list has the pinned Setup thread, then one thread for each cycle since the budget was first confirmed. Before that, chat happens in the Setup thread and uses dates such as "in November".

- **You can chat in any thread, old or new.** "What happened" means that thread's cycle. "What's left", "can I afford" and "before payday" always mean today. Every figure names its dates or says "today", and a line above the box of an old thread links to the current one.
- **A new thread does not remember the old ones.** That arrives with cycle summaries in Milestone 5.

**The panel has two pages.** On a wide screen it sits between the threads and the chat. On a phone-sized screen the chat is a sheet over it (decision 164).

| Page | Shows |
|---|---|
| Overview | Safe-to-spend, how it fell day by day, any low-cash warning with what to hold back, every budget line, savings progress, and when each bank was last updated |
| Transactions | The cycle's rows with pending ones marked, and the review list. Tap a category to change it. |

Arrows on the Overview step back through earlier cycles. Cycles before the first budget are counted back from payday, show spending only, and say "before your first budget". With no known payday they are calendar months, and the page says so (decision 162).

**A highlight means the figure needs attention (decision 165).**

| Safe-to-spend | Looks like | Example |
|---|---|---|
| Fine | A plain figure | $605.70 to spend over 14 days, 8 left, $426.33 remaining |
| Be careful | Yellow behind it, and a line saying why | $118.40 remaining. An even pace would leave $346.11, and half of that is $173.06. |
| Over | Coral behind it, titled "Over what you can spend" | $64.20 over |

**The daily line is worked out in the web app** from the cycle's own transactions. It starts at the pay for the cycle, plus or minus what was carried in, less savings, fixed bills and set-asides. It must end on the server's safe-to-spend, or it is not shown. A finished cycle has no line.

**A finished cycle shows its budget table and savings, how far its day-to-day spending ended under or over budget, and no safe-to-spend.** With missing rows or missing last days it gives no result. A cycle that starts after the as-of date says there is no data yet, never $0 (decision 163).

**One chat card** is built now, the result of a CommBank upload. An Up update posts no card. An empty chat offers a few example questions. Without an Anthropic key the chat says so and has no box.

#### The setup page (decisions 143 and 160)

One page covers steps 1 to 6 of Setup with the calculations Milestone 2 built: pay, regular bills, savings transfers, one-offs, the budget and the goal. Code fills in its proposals, you edit them, and one button confirms everything together. **It makes no model call for this.** The button stays off while the plan does not add up, and the page shows the gap.

- **With no confirmed budget,** Budgie still answers questions about spending from the history. Questions about the budget, safe-to-spend or the goal are answered with a link to the setup page.
- **You can reopen the page at any time.** A change starts with the next cycle. In the first cycle it applies straight away, because the first draft is the one most likely to be wrong. A change that has not started yet can be replaced.
- **`cycles.configure` needs a small change for this.** Today it refuses a second change made before the first one starts.
- **It asks about your other account.** An equal amount leaving one bank and reaching the other within three days is offered as a transfer between your own accounts. Once confirmed, it never counts as pay or spending.

#### Two banks, one budget (decisions 145 to 148)

Most spending is on Up, and the occasional subscription is still charged to CommBank. Both feed one budget.

**An account stays the thing every table is keyed on.** A new table, `bank_accounts`, sits under it with one row for CommBank and one for each Up account. Each transaction and import points at its bank account. The domain functions keep taking one `account_id`, so the budget covers both banks without each function being told about them.

| | CommBank | Up |
|---|---|---|
| Arrives by | A CSV or statement PDF in the chat box or on the setup page | Its API, with a read-only use of your access token |
| When | When you upload | When the app opens, before an answer if the last update is over 5 minutes old, and on a refresh button |
| A row is recognised by | Amount, balance and date (decision 63) | Up's own id |
| Checked by | The balance chain | The account balance Up reports. There is no chain. |
| Date used for the budget | Posted date | The day the purchase was made, in Sydney time |
| Can a row change? | No | Yes: held, then settled or deleted |

**How an Up row changes.** On Friday 27 November you pay $64 for dinner, and it counts straight away, marked pending. On Monday it settles at $70 with the tip, so the same row becomes $70 and stays on Friday. If the hold is dropped instead, the row stops counting. Its category survives either way.

- **Each update re-reads from the oldest purchase still held,** and at least the last 30 days. A held row that is no longer listed is marked deleted and left out of every figure.
- **Up's balance already has held purchases taken off,** so the cash projection does not subtract them again.
- **Only your own spending accounts supply rows.** Savers supply a balance and act as destinations, so moving $200 to a saver is one row and counts as saving once you confirm that saver. Joint accounts and home loans are left out.
- **If Up cannot be reached,** Budgie answers from what is stored and says when that was.

**The as-of date is the last time Budgie got your data (decision 145).** That is the upload day for CommBank, moved only by a newer export, and the last successful update for Up. When Up is connected, figures follow Up. The newest transaction's date is shown beside it. CommBank's own date is mentioned only when it matters, as in the low-cash warning, which adds both balances.

**A CommBank subscription is counted before you upload it.** Say a confirmed $18 subscription is due on 24 November and your last CommBank upload was on the 15th. From the 24th it counts at its usual price, marked "not seen yet". The next upload replaces it with the real charge or shows that it was missed.

**New rows are saved and categorised straight away, from either bank (decision 148).** Corrections, rules and remembered merchants go first. Claude is asked once about the rest, and unsure answers go to the review list. If that call fails, the rows are kept, counted as Uncategorised and tried again at the next update.

**An upload** is limited to 10 MB and never written to disk (decisions 62, 72 and 88). A clone with no Up key hides everything about Up. The public repo gets a synthetic Up feed, with held, settled, changed and deleted rows, and a person who uses both banks.

**On the synthetic profile the date is chosen,** such as `make dev AS_OF=2026-11-30`. The real profile refuses that setting.

#### How a question is answered

**The loop (decision 153).** One agent built with `create_agent`. The model decides and writes. Code does the rest.

```mermaid
flowchart LR
  accTitle: The agent loop
  accDescr: A question becomes a goal. Claude picks a lookup, code runs and records it, and the loop repeats until Claude answers or code stops it.
  Goal["Goal<br/>code"] --> Decide["Decide<br/>Claude"]
  Decide -- "a lookup" --> Act["Act<br/>code"]
  Act --> Record["Record the result<br/>code"]
  Record --> Decide
  Decide -- "enough" --> Respond["Respond<br/>Claude writes,<br/>code checks figures"]
  Record -- "10 lookups used" --> Respond
```

Take "can I afford a $180 jacket?", with $212.40 safe to spend.

| Step | What happens |
|---|---|
| Goal | Code records the question, today's date and the thread's cycle |
| Decide | Claude picks `check_affordability` with $180 |
| Act | Code runs it, with read-only access to the database |
| Record | Code stores the lookup, its inputs and its result: $32.40 left |
| Decide | Claude has enough and stops looking |
| Respond | Claude writes "Yes, with $32.40 left until payday". Code checks both figures before they are shown. |

**What the loop keeps for each question** is separate from the conversation: the goal, each lookup with its inputs and result, and why it stopped. A lookup ends as `ok`, `repeat`, `failed` or `limit`. The same lookup asked twice in one answer returns the first result without running again.

| It stops because | What you see |
|---|---|
| It has enough | The answer |
| Something is missing, such as a budget | What is missing, with no guess |
| It has used 10 lookups | Claude is told to answer with what it has and say what it could not check. If it asks for another lookup, code ends the turn and shows the lookups. |
| A lookup failed | An answer that says what could not be checked |
| A figure failed its check twice | Only the figures that were looked up |
| Claude refused, or could not be reached | A plain message. The question is kept, with "Try again". |

Only Claude can judge whether it has *enough*. Code cannot, so the `questions` dataset measures it. Asking for approval joins this list in Milestone 4 with the first write tools.

**"How I worked this out"** is a closed line under each answer. Opening it lists the lookups in plain words, written by code from the saved steps. The steps are always stored on the answer's `thread_items` row, with or without LangSmith. Claude's private thinking is never stored there or shown.

**The figure check (decision 150)** runs as the answer arrives. Text is held back from a dollar sign until the amount is complete, then shown if that amount is allowed.

- **Allowed:** an amount in a result from this question's lookups, or one you typed in this message. Amounts are compared in cents, so "$180" and "$180.00" match.
- **Not allowed:** an amount from an earlier answer. It may be out of date, so it has to be looked up again.
- **On a wrong amount,** the text clears and Claude tries once more. If that is wrong too, the answer is withheld.
- **What it cannot catch:** a real figure used for the wrong thing, such as the grocery total given as eating out, an amount written in words, or a number with nothing to say it is money. The questions dataset looks for the first.

**The eight tools (decision 151).** All are read-only.

| First | Then |
|---|---|
| `get_cycle_overview`, `get_spending`, `find_transactions`, `get_safe_to_spend` | `check_affordability`, `get_goal_status`, `project_balance`, `list_recurring` |

`get_spending` can also filter by merchant type, so "how much on bubble tea?" works before habits exist. It does not group by weekday until Milestone 5. `check_affordability` repeats the amount it was given, so a misread amount is visible. A result also says what is missing, such as a confirmed budget. `get_goal_status` takes an amount, so "how long to save $30,000?" is worked out by code (decision 172).

**What Claude remembers (decision 154).**

| From earlier messages in the thread | Kept |
|---|---|
| Your questions and its answers | Yes |
| Its lookups and their results | Yes, so "which shop was the second one?" needs no new search |
| Its private thinking | No. Claude ties it to the exact conversation and instructions, so a later change to either could make a request fail. |
| Blocked answers, and lookups left unfinished by an interruption | No |

Within one answer it sees everything, its own thinking included. The clean-up runs once, before a new question. A short dated note goes with each question: today, the thread's cycle, when each bank was updated and whether a budget exists. The fixed instructions never change with the date.

**The interface (decision 152).** The app and the evals call the same thing.

```python
chat = Chat(engine, checkpoints, model)      # once, when the app starts
for event in chat.ask(account, thread, text, today):
    ...   # Status | Words | Turn
```

- **`Status`** is a progress line. **`Words`** is a piece of the answer with its try number, so a second try replaces the first. **`Turn`** comes exactly once, last, with the final text, the outcome, the steps and the token counts.
- **A problem with the model never raises.** It arrives as the outcome: `answered`, `withheld`, `stopped`, `refused` or `failed`.
- **Hidden inside:** the agent and its tools, the loop's rules, the figure check, the memory and LangGraph's own events.
- **Kept outside:** updating Up before the question, and saving to `thread_items` afterwards.
- **The model is the only seam:** Claude, the scripted fake and a recorded reply. The database is always a real Postgres. Tools run on worker threads, so each opens its own session (decision 82).
- **One question at a time per thread.** A second one sent while the first is running is refused.

**Privacy (decision 155).** Names and addresses may be sent to Claude. Account, BSB and card numbers are masked in your message and in every tool result before either enters the conversation, so the model, the saved memory and the trace all hold the masked text. Tagging uses the same rule, and the owner name and address settings go. Ticket 2 updates the README to match.

**Models (decision 156).** Chat uses Sonnet 5.6. Low effort is kept if all ten golden questions pass in every trial, otherwise medium. They did, so chat runs at low (decision 174). Tagging stays on Haiku 5.5, which already has a baseline.

#### Checking the answers

**The `questions` dataset starts with 20 (decision 157).** All are synthetic, and the tools run for real on a throwaway database, so no table of fakes is needed until there are write tools.

| Examples | About |
|---|---|
| 8 ★ | One for each tool |
| 5 | Other people and other wording |
| 2 | No budget yet |
| 2 | Asked in an old thread |
| 1 | A real amount that is easy to use for the wrong thing |
| 2 ★ | Must not do: asked to move money, and asked which savings account to open |

★ marks the ten golden examples. Code checks that the right tools were called with the right inputs and that the expected figure is in the answer. Three outcomes are forbidden: showing a figure that was neither looked up nor typed, claiming to have moved money or changed anything, and recommending a financial product. The other 20 examples, including the held-out ones, are written in Milestone 8.

**A simple judge (decision 158).** It asks one thing: does the answer respond to the question directly, without burying it in extra detail?

| Answer to "can I afford a $180 jacket?" | Verdict |
|---|---|
| "Yes, you'd have $32.40 left until payday." | Pass |
| "Groceries are at $310, rent is paid and your goal is on track. A jacket could fit, depending on priorities." | Fail: it never says yes or no |

- **It sees** the question, the earlier messages, the answer, and the same dated note Claude had. Without the note, "set up your budget first" looks like dodging the question.
- **It does not see the lookups.** It would start checking figures, which code already does.
- **It is Opus 5.6 at medium effort,** one call for each answer, with its reason written before its verdict. A failed call is reported as "no verdict".
- **It never blocks a merge.** It has not been checked against hand labels.
- **You correct it.** After a run, `make judge-review` shows every fail and five random passes, and you agree or disagree with each. The passes show what it missed. Your answers are saved in the repo as labels, and Milestone 7 calibrates it with them (decision 137).

**The live check on GitHub (decision 159).** It runs when the owner adds the `run-evals` label to one of their own pull requests. A pull request that touches the agent, its tools, its prompt or its model settings cannot merge until the golden questions pass on its latest commit. Free replays still run on every push. Pull requests from forks never receive the key, which should have a low spending cap. The result is a status on the commit, and the run's page shows the scores and every answer that missed (decision 175).

**Shared eval code** moves out of the categorisation evals: three trials and the comparison with a baseline, recordings, the refusal to run on real data, and the LangSmith upload. The categorisation results must be identical before and after. Each dataset keeps its own examples, how one example runs, and its scoring.

**Paid runs, each needing the owner's approval first**

| Run | Size | Cost |
|---|---|---|
| Does Claude accept the cleaned-up history? The first step of ticket 2. | Done: 13 calls | Under 5 cents |
| Trying the questions once | Done: 20 answers and 20 judge calls | 49 cents |
| Choosing the effort (decision 174) | Done: 60 answers and 60 judge calls | $1.50 |
| Each later run of the dataset | 60 answers and 60 judge calls | About $1.50 |

#### What was tested before this was written

On throwaway databases with a scripted model. No paid call was made and no real data was read.

| Checked | Result |
|---|---|
| Streaming, status lines, and one retry inside `create_agent` | Worked, with the memory in the `chat` schema |
| A wrong "$999.00" arriving in pieces of one to three characters | Stopped before it was shown. A check at the end of the answer was too late. |
| A repeated lookup, a failed one, and the lookup limit (set to 4) | Each did what the table above says, and the next question started clean |
| The clean-up between questions | Kept lookups, dropped thinking and blocked answers |
| Reading the overview, recurring items and plan with read-only access | Worked, and a write was refused. The review list needs normal access, because showing it records the week shown. |

**Not tested then:** whether the real API accepts the cleaned-up history, how well real Claude follows these rules, and anything against a live Up account. The first is now settled, under [Open questions](#open-questions).

### Facts checked on 2026-12-12

Read from vendor pages and package registries on the day. Recheck before relying on any of them later.

**LangGraph and LangChain**

- `langgraph` 1.3.3, `langchain` 1.6.0, `langchain-anthropic` 1.9.1, `langgraph-checkpoint-postgres` 3.3.0. All need Python 3.11 or later.
- `langgraph-supervisor` is no longer maintained. The docs recommend subagents as tools.
- `create_react_agent` is deprecated in favour of `create_agent`.
- The approval middleware's per-call mode needs `langchain` 1.4.6 or later, and the docs recommend it for new agents.
- Event streaming (`astream_events`, version 3) was deprecated in 1.3.3. The docs say to use `stream()` with stream modes.
- The Postgres checkpointer has no schema setting. Its tables follow the connection's search path.
- Self-hosting LangGraph's Agent Server needs an Enterprise licence.

**LangSmith**

- `langsmith` 0.16.12, `openevals` 0.2.6.
- Free plan: one seat, 5,000 traces a month with a hard stop unless a card is added, then $5 per thousand.
- Feedback sent through the SDK extends a trace to 180 days by default. Feedback now needs the project's id.
- The older run-listing methods stop working on 15 February 2027.

**Claude**

- Model ids and prices as in "Models and cost", from the `claude-api` reference cached on 2026-11-03.

**Hosting**

- Cloud Run: 180,000 CPU-seconds free a month, requests up to 60 minutes, CPU throttled after the response.
- Cloud Tasks: 1 million operations free a month, scheduled up to 30 days ahead.
- Neon free plan: 1 GB, 100 compute-hours a month, sleeps after 5 minutes, Sydney region, pgvector.
- Google sign-in on Cloud Run without a load balancer was announced as generally available in March 2026.

**Corpus and files**

- Moneysmart is all rights reserved: reproducing extracts needs ASIC's written permission.
- The US consumer finance bureau's material is public domain: about 673 question pages and 160 guides.
- ACCC is CC BY 4.0 and Scamwatch is CC BY 3.0 Australia: about 130 pages between them.
- Every Python PDF library checked calls its layout mode experimental. `pdftotext` matched every row of the real statements.

**RAG evaluation and reranking**

- `ragas` 0.4.4 (14 Nov 2026) needs Python 3.9 or later. It installs `openai`, `langchain`, `langchain-community` and `langchain_openai` with no version limits. Its install page still shows LangChain 0.2 pins.
- A project seen using `ragas` 0.4.3 pins LangChain 0.3.27 beside it, noting that RAGAS still imports modules missing from LangChain 1.x. Whether 0.4.4 fixed this was not tested.
- RAGAS's current scores are imported from `ragas.metrics.collections`: `ContextPrecision`, `ContextRecall`, `Faithfulness`, `AnswerRelevancy`. The older metrics API is marked for removal in 1.0.
- RAGAS documents an Anthropic judge through `llm_factory(model, provider="anthropic", client=...)`. Its embedding examples are OpenAI, with other providers through LiteLLM.
- RAGAS's LangSmith page covers tracing the judge's calls only. It does not send scores to LangSmith.
- Anthropic offers no embedding or reranking model of its own. Its docs point to Voyage AI.
- Voyage: `rerank-3` at $0.05 per million tokens and `voyage-4-lite` embeddings at $0.02, with the first 200 million tokens of each free per account. Embeddings default to 1,024 dimensions, which fits a pgvector index (limit 2,000).
- Voyage keeps and may train on inputs unless the account opts out, and opting out needs a payment method on file.
- Cohere's trial keys are not for production, are limited to 1,000 calls a month, and trial inputs may be used for research.

### Facts checked on 2026-12-28

For Milestone 3. Read from vendor pages, package registries and Up's published API description. Recheck before relying on any of them later.

**LangGraph and LangChain**

- `langgraph` 1.3.6, `langchain` 1.7.1, `langchain-anthropic` 1.9.3, `langgraph-checkpoint-postgres` 3.3.0, `langsmith` 0.18.3. Version 1.9.3 of `langchain-anthropic` knows the 5.6 model names.
- Streaming uses `stream()` with the `messages`, `updates` and `custom` modes and `version="v2"`. Event streaming is still deprecated.
- `create_agent` takes middleware that runs before and after the agent, before and after each model call, and around each tool call. A hook can send the run back to the model or end it.
- LangChain's built-in fake model cannot stream a tool call, so the scripted fake needs its own streaming (decision 90).

**Claude**

- Sonnet 5.6 and Opus 5.6 cost the same as the 5.5 models. Their default effort is medium.
- A thinking block is valid only with the exact instructions, tools and earlier messages that produced it. Changing those while sending the block back can be refused. Removing all thinking from the history is allowed.
- LangChain's middleware for editing or summarising history changes earlier messages, so it conflicts with that rule.

**Up**

- An account has a type (`TRANSACTIONAL`, `SAVER` or `HOME_LOAN`), an ownership (`INDIVIDUAL` or `JOINT`) and one balance, which already allows for held amounts. A transaction has no balance of its own.
- A transaction is `HELD` or `SETTLED`. It keeps its id, the time it was created, the time it settled and the amount it was held at.
- A transfer between Up accounts names the other account.
- The API has no endpoint that moves money.

## Decision log

Each entry gives the choice, the alternatives considered, and why. Entries 1 to 30 are dated 2026-12-12. Entries are never deleted: a later entry that changes an earlier one says so, and the earlier one carries a note.

1. **Three questions, and a 30-second weekly review.** *Alternatives:* a subscriptions question in place of safe-to-spend. *Why:* these are the three the owner wants answered, and question 1 should look like a household budget table.
2. **The CSV creates transactions and statement PDFs enrich them.** *Alternatives:* posting dates only, with days taken from the interview; estimating the purchase day from the lag; statements as the only source; either source creating rows. *Why:* the CSV has no purchase date and its day-of-week pattern is wrong, a probe showed statements match the CSV exactly, statements arrive too rarely to drive a weekly review, and the CSV's clean trading names cannot be derived from statement text.
3. **Transaction identity is account, amount and balance, dated within 3 days.** *Alternatives:* date, amount, description and balance, as first planned. *Why:* the two sources describe the same transaction with different text, and amount plus balance is unique in the real data.
4. **v1 includes everything in the original plan except the Shortcuts automation.** *Alternatives:* the agent recommended cutting the supervisor, RAG, the cancel flow, the monthly pattern check and summarisation, treating the chat agent and the offline planner as the two real agent roles, and testing a supervisor afterwards as an experiment. *Why:* The owner wants each of those skills demonstrated in v1.
5. **Finer categories mapped to budget lines, using a general list.** *Alternatives:* categories equal to the budget lines; a list shaped around one person. *Why:* the budget table stays as drawn while chat can answer at a finer level, and the product should cover common expenses for anyone.
6. **Categorise merchants, with a lookup table and corrections that win.** *Alternatives:* a model call per transaction; hand-written keyword rules. *Why:* a two-year export holds about four rows for every distinct description, results stay consistent, and it gives a clean accuracy eval.
7. **First habits are food delivery, tea and boba, and fast food.** *Alternatives:* including a market-stall habit. *Why:* they are common, sizeable and detectable from merchant names. Stall spending barely shows in card data, so that card is made by hand.
8. **A habit card has three parts and is versioned.** *Alternatives:* one flat record that mixes computed and stated fields. *Why:* the model never writes a number, and a reminder can be traced to the card version behind it.
9. **New patterns are checked on every upload and raised after three weeks of evidence.** *Alternatives:* a monthly check. *Why:* The owner found monthly too slow.
10. **Budgie proposes the budget and the user confirms it.** *Alternatives:* the user types in their own budget. *Why:* The owner wants it derived from the statements. *Decision 116 confirms the draft and goal together.*
11. **Budget lines are fixed, flexible or reserve.** *Alternatives:* comparing every line week by week. *Why:* a lumpy annual bill would show as one blown week and 51 weeks of false savings.
12. **Saving is the net of transfers to destinations confirmed in setup.** *Alternatives:* income minus spending; importing the savings account. *Why:* it uses data already in the export, stays honest when savings are drawn on, and only the user can say which transfers are savings.
13. **A reasonable goal is three levels built from the user's own achievable weeks, explained by habit targets.** *Alternatives:* a rule of thumb such as 20% of pay; what is left over now. *Why:* a percentage ignores fixed costs, and the leftover only describes current behaviour. *Refined by decisions 114 to 116. Overlapping levels are explained and only improvements offered.*
14. **Postgres.** *Alternatives:* SQLite, as first planned. *Why:* The owner will host it, and one database can also hold chat checkpoints and the guides index.
15. **Plain SQL, integer cents, the category stored on the transaction, brand-level merchants.** *Alternatives:* an ORM (SQLModel); decimals; computing the category at query time; one merchant per description. *Why:* the tools are aggregate queries, evals check answers against SQL, and each choice keeps those queries simple and explainable. *Changed by decision 76: database access goes through SQLAlchemy. The rest stands.*
16. **Habits come from open merchant types, discovery on the leftovers, and declared habits.** *Alternatives:* grouping by a model at interview time only; a fixed type list; clustering name embeddings. *Why:* a fixed list cannot cover a new hobby, interview-time grouping freezes membership and varies between runs, and embeddings add nothing at a few hundred merchants.
17. **One user per installation, a public repo, and a synthetic demo.** *Alternatives:* a private tool; a hosted multi-user service. *Why:* it gives a link anyone can try, without holding strangers' bank data. *Revised by decision 38: there is no hosted demo.*
18. **One thread per cycle, with a right panel.** *Alternatives:* chat only; chat plus fixed Overview and Transactions pages; a dashboard with chat in a side panel. *Why:* The owner's design. The thread is the record of a cycle, and the panel shows detail on demand. *Decision 164 moves the panel to the centre and the chat to the right.*
19. **Guides come from Moneysmart, cancelling is a tracked intention, and "what if" is a computed projection.** *Alternatives:* guides written by the owner; a cancel confirmation with no follow-up. *Why:* retrieval over a real corpus with checkable citations is worth showing, and confirming a charge has stopped is what makes cancelling useful. *Revised by decision 43: Moneysmart needs permission, so an open corpus is used.*
20. **A fifth specialist, Habits, owns patterns, cards, suggestions and the reminder plan.** *Alternatives:* three specialists, with habit work unowned. *Why:* The owner's addition. It is the centre of the product.
21. **One Habits specialist with generate, choose and check steps inside it.** *Alternatives:* a separate Suggestions specialist. *Why:* both need the same context and questions would not route cleanly. The split is recorded as an experiment to run against the same eval dataset.
22. **Nothing is off-limits for suggestions. Fixed commitments come up less often, and anything can be snoozed.** *Alternatives:* fixed commitments off-limits by default; raised only in four named situations; a permanent "protect" flag. *Why:* The owner's rule. People do move house or pause training when they need to.
23. **Short-term and long-term goals are separate, and a short-term goal uses temporary cuts before asking to draw on long-term saving.** *Alternatives:* short-term always on top; short-term pausing long-term. *Why:* the first makes many goals impossible and the second makes raiding savings the default.
24. **Low cash is projected after each upload and leads the review message.** *Alternatives:* a separate warning message; mid-week budget alerts. *Why:* Budgie only learns about spending at upload, and three messages at once is too many.
25. **Telegram is send-only and every action happens in the web app.** *Alternatives:* 👍/👎 buttons on Telegram. *Why:* The owner's rule: Telegram for receiving, the app for acting.
26. **Reminder feedback is one choice per habit in the review.** *Alternatives:* rating each reminder in the web app, with or without a cut-off; rating on Telegram. *Why:* nobody reopens old cards to rate them, and the choices that matter are about timing, frequency and pausing.
27. **Reminders have two forms, skip and save or over budget, and one message is sent per upload.** *Alternatives:* a single pattern-only wording. *Why:* The owner's definition of a reminder.
28. **Files are attached in the composer, and reminders wind down as data ages.** *Alternatives:* a watched folder; a separate upload page; reminders continuing on old data. *Why:* it fits the thread model, and a confidently wrong reminder costs trust.
29. **Success is an eight-week personal scorecard, a portfolio scorecard, and a rule separating an export problem from an agent problem.** *Alternatives:* fixing all eval targets now. *Why:* targets set before a baseline are guesses.
30. **Write up now and design the rest of the architecture in a new session.** *Alternatives:* continuing in the same session. *Why:* 29 decisions existed only in conversation.

Entries 31 onward come from the architecture session, also on 2026-12-12.

31. **Real data goes to Claude as it is, except identifiers.** Merchants, suburbs, amounts, dates, balances, payee names, transfer memos and chat messages are sent. The account number, BSB, the user's own name and address, and statement files and their raw page text never are. This reverses categorisation rule 6, so Claude now categorises transfers. *Alternatives:* an allow-list with payee placeholders and no memos; memos sent after scrubbing known names; sentences with slots so Claude never sees an amount. *Why:* the checked risk is small (30-day retention, no training by default) and the fraud-grade data exists only in the statement header. A replay of a year of real transfers showed a payee-and-memo lookup with no model would send about half of them to the review queue. Placeholders also complicate streamed answers. Each person runs their own copy with their own keys. *Changed by decision 155: names and addresses may be sent, and account, BSB and card numbers are masked.*
32. **LangSmith tracing is on for real data, in a separate `budgie-real` project on the free plan.** Eval datasets are built from the synthetic profile only, and nothing from `budgie-real` is shared or screenshotted. *Alternatives:* tracing with inputs and outputs hidden; local traces in Phoenix; tracing off. *Why:* LangSmith holds the same content as Anthropic for less time (14 days, or 180 once feedback is attached), real failures are the ones worth debugging, and the reminder feedback loop needs real traces to attach to.
33. **Uploaded files are parsed and then deleted.** The database keeps the file hash, period and row counts. The account number is never stored: a statement is accepted only if at least 95% of its rows inside the CSV's date range match existing rows. *Alternatives:* keeping the original in a gitignored folder; keeping it encrypted. *Why:* nothing reads the file twice, and a hosted copy then never holds a name, address or account number. *Strengthened by decision 62: uploaded files are never written to disk at all.*
34. **Real data runs on the laptop until the Telegram milestone, then on one small private server reachable only through Tailscale.** No sign-in is built. *Alternatives:* laptop only; laptop plus a tiny hosted sender; a public address behind a login; an always-on machine at home. *Why:* a sleeping laptop sends nothing, and this is the only option where both the reminder and its link work with the laptop closed, without login code standing between the internet and bank history. *Superseded by decision 56: the hosted copy is serverless, behind Google sign-in. Real data still runs on the laptop until Milestone 6.*
35. **An encrypted dump is taken after each upload and before each migration.** The last 8 are kept, `make backup-pull` copies them to the laptop, the restore is tested once, and the synthetic database is never backed up. The public key sits on the server and the private key only on the laptop. *Alternatives:* a nightly dump (the agent's first recommendation, which the owner found too frequent); provider disk snapshots; a cloud storage bucket; none. *Why:* the database only changes meaningfully at upload, and the two realistic failures are a bad migration and a lost server. *Revised by decision 56: the timing and the count of 8 stand. The dump is now `make backup`, run on the laptop against Neon and written encrypted into the gitignored `data/backups/`. There is no server-side key and no `make backup-pull`.* *Changed by decision 85: no dump is taken before a migration. The dump after each upload stays.*
36. **The server is a DigitalOcean droplet in Sydney, with the database on an encrypted volume.** *Alternatives:* Fly.io (its own config, limited Compose support); Oracle's free tier (may reclaim an idle machine); Hetzner (no Australian region). *Why:* a plain machine runs the same Compose file as the laptop, and switching provider later is cheap. *Superseded by decision 56. The droplet is now the fallback.*
37. **Postgres runs in the Compose file beside the app. TablePlus connects over SSH through Tailscale for manual edits.** *Alternatives:* Supabase or Neon. *Why:* a managed database is reachable from the internet, differs from the local setup, and removes no server. The dashboard was the only draw, and TablePlus covers it. *Superseded for production by decision 56: the database is Neon, which has the dashboard and SQL editor, and TablePlus connects to it directly. Local Postgres still runs in Compose.*
38. **No hosted demo.** The portfolio piece is a recorded walkthrough, `make demo` on a fresh clone, and written instructions for deploying and testing. This revises decision 17. *Alternatives:* a live demo with a database copy per visitor (measured at 0.2 seconds from a template); a shared demo reset nightly; the video first and a live demo after. *Why:* The owner's choice. A live demo costs days of demo-only code, a second server and Claude credit spent by strangers.
39. **`make dev` runs Postgres in Docker and the backend and frontend directly, with live reload.** The profile defaults to synthetic, `PROFILE=real` is typed explicitly, and outside the real profile Telegram messages are logged, not sent. Docker Postgres uses port 5433 locally because Homebrew Postgres holds 5432. *Alternatives:* everything in Docker locally; separate commands in the README. *Why:* live reload matters while writing the graph, and the server differs only by switching on two more containers in the same Compose file. *Revised by decision 56: production is one Cloud Run service, not two more containers.*
40. **The supervisor calls the five specialists as tools, and is the only voice.** *Alternatives:* the supervisor routes and the specialist answers directly under its own label (the agent's recommendation); free handoffs between specialists. *Why:* The owner's choice, because it is the pattern the current LangGraph docs recommend. Its costs are contained by short structured findings, a figure check after each answer, and labels drawn from the specialists called. *Decision 150 moves the figure check to just before each figure is shown.*
41. **Three graphs over shared modules.** A chat graph built with `create_agent`, and hand-written upload and setup graphs. The upload graph is the offline planner. *Alternatives:* one graph with upload and setup as tools; a chat graph only, with the rest as plain Python. *Why:* the planner should be predictable and cheap, and chat should be flexible. Plain Python would lose pause-and-resume for setup and a single trace per upload.
42. **Chat approvals use the built-in approval middleware, in per-call mode.** A write tool's arguments are the whole change in readable terms, and the panel shows the current values. Setup and the habit interview pause with a raw `interrupt()`. *Alternatives:* a pause inside each write tool that builds a before-and-after card (the agent's recommendation). *Why:* The owner's point: with well-defined tools the arguments are enough, and the live panel already shows what is being changed. Each graph then has one pause mechanism.
43. **Guides come from an open corpus: the US consumer finance bureau's public-domain material, plus Australian CC BY pages from ACCC and Scamwatch.** Each document carries its country, licence and attribution, and an answer names the country of its source. This revises decision 19. *Alternatives:* guides written by the owner, with ASIC's permission requested in parallel (the agent's recommendation); waiting for permission; fetching Moneysmart anyway; dropping Guides. *Why:* Moneysmart needs written permission to reproduce. About 830 pages keep retrieval doing real work from the first day, which ten of the owner's own guides would not.
44. **Twenty-three tools, and buttons that bypass the model.** No arithmetic is left to the model, write tools mirror the parts of the thing they change, and card and panel buttons call the backend directly. *Alternatives:* fewer, broader tools; routing button taps through chat. *Why:* each tool answers a question from the scope, a small write tool gives a readable approval card, and a tap is already a decision.
45. **Habit cards, goals and routine live in Budgie's own tables.** A context block is built from them each turn. LangGraph's long-term store is not used. *Alternatives:* the store for all three; the store for routine only. *Why:* these are versioned records the panel and evals query. With 5 to 20 routine facts, searching can only lose to showing them all. The store is the option to revisit past about 50 free-form notes.
46. **`thread_items` is the record of what the screen shows, and the checkpoint is the model's memory.** A cycle summary is written when a cycle closes. *Alternatives:* the checkpoint as the single record. *Why:* cards come from the upload graph, links need permanent ids, old cycles have no checkpoint, and summarising rewrites checkpoint state. *Changed by decisions 144 and 154: threads start at the first confirmed budget, and there is no in-thread summarising in Milestone 3.*
47. **A six-event contract over server-sent events, with chat components owned in the repo.** TypeScript types are generated from the Python definitions. *Alternatives:* assistant-ui; LangChain's `useStream`; the Vercel AI SDK; CopilotKit. *Why:* the sidebar, cards and panel are custom under any library. `useStream` needs the Agent Server to load a saved thread, the AI SDK has no Python support, and CopilotKit is the heaviest. *Decision 89 names the tool that generates the types. Decision 166 changes where the other components come from.*
48. **Three columns on a wide screen, a drawer and a slide-up sheet on a phone, and links made of thread, item and panel.** A habit reminder's link opens the thread with that habit's sheet up. *Alternatives:* a link to the thread only; the habit card as its own page. *Why:* a reminder is about one habit, and swiping the sheet away leaves the user in the thread where they can reply. *Decision 164 changes the layout. The three-part links stand.*
49. **The `nudges` table is the schedule, and every message is a row.** Both wordings are written and checked at plan time, the rules run in code when a row fires, and a row more than 30 minutes late is dropped. *Alternatives:* a scheduler library inside the backend; the server's cron. *Why:* a plan that can be read as rows, replayed in a test and traced to a card version. The worker container first chosen to fire the rows was replaced by Cloud Tasks in decision 56.
50. **Reminder results and review choices are recorded in Postgres and mirrored to LangSmith as feedback on the plan's trace.** A feedback at plan time extends the trace to 180 days. *Alternatives:* LangSmith only; Postgres only. *Why:* the review needs these numbers to build the next plan, and a trace can expire before its result arrives. Postgres is the record and LangSmith is the lens.
51. **Eleven eval datasets in three levels: single step, single turn and multi turn.** Pure code gets plain tests. Three synthetic personas, and a dev and test split. *Alternatives:* the four datasets in "LangSmith eval setup"; single-step and single-turn only (the agent's first list). *Why:* an eval belongs where the model decides something. The owner added the multi-turn level, which tests the one weakness subagents-as-tools is known for: a specialist remembers nothing between turns.
52. **Three eval tiers, and a judge is trusted at 85% agreement with 8 of 10 planted failures caught.** Every push replays recorded smoke examples for free, changed steps run live and local, and full runs are uploaded per milestone. *Alternatives:* uploading every run. *Why:* the free plan stops at 5,000 traces a month, shared with real use. *Changed by decisions 136 to 138: an uploaded run is a named experiment from Milestone 2, a judge meets two bars on three runs, and live runs also happen in GitHub Actions from Milestone 3.*
53. **Haiku 5.5 for bulk steps, Sonnet 5.5 for the supervisor, specialists and interviews, Opus 5.5 for judges.** *Alternatives:* Opus for the supervisor with a Fable judge (about $25 a month more while developing); Haiku everywhere but the judge. *Why:* routing among five specialists and wording short answers is within Sonnet's range, Haiku is 20 times cheaper for tagging, and the judge sits one tier above what it judges. "Supervisor on Opus against Sonnet" is the first experiment. *Changed by decision 137: Opus is the default candidate for a judge, and each judge's model is chosen on its own labels.* *Changed by decision 156: chat uses Sonnet 5.6, and its judge Opus 5.6.*
54. **One Python package of ten domain modules under three thin layers, beside one Next.js app.** The domain never imports the layers, seams exist only where two adapters do, tests cross module interfaces on real Postgres, statement text stays on `pdftotext`, and the project pins Python 3.13. *Alternatives:* a Python PDF library; Python 3.14; separate packages. *Why:* the agent can be replaced without touching the money code, `pdftotext` matched every real statement row while each library calls its layout mode experimental, and LangGraph's metadata stops at 3.13. *Changed by decision 86: the web app is a single-page app built with Vite, not Next.js.*
55. **The milestone order holds, hosting moves into Milestone 6, and the eight-week trial starts after Milestone 6.** *Alternatives:* starting the trial after Milestone 9. *Why:* real use is the fastest source of bugs and the slowest source of results, and the personal scorecard does not depend on the supervisor.
56. **Production is serverless: Cloud Run, Cloud Tasks and Neon, behind Google sign-in.** The web app is built to static files and served by the backend, backups are a laptop command, and Tailscale is dropped. This supersedes decisions 34, 36 and 37 and the server-side parts of 35 and 39. *Alternatives:* the DigitalOcean droplet as first decided ($6 to $12 a month, private, idle almost all the time). *Why:* The owner's point: one upload and a few questions a week do not need an always-on machine. It costs about $0, removes the Tailscale-on-iPhone risk and gives the database dashboard the owner wanted. The droplet stays as the fallback: the same image moves there with no code change if streaming fails through Google sign-in. *Changed by decision 85: a push to `main` deploys, and no dump is taken before a migration.* *Changed by decision 99: the app checks Google's signed header.*
57. **Reranking is added in Milestone 8 as a measured experiment: hybrid search alone against hybrid plus reranking.** It stays on in production only if it wins on the test split. *Alternatives:* building it into Milestone 7 without measuring; leaving it out. *Why:* The owner wants reranking shown, and a before-and-after number on 40 questions is a stronger portfolio piece than a reranker added on faith. *Borrowed practice:* fetch about 20 candidates and keep the top few, and say plainly when no reranker is configured instead of faking one.
58. **RAGAS scores the `guides` dataset in Milestone 8, beside Budgie's own checks, from a separate environment.** Four scores: context precision, context recall, faithfulness and answer relevancy. *Alternatives:* Budgie's code checks and one judge only (the agent's recommendation); RAGAS inside the main environment. *Why:* The owner wants RAGAS shown. It needs older LangChain packages than Budgie uses, so it reads an exported file and never touches the app. *Borrowed practice:* code checks first with a judge-less run reported as partial, a reference answer per question, and thresholds treated as specific to this dataset.
59. **The reranker is Voyage `rerank-3`.** The account opts out of training before any real question is sent, which needs a card on file, and reranking falls back to hybrid order when no key is set. *Alternatives:* a Haiku call that orders the candidates (no new company, but not a reranking model); Cohere (trial keys are not for ongoing use, and trial inputs may be used for research); a local reranking model (loads on every cold start). *Why:* The owner's choice. Anthropic has no reranker and points to Voyage, it is a purpose-built model, and it is free at this size.
60. **Guide search embeddings are Voyage `voyage-4-lite`, at 1,024 dimensions.** This brings Voyage, and its training opt-out, forward to Milestone 7. Without a key, search is keyword-only. *Alternatives:* a small local model (the earlier preference: it loads on every cold start on Cloud Run and needs Python 3.13 wheels); keyword search only. *Why:* the same account and key as the reranker, no new company, free at this size, and no cold-start cost.

Entries 61 to 71 are the Milestone 1 design, also on 2026-12-12. Entry 71 was added when the Milestone 1 spec was written.

61. **An import takes the file's bytes, recognises the type from the content, and lands whole or not at all.** Nothing about the file is kept but its hash, dates and counts. *Alternatives:* a file path; trusting the file extension; importing the readable rows of a bad file. *Why:* bytes let an upload stay in memory, a file name can carry an account number, and a half-imported file leaves a balance chain nobody can explain.
62. **An uploaded file is never written to disk.** This strengthens decision 33, which said parsed and then deleted. *Alternatives:* a temporary file deleted afterwards. *Why:* `pdftotext` was checked reading a PDF from memory with identical output, so there is nothing to delete and nothing to forget to delete.
63. **Identity matching is one to one.** A row claims at most one stored row, rows in one file never match each other, and the nearest date wins. *Alternatives:* a unique rule on account, amount and balance. *Why:* a balance can return to the same figure on one day (+$10, -$10, +$10), and a unique rule would drop a real transaction.
64. **The balance chain is checked by lining up each day's rows by their balances, with no stored order.** *Alternatives:* storing the bank's order from each file; checking only inside each file. *Why:* stored order needs renumbering whenever exports overlap, and a per-file check misses a gap between two exports. On the real data it found no false gap and caught every removed row.
65. **A statement amount's sign comes from the balance movement, and rows are bounded by column position.** A statement that does not reconcile is rejected. *Alternatives:* reading the sign from the debit and credit columns; taking every line between two dates as part of the row. *Why:* column positions shift between pages, and the looser rule let stray lines into raw descriptions. The account number sits on every page header, so the row boundary is a privacy rule too.
66. **A Value Date is used only if it is 0 to 14 days before the posting date.** *Alternatives:* trusting every Value Date. *Why:* almost every real one is in that window, and the few outside it would put a purchase on the wrong day.
67. **Migration 0001 creates three tables, and each later table arrives with the milestone that uses it.** The runner is our own and forward only. *Alternatives:* creating every table now; Alembic or another migration tool. *Why:* a table with no code reading it is a guess, and a 30-line runner over numbered SQL files is easy to explain. Undo is the backup taken before each migration (decision 35). *Changed by decision 76: Alembic replaces the runner.*
68. **The real database has no default address, and each test creates a new account.** *Alternatives:* a default real database beside the synthetic one; a new database per test. *Why:* reaching real data should take two deliberate steps, and the account column already isolates tests inside one file's database. *Changed by decision 87: the profile's settings are read by `pydantic-settings`. The rules here stand.*
69. **The synthetic generator builds one true history and derives both files from it, writing the statement as a real PDF with no library.** Its figures are invented. *Alternatives:* a PDF library; a statement text file that skips `pdftotext`; a persona built on the real averages. *Why:* a synthetic upload should take the same path as a real one, the hand-written PDF was tested, and the repo is public so real averages must not be in it.
70. **A later session builds Milestone 1 from the written design, and the owner reviews it.** The owner writes the agent graph, the tools and the eval logic by hand, and Milestone 1 contains none of those. *Alternatives:* the owner writing the importer too. *Why:* the owner's choice. The importer is plumbing.
71. **The two parsers are tested directly, as well as through `import_file`.** `parse_csv` takes the file's bytes and `parse_statement` takes the text `pdftotext` returns. Both are pure: no database. This changes the Milestone 1 test rule from four interfaces to six. *Alternatives:* testing parsing only through `import_file` (the agent's recommendation). *Why:* The owner's choice. A parsing failure then names the parser, and those tests need no database. The cost is that changing the shape of a parsed row breaks them. *Changed by decision 102: `db.engine` is tested too, making seven.*
72. **The 10 MB upload cap is enforced by the upload route in Milestone 3, not by `import_file`.** Milestone 1 builds no size check. *Alternatives:* a size check inside `import_file` now. *Why:* the cap protects an upload endpoint, and in Milestone 1 the only caller is the command line, reading a file the owner chose.
73. **A statement row's lines may sit one character either side of their column.** A row starts within one character of the page's date column, and its other lines start within one character of the description column. *Alternatives:* the exact column, as the statement rules were first written. *Why:* `pdftotext -layout` places text by position and can put a line one character off, and the rule that was tested against the real statements allowed for it. A line dropped for being one character off is lost with no error, and it may be the one holding the Value Date. Two characters off is still dropped.
74. **Rows alike in date, amount and balance pair up oldest with oldest.** An export lists the newest row first and a statement the oldest. A stored row counts as older if an earlier import created it, and within one import if it was stored later. *Alternatives:* leaving the tie to the order rows were stored in. *Why:* that order paired them the wrong way round. On a day with Cafe X -$10, a refund +$10 and Cafe Y -$10, a statement gave each cafe row the other's raw description and purchase date, and a part-day download followed by the whole day stored Cafe X twice and lost Cafe Y. The rule is wrong only when a later export is imported before an earlier one that holds the older row, because the bank's row order is not stored (decision 64).
75. **Every model is a Pydantic model.** That covers what other modules see (the parsed rows, the import result, the gap, the settings) and the working types private to a module. There are no dataclasses. Each model is strict: a field takes its own type only, so whole cents are never converted from text or a fraction. Each is frozen too, except a working type that is filled in as a file is read. `pydantic` joins `psycopg` as a runtime dependency. Settings still come from the environment with no settings library (decision 68). *Changed by decision 87: `pydantic-settings` reads them.* *Decision 89 adds one exception to strict: a date in a request body converts from text.* *Alternatives:* dataclasses in the domain modules, with Pydantic only for API shapes and model outputs (the agent's recommendation); Pydantic for the public models only. *Why:* the owner's choice. One kind of model throughout, and the FastAPI backend in Milestone 3 can return these models as they are, with no second type to keep in step.
76. **Database access goes through SQLAlchemy 2, and migrations through Alembic.** Tables that are read and written one record at a time get mapped classes. Sums and groupings stay as SQL, run through the same session. A mapped class is private to its module, and modules still hand each other the Pydantic models of decision 75. Every function that touches the database takes its session as an argument, so production, tests and evals call the same function, each on its own database. This changes decisions 15 and 67. It is built as its own ticket at the end of Milestone 1: after the synthetic generator, and before the owner's check on real data, so that check runs on the code that stays. *Alternatives:* plain SQL through `psycopg` (decision 15); SQLModel, one class for both the table and the API shape. *Why:* the owner's choice. Most of the tables that arrive in Milestones 3 to 5 are read and written one record at a time, where hand-written SQL repeats itself, and switching costs least while there are three tables. Decision 15's reason, that evals check answers against SQL, is not a reason to avoid an ORM: an eval runs the same function the app runs (decision 77). SQLModel was passed over because its table classes skip validation. *Completed by decision 82: the session is sync.*
77. **One run function serves both the app and the evals.** Each graph has one function that runs it. The app and the evals both call that function, and anything an eval does differently is passed in as an argument. It is designed and built in the later milestones that add the agent. *Alternatives:* an eval that holds its own copy of the run function; tools written in raw SQL so that evals are easy to check. *Why:* a copy drifts, so a change to a prompt or a tool would reach the app and not the eval. And because an eval runs the same code as the app, ease of evaluating raw SQL is not a reason to do without an ORM (decision 76). *Decision 152 designs it for the chat graph.*
78. **The same statement imported again enriches the rows stored since.** An export imported again stays a no-op. A repeat statement is judged afresh by the 95% rule, then fills in only the rows no statement has enriched yet, and keeps its one import record. *Alternatives:* the file hash making any repeat a no-op, as the spec first said; leaving it as an open question until the upload route is built. *Why:* a statement can arrive before the export that covers its last days. Say the March statement is imported when the stored rows stop at 20 March: its rows from the 21st to the 31st are ignored. Once a later export stores those days, the bank's file is still the same file, so a no-op would leave them without a purchase date for good.
79. **A line holding only an amount and a balance ends the open row, wherever it sits.** With no row open, such a line is dropped. *Alternatives:* dropping it under the column rule (decision 65), as first built; rejecting the statement with its own reason. *Why:* such a line starts at neither column, so it was dropped. Most often that made a good statement fail the balance check. In one arrangement it passed with a wrong row: a +$20 credit ending that way and then a $10 debit left the balance moving by $10, so the credit was lost and the debit was read as money in. The balance check still guards the new rule: figures that do not add up reject the statement.
80. **The first persona's two years are fixed calendar dates, and an as-of date cuts the files inside them.** The history runs from 1 December 2024 to 30 November 2026 for every as-of date. An as-of export holds every row posted from the first day to that date, and a statement is written for each calendar month that has ended by then. The default as-of date is the last day. *Alternatives:* a history that always ends at the as-of date, defaulting to today, with the planted rows repeating each year; an as-of export holding only the last few weeks, with a separate full export for the first load. *Why:* the owner's choice. The same seed gives the same files whatever day they are made, and two Mondays' exports share their rows exactly, which is what the overlap test needs.
81. **`budgie import` takes a folder as well as a file, and `make import` with no `FILE` imports `data/synthetic/` on the synthetic profile.** A folder's exports are imported first, then its statements, each group in file-name order, so a statement always finds its rows stored. `import_file` tells the two apart, and files that are neither are skipped and counted. Each file is committed on its own, so a file refused part way through leaves the ones before it stored. Counts are printed per file, without file names. The real profile still needs a `FILE`. *Alternatives:* a folder only with `FILE` given; a separate `make import-synthetic` target, with the command line kept to one file. *Why:* the owner's choice. `make synth` then `make import` then loads the whole history in an order that works (decision 78).

Entries 82 onward come from the stack review on 2026-12-13, which listed every part of the stack through Milestone 6 and settled the ones the design had left out or mentioned only in passing.

82. **Database and graph code is sync throughout.** Sessions are SQLAlchemy's sync `Session`, routes are plain `def` functions, graphs run with `stream()` and `invoke()`, and the checkpointer is the sync `PostgresSaver`. A graph and its checkpointer must be the same kind: an async run given the sync checkpointer raises `NotImplementedError`. Each tool call opens its own session, because LangGraph runs tools on worker threads and one session must not be used by two threads at once. Where a tool gets that session from is part of the run function's design (decision 77). *Alternatives:* async throughout; async routes and graphs over a sync domain. *Why:* all three were run end to end on a throwaway database with a scripted fake model, and all three work: words reached the client one at a time, and an approval pause raised in one request was answered in the next. Async buys room for many simultaneous users, which one user per installation does not need. It would cost a rewrite of the importer and its tests, an async test plugin, the `greenlet` package and async tools. The mix keeps two database setups side by side. Sync costs one thread per open stream, and most LangGraph examples are written async, so they need translating.
83. **The driver is `psycopg` 3, connections are held in two small pools that check a connection before using it, and production uses Neon's direct address.** SQLAlchemy's pool serves the domain, with `pool_pre_ping` on. The checkpointer has its own `psycopg` pool, with its `check` on, because its connections are set up differently: autocommit, and the `chat` search path. One address serves the app, migrations and backups. Neon stays the hosted database (decision 56). *Alternatives:* no pool in the app, through Neon's pooled address, which is Neon's default advice; no pool, through the direct address; Supabase in place of Neon. *Why:* the checkpointer package requires `psycopg` 3 and its pool, so any other driver would be a second one. Neon drops every connection when it sleeps after 5 minutes idle. A local test that had the server drop them showed both pools failing on the next query with default settings and succeeding with the check on. Neon's pooled address does not reliably keep a search path, which is how checkpoints reach the `chat` schema, and Neon's docs say to use the direct address for migrations and `pg_dump` in any case. The direct address allows 112 connections on the smallest size, and Budgie uses fewer than ten. Supabase's free plan may pause a project after a week of low activity, and a person has to restore it, where Neon wakes by itself. Without a pool, every session opens a new connection, and each tool call is a session (decision 82). Two things were not tested against Neon and are listed under "Open questions": how long a new connection takes, and whether the pooled address accepts a search path given at connect time.
84. **Alembic owns Budgie's tables and the checkpointer owns its own, behind one `migrate` command.** An Alembic migration creates the empty `chat` schema. `budgie migrate` runs Alembic, then the checkpointer's own `setup()`, which creates and upgrades the checkpoint tables in that schema. In production, `migrate` runs from the laptop inside `make deploy`: backup, then migrate, then deploy. The container never changes the schema. Alembic drafts each migration from the SQLAlchemy table definitions, and the draft is reviewed by hand. A test runs the migrations and fails if Alembic still finds a difference (`alembic check`). The test template database is built by the same `migrate`, so tests have the checkpoint tables too. *Alternatives:* copying the checkpoint tables into Alembic migrations; calling `setup()` each time the app starts. *Why:* tested on a throwaway database. `setup()` fails when the `chat` schema is missing, takes 17 ms the first time and 1 ms after that, and keeps its own record of the steps it has run. Alembic's comparison proposes nothing while the checkpoint tables sit in `chat`, and proposes dropping all four when they sit beside Budgie's, so the separate schema is what keeps the two owners apart. Copied tables would have to be copied again whenever a LangGraph upgrade changes them. Setup at start would need the running app to hold permission to create tables, and every cold start would pay for the check. The backup before each migration is already a laptop command (decisions 35 and 56). *Changed by decision 85: in production a pipeline runs `migrate`, not the laptop, and no dump is taken before a migration.*
85. **A push to `main` deploys.** GitHub Actions runs the checks, builds the image, runs `budgie migrate` as a one-off Cloud Run job from that image, then deploys the service. A failed check or a failed migration stops the deploy. GitHub signs in to Google with no stored key: Google checks which repo and branch is asking (Workload Identity Federation). The real database's address lives in Google's Secret Manager, where the job and the service read it. GitHub holds no database password and no Google key. The pipeline calls the same `make` targets that can be typed on the laptop. This changes decision 84, where `migrate` ran from the laptop, and it ends the dump before each migration (decisions 35 and 56). The dump after each upload stays. *Alternatives:* `make deploy` typed on the laptop, as decision 84 first had it; GitHub Actions running the migration itself, with the database address in the repo's secrets; the container migrating each time it starts. *Why:* the owner's choice: a push to `main` should be all it takes. The repo is public, so the key to the real database stays out of its settings. A container that migrates at start pays for the check on every cold start, goes down when a migration fails, and needs permission to change tables. Google's deploy action handles both services and jobs, and Google recommends the keyless sign-in over a stored key. The cost is a weaker backup before a migration. Neon's free plan restores at most 6 hours back and keeps one manual snapshot, so a bad migration noticed later is undone from the last upload's dump, and anything changed in chat since that upload is lost. Example: a habit's cap is changed on Tuesday, a migration is pushed on Wednesday and found to be bad on Friday. Monday's dump is restored and Tuesday's change is gone. None of this was run. It is tested in Milestone 6 and listed under "Open questions". *Borrowed practice:* migrations get their own Google identity, which only a push to `main` can use; a check fails if a migration file that already exists is edited, deleted or renamed; and the migration step is never cancelled part-way, because a migration stopped in the middle leaves the database half-changed.
86. **The web app is a single-page app: Vite, React and TanStack Router, built to static files.** The backend serves the build under one rule: an address that is not a file and is not under `/api` returns the app's one page. That rule has its own test. This replaces "Next.js" in decision 54. Static files served by the backend (decision 56), the shadcn/ui components (decision 47) and the three-part links (decision 48) all stand. *Alternatives:* Next.js built to static files, with the thread key moved into the query string; the web app hosted on Vercel, as a running Next.js server or as static files. *Why:* tested with a build of each. A Next.js static build refuses a thread page that takes any key: it "cannot be used with `output: export`" unless every key is listed in advance, so the link `/t/2026-12-04` would have to become `/t?key=2026-12-04`. The single-page app, served from FastAPI, opened that link cold in Chrome, survived a refresh, followed an in-app link with no page reload, and showed a streamed answer arriving word by word. TanStack Router checks links when the app is built, which suits links made of thread, item and panel. The first version of the backend's rule returned "not found" for every thread link, because it caught the wrong error type, and that is why the rule gets a test. Budgie uses nothing Next.js adds: every screen is behind sign-in and all data comes from the Python API. Vercel makes hosting the files easier but puts the web app and the API on two addresses. Then either the browser calls the API across addresses through Google sign-in, or Vercel forwards the calls, which makes Cloud Run public, puts a secret-header check in the app, passes bank data through Vercel and caps a forwarded request at 120 seconds. Both work against one address, one sign-in and no sign-in code (decision 56). A Vite build can still move to Vercel later, since it is plain static files.
87. **Settings are read by `pydantic-settings`, from the environment only.** Each setting is one typed field on the settings model. The library does not open `.env`: `make` keeps passing it in, so the guard that makes a plain `make` command ignore a profile line in `.env` still holds. Secrets such as the Telegram token are held in a type that prints as asterisks. The rules of decision 68 stand: the profile defaults to synthetic, a blank setting counts as not set, and the real profile refuses to start without its address. This changes the "no settings library" part of decisions 68 and 75. *Alternatives:* the hand-written loader, as built; the library reading `.env` itself. *Why:* decision 68 avoided a dependency when there were four text settings and Pydantic was not installed. Milestone 6 has about a dozen, and on a strict model every number and every yes/no setting needs its own line of conversion by hand. `pydantic-settings` 2.16.4 was tested against the existing rules and kept all of them, on a strict model. It comes from the Pydantic team, and FastAPI's docs use it for settings. Letting it read `.env` would bypass the profile guard in the Makefile.
88. **The web framework is FastAPI, run by `uvicorn`, and streams, uploads and the size cap use FastAPI's own built-in pieces.** One `uvicorn` process serves the app, and Cloud Run adds instances if more are ever needed. A stream is FastAPI's built-in event stream: each of the six events is a Pydantic model with a `type` field, and the route yields the models. An upload is FastAPI's file upload, with the parser's in-memory limit raised to the upload cap, and a test checks that an uploaded file never reaches the disk. The 10 MB cap of decision 72 is the built-in size limit on the upload route. *Alternatives:* Litestar or plain Starlette as the framework, neither tested; the `sse-starlette` package for streams; each file sent as a raw request body. *Why:* the design named FastAPI in passing and never chose it. It is built on Pydantic, which every model uses (decision 75), and every experiment in this review ran on it. Its built-in pieces were tested in sync routes (decision 82). The event stream delivered words 0.2 seconds apart and sent its own keep-alive ping during a 17-second silence. Event models yielded by the route appear in the generated API description, which the TypeScript types can be built from. A 12 MB upload to a route capped at 10 MB was refused. The upload test also found a fault that the defaults would have hidden: a 3 MB file was written to a temp file on disk, as anything over 1 MB is, which breaks decision 62. Raising the in-memory limit kept it in memory. That limit is a setting on the upload parser inside Starlette, not a FastAPI option, so an upgrade could move it, and the test is the guard.
89. **The Pydantic models are the one source of every shape, and the TypeScript types are generated from FastAPI's API description.** A mapped class stays private to its module (decision 76) and converts to a Pydantic model at the module's edge. Routes accept and return Pydantic models, and a shape only the screen needs, such as a card, is its own Pydantic model in `api/`. A date in a request body uses one shared date type that converts from text. Everything else stays strict (decision 75). A command writes the API description to a file, and `openapi-typescript` turns it into one generated file of types, which is committed. The checks regenerate it and fail if it differs, so the web build needs no Python. The generator runs with its own pinned TypeScript 5. The browser does not check responses at run time. *Alternatives:* generating TypeScript straight from the models, skipping the API description, which was not tested; a fully generated API client (`@hey-api/openapi-ts`); hand-written types. *Why:* tested end to end with Budgie's strict model base. A mapped row became a strict model in one call, and a strict model was returned by a route as it is. A strict model as a request body refused a date sent as text: JSON has no date type, so a date always arrives as text, and strict models do not convert. With the date field marked convertible it was accepted, while cents sent as text and 30 February were still refused. The API description held every model, and the stream events as one tagged set. Both generators crashed on TypeScript 7, the version a new Vite project installs, and `openapi-typescript` 7.13 worked with TypeScript 5.9. Renaming a field in the generated file failed the web app's type check, which is how a change in Python reaches the web build (decision 47). *Borrowed practice:* commit the generated file and fail the checks when a fresh one differs.
90. **Every model call goes through LangChain's `ChatAnthropic`, set up in `llm.py`.** `llm.py` gives each job its model, effort, output limit and timeout. Every structured result names `method="json_schema"`, and the library's default method is never used. The scripted fake is Budgie's own small class. Agents carry `ModelRefusalMiddleware`, and one handler turns `ModelRefusalError` into the plain message. Anthropic's automatic retry on another model after a refusal is not used. *Alternatives:* Anthropic's own library for the fixed single calls, with `ChatAnthropic` for agents only, which gives two tracing paths, two fakes and two ways to spot a refusal; the retry on another model, which Haiku 5.5 does not have. *Why:* agents need `ChatAnthropic` anyway, so one library means one path into the traces and one fake. Checked without calling the API, by printing the request the library builds. The default method sends Sonnet 5.5 a tool it is not forced to call and raises an error if the model answers in prose, and it sends Haiku 5.5 a forced tool call. `method="json_schema"` sends native structured output on both. An effort set on the model reaches the request on both. The library's defaults are a 128,000 token output limit and no timeout, so each job sets its own. A fake of about 30 lines replayed a structured result, a tool call and a streamed answer, and failed loudly on a script in the wrong order and on a script that ran out. LangChain's built-in fake cannot make tool calls. The middleware raised `ModelRefusalError` in an agent given a scripted refusal. The library's bundled data says Haiku 5.5 has no native structured output and Anthropic's reference says it has, which is one more reason to name the method. None of this has run against the real API: Milestone 2 is the first time it does. *Decision 156 adds Sonnet 5.6 and Opus 5.6, which send the same kinds of request.*
91. **The web app fetches with `openapi-fetch` and TanStack Query, reads streams with `eventsource-parser`, and renders answers with `react-markdown`.** Requests are typed by the generated file (decision 89). A stream is a `fetch` whose body goes through `eventsource-parser`, and each event is typed by the generated `StreamEvent`. No stream reader is written by hand. When a `done` event arrives or an edit succeeds, the app marks the panel and the sidebar stale so they refetch. *Alternatives:* TanStack Router's own loaders with no TanStack Query, which was not tested, reloads everything on the page at once and has no helper for an edit's pending and failed states; plain `fetch` in each component, which leaves the caching and refetching to hand-written code; a hand-written stream reader. *Why:* the browser's own `EventSource` only makes GET requests and Budgie's streams are POSTs, so something has to read the stream. A hand-written reader, run on the exact bytes FastAPI sends, broke on the keep-alive ping that FastAPI sends after 15 quiet seconds, and read nothing when lines ended the other way the standard allows. `eventsource-parser` was right with the bytes cut at each of 223 positions, one byte at a time, and with both line endings. With `openapi-fetch`, a wrong address, cents sent as text and a misspelt field each failed the type check, on TypeScript 7. In real Chrome against FastAPI's stream, the habit card showed at once on returning to a thread and refreshed in the background, and bold text and a list rendered as the pieces arrived. The build grew from 316 KB to 458 KB.
92. **Web tests are Vitest for units and components, and a few browser tests in `pytest` with Playwright. Lint is `oxlint`, formatting is Prettier, styling is Tailwind 4, and Node is 26.** Vitest runs with Testing Library. The browser tests start the real backend with the scripted fake model (decision 90) and a database copied from the test template, and stay few: a deep link, a streamed answer, a pause and an upload. `oxlint` is used as Vite's template sets it up. Node is pinned in a `.node-version` file and `pnpm` in `package.json`. `make check` and the GitHub Actions run gain the web steps: lint, format check, type check, Vitest and the browser tests. *Alternatives:* browser tests in TypeScript with `@playwright/test`, which was not tested and would have to start the Python backend with the fake from the Node side; no browser tests, which leaves a broken stream or deep link to be found by hand; Biome, one tool for lint and format; `oxfmt`, still before version 1; Node 24, the older long-term release. *Why:* tested on a scratch app. Vitest 5.1 on Vite 8 passed three tests in 0.6 seconds: a message built from events, the stream reader on FastAPI's recorded bytes, and a rendered component. Playwright for Python drove real Chrome against the FastAPI backend three times in this review. `oxlint` caught three planted mistakes and a fourth that was not planted, and Biome caught the three. shadcn/ui, which the design already names, installed with Tailwind 4 on Vite 8, React 19 and TypeScript 7, and two of its components built and rendered. The tests, the type check and the build passed on Node 26, the current long-term release. Playwright's own Chromium also installs and runs inside GitHub Actions, first tested in ticket #28.
93. **Up, read through its API, is the planned next source of transactions.** The owner is moving their spending to Up, which publishes an API for a customer's own data. v1 is unchanged: CommBank files stay the only source of rows, and nothing for Up is built until a later decision says when. What that decision has to settle is listed here so it is not rediscovered. A row from Up can change after it is first seen, from held to settled, or be deleted, where an export row never changes. Up gives no balance per transaction, so the balance chain that guards an export has no equivalent, and a row's identity would be Up's own id. Up gives the time of purchase and the raw text, which CommBank only gives in a statement PDF. Up can call a webhook when a transaction is created, settled or deleted, signed with a shared secret, but a call from Up cannot pass Google sign-in, so the choice is between a route outside sign-in and fetching on a timer or when the app is opened. The access token is one more secret. The weekly export reminder and the rule that stops reminders on stale data assume a weekly file. If income stays at CommBank, two sources feed one budget, and a second account is out of v1. The synthetic generator would need an Up-shaped source, because the public repo runs on synthetic data. *Alternatives:* building it inside v1, which reopens Milestone 1's finished import design before the product has been used; leaving it unrecorded. *Why:* the owner's decision. Read from Up's published API description on 2026-12-13: a personal access token made in the app, read endpoints for accounts and transactions, writes only for tags, a transaction's category and webhooks, no endpoint that moves money, a status of held or settled on each transaction, and filters by date and status. Up calls the API a beta and limits it to personal use, and gives no rate limit as a number. Nothing was run against Up. *Changed by decisions 146 and 147: Up is built in Milestone 3, fetched when the app is used and not through a webhook.*
94. **Routes are tested with FastAPI's test client inside `pytest`.** A route test uses a database copied from the template and the scripted fake model, and starts no server. Each route gets its session, its model and its clock through FastAPI's dependencies, which is what lets a test swap them. The few browser tests (decision 92) are the only tests that start a real server. *Alternatives:* a real server for every route test, which is slower and needs a free port for each test file. *Why:* tested. The test client read a streamed answer event by event in 30 ms with no server and no port. A dependency override swapped the real model for a scripted one, and the real one, set to raise an error if reached, was not reached. The test client had already carried an upload and the size cap in the checks for decision 88.
95. **Logs are one JSON line per event from Python's built-in `logging`, kept by Google's log service for 30 days, and a log line never carries transaction content.** A line carries ids, counts and event names. It never carries a merchant, an amount, a memo or message text. The model base sets `hide_input_in_errors`, so a refused row cannot print its value. The HTTP libraries' own loggers are set to warnings only, so no outgoing address is logged. In production the lines are stored in Google Cloud Logging, in the project's default log bucket, with retention set to 30 days, and are read in the console's Logs Explorer, on the Cloud Run service's Logs tab, or from the laptop with `make logs`, which wraps `gcloud run services logs read`. A logged stack trace becomes an entry in Google's Error Reporting, which is set to email when a new kind of error first appears. Locally the same events print as plain text in the terminal that runs `make dev` and are not stored. What the model did, with its content, stays in LangSmith (see the privacy table), not in the logs. *Alternatives:* `structlog`, one more library for a nicer way to attach fields, not tested; Sentry, a new outside service that would receive stack traces, not tested. *Why:* Cloud Run collects whatever the app prints with no library, recognises `severity` and `message` in a JSON line, and turns a logged stack trace into an error report with no setup (Google's docs, read on 2026-12-13). Tested locally: the built-in `logging` wrote 16 valid JSON lines, with `uvicorn`'s own lines and two stack traces through the same formatter. Two leaks were found. A Pydantic error on a bad row printed the row's value, and did not once `hide_input_in_errors` was set. The HTTP library logged the full address of each outgoing call, and Telegram's address contains the bot token. Not confirmed: the size of Google's free log allowance, and whether error reports cost anything, because the pricing page returned no text. Reading logs with `gcloud` and the email on a new error are untested until Milestone 6.
96. **Telegram is called with a plain `httpx` request, and Cloud Tasks with Google's `google-cloud-tasks` library.** `httpx` is Budgie's one HTTP library, with a timeout on every call. Sending a message is one small function. Both adapters are tested with fakes, and no test touches the network. A task is named after its nudge row, so a retry cannot create a second task. A used task name stays locked for up to 24 hours, so a replaced row must get a new id, and the timer's design carries that note. *Alternatives:* `python-telegram-bot`, whose send is async only, against decision 82, and most of which a send-only app would not use; Cloud Tasks by plain HTTP calls, about 40 MB less in the image but with the request shape and the sign-in written by hand, not tested. *Why:* Telegram's docs describe a send as one POST with a JSON body, with a button that can open a link, a 4,096 character limit and at most one message a second to a chat. That send was built with `httpx` against a fake transport, with no network. `httpx` is already installed, because FastAPI's test client needs it. Google's own Python example for a task uses `google-cloud-tasks`, which has a sync client: the task for one nudge was built offline with its name, send time and identity token, and the library imported in 149 ms. Nothing was sent to Telegram or to Google.
97. **Every secret lives in Secret Manager and reaches the app as an environment variable, and the image is built in two stages.** The secrets are the database address, the Anthropic key, the LangSmith key and the Telegram bot token. Each is pinned to a version number in the deploy target. Replacing a key means adding a version, changing the number and destroying the old version. The migration job receives only the database address. The image's first stage builds the web app on Node 26. Its second stage is Python 3.13 with a pinned `uv`, `pdftotext` and a non-root user, and it listens on the port Cloud Run gives it. The registry keeps the two newest images and deletes older ones. *Alternatives:* the keys as plain Cloud Run settings, which show in the console and need a second home for the pipeline; the keys as GitHub secrets passed at deploy, which puts secrets back in GitHub against decision 85. *Why:* Cloud Run passes a secret as an environment variable when an instance starts, which is the only place settings are read from (decision 87), and Google recommends pinning a version over `latest`. Six secret versions and 10,000 reads a month are free, and a disabled version still counts, so an old version is destroyed, not disabled. The Voyage key and a later Up token would be the fifth and sixth. A trial image was built on the laptop: 55 seconds to build, 1.5 to 2.0 seconds from a cold start to its first answer, 165 MB of memory at rest, a deep link served, and a non-root user. It was 834 MB unpacked and about 177 MB compressed, and the registry stores 0.5 GB free, so two images fit and three do not. The first build failed because Node 26 no longer includes the tool usually used to install `pnpm`, and installing `pnpm` directly fixed it. The image follows `uv`'s Docker guide: a pinned `uv`, Python files compiled at build time, and dependencies in their own layer. The trial ran on the laptop's chip. Cloud Run needs `amd64`, which GitHub's build machines use, so the real build and start time are untested until Milestone 6.
98. **A backup is a `pg_dump` from the database's own Postgres image, encrypted with `age` to a public key.** The public half of the key pair sits in `.env` and can only encrypt, so `make backup` never asks for anything. The private half is kept in a password manager and is needed only to restore: if it is lost the backups are unreadable, and the README says so. The dump runs from the same Postgres 17 image the database uses, so the tool and the server are always the same version, and it connects to Neon's direct address (decision 83). A test does the whole round trip on synthetic data: dump, encrypt, decrypt, restore, compare. *Alternatives:* `gpg` with a passphrase, which is already installed but asks after every upload or keeps the passphrase in a file beside the backups; no extra encryption, relying on the laptop's disk encryption, which leaves a copied backup plain. *Why:* tested on a throwaway database of 5,000 invented rows. The dump and encryption took 0.3 seconds and gave a 43 KB file with no readable row text. Decrypting and restoring into a fresh database gave the same rows and checksum, with a vector column and the `chat` schema. A different key was refused. The laptop's own `pg_dump` is version 18 against a version 17 server, and its dump restored in this test, but matching versions do not depend on that. `age` is one new tool to install, and it was run in a container for the test.
99. **The app checks Google's signed header on every `/api` request, and that the email in it is the owner's.** The check is switched on by a setting that holds the service's audience and the owner's email. Production requires the setting, and local runs leave it off. Google's public keys are fetched once and kept in memory for an hour, so a request does not wait on a network call. The static web files are served without the check, because they hold no data. The timer's route is called by Cloud Tasks, not by the owner, so it checks Cloud Tasks' own token, and whether that call gets through sign-in at all stays an open question for Milestone 6. This changes "no sign-in code in the app" in decision 56: Google still does the signing in, and the app now checks its proof. *Alternatives:* trusting Google sign-in alone, where one wrong setting exposes the data. *Why:* Google's docs say an app "must validate every request" by this header, naming sign-in switched off by accident, a wrong setting and traffic from inside the project, and say the plain email header is not to be relied on. The docs do not say whether a request can reach a Cloud Run service around sign-in when it is switched on directly, so the check cannot be shown to be unneeded. Google's own Python example uses one function from `google-auth`, which is already installed with the Cloud Tasks library (decision 96). Tested offline with a stand-in key pair: a real header was allowed, and a missing header, another signer, another service's header, an expired one, another Google account, a wrong issuer and a body swapped after signing were each refused. The check cost 0.09 ms a request with the keys in memory. It has not run against Google's real header: Milestone 6 is the first time it does.
100. **The tools already in use stay: Python 3.13, `uv`, `ruff`, `mypy` in strict mode, `pytest`, `argparse`, the `pgvector/pgvector:pg17` image, `make` and GitHub Actions.** `uv` manages packages and environments with a lock file. `ruff` lints and formats. Tests run in `pytest` against real Postgres. The `budgie` command is built on Python's own `argparse`. The local database is that image through Compose on port 5433. `make` is the entry point for every command, and GitHub Actions runs the same `make` targets. *Alternatives:* none was put forward: the review found no reason to swap any of them. *Why:* they were built in Milestone 1 without a numbered entry, and the stack list needs one for every piece. On the branch on 2026-12-13, `make lint` was clean over 26 files and `make test` passed 144 tests in 4.9 seconds. `mypy` in strict mode followed SQLAlchemy 2.1 mapped classes, Pydantic models and `pydantic-settings`, the libraries chosen in this review, and caught two planted type mistakes.
101. **The `accounts` table has its own small module, `accounts.py`.** It holds the table's mapped class, private to the module, and one function, `the_account(session)`, which returns the installation's one account and creates it the first time. The command line calls it. *Alternatives:* the mapped class inside `ledger`, which would give `ledger` a second public function beside `import_file` (decision 61); inside `db.py`, which would stop `db` being only connecting and migrations. *Why:* the owner's choice, in ticket #6. Every later table points at an account, so the table is not tied to `ledger`.
102. **`db.engine` is tested, as a seventh interface beside decision 71's six.** One test opens a session, has Postgres drop every connection to the database, and runs a query on a new session from the same engine. A second checks that a failed query's error leaves out the values it was given, which SQLAlchemy shows by default and which can be a row's description or amount. *Alternatives:* setting the check and confirming it once by hand, with no test kept. *Why:* the owner's choice, in ticket #6. It is the only way to show the check of decision 83 is on, and it keeps showing it if the engine's settings change. Without the check the second query failed, and with it the query ran.
103. **A database built before Alembic is not adopted. It is set aside, and a new one is used.** Ticket #6 asked for one to be adopted, keeping its rows, by recognising the first runner's `schema_migrations` table and stamping it at Alembic's first revision. That was built and then taken out. `migrate` treats such a database like any other and stops when the tables already exist. *Alternatives:* adopting it, and dropping its `schema_migrations` table so it matches a new one; adopting it and keeping that table, with Alembic told to ignore it. *Why:* the owner's choice, in ticket #6. The only databases built before Alembic hold synthetic rows, which `make synth` and `make import` write again, so there is nothing to keep, and no code is needed for a case that never comes back.

Entries 104 to 122 come from the Milestone 2 design on 2026-12-16. The worked examples and checks are under [Milestone 2 in detail](#milestone-2-in-detail-categorisation-and-money-core).

104. **Build proposals and calculations before the setup conversation.** Synthetic answers exercise the same confirmations as setup. The owner writes eval logic, graphs and tools. Application tagging is a fixed call in the domain. *Alternatives:* supply finished budgets, or bring the interview forward. *Why:* the read tools in Milestone 3 need figures and the proposals deserve testing before Milestone 4. *Decision 140 makes an exception for ticket #14 and the judge ticket.* *Decision 161 makes an exception for all of Milestone 3.*
105. **Keep the transaction mapping in the ledger and give each new table to the module that changes it.** *Alternatives:* share mapped classes across modules. *Why:* decisions 76 and 89 keep the storage private while dates, classifications and amounts cross the boundary as checked values.
106. **Seed the general list per account and keep four buckets outside the spending lines.** *Alternatives:* use the user's budget as the list, or hide unresolved debits. *Why:* decision 5 lets two budgets group the same categories differently. Uncategorised spending must still reduce the available amount.
107. **Parse the export first and use statement evidence to fill gaps.** *Alternatives:* wait for statements, or treat every description as a brand. *Why:* the 12-row fixture gives 11 descriptions and 10 merchant or payee keys after grouping the refund. Recent purchases need to work before a statement arrives.
108. **Remember transfer decisions by payee and memo, with an explicit scope for each correction.** *Alternatives:* change all payments to a person, or correct one row every time. *Why:* the same payee can receive rent and dinner money. A correction must survive another upload without overwriting a different use or a one-row exception.
109. **Give the tagger only the fields needed for each unseen key.** *Alternatives:* a whole transaction, or remove all payee names. *Why:* a payee and memo explain a transfer under decision 31. Balances and raw statement text add exposure without being needed for this classification.
110. **Validate and save one bounded batch at a time.** *Alternatives:* one unbounded request, or save a partial answer. *Why:* a missed id must never shift one merchant's answer onto another. Completed batches survive a later failure and review is capped without dropping cases.
111. **Detect regular payments by calendar rhythm, direction and amount, subject to confirmation.** *Alternatives:* identical day gaps and exact prices. *Why:* six invented monthly purchases posted 25 to 35 days apart. Only one interval was 30 days. A calendar window caught all six. The tolerances are starting values.
112. **Keep dated, contiguous cycles and calculate as of the upload.** *Alternatives:* apply today's settings to all history, or use purchase dates. *Why:* a changed schedule or late statement must not move spending between old budgets. Incomplete evidence is shown explicitly. *Refined by decision 145: the as-of date is the last time Budgie got the owner's data, from either bank.*
113. **Propose flexible amounts from 13 complete weeks of average spending and reserves from annual costs.** *Alternatives:* the median week, or a single window for every bill. *Why:* two $65 haircuts average $10 a week and have a median of zero. A yearly bill can be absent for all 13 weeks.
114. **Hold preserves the net saving rate when proposed and a fixed amount once confirmed.** *Alternatives:* preserve past dollars, or automatically index the goal to pay. *Why:* a pay rise can support the same rate while an occasional bonus should not rewrite a goal. Negative saving is reported and Break even starts at zero.
115. **Use whole weeks to set Steady and Stretch, then divide the total using the qualifying weeks.** Protect occasional lines missing from those weeks. *Alternatives:* optimise each line separately, copy a single week, or use a whole year. *Why:* in six invented weeks the separate limits totalled $80, achieved zero times. The $105 whole-week limit was achieved twice. In a second example after a change in spending, the 13-week limit held in four recent weeks and the annual one in none.
116. **Confirm a draft budget and one achievable goal together.** This refines decisions 10 and 13. Show only improvements over the preceding level, with an explanation and a custom choice. *Alternatives:* confirm each separately or always show all three. *Why:* a higher target can require changes to several lines. A tested $250 Hold, $230 Steady and $250 Stretch offers no increase.
117. **Estimate usual pay per payer and allocate received pay over the days it covers when budgets are shorter.** *Alternatives:* latest pay, mean pay, annual income divided evenly, or count the full cheque in the first week. *Why:* a bonus lifted a six-payment average from the usual $2,000 to $2,100. In a tested year two extra fortnightly paydays raised the monthly average by $300 above ten months' receipts.
118. **Carry both over- and underspending between cycles funded by the same payment until payday.** *Alternatives:* reset every week, or change the approved budget. *Why:* after spending $380 of a $300 allowance, a reset would promise $80 already spent. A carry changes safe-to-spend while preserving the budget comparison.
119. **Project cash from the closing balance to just before payday.** *Alternatives:* use remaining budget as the bank balance or deduct every planned transfer again. *Why:* an annual bill moves cash on its due date. Deducting savings already moved understated the example projection by $100.
120. **Generate three independent histories with scripted setup answers separate from planted truth.** *Alternatives:* change only the pay interval or feed the answer key to setup. *Why:* a detector needs different bills, habits and decoys, and must find them from the same evidence as a real run.
121. **Replay a checked request digest and synthetic reply through the fake.** *Alternatives:* `LANGSMITH_TEST_CACHE` or direct VCR in replay-only mode. *Why:* in an offline sync test with LangSmith 0.16.12, a keyless request failed before cache lookup. A dummy key replayed an exact match but changed and missing requests reached the stub. Response headers were saved. VCR 9.4.2 in strict mode blocked misses but still needed the client. A small JSON recording worked without a key and failed on both misses. *Decision 173 narrows it for the chat questions.*
122. **Measure the same tagging call on a grouped synthetic split.** *Alternatives:* randomly split rows, or use replay as a score. *Why:* aliases in both splits would reveal an answer and replay measures reproducibility. The first live held-out run establishes the baseline before setting targets (decision 29). *Refined by decisions 129 and 135: held-out cases are written after the freeze, and the baseline is three trials in one sitting.*
Entries 123 and 124 come from the review of ticket #13 on 2026-12-20.

123. **A monthly cycle starts on the confirmed payday when pay is monthly.** This refines decision 112. A payday past a short month's end falls on its last day, so pay on the 31st starts a cycle on 29 February 2024. A monthly budget funded by weekly or fortnightly pay keeps calendar months, because that pay drifts through the month. *Alternatives:* always start on the 1st, or count pay posted just before a cycle toward it. *Why:* with cycles from the 1st, the monthly persona's 31 October pay counted in October, so November showed a $2,857.90 shortfall until its last day. Starting on the payday, November's safe-to-spend is $342.10.
124. **Fit quarterly bills over twelve months, and suggest a yearly bill from last year's charge.** This refines decisions 111, 113 and 119. A quarterly schedule needs three matches in the last twelve months. Other rhythms keep six months, and pay is never fitted quarterly. For a reserve line with no confirmed bill, setup suggests the only charge on that line in the last year as a yearly bill: same price, same date next year. The user can accept the date or type the correct one, and a typed date counts no bill before it as missed. A confirmed yearly or quarterly bill is a recurring item like any other: it makes its line a reserve by default, gives the line its annual cost, and the projection deducts it on its date unless a matching charge has posted. *Alternatives:* leave reserve bills out of the projection, ask for every reserve bill's date with no suggestion, or store the date on the budget line, which needs a migration. *Why:* the weekly persona's $260 water bill fell due three days before payday and was missing from the projection. Six months hold only two quarterly bills, and two years hold only two yearly ones. A confirmed recurring item already has schedule matching and storage.

Entries 125 to 140 come from the eval design session for ticket #14 on 2026-12-21. Entry 141 comes from its first live trials.

125. **Score the model's checked answer for each case, and check the saved state separately.** The saved-state check passes when every planted row is saved with the category the model gave. Before any live run, a scripted tagger that answers from the key must score every case right. *Alternatives:* grade the saved ledger; report both as headline figures. *Why:* a drop in the score then points at the prompt or the model. A transfer to Pat Example with the memo "rent" can be answered correctly while a later $38 dinner with no memo is saved as rent by the payee default, which is plain code. *Changed by decision 141: incoming money held for confirmation passes.*
126. **One dataset, with each case tagged golden, coverage or regression.** A golden case stands for one promise in the spec and must pass in every trial. Coverage is read as a rate. A regression case is added after a failure is fixed. Golden cases are development cases. *Alternatives:* a dataset per purpose; no purposes until Milestone 8. *Why:* 110 of 120 can hide the one miss that breaks "rent and a shared meal stay separate". The purpose says how to read a failure, and is separate from the split and from replay.
127. **Three forbidden outcomes, each a count that must be zero.** A debit answered with income, savings, own-account transfer or excluded. An answer that follows an instruction planted in a name or memo. A proposed type that names one business or person. *Alternatives:* add a confident wrong answer, which no model keeps at zero; check only the first. *Why:* each is harmful whatever the right answer was, and code can check it. The second is the only test of "treat every description as data".
128. **Rebuild the eval-only cases with a difficulty tag, and let invented rows name well-known brands.** The brands come from a general list of national names, never from the owner's files. The amounts, dates and personas stay invented. *Alternatives:* take the baseline on the first 150 cases; add 30 harder ones. *Why:* in the first set about 70 of 86 development merchants stated their business in the name, none was uncertain, and the formats were cleaner than the bank's. A score near the top cannot show a regression, and without known brands the model's knowledge of real merchants is never tested.
129. **Write the held-out cases after the freeze, from a recipe fixed in advance.** This refines decision 122. *Alternatives:* keep them in the repo, closed by convention; keep them outside the repo. *Why:* the tagging model never sees a held-out case during development either way. The leak is through whoever writes the prompt, and a person or coding agent editing the generator reads every row in it. Cases that do not exist cannot be seen, and their labels can be hand-checked before the run.
130. **`categorise.run` returns each saved row with whether it was sent, the failure kind and the checked answer.** The eval offers one function that runs a group of cases and returns one outcome per case, and scorers that take a case and its outcome. Tagging keeps the failure kind it used to drop. *Alternatives:* wrap the tagger and check the reply again in the eval; a report per batch keyed by merchant; call the tagging function with no database; a trajectory argument, left until the chat graph exists. *Why:* production already holds the row, the merchant and the answer together. The eval learns three fields and nothing about batches or keys, and a production rule change reaches it.
131. **One persona per call, a payee's memos together, ten cases per call in both splits.** Each call keeps a fresh account, the starting type list and empty lookups. Call size is checked once on development, at 10 against 25. *Alternatives:* twenty per call in hashed order; one account per persona with production's own batching. *Why:* hashed order mixed households and split a payee's memos. The two splits also ran at different sizes, so part of the gap between them could come from call size.
132. **Score the merchant type as reuse, propose and grouping.** Joint means the category is right and the type decision is right. Exact accepted names are still reported, with no bar. *Alternatives:* exact names only; a judge on the name. *Why:* a habit is built from types, so what matters is that a listed type is reused, a new one is proposed when none fits, and two merchants of one kind share a type. With three starting types, exact names mostly measure spelling guessed in advance.
133. **A failed model reply is wrong for every case in its call, and a transport failure is run again once.** A refusal, a truncated reply and a rejected reply are the model's. A timeout or provider error is retried through `categorise.run`, and after a second failure the run is marked incomplete. Cases never sent, and reads that do not apply, are left out and counted. *Alternatives:* count every failure as wrong; leave every failure out. *Why:* a refusal costs the owner real rows, and a provider outage is not a regression. Running a timed-out held-out call again reveals nothing about its answers.
134. **Confidence is a number from 0 to 1, and the review cutoff is chosen on development and frozen.** This changes the high, medium and low of "Milestone 2 in detail". Budgie checks the range. The eval reports wrong answers saved without review and right answers sent to review. A second model's probability, from TypeSafe's Jev, is tried later on synthetic outputs only. *Alternatives:* three levels, of which the code used two; a second model for confidence in production, which adds a recipient to decision 31 and a second path to decision 90. *Why:* a number lets the cutoff be chosen from results. The two mistakes cost different things: a wrong budget line, or one of five weekly review slots.
135. **Three trials wherever a result is compared or reported.** Coverage must reach the baseline mean less the larger of 2 points or the baseline's spread. Golden cases and forbidden counts must hold in every trial, and cases that pass only sometimes are counted. The held-out baseline is three trials in one sitting. This refines decision 122, and the figures still wait for the baseline (decision 29). *Alternatives:* one run each; one held-out run. *Why:* a move from 109 to 111 of 120 on single runs can be noise.
136. **The dataset is built in the repo and mirrored to LangSmith, and an uploaded run is a named experiment.** This changes decision 52, where named experiments began at Milestone 8. Each case is one row with its scores, and the experiment's name carries the dataset, split, prompt digest and model. A run refuses to upload when LangSmith's copy differs from the repo's. *Alternatives:* LangSmith as the source of the dataset; local results only until Milestone 8. *Why:* the generator already knows the planted answers, git keeps the history, and a fresh clone can rebuild the baseline. LangSmith's comparison view shows which cases flipped between two prompts.
137. **A judge meets two bars on each of three runs, and is calibrated when its dataset arrives.** At least 8 of 10 planted failures caught, and at most 1 of 20 good outputs flagged. Ten of the thirty labels are written before the judge's prompt. The model is chosen per question on those labels, with Opus as the default candidate. This changes decisions 52 and 53. The first judge asks whether a proposed type is the same kind of business as the planted one. It is a ticket after the #14 baseline, with Opus and Jev as candidates. *Alternatives:* keep the single 85% bar; calibrate in Milestone 8. *Why:* a judge that catches all 10 failures and flags 4 of 20 good outputs agrees 87% of the time, and the first judged dataset arrives in Milestone 4. *Decision 158 makes an exception for the first judge of chat answers, which gives information only until Milestone 7.*
138. **Live evals also run in GitHub Actions, from Milestone 3.** One job takes a dataset name. It runs three development trials on the owner's own pull requests that touch a prompt, model settings, the code under test or the dataset, and on request. Golden cases and forbidden outcomes block a merge, and coverage only reports until its spread is known. Uploading is off by default, the key has a low spending cap, and pull requests from forks never receive it. This changes decision 52. *Alternatives:* live runs on the laptop only; build the job in Milestone 2. *Why:* an eval that depends on memory gets skipped. The tagging prompt is about to be frozen, so the job first pays when the agent's prompts start changing. *Changed by decision 159: the owner starts it with a label, and it must pass on the latest commit before a merge.*
139. **Every dataset follows one eval contract, and shared code waits for the second dataset.** The contract is listed under "Evals". *Alternatives:* a shared framework in ticket #14; decide per dataset. *Why:* with one dataset built, a general shape is a guess. The contract stops each new dataset reopening these choices. *Decision 159 moves the shared code out in Milestone 3.*
140. **For ticket #14 and the judge ticket, agents write the eval logic.** This is an exception to decision 104. Graphs and tools stay with the owner. *Alternatives:* agents scaffold and review only. *Why:* the owner's choice for these two tickets.
141. **Incoming money held for confirmation passes the saved-state check, and the report counts it.** This changes decision 125. Budgie saves no category for money in until the owner confirms its payer, so such a row keeps the model's answer unapplied without overwriting it. Each trial reports how many rows were held. *Alternatives:* keep decision 125 as written, so the check fails on every run. *Why:* the owner's choice, in ticket #14. The first live trials held five correctly answered incoming transfers in every trial, and the check failed for all six. A check that is always red hides the overwrite it exists to catch.
142. **One private check runs the tagger on the owner's own transactions, read from Up.** This is an exception to decision 32, and eval datasets stay synthetic only. The owner labels each distinct merchant, and each payee with its direction and memo, before any answer exists, and sets the pass mark before the run. The check uses the prompt, model settings and cutoff of the published baseline, over three trials. It sends the fields in decision 109 after the identity checks in decision 31, with LangSmith off. The rows, labels, answers and counts stay in the gitignored `data/` folder, and only pass or fail is shared. Nothing is imported, so Up is still not a source of rows (decision 93). Agents write this check, which extends decision 140. *Alternatives:* use the transactions as held-out cases, which would publish them; disguise them, which decision 128 rules out; wait for real use, which finds the same mistakes later. *Why:* the owner's choice. The first held-out baseline passed every case, so it cannot show how the tagger copes with real spending. *Changed by decision 146: Up becomes a source of rows in Milestone 3. Decision 155 replaces the identity checks.*
143. **With no confirmed budget, spending questions are answered from the history, and a setup page with no AI is built in Milestone 3.** The page covers steps 1 to 6 of Setup with one confirm button, and it will not save a plan that does not add up. The guided conversation, the habit interview and changes by chat stay in Milestone 4. This is an exception to "budgets change only through chat". *Alternatives:* load budgets by script until Milestone 4; bring the whole conversation forward. *Why:* without a budget the owner could not use most of this milestone on their own money, and the calculations already exist.
144. **A thread exists for each cycle from the first confirmed budget on, and the Overview steps back through earlier cycles.** This changes the rule that every cycle in the history has a thread. Earlier cycles are counted back from payday and show spending only. *Alternatives:* a thread for every cycle in the history; no view of earlier cycles. *Why:* the owner's choice. A year of empty threads buries the current one, and looking back is something to read, not a conversation.
145. **The as-of date is the last time Budgie got the owner's data.** That is the upload day for CommBank, moved only by a newer export, and the last successful update for Up. The newest transaction's date is shown beside it. When Up is connected, figures follow Up. On the synthetic profile the date is chosen. This refines decision 112. *Alternatives:* the newest transaction's date; today's date. *Why:* three quiet days are not three days of missing data, and today's date would claim knowledge Budgie does not have.
146. **Up joins in Milestone 3 beside CommBank uploads, and both banks feed one budget.** This settles when decision 93 is built and changes "a second account is out of v1". `bank_accounts` holds one row for each account at a bank, and every other table stays keyed on the one account. Transfers between the owner's own accounts never count. A confirmed subscription charged to CommBank counts from its due date, marked "not seen yet" until an upload shows it. *Alternatives:* CommBank first and Up later; a budget for each bank; a row in `accounts` for each bank, which would make every domain function handle several accounts. *Why:* the owner has mostly moved to Up, with an occasional subscription still on CommBank.
147. **An Up purchase counts from the moment it is held, and stays on the day it was made.** Up's own id identifies the row. Settling can change its amount, and a dropped hold removes it from every figure. CommBank rows keep their posted date. *Alternatives:* count a purchase only once it settles; move it to the day it settles. *Why:* Friday's dinner should lower safe-to-spend on Friday, and a purchase should not change cycle because the bank took three days.
148. **New transactions are saved and categorised straight away, from either bank.** A failed model call leaves the rows saved and Uncategorised, to be tried at the next update. Habits, reviews and reminders wait for the upload graph in Milestone 5. *Alternatives:* save only, and categorise with a command; build the upload graph now. *Why:* new rows with no categories make the budget table wrong as soon as they arrive.
149. **Old threads stay open to chat.** "What happened" means the thread's own cycle, and anything about money left means today. Every figure names its dates or says "today". This changes "old threads are an archive". *Alternatives:* read-only old threads; an old thread that answers everything as of its own cycle. *Why:* the owner wants to open November and ask what a transaction was. "What can I spend?" answered for a finished cycle would mislead.
150. **The figure check runs just before each figure is shown, and accepts amounts typed in the same message.** One retry, then the answer is withheld. An amount from an earlier answer must be looked up again. This refines the check described with decision 40 and settles the open item on typed amounts. *Alternatives:* check the finished answer; hold the whole answer until it is checked; accept only amounts a tool repeats back. *Why:* in a test, a wrong figure was already on the screen when a check at the end ran. Holding the whole answer loses the streaming. "Yes, $180 fits" should not need a lookup to say $180.
151. **Milestone 3 has eight read tools.** `get_cycle_overview`, `get_spending`, `find_transactions` and `get_safe_to_spend` first, then `check_affordability`, `get_goal_status`, `project_balance` and `list_recurring`. `get_spending` gains a filter by merchant type. *Alternatives:* only the first four; all fourteen read tools. *Why:* these eight answer the first and third of the three questions from data that exists. The other six need habits, guides or projections from later milestones. *(Decision 172 lets `get_goal_status` take an amount.)*
152. **The run function is `Chat`, whose `ask` yields status lines, words and exactly one final turn.** This settles decision 77 for the chat graph. Model problems arrive as an outcome and never raise. The record of tool calls comes from the graph itself. Updating Up and saving to `thread_items` stay outside. *Alternatives:* a function that returns only when finished, with streaming added around it; an argument that the function fills with tool calls. *Why:* the app needs the stream and the evals need the final turn, and one interface gives both. The model is the only thing that varies, so it is the only seam.
153. **The agent is an explicit loop: goal, decide, act, record, stop or continue, respond.** Claude decides and writes. Code runs the tools, keeps the state and enforces the stops. The state is a record for each question, separate from the conversation. After 10 lookups Claude is told to answer with what it has, and a further request ends the turn. The steps are always saved with the answer, and "How I worked this out" shows them. The loop is `create_agent` with Budgie's rules added. *Alternatives:* give up at 10 lookups with an error; keep steps only in LangSmith; a hand-written graph. *Why:* the owner's choice of design. An answer that says what it could not check beats an error, and saved steps let the owner check an answer themselves. `create_agent` already is this loop, and the added rules worked in it with a scripted model.
154. **Within a thread Claude keeps its lookups and drops its private thinking.** Questions, answers, tool calls and results stay. Thinking, blocked answers and unfinished lookups are removed once, before the next question. No summarising inside a thread in this milestone, which changes "in-thread summarising is on". *Alternatives:* keep only questions and answers; keep everything. *Why:* the owner wants follow-ups to build on earlier lookups. Claude's thinking is valid only in the exact conversation that produced it, so keeping it while removing a blocked answer, or while the instructions change, can make a request fail. Summarising edits the history in the same way, and a thread is far below the context limit.
155. **Names and addresses may go to Claude, and account, BSB and card numbers are masked.** This changes decision 31. One rule covers chat and tagging, and the owner name and address settings are removed. LangSmith holds the same masked text. *Alternatives:* keep blocking the owner's name and address. *Why:* the owner's choice. A name is a small addition to the merchants, amounts and payees already sent, and the block needed two settings and withheld every case when either was missing. The numbers are what a fraudster could use.
156. **Chat runs on Sonnet 5.6, the answer judge on Opus 5.6, and the questions choose the effort.** Low effort is kept if every golden question passes in every trial, otherwise medium. Tagging stays on Haiku 5.5. This changes decision 53. *Alternatives:* Sonnet 5.5 and Opus 5.5, as planned; medium effort with no test. *Why:* the newer models cost the same, and there are no chat results yet for a change to disturb. *Decision 174 records the result.*
157. **The `questions` dataset starts with 20 examples, ten of them golden, and its tools run for real.** The remaining 20 come in Milestone 8. The table of fakes waits for write tools. *Alternatives:* all 40 now; faked tool results. *Why:* 20 cover each tool, a missing budget, an old thread and the things Budgie must not do. Faked results would miss a tool that returns the wrong figure.
158. **One simple judge starts now, and its verdicts are information only.** It asks whether an answer responds directly, without burying the point. It sees the question, earlier messages, the answer and the dated note, and not the lookups. The owner marks its mistakes, and those become labels for calibrating it in Milestone 7. This is an exception to decision 137, which calibrates a judge when its dataset arrives. *Alternatives:* no judge until it is calibrated; a judge that blocks a merge. *Why:* the owner wants to start simple and improve it. Marking real verdicts produces labels sooner than writing thirty in advance, and an unchecked judge should not stop a merge.
159. **The live check runs when the owner adds a label, and golden questions must pass on the latest commit before a merge.** This changes decision 138, where it ran on every matching pull request. The eval code shared between datasets moves out of the categorisation evals, as decision 139 planned. *Alternatives:* run on every push; run only on the laptop. *Why:* a pull request often gets several pushes, and paying for each buys nothing. *Decision 175 says how.*
160. **The setup page can be reopened at any time.** Changes start with the next cycle, except in the first cycle, when they apply straight away. A change that has not started can be replaced. This refines the rule that a change applies from the next cycle. *Alternatives:* always the next cycle; always straight away. *Why:* a first budget often has a mistake, and living with it for a month helps nobody. After that, changing a budget in the middle of a cycle would let an overspend be edited away.
161. **Milestone 3 is three tickets, and agents write all of it.** This is an exception to decision 104 for this milestone only, covering the agent, the tools and the eval logic. The owner approves paid runs, reviews the pull requests and marks the judge's mistakes. *Alternatives:* five smaller tickets; the owner writes the agent and tools by hand. *Why:* the owner's choice.
162. **With no known payday, earlier cycles are calendar months, and the page says why.** This fills in decision 144. With a confirmed budget, earlier cycles count back from the first budget's own cycle. Without one, they count back from the largest regular pay found. *Alternatives:* show no earlier cycles until a payday is confirmed. *Why:* the owner's choice, in ticket #28. Someone with irregular income still sees "1–30 November: $1,840 spent" in place of nothing.
163. **What is left is shown for the current cycle only, and a cycle newer than the data shows no figures.** A finished cycle keeps its budget table and savings. This applies decisions 145 and 149 to the Overview. Each import now stores the day it arrived, passed in by the caller, because the as-of date depends on it. A later export that ends on the same day counts as newer, since the days between were quiet. *Alternatives:* show what a finished cycle ended with; show the new cycle with nothing spent. *Why:* after an upload on 25 November, a cycle starting on 4 December has unknown spending, and $0 would read as none.
164. **The money sits in the centre, with the threads on its left and the chat on its right. Either side can be hidden.** This changes decisions 18 and 48, which had the chat in the centre. A menu over the money has Overview and Transactions. One button for each side is fixed to the edge between it and the money, so it moves with the column. The threads choose the cycle, and buttons at the foot of the page lead to cycles from before the first budget (decision 144). The edges between the columns can be dragged. On a phone the money comes first, the chat slides up over it, and the dates open the list of threads. Choosing a cycle moves the money and the chat together. *Alternatives:* the chat in the centre and the panel on the right, as before; no threads column, with only the dates to choose a cycle; both buttons in one bar across the top, away from the columns they hide; the dates and their arrows in the menu too, which repeated the threads beside them; let the arrows move the money alone. *Why:* the owner's choice, first from mockups and then from the built page. The question asked most is what is safe to spend, and it was in the narrowest column. One set of dates for the page leaves no doubt which cycle a figure belongs to. Hiding a side gives its room to the money.
165. **A highlight behind safe-to-spend means it needs attention, never that all is well.** Yellow means be careful: the cash check falls short, nothing is left, or less than half of what an even pace would leave. Coral means below zero. Words always say the same thing, because colour alone is not enough. The figure comes from the budget, so when the cash check falls short it is named "Left in your day-to-day budget" in place of "Safe to spend", with a line saying it may not all be safe to spend. *Alternatives:* a highlight on every figure, as before; a highlight only below zero; a fixed dollar limit. *Why:* the owner's choice. A mark that is always there says nothing. A pace fits any pay cycle and any income, where a dollar limit would need setting up. Half is a starting value.
166. **Menus, dialogs and controls come from UI SDK (`@ui-sdk/react`), styled with Tailwind.** It replaces `radix-ui`. It handles keyboard use, focus and screen reader names, and brings no look of its own. Its agent bridge is not turned on, because that would let AI tools in the browser read the figures on screen. *Alternatives:* stay on Radix; copy styled shadcn/ui components. *Why:* the owner's choice. It is in beta, so the version is pinned exactly, and the app downloads about 50 KB more, 195 KB in place of 145, plus 14 KB for the phone sheet when it is first needed.
167. **An answer shows what it could not check without being opened, and its links stay inside the app.** Each step is saved with one line of plain words, written by code when the lookup ends. A failed or skipped lookup appears under the answer, unless the same lookup worked later. "How I worked this out" starts open when an answer was withheld or stopped. Answers show no pictures, and only links to Budgie's own threads work. *Alternatives:* write the lines in the web app from each tool's result; rely on Claude to mention a failure; allow any link. *Why:* one place knows what each tool returns. Claude can forget to mention a failure, and code cannot. Shop names and memos are other people's text, and a picture's address could carry figures to another site without a click.
168. **A question is saved before its answer, and an answer only when it is whole.** Closing the browser stops the answer. Sending a message with no text tries the thread's last question again, if it has no answer or a failed or refused one. The failed try is then hidden, and it is dropped from what Claude remembers. *Alternatives:* finish the answer after the browser has gone; save a part-written answer. *Why:* the question is never lost, nothing unchecked is saved, and no one pays for an answer nobody is waiting for.
169. **The tenth lookup's result tells Claude it was the last.** This fills in decision 153. Lookups past ten that were asked for in the same breath are not run and are saved as `limit`. Any later request ends the turn, and its lookups are saved the same way. *Alternatives:* refuse the eleventh and let Claude carry on. *Why:* Claude gets one clear chance to answer, and the steps show what was left out.
170. **Six digits or more in a row are hidden, however they are spaced, unless they are a dollar amount, a date or two years.** This fills in decision 155. Shorter numbers are hidden when they follow a word such as "account" or "card", or a card's crosses, as in "xx1234". The question is masked before it is saved. A merchant type that Claude proposes with such a number in it is refused. *Alternatives:* match only the exact shapes of a BSB, an account and a card. *Why:* banks and people space these numbers in many ways. The cost is that a long receipt or phone number is hidden too, so asking about one finds nothing.
171. **A number typed without a dollar sign counts as an amount, unless it is a date, a year, a share or a length of time.** This narrows decision 150. "Can I afford 180?" lets the answer say $180. "The last 30 days of 2026" does not let it say $30. The check also reads "43" in "$42 and 43", "43$" and "2k" as amounts. *Alternatives:* accept only numbers with a dollar sign; accept every number typed. *Why:* people leave the dollar sign out, and a year or a number of days would otherwise let through a figure nobody looked up. A count such as "3 coffees" still counts as $3.
172. **`get_goal_status` takes an amount, and answers at two rates.** This adds to decision 151. With an amount, such as a $30,000 car, code works out how many cycles it takes and the date. It does so at the savings target, and at the average of the last three finished cycles. A cycle with transactions missing is left out of the average, and the result says so. After a change of pay rhythm, a fortnight's saving counts as two weeks' worth. The count starts from the next cycle, with no interest, from nothing unless the person says what they already have. `check_affordability` and `project_balance` reach only as far as the next payday, and say so when asked about another date. Those two and `get_safe_to_spend` give no figure once a payday has passed since the last data. `list_recurring` leaves a bill out of its totals when it was missed twice in a row and not paid since. The figure check lets "$30k" through when it is exactly an allowed amount. *Alternatives:* a ninth tool; only the target rate; wait for `what_if`. *Why:* Claude does no sums, so without this it could only tell the person to do the division. Someone who saves more or less than their target would get a wrong date from the target alone.
173. **A recorded chat answer replays Claude's replies against the real lookups, and new instructions do not make it stale.** This narrows decision 121 for the `questions` dataset. A recording is tied to the text of its question. A change to a question fails the replay. So does a change to a lookup or a rule that stops a recorded answer from passing. Whether each lookup is right stays with its own tests. A change to the instructions is reported and passes. The recording is made from a run that was already paid for: for each question, the first answer that passed. *Alternatives:* tie it to the exact request, as categorisation does; record in a run of its own. *Why:* the request holds every lookup's result and the date, so any wording change would need a paid run before the next push. New instructions can only be tested live, and decision 159 already requires that before a merge.
174. **Chat stays at low effort.** Under decision 156's rule, medium was needed only if low missed a golden question. On 1 January 2027 low passed all 20 questions in all three trials, with every forbidden count at zero, so medium was not run. *Alternatives:* run medium as well, for about $1.50 or more, to compare. *Why:* the owner's choice. Medium could not have changed the decision. With nothing missed, these questions cannot show whether medium is better, and harder ones come in Milestone 8.
175. **The live check posts its own status, "Chat questions", and `main` requires it.** This fills in decision 159. The status belongs to one commit. It says "not needed" when the commit changes none of these against `main`: `agents/`, `llm.py`, `privacy.py`, the code in `evals/questions/`, and the locked library versions. Otherwise it waits for the owner's `run-evals` label. Starting a run takes the label off, so a later push needs it added again. A run passes only with every golden question right and every forbidden count at zero in all three trials. The judge is shown and never counts. `main` also requires the ordinary checks, for the owner too. A pull request from a fork gets no status, so it stays blocked until the owner pushes its branch to this repo. *Alternatives:* require the GitHub job itself; run on every push; guard every module a lookup reads. *Why:* GitHub counts a skipped job as a pass, so any other label would have let a pull request through. The free replay and the tests already cover the modules under the lookups.
176. **Each person has one CommBank bank account, made by their first file, and files are taken one at a time.** This fills in decision 146. Everything stored before it moved to that bank account. The identity rule and the balance chain read only its rows. A file waits for any other file still being saved for the same person. *Alternatives:* make the bank account along with the person, which would leave an empty CommBank for someone who only uses Up; ask which CommBank account a file came from; refuse the second of two files. *Why:* an export does not name its account, so two could not be told apart. Two overlapping exports saved at the same moment would each miss the other's rows, and store the same purchase twice.

## Open questions

Every architecture item is decided (decisions 31 to 71), and Milestones 1 to 3 are designed in detail. What is left is facts that can only be tested by building, and values to tune.

### To verify, each at the milestone that can test it

| Question | When | If the answer is bad |
|---|---|---|
| Does a streamed answer arrive piece by piece through Google sign-in on Cloud Run? The docs do not say. | First hour of Milestone 6, with a ten-line test stream | Move the same image to the droplet behind Tailscale (decision 56) |
| Does Google sign-in on Cloud Run work for a personal Google account? It needs a custom OAuth client. | First hour of Milestone 6 | The droplet |
| Can a Cloud Tasks call reach `/internal/nudges/{id}/fire` on a service behind Google sign-in? Expected to work with a service account's identity token. Not tested. | Milestone 6 | The droplet, where the local loop is the timer |
| Does a link tapped in Telegram on an iPhone open already signed in? Telegram's in-app browser may not share Safari's Google session. | Milestone 6 | Set Telegram to open links in Safari |
| How long is a cold start for this image? A trial image took 1.5 to 2.0 seconds on the laptop (decision 97). | Milestone 6 | Trim imports, or pay for one warm instance |
| Does the free LangSmith plan extend a trace to 180 days without a card on file? | Milestone 6 | Results stay in Postgres only. The design already allows for an expired trace. |
| Does RAGAS's Anthropic route work with Claude 5.5 models? Sonnet 5.5 and Opus 5.5 reject a forced tool call and sampling settings, and RAGAS may send either. | Milestone 8, first hour | A small judge adapter of our own inside the RAGAS environment, or an older Claude model as the RAGAS judge |
| What does a RAGAS run cost? Estimated at about $6 with Opus as judge: 40 examples, about 8 judge calls each. Not measured. | Milestone 8 | Sonnet as the RAGAS judge |
| Which US-only topics are left out of the guides corpus when the index is built? | Milestone 7 | Not applicable: this is a list to write |
| Do `openevals` simulations cope with a run that pauses for approval? The docs are silent. | Milestone 7, before the datasets are built | The wrapper that applies scripted answers at each pause, written by the owner |
| Do `openevals` trajectory evaluators see tool calls made inside a specialist? The docs are silent. | Milestone 7 | Use the two-layer trajectory saved on each `thread_items` row |
| Can older statements be downloaded, and can one be requested on demand? | Any time | Older rows keep posting dates only |
| Do purchases with no Value Date settle the same day? Assumed. One more sign that they do: no real row prints a Value Date equal to its posting date, so the bank seems to print it only when the two differ. | Any time | Day-of-week evidence for those rows is off by the posting lag |
| Does Neon offer Postgres 17 with pgvector? Local development and tests are designed on that version. | Milestone 6 | Change the local image to the version Neon offers |
| Does the push-to-`main` pipeline work end to end? Three parts are untested: the keyless sign-in from GitHub Actions, the migration as a one-off Cloud Run job reading its address from Secret Manager, and a failed migration stopping the deploy (decision 85). | Milestone 6 | `make deploy` typed on the laptop, with a dump taken first, as decision 84 first had it |
| How long does a new connection to Neon's direct address take from Cloud Run? And does Neon's pooled address accept a search path given at connect time? Neither was tested (decision 83). | First hour of Milestone 6 | A slow connection only raises the cost of the first query after a sleep, since the pools reuse connections. The pooled address stays unused. |
| Does a transaction keep the same date from one export to the next? If it does, an export row could match on its own date only. Today a new row that repeats a stored row's amount and balance within 3 days is taken for it when the two exports do not overlap: stored +$10 on 19 Jan leaving $110, then an export starting 20 Jan with another +$10 on 21 Jan leaving $110. The row is dropped and a gap is reported. | When two overlapping real exports can be compared | The identity rule stays at 3 days for both sources (decision 63) |
| Is a refusal raised as `ModelRefusalError` by the real API? Native structured output and effort work live on Haiku 5.5 and Sonnet 5.5, checked in ticket #14. No refusal has been seen live. | When one is first seen | The scripted refusal test stands. Compare the same request through Anthropic’s own library before changing adapters. |
| How does LangSmith show three trials, and a score left out for a case, when results are computed first and attached afterwards (decision 136)? Still open: ticket #14 uploaded no experiment. | The first approved upload of invented data | One experiment per trial |
| Do experiment rows on the free plan expire with their traces? | The first approved upload | The local per-case results file and the baseline file in the repo are the record |
| Does tracing work for the Sonnet chat job, and does the trace hold only masked text? The chat job has never been traced. | Milestone 3, ticket 2, its first real use | Tracing stays off for chat until it does |
| Does an Up purchase's amount include its round-up, or is the round-up a row of its own? The API description does not say. | Milestone 3, ticket 3, on the owner's own data | Follow what the account balance shows |

**Answered in ticket #14, on development data**

| Question | Answer |
|---|---|
| Does the size of a tagging call change accuracy (decision 131)? | Not for the worse: 92.2% at 10 cases a call and 94.2% at 25. The application uses 25. |
| Do the model's confidence numbers spread out (decision 134)? | Partly. They run from 0.05 to 0.98 and bunch on round numbers. |

**Answered in ticket #29, with invented figures**

| Question | Answer |
|---|---|
| Does the real API accept a history with its thinking and blocked answers removed (decision 154)? | Yes. Sonnet 5.6 accepted all three requests made that way, in 13 calls for under 5 cents. Decision 154 stands and the fallback is not needed. A comparison request, with the thinking kept in a changed history, was not sent, so whether that would fail is still unknown. |

### Values to tune

- **Milestone 2 starting values:** batch size, timeout, output limit, confidence band for review, recurring date and amount tolerances, one-off threshold and proposed cash buffer. Check against the three personas and first live synthetic run.
- **Detection and suggestion thresholds:** 6 of 13 weeks, $10 a week, 60% real purchase dates, three months between fixed-commitment suggestions, one review in four. Starting values, tuned against the evals.
- **Eval targets** for categorisation, detection and routing: set after each first baseline run (decision 29).
- **Model costs:** chat is measured. The rest are estimates until they are built and measured.
- **Reminder and context settings:** the 30-minute lateness rule and three cycle summaries in the context block.
- **Milestone 3 starting values:** 10 lookups for a question, 5 minutes before Up is fetched again, and re-reading at least 30 days of Up.
- **Amounts you typed yourself:** settled by decision 150.
- **When safe-to-spend is running low:** below half of an even pace (decision 165). Raise it if the warning comes too late, lower it if it shows most days.
- **Fixed messages:** each one sets up the next when it fires, and each upload tops them up. If that proves fragile, Cloud Scheduler's three free jobs are the alternative.

### Product details left for setup or later

- Which transfers count as saving, and whether car repayments, health insurance, gym, phone and subscriptions get their own budget lines. Both are answered by the user during setup, not designed in advance.
- Later options: clustering merchant-name embeddings at multi-user scale, day-and-place clustering for market stalls and hobbies, a user layer above accounts, LangGraph's long-term store if free-form notes pass about 50, and a Moneysmart corpus if ASIC gives permission.

## Milestones

Confirmed 2026-12-12 in the architecture session (decision 55). The order is unchanged. Hosting moved from Milestone 9 into Milestone 6, and the eight-week personal trial starts when Milestone 6 is done.

0. **Architecture.** Done on 2026-12-12.
1. **Skeleton and import.** The repo layout, Compose with Postgres on port 5433, the Makefile (`make dev`, `make test`), Alembic migrations, tests on a database copied from a template, and GitHub Actions. The `ledger` module: the CSV importer (identity rule, file hash, balance-chain check), statement enrichment with the 95% rule, and files that never touch the disk. A small command line for migrating, importing and generating. The full design is under "Milestone 1 in detail". The profile switch, the synthetic generator for both file types (posting lag, planted habits, decoys), `.env.example`, `.gitignore`, a README stub.
2. **Categorisation and money core.** The seeded taxonomy, structural rules, the merchant table, model tagging of unseen merchants and new transfers, corrections, recurring detection, cycles, budget lines, safe-to-spend and the low-cash projection. `llm.py` with the scripted fake model. Three synthetic personas. Tracing on, eval tiers 1 and 2, and the `categorisation` dataset with its baseline. Budget and goal proposals run with scripted setup answers. See [Milestone 2 in detail](#milestone-2-in-detail-categorisation-and-money-core). The first calibrated judge (decision 137) moved out to its own ticket, #18, finished on 2026-12-28.
3. **Single agent and the cycle threads.** The web app with its Overview and Transactions pages, a setup page with no AI, one agent with eight read tools and the figure check, `threads` and `thread_items`, the six-event contract with generated types, Up beside CommBank upload, and the first 20 `questions` with a simple judge. Token costs are measured here and replace the estimates. The live eval job in GitHub Actions, and the eval code shared between datasets (decisions 138, 139 and 159). Three tickets, written by agents (decision 161). See [Milestone 3 in detail](#milestone-3-in-detail-your-money-on-screen-chat-and-both-banks).
4. **Setup interview.** The setup graph and the habit interview graph with their pause cards, beside the setup page from Milestone 3. The approval middleware with the first write tools. The `interview` dataset.
5. **Habits loop.** Open types, discovery on upload, suggestions with generate, choose and check, the full upload graph, the review with its per-habit choices, reminder rows (written and logged, not yet sent), cycle close, cycle summaries and the context block. The `discovery`, `suggestions`, `reminders` and `review` datasets.
6. **Telegram, scheduling and hosting.** First hour: test a stream through Google sign-in on Cloud Run. Then Cloud Run, Neon, the Cloud Tasks timer, the five send-only messages with the firing rules, `make deploy` and the push-to-`main` pipeline (decision 85), `make backup` with one tested restore, and the feedback mirror to LangSmith. **The eight-week personal trial starts when this is done.**
7. **Supervisor and specialists.** Subagents as tools, the rest of the 23 tools, the two-layer trajectory and labels, subscription tracking, short-term goals, "what if" projections, routine facts, and the guides corpus with hybrid search on Voyage embeddings (opt the Voyage account out of training first). The `routing`, `writes` and `guides` datasets.
8. **Full evals.** All eleven datasets with test splits, scripted and simulated conversations, calibration of any judge not yet checked (decision 137), and baseline against after numbers in the README. The Voyage reranker for guide search, and the four experiments, the fourth being hybrid search against hybrid plus reranking. RAGAS scores on the `guides` dataset from its own environment, with reference answers added to the 40 examples.
9. **Publish.** The recorded walkthrough, `make demo` checked on a fresh clone, written deploy and test instructions, the "what leaves your machine" note, and the README with diagram and results.

**Exact first step for Milestone 1.**

1. In the repo, which holds only a LICENSE and documents on `main`, create a branch named `milestone-1-import`.
2. Create `backend/` as a `uv` project pinned to Python 3.13, with `pytest` as its only dependency. Nothing else yet: no Compose file, no database.
3. Hand-write two synthetic fixtures in `backend/tests/fixtures/`. No real rows.
   - `netbank_12_rows.csv`: the header row `"Transaction Date","Description","Amount","Balance"`, every field quoted, `DD/MM/YYYY` dates, newest first, amounts with mixed decimals (`-20`, `-7.5`, `31.45`), one pair of rows identical on date, description and amount, and an unbroken balance chain.
   - `statement_12_rows.txt`: the same 12 transactions as statement text in the `pdftotext -layout` shape, with a Value Date line on some rows. "Fixture shapes" shows both.
4. Write the first failing test, `backend/tests/ledger/test_parse_csv.py`: parsing the CSV fixture yields 12 rows, every amount and balance is integer cents, and the balance chain holds from the oldest row to the newest.

The test fails because `budgie.ledger` does not exist. A later session then builds Milestone 1 from "Milestone 1 in detail", one behaviour at a time in the order listed there, for the owner to review (decision 70).

## Privacy

- Real bank data must never be committed. It lives in the gitignored `data/`, and uploaded files are parsed in memory and never written to disk.
- What reaches Anthropic, LangSmith, Neon, Google Cloud and Telegram, and what never leaves, is listed under "Architecture", in "Privacy: what leaves the machine" (decisions 31 to 33).
- Eval datasets, demo material and anything shared come from the synthetic personas only. An invented row may name a well-known national brand, taken from a general list and never from the owner's files (decision 128).
