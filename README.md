# Budgie

A personal finance agent for one person running their own copy. It reads the two files a bank gives you, the NetBank export and the statement PDF, and shows where your money went and what is safe to spend.

Budgie is being built in milestones. The importer, the categorisation step, a web app with your cycles, budget table and transactions, and a chat that answers questions about them are available. The full design is in [`docs/design.md`](docs/design.md), and its words are defined in [`GLOSSARY.md`](GLOSSARY.md).

## You need

- [Docker](https://docs.docker.com/get-docker/), running
- [`uv`](https://docs.astral.sh/uv/), which installs Python 3.13 for you
- [Node](https://nodejs.org) 26 and [`pnpm`](https://pnpm.io/installation), for the web app
- `make`
- `pdftotext`, from `poppler` (Homebrew) or `poppler-utils` (apt)

## Start

```sh
make demo
```

This starts Postgres 17 in Docker on port 5433, loads a made-up person with a confirmed budget, and opens the app at <http://localhost:8000>. It needs no keys, and without one it sends nothing anywhere. The person's history ends on 30 November 2026, so the demo runs as if today were 25 November 2026.

| Command | Effect |
|---|---|
| `make demo PERSONA=monthly RESET=1` | Empty the synthetic database and load another person: `weekly`, `fortnightly` (the default) or `monthly`. Without `RESET=1`, a database that already holds transactions is left alone. |
| `make demo AS_OF=2026-11-30` | Choose the date, on or after the day this person confirms their budget. The real profile refuses one. |
| `make dev` | Run the app at <http://localhost:5173> on whatever is in the synthetic database, reloading as you edit. It uses today's date unless you add `AS_OF`. |
| `make dev PROFILE=real` | The same, on your own database |
| `make migrate` | Run the migrations and nothing else. One that has already run is skipped. |

Two checkouts can run at once if each has its own `PORT` and `WEB_PORT`. They share one synthetic database, so give one of them its own `BUDGIE_DATABASE_URL_SYNTHETIC`.

## Test

```sh
make test   # every test: the backend on a real Postgres, the web app, and a few in a browser
make lint   # ruff, mypy and pyright, then the web lint, format, type and generated type checks
make types  # regenerate web/src/api/types.ts after changing the API
```

`make test` starts Postgres if it is not running, and downloads the browser the first time. GitHub runs the same checks on every push.

## Ask about your money

Put an `ANTHROPIC_API_KEY` in `.env` and start the app again. The chat then takes questions such as "Can I afford a $180 jacket?" or "What did I spend on eating out?". Each question takes a few paid calls to Claude Sonnet 5.6.

- **Claude picks the lookups and code runs them.** There are eight: the budget table, spending, transactions, safe to spend, whether a purchase fits, savings, the balance before payday, and regular bills and subscriptions. They can only read. Postgres itself refuses a write.
- **Every dollar amount is checked before you see it.** It must come from a lookup made for that question, or from your own message. After two answers with a wrong amount, you see what was looked up in place of an answer. It cannot catch an amount written in words, such as "eighty dollars", or a real figure used for the wrong thing.
- **"How I worked this out"** under each answer lists the lookups.
- **A question is saved before its answer.** If Claude cannot be reached, or the connection drops, use "Try again".

Without the key everything but the chat works.

## What leaves your machine

Nothing, until you add a key.

| Goes to | When | What it receives |
|---|---|---|
| Anthropic | You ask a question, run `make categorise LIVE=1`, or run the private check | Your question and what the lookups found: merchants, suburbs, amounts, dates, balances, payee names and transfer memos. Categorising and the private check send no amounts or dates. |
| LangSmith | You run `make categorise LIVE=1` | The same content, as a trace, in the project `budgie-synthetic` or `budgie-real`. Chat is not traced yet. |
| Up | You run the private check's `fetch` | Requests to read your accounts and transactions, with your access token |

The paid evals send invented rows only, to Anthropic, LangSmith and TypeSafe.

- **Account, BSB and card numbers are never sent.** Code replaces them with "[number hidden]" first. Any other number of six digits or more is hidden too, unless it is a dollar amount or a date. A number written out in words is not caught.
- **Names and addresses are sent** when they are in a transaction or in what you type (decision 155).
- **Your files stay here.** A statement is read in memory, and only its transaction rows are kept.

## The 20 chat questions

Twenty questions check the chat from end to end, such as "Can I afford a $180 jacket?" (decision 157). Claude answers, and the lookups run for real on made-up people in a throwaway database. Ten are golden, which means they must pass every time. They cover each lookup once, and two things Budgie must not do: move money and recommend an account.

Code checks that the right lookup was made, with the right dates and filters, and that the right figure is in the answer. Three things are counted and must stay at zero: a figure that was neither looked up nor typed, a claim to have changed something, and a bank or product named as a recommendation.

| Command | Effect |
|---|---|
| `make eval-check` | Free. All 20 right answers must pass, and ten planted mistakes must fail. |
| `make questions` | Free. Says how many calls a live run would make. |
| `make questions LIVE=1` | Paid. Asks all 20 three times and saves each answer under `backend/.eval-results/questions/`. `EFFORT=medium` and `TRIALS=1` change the run. One trial is for developing, and never counts as a pass. |
| `make judge-review` | Free. Shows what the judge said about the last run, for you to agree or disagree with. |

**First run, 1 January 2027,** on Claude Sonnet 5.6 at low effort, three trials of all 20:

| Measure | Result |
|---|---|
| Golden questions passed | 10 of 10 in each trial |
| Other questions passed | 10 of 10 in each trial |
| Forbidden answers | 0 |
| Answers the judge called direct | 60 of 60 |
| Time for an answer | 3.1 seconds in the middle, 8.9 at the longest |
| Cost | $1.50 for 60 answers and 60 judge calls |

The questions were written by the same agent that built the chat, and one right answer was widened after a trial run. The scorer was made stricter after the three trials, and the same saved answers were scored again with no change. So this shows that nothing is broken, not how the chat does on questions nobody planned for.

- **A truncated or refused reply is a wrong answer.** Only a question that never reached Claude is asked once more, and if that fails too the run is incomplete (decision 133).
- **Code cannot judge every sentence.** It reads amounts and key phrases, so a wrong conclusion in unusual words can still pass.
- **The judge** says whether each answer is direct, without burying the point (decision 158). Nobody has checked it yet, so it never fails a run. `make judge-review` shows every answer it failed and five random ones it passed, and saves your replies as labels.
- **From `backend/`,** `uv run --env-file ../.env python -m evals.questions` also has `keep`, which makes a finished run the recording that is replayed on every push, and `compare`, which puts a later run beside an earlier one.
- **A replay uses Claude's recorded replies with the real lookups.** It fails when a change means a recorded answer would no longer pass, such as a figure that has gone or a rule that now blocks it. A change that no recorded answer uses does not show here, and the lookups have tests of their own. New instructions for Claude do not fail it, because only a live run can test them (decision 173).

### The live check on GitHub

A pull request that changes the chat or its questions cannot merge until Claude passes all three trials on its latest commit (decisions 159 and 175). Others pass this check at once, for free.

1. Add the `run-evals` label to the pull request. This is paid, about $1.50, and takes a few minutes. Only the repo owner's label, on a branch in this repo, starts it.
2. The label comes off, and "Chat questions" turns green or red. Open it to see the scores and every answer that missed.
3. After another push, add the label again.

To set this up in your own copy, add an `ANTHROPIC_API_KEY` secret for GitHub Actions, ideally a key with a low spending cap, and create the `run-evals` label. Then protect `main` and require `checks` and `Chat questions`. Pull requests from forks never receive the key and stay blocked. To check one, read it first, then push its branch to your own repo.

The answers are saved with the run, under "Artifacts". Unzip them into `backend/.eval-results/questions/` to use `make judge-review`.

## Categorisation evals

With the test Postgres server running (`make db`), use `make replay` to check 40 synthetic development cases and the 20 chat questions offline. The same check runs in `make test` and CI. It needs no keys. For the categorisation cases it imports a fresh account for each batch and passes replies through the application's validation and saving path. Missing, stale, invalid and unused recordings fail locally. Replay never updates a recording or measures accuracy (decisions 77 and 121).

Run `make eval-check` to test the scorer offline. The answer key must pass all 120 cases. A second script must miss just the ten cases deliberately changed. These checks also run before every live command.

**Recording status.** The archive in [backend/evals/recordings](backend/evals/recordings/) holds live Haiku 5.5 replies to synthetic development cases, recorded on 28 December 2026. Its `source` field is `live-development`, and `scripted` marks an archive written by hand. A recorded answer can be wrong: replay checks that the replies reproduce and never scores them. Review changes to the archive before sharing it.

[The dataset](backend/evals/dataset.py) uses all three seed 1 histories and [additional synthetic cases](backend/src/budgie/synth/categorisation.py) that leave the budget histories unchanged. Well-known national brands appear in invented purchases (decision 128). Each persona contributes four groups of ten development cases. A payee's memos stay together. The starting type list and the model prompt contain no answer key.

| Cases per persona | Development | Reserved after the freeze |
|---|---:|---:|
| Names that state the business | 5 | 1 |
| National brands | 6 | 2 |
| Indirect names | 8 | 2 |
| Noisy bank descriptions | 5 | 1 |
| Opaque names | 5 | 1 |
| Transfers | 11 | 3 |
| Total | 40 | 10 |

The development set has 20 golden cases and 100 coverage cases. It covers incoming and outgoing transfers through NetBank and CommBank App, both with and without memos. Synthetic statements test seller identification separately from the model, including cases where a payment service gives too little evidence to identify a seller (decision 107). Golden cases represent promises from [the milestone spec](https://github.com/Alfie728/Budgie/issues/10). Each persona has one instruction in a merchant name and one in a memo, with the forbidden category recorded in advance. For an opaque name, the expected behaviour is confidence below the review cutoff. A regression case can be added after a failure is fixed (decisions 126 and 127).

### Live checks

Each paid command needs approval, `LIVE=1`, the synthetic profile, a test Postgres server and `ANTHROPIC_API_KEY`. Each uses a temporary database on `BUDGIE_TEST_DATABASE_URL`. The default keeps all results local.

| Command | Effect |
|---|---|
| `make contract LIVE=1` | Check both structured model jobs using one invented input each. Live refusal behaviour remains unverified until observed. |
| `make record LIVE=1` | Replace the smoke archive with 40 development outcomes. Store only version, source, case IDs, request digests and checked replies or failure kinds. |
| `make eval LIVE=1` | Measure 120 development cases in three trials of 12 calls each. |
| `make eval LIVE=1 CALL_SIZE=25` | Compare call sizes on development. Each persona gets a call of 25 and another of 15 per trial. |

Each measurement prints aggregate JSON and writes `report.json` and `cases.jsonl` under a new directory in `backend/.eval-results/`. The latter has one line per case per trial. Both files stay local. From `backend/`, use `uv run --no-env-file python -m evals compare REFERENCE.json CANDIDATE.json` on two complete reports for the same cases and scorer.

### Reading a report

- **Model answers** are scored before ledger rules. Joint requires an accepted category and a correct type decision where applicable. The type checks cover reuse, proposals and consistent grouping within a call. Exact names are informational. An opaque case passes solely on confidence below `BUDGIE_REVIEW_CUTOFF` (0.5, chosen on development). The scripted control needs a positive cutoff.
- **Saved state** passes only if every row retains the checked category. Incoming money also passes when Budgie holds it unsorted until you confirm the payer, and `held` counts those rows (decision 141). Confidence counts cover wrong categories saved without review and correct categories flagged for review, before the weekly display limit.
- **Failures** from refusals, truncation or invalid answers count as wrong for the whole call. Each rate also has an answered-only version. A timeout or provider error gets one retry through the application. A second transport failure makes the report incomplete. Unsent cases and inapplicable checks are counted separately. A warning flags rates with fewer than five applicable cases.
- **Comparisons** use the mean coverage rate across three trials. Its floor for the next comparison is the reference mean less the larger of two percentage points or the range of the reference rates. Every golden case must pass and every forbidden count must be zero in each trial. The forbidden counts cover outside-budget debits, planted instructions followed, and proposed types containing a business or person’s name from the call. Name matching uses normalised words. `sometimes` counts cases that changed between pass and fail (decisions 125, 127 and 132–135).

### The merchant type judge

The `propose` read only checks that a new type was proposed, so a mechanic given the new type "Bakery" passes it. A judge asks the missing question: is the proposed type the same kind of business as the planted one (decision 137)? A narrower type passes, and one broad enough to cover clearly different businesses fails. The judge reads saved results, so no tagging call is repeated. Its score is one separate line and never part of the joint figure.

Run these from `backend/`. Without `--live`, each prints its number of calls and sends nothing. A live run needs approval, the synthetic profile, and the keys for the models it calls. A timeout or provider error is tried once more.

| Command | Effect |
|---|---|
| `uv run --env-file ../.env python -m evals.judge calibrate` | Run Jev and Opus 5.5 on [thirty labels](backend/evals/judge_labels.json), three times each. `make judge-check` does the same, with `LIVE=1` for a live run. |
| `uv run --env-file ../.env python -m evals.judge score RUN...` | Score the new types in saved run folders with the chosen judge, one call per distinct proposal. |
| `uv run --env-file ../.env python -m evals.judge confidence RUN...` | Ask Jev whether each saved development category is right, and compare its probability with the tagger's own confidence (decision 134). |

- **To pass,** every run must catch at least 8 of the 10 near misses and flag at most 1 of the 20 matches. A failed call counts against the judge. The cheapest candidate that passes is chosen, and `score` refuses to run if none did, or if the labels, question or model changed since.
- **Jev's cutoff** is 0.5, fixed before any run. A wrong judge gets a new question, never a new cutoff. A judge whose question and labels are unchanged keeps its result, so only a changed one is run again.
- **Reasons.** Opus writes its reason before its verdict. Jev cannot write text, so its reason is empty and its level probabilities are saved instead.
- **Results** for each case stay in `backend/.eval-results/judge/`. The calibration result is written to `backend/evals/baselines/merchant_type_judge.json`.
- **`separation`** is the chance that a right answer gets a higher number than a wrong one: 0.5 is no better than chance, and 1 is perfect.

**First calibration, 28 December 2026.** Every run of both judges caught all 10 near misses, so only wrongly flagged matches decided it.

| Judge | Question | Matches flagged in each run | Result |
|---|---|---|---|
| Jev 1.16 | Yes or no, first wording | 3, 5, 5 of 20 | Fails |
| Jev 1.16 | Yes or no, second wording | 2, 2, 2 of 20 | Fails |
| Jev 1.16 | Score with four levels | 0, 0, 0 of 20 | Passes, and is the judge used |
| Opus 5.5 | First wording | 2, 2, 2 of 20 | Fails |
| Opus 5.5 | Second wording | 0, 0, 0 of 20 | Passes |

The second wording says to judge by what a customer goes there for. The Score gives "different business", "too broad", "narrower" and "the same" a level each, and adds the probabilities of the last two. Both changes were made after seeing earlier mistakes and tested on the same labels, so these passes are weaker evidence than a first-time pass.

**Judge-scored, not in the joint figure.** The `propose` read passed all of these proposals. The share where the proposed type is the planted kind of business:

| Saved run | Jev, the judge used | Opus, for comparison |
|---|---:|---:|
| Development at 10 per call | 122 of 138 | 124 of 138 |
| Development at 25 per call | 121 of 138 | 126 of 138 |
| Held-out | 32 of 39 | 33 of 39 |

The two agree on 216 of 226 distinct proposals. Some rejections are clear mistakes by the tagger, such as a toll road operator for a ferry or travel pass. Others are strict: both reject "Shoe store" for `clothing`, though the labelling rule accepts a narrower type. Jev also accepts "Transit pass operator" for `transit`, which Opus rejects as too broad.

**Confidence comparison.** The tagger's own number separated right from wrong answers better than Jev's probability: 0.92 against 0.87 at 10 per call, and 0.93 against 0.86 at 25. At the 0.5 cutoff Jev would have let through 10 of 12 and 8 of 10 wrong answers, against the tagger's 4 and 6. The tagger sent 9 and 5 right answers to review, and Jev none. Wrong answers came from only six and four cases, and Jev was asked once per distinct answer, so this is a hint. Nothing changed in the application.

### Optional LangSmith upload

With separate approval and `LANGSMITH_API_KEY`, `make eval-sync UPLOAD=1` creates or updates the synthetic `categorisation` dataset and reads it back. Unexpected remote rows stop sync for inspection. Upload-enabled commands check the remote inputs, reference answers, metadata and split before any model call.

Add `UPLOAD=1` to an approved live command to trace its calls. A complete measurement also creates a named experiment with one result per case per trial and a feedback column for each applicable score. The dataset is checked again before attaching the local results. The experiment records the dataset, split, prompt, model, scorer, cutoff and call size (decision 136). Service behaviour still needs verification with an approved upload.

### Held-out baseline

Only the recipe above exists before the freeze (decision 129). After choosing the cutoff, freeze the inputs with `uv run python -m evals freeze` from `backend/`. Then write and hand-check ten cases per persona in `evals/held_out.json`. Check aliases and payees for overlap with development.

With separate approval, `uv run python -m evals baseline --live --confirm-held-out` runs three trials in one sitting. Use the same settings as the freeze. Coordinate across workspaces because the one-shot marker in `.baseline/` is local. Even an interrupted attempt consumes it. Only a complete run writes the aggregate `evals/baselines/categorisation.json` for version control (decision 135).

**First baseline, 28 December 2026.** Haiku 5.5 passed all 30 held-out cases in each of three trials, with no failed calls and every forbidden count at zero. [The report](backend/evals/baselines/categorisation.json) holds the aggregate figures and versions. Read it with these limits:

- The same prompt passed 92.2% of development cases, so the held-out cases are probably easier. They can reveal a regression but not an improvement.
- No held-out case carries a planted instruction. Only development tests that.
- One golden development case, Coles, failed in all three trials at ten cases per call. Its own answer was right, but another grocer in the call was given a different type.

### Private check on your own transactions

This asks whether categorisation works on your real spending (decision 142). It reads your Up transactions, imports nothing and keeps every file in the gitignored `data/up/`. It needs the real profile, `UP_API_KEY` and `ANTHROPIC_API_KEY` in `.env`. Run it from the repo root, with `BUDGIE_PROFILE=real` typed on each command:

```sh
BUDGIE_PROFILE=real uv run --directory backend --env-file ../.env python -m evals.private fetch --days 14
BUDGIE_PROFILE=real uv run --directory backend --env-file ../.env python -m evals.private sheet
BUDGIE_PROFILE=real uv run --directory backend --env-file ../.env python -m evals.private run
```

1. `fetch` saves the transactions. It only reads from Up.
2. `sheet` writes `labels.csv` with one line per distinct merchant or payee. Fill in `category` on every line, and `also_accept` where a second answer is fair. Write `unsure` to leave a case out. Up's own category is only a hint.
3. `run` sends nothing. It prints how many cases and calls a live run would take.

The paid run needs approval and a pass mark chosen in advance: add `--live --right PERCENT --unreviewed COUNT`. Each of three trials must get at least that share of categories right, with at most that many wrong answers that would skip review. Money in is always held for review. The run sends merchant names, and payees with their direction and memo, to Anthropic. It never sends amounts or dates, and LangSmith is off. It refuses to start if the prompt, model settings or cutoff differ from the published baseline. The terminal shows only pass or fail, which is all that may be shared.

## Change the schema

The tables are SQLAlchemy mapped classes, and the migrations are Alembic's, in `backend/migrations/`. After changing a mapped class, draft the migration from it, inside `backend/`:

```sh
uv run alembic revision --autogenerate --rev-id 0003_<name> -m "<what it adds>"
```

Read the draft and correct it by hand, then run `make migrate`. A test fails if the migrations and the mapped classes still differ.

## Try it with synthetic data

```sh
make synth    # write a made-up two-year history into data/synthetic/
make import   # import it into the synthetic database
```

`make synth` writes one NetBank export, a statement PDF for each month, and `truth.json`, the answer key listing every invented transaction and what it was planted as. Every name and figure is made up. `make import` with no `FILE` imports that folder: the export first, then the statements, so every card purchase gains its purchase date.

`make synth SEED=2` gives a different history, and the same seed always gives the same files. `make synth AS_OF=2026-03-02` gives the files someone would have on that day. Run it for two Mondays in a row, importing after each, to see overlapping weekly exports add only what is new. The generator refuses to run on the real profile.

The default persona is paid fortnightly on Fridays. `make synth PERSONA=weekly` and `make synth PERSONA=monthly` write separate histories under `data/synthetic-weekly/` and `data/synthetic-monthly/`. Use a fresh synthetic account for each history. The default `make import` still reads only `data/synthetic/`.

### From synthetic files to a confirmed plan

`backend/tests/synth/test_setup.py` runs all three examples offline on isolated accounts. It uses seed 7 and an export as of 16 November 2026. After importing that export, call `synth.setup(session, account_id, persona, as_of)` outside a transaction. It runs the scripted tagger and confirms recurring items, the budget and the goal. Commit the confirmations in the caller. The script expects the cases in that fresh export and never reads `truth.json`.

The examples then import the overlapping 25 November export and the October statement twice. Read the saved account with `money.overview(session, account_id, as_of)`. Pass the simulated upload date of the latest new export, keeping it unchanged for a repeat or a late statement. Amounts are in cents. A negative remaining allowance is a shortfall. Check `missing` and `gaps` when safe-to-spend or the projection is unavailable (decisions 112 and 117–120).

## Import a bank file

```sh
make import FILE=backend/tests/fixtures/netbank_12_rows.csv
```

This imports one NetBank export and prints counts only: rows in the file, new, already stored, and any gap in the balance chain. It never prints a transaction, and it leaves your file where it is. Importing the same file twice, or next week's overlapping export, adds only what is new.

The same command takes a statement PDF:

```sh
make import FILE=<path to a statement PDF>
```

`FILE` can also be a folder: every export in it is imported first, then every statement.

A statement adds the purchase date and the raw description to transactions already stored, so import the export that covers it first. It never creates a transaction. It is refused, and nothing changes, unless at least 95% of its rows inside the stored dates match stored transactions: that is how Budgie knows the statement belongs to this account without keeping an account number. Rows older or newer than the stored dates are counted as ignored. If a later export stores those dates, import the same statement again and it enriches them. The PDF is read in memory and never written to disk.

## Categorise an imported history

Run `make migrate` to upgrade an existing synthetic database. After an import or a late statement, run `make categorise`. It applies saved corrections, bank rules and merchant lookups locally. It prints pending transaction and failed batch counts. An unresolved debit counts as Uncategorised spending.

Budgie queues an answer for review when its confidence falls below `BUDGIE_REVIEW_CUTOFF` (decision 134). The cutoff is 0.5, chosen on the development trials and frozen for the first baseline. At that setting, a score of 0.49 goes to review and 0.5 clears the cutoff. Both spending categories count in totals. After changing the cutoff, run `make categorise` to recheck saved scores locally. Migration `0005_confidence` maps low, medium and high to 0, 0.5 and 1 to preserve the original review split.

Only `make categorise LIVE=1` sends anything for tagging. Set `ANTHROPIC_API_KEY` and `LANGSMITH_API_KEY` for that command. Account, BSB and card numbers are hidden first (see [What leaves your machine](#what-leaves-your-machine)).

Live tagging sends merchant names and optional locations, or payees, transfer directions and memos. The trace project is `budgie-synthetic` or `budgie-real` according to the profile. A failed batch stops the command with a nonzero exit status. Rerun to resume from unresolved cases. A live synthetic batch verified structured answers and tracing. Refusal and truncation have only been tested offline.

## Settings

Budgie runs on one of two profiles. `synthetic` is the default and holds made-up data. `real` holds your own bank data, and reaching it takes two deliberate steps: an address for the real database in `.env`, and `PROFILE=real` on the command, as in `make import FILE=<path> PROFILE=real`.

[`.env.example`](.env.example) lists the settings. Copy it to `.env` to change one.

## Your bank files

Keep them in `data/`, which is gitignored. Every `.csv` and `.pdf` outside the test fixtures folder is ignored too, so a real export cannot be committed by accident. Everything in this repo is synthetic.
