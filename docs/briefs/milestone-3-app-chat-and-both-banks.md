# Design brief: Milestone 3, your money on screen, chat and both banks

Budgie can already work out where your money went and what is safe to spend, but only through commands and tests. It also reads only CommBank files, while most spending now happens on Up. This milestone adds a web app, a page to set your budget, a chat that answers from your own data, and Up beside CommBank.

## What users will notice

- **Seeing:** commands and test output → an app with your budget, your transactions and earlier cycles. Tap a category to fix it.
- **Setting a budget:** scripted answers for made-up people → one page that proposes a budget from your history. It uses no AI and won't save a plan that doesn't add up.
- **Asking:** nothing → "Can I afford a $180 jacket?" gets "Yes, with $32.40 left until payday". Open the line below to see what was looked up.
- **Trusting it:** every dollar figure is checked just before you see it. If a figure can't be confirmed, the answer is withheld.
- **Both banks:** weekly CommBank files only → Up updates itself, and tonight's dinner counts tonight. CommBank files go in through the chat box, and both feed one budget.

## How the architecture changes

The money calculations stay as they are. An API and a web app go on top of them, with one agent beside them. The agent can only read, through eight lookups. Code runs each lookup, records it, checks the figures and decides when to stop. Up joins CommBank under the same single account, so the calculations do not need to know which bank a row came from.

**Before**

```mermaid
flowchart TB
  accTitle: Before Milestone 3
  accDescr: CommBank files feed a categorised history, which feeds the budget and figures, reached only by commands and tests.
  Files["CommBank files"] --> Ledger["Ledger import"]
  Ledger --> History["Transaction history"]
  History --> Categories["Categorisation"]
  Categories --> Tagger["Claude: sort new shops"]
  Categories --> Money["Budget, safe-to-spend and cash warning"]
  Answers["Scripted setup answers"] --> Money
  Money --> Commands["Commands and tests"]
```

**After**

```mermaid
flowchart TB
  accTitle: After Milestone 3
  accDescr: Up and CommBank feed one history. A web app shows the figures, sets the budget and asks an agent that reads through lookups.
  Files["CommBank files"] --> Ledger["✏️ Ledger import, two banks"]
  Up["🆕 Up"] -.-> Ledger
  Ledger --> History["✏️ Transaction history"]
  History --> Categories["Categorisation"]
  Categories --> Tagger["Claude: sort new shops"]
  Categories --> Money["Budget, safe-to-spend and cash warning"]
  Answers["Scripted setup answers"] --> Money
  Money --> Commands["Commands and tests"]
  App["🆕 Web app and API"] -.->|Overview and Transactions| Money
  App -.->|Setup page| Money
  App -.->|A question| Agent["🆕 Agent: Claude chooses, code checks"]
  Agent -.->|Eight read-only lookups| Money
  class Ledger,History changed
  class Up,App,Agent added
  classDef changed stroke-width:3px
  classDef added stroke-width:3px
```

🆕 Added · ✏️ Changed · Dashed arrows show new flows.

## Key decisions

| Decision | Why | What we gave up |
|---|---|---|
| A setup page with no AI comes before the guided conversation (143) | You can use Budgie on your own money now | The friendlier setup waits for Milestone 4 |
| One budget across both banks (146) | An occasional subscription is still on CommBank | More work now, including moving existing data |
| Up purchases count while still pending (147) | Friday's dinner should lower what's left on Friday | A figure can change when a purchase settles |
| Check each figure as it is written (150) | A check at the end was too late in testing | It can't spot a real figure used for the wrong thing |
| Claude chooses lookups, code keeps the record and stops it (153) | Answers can be traced, and can't run on forever | At 10 lookups you may get a partial answer |
| A simple judge that only informs (158) | It starts collecting your corrections now | Its verdicts aren't reliable yet |

## Not doing / risks

- Changes by chat, habits, reminders and using it on your phone away from home come later.
- Your name and address may now reach Claude. Account, BSB and card numbers are masked first (155).
- The real Claude hasn't been tried with this design yet. The chat ticket starts with a check that costs a few cents.
- It's three large tickets, so each may take several pull requests.

[Full agent spec →](https://github.com/Alfie728/Budgie/issues/26)
