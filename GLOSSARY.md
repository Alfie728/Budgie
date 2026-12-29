# Glossary

Budgie's vocabulary. Use these words, with these meanings, in specs, tickets and code.

**Money data**

| Term | Meaning |
|---|---|
| Account | The one budget holder in an installation. Every table carries it. |
| Bank account | One account at CommBank or Up. Each transaction belongs to one, and all of them feed one budget. |
| Up update | One fetch of accounts and transactions from Up's API. |
| Pending | An Up purchase the bank is still holding. It counts straight away and can still change or disappear. |
| Export | The CSV downloaded from NetBank. The only source of CommBank transactions. |
| Statement | The bank's PDF. It adds detail to transactions and never creates one. |
| Import | One file taken in. Recorded by its hash, dates and counts, never by its name or contents. |
| Enrich | To fill a stored transaction's purchase date and raw description from a statement. |
| Posted date | The day a transaction counts in budgets and reviews. For CommBank, the day the bank recorded it. For Up, the day it was made. |
| Purchase date | The day the purchase was made, when a statement gives it. Day-of-week evidence uses it. |
| Identity rule | Two CommBank rows are the same transaction if they share account, amount and balance and are dated within 3 days. Applied one to one. |
| Balance chain | Each CommBank transaction starts from the balance the one before it left. |
| Gap | A break in the balance chain, reported as the two dates that rows are missing between. |
| Merchant | The brand, not the branch. A transfer payee is a merchant too. |
| Merchant type | A kind of merchant, such as food delivery. An open list. A new type is provisional until the user confirms it. |
| Category | What a transaction was for. Each category maps to one budget line. |
| Recurring item | Income, a commitment or a subscription: a regular rhythm at a near-constant amount. |

**Budget and goals**

| Term | Meaning |
|---|---|
| Cycle | The budget period: weekly, fortnightly from payday, or monthly. |
| Budget line | One row of the user's budget. Fixed, flexible or reserve. |
| Safe-to-spend | What can be spent before payday while still meeting the savings target. Computed by code, as of the as-of date. |
| Goal | A savings target. Long-term is an ongoing rate. Short-term is an amount by a date, met by a time-boxed plan. |
| Low cash | The projected balance at the next payday falling below a buffer. |

**Habits**

| Term | Meaning |
|---|---|
| Habit | Variable, discretionary spending that recurs, such as food delivery. One or more merchant types, plus merchants the user adds or removes. |
| Habit card | A habit's record in three parts: evidence (code), stated (user) and plan (user). Versioned. |
| Pattern | A possible new habit found by discovery, waiting for the user to track or dismiss it. |
| Discovery | The check on every upload for spending the merchant types cannot explain. |
| Habit interview | The short question-and-answer that turns a pattern into a confirmed habit card. |
| Suggestion | One data-backed way to cut back, offered in a review, with its evidence and saving. |
| Routine fact | A confirmed fact about the user's week, such as office days. |

**The app**

| Term | Meaning |
|---|---|
| Thread | The chat for one cycle, from the first confirmed budget on. There is also one Setup thread. |
| Setup page | The page with no AI where the budget and goal are confirmed or changed. |
| Thread item | One message or card in a thread, with a permanent id. |
| Card | A snapshot shown in a thread, with an as-of date. It does not change afterwards. |
| Panel | The live view of the money, between the threads and the chat: Overview, Transactions, a habit card, the goal, the reminder plan, a guide. |
| Review | The summary posted after each upload: total against budget, the habit furthest over target, safe-to-spend, goal pace, and at most one suggestion. |
| As-of date | The last time Budgie got the user's data: the upload day for CommBank, the last successful update for Up. Every figure about the user's money carries it. |
| Message | Anything Budgie sends to Telegram. Five kinds: export reminder, review ready, habit reminder, payday note, new pattern found. |
| Nudge | The stored row for one planned message, of any kind. |
| Reminder | Short for habit reminder: the message sent before a habit's usual time. Two forms: skip and save, and over budget. |
| Reminder plan | The nudges planned from one upload for the weeks ahead. |

**Agents**

| Term | Meaning |
|---|---|
| Agent loop | How a question is answered: goal, decide, act, record, stop or continue, respond. |
| Turn | One question and everything done to answer it. |
| Step | One lookup in a turn: the tool, its inputs, its result and how it ended. |
| Figure check | The check that every dollar amount came from a lookup in this turn or from the user's message. |
| Supervisor | From Milestone 7, the one agent the user talks to. Its only tools are the five specialists. |
| Specialist | Spending, Subscriptions, Savings, Habits or Guides. An agent with its own tools and no memory between calls. |
| Findings | What a specialist returns: a summary line, figures, cards to show, citations, anything unanswered. |
| Write tool | A tool that changes saved data. It pauses for approval before it runs. |
| Pause | A point where a graph stops and waits for the user. An approval is a pause on a write tool. |
| Chat graph | The agent behind the chat. One agent with read tools in Milestone 3, the supervisor and specialists from Milestone 7. Open-ended. |
| Upload graph | The fixed sequence that runs when a file is attached. Also called the offline planner. |
| Setup graph | The seven first-run steps as a conversation, each pausing for confirmation. |
| Context block | A few hundred words about the user and the cycle, rebuilt from the database each turn. |
| Cycle summary | Figures plus up to five bullets written when a cycle closes. |
| Guide | A page from the open corpus of general money information, cut into passages for search. |

**Development**

| Term | Meaning |
|---|---|
| Profile | `synthetic` or `real`. It selects the database, the trace project, the sender and the timer. |
| Persona | A made-up person whose bank files the synthetic generator writes. |
| Answer key | The generator's record of what it planted. Evals check against it. |
| Seam | A place where two real adapters exist, such as the sender (Telegram and log). |
| Judge | A model that answers one pass-or-fail question about an output. Trusted only after it agrees with hand labels. Until then its verdicts are information only. |
