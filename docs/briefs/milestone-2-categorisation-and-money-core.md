# Design brief: Milestone 2, categorisation and money core

Budgie checks bank exports for missing transactions. Now it will answer two questions. Where did my money go against my budget? How much can I spend before payday and still meet my savings goal?

## What users will notice

- Purchases at two branches of a shop count together. Correct the shop once, or change just one purchase.
- Rent and dinner money sent to the same person stay separate when their transfer memos differ.
- A draft budget shows how much you typically spend and what would need to change to save more. You approve the budget and goal together.
- A fortnightly pay cheque can support two weekly budgets. With $300 available each week, spending $380 in the first leaves $220 for the second. The weekly budget still shows where you went over.
- A separate cash warning catches bills due before payday. A projected balance of $40 against a $100 buffer leaves a $60 gap.

## How the architecture changes

Import stays local. A separate command applies corrections and rules, checks remembered merchants and can ask Claude about unfamiliar cases when explicitly enabled. The money calculations use posted transactions and confirmed choices. Scripted answers stand in for the setup interview in the synthetic runs.

**Before**

```mermaid
flowchart TB
  accTitle: Before Milestone 2
  accDescr: The ledger imports synthetic files into a checked history.
  Synth["One synthetic persona"] --> Files["Export and statements"]
  Files --> Ledger["Ledger import"]
  Ledger --> History["Checked transaction history"]
```

**After**

```mermaid
flowchart TB
  accTitle: After Milestone 2
  accDescr: Categorised transactions and scripted choices feed the budget, overview and cash warning.
  Synth["✏️ Three synthetic personas"] --> Files["Export and statements"]
  Files --> Ledger["Ledger import"]
  Ledger --> History["✏️ History with category and merchant fields"]
  History -.-> Categories["🆕 Categorisation and corrections"]
  Categories -.->|Unfamiliar cases| Tagger["🆕 Claude or scripted fake"]
  Tagger -.->|Checked answers| Categories
  Categories -.-> Recurring["🆕 Recurring pay and bills"]
  Synth -.-> Answers["🆕 Scripted setup answers"]
  Answers -.-> Budget["🆕 Confirmed budget and goal"]
  Recurring -.-> Budget
  Categories -.-> Budget
  Budget -.-> Figures["🆕 Cycle overview, safe-to-spend and cash warning"]
  History -.-> Figures
  class Synth,History changed
  class Categories,Tagger,Recurring,Answers,Budget,Figures added
  classDef changed stroke-width:3px
  classDef added stroke-width:3px
```

🆕 Added · ✏️ Changed · Dashed arrows show new flows.

## Key decisions

| Decision | Why | What we gave up |
|---|---|---|
| Remember a brand or a payee and memo (107–108) | Corrections stick across uploads | Ambiguous descriptions need review |
| Use 13 complete weeks for flexible spending (113–115) | A quiet week for groceries might be an expensive week for eating out | Short histories need manual amounts |
| Offer only savings levels that improve on the previous one (116) | Someone already meeting Stretch gains nothing from a lower target | Sometimes there is just one proposal |
| Keep the spending allowance and the cash projection separate (117–119) | An annual bill changes the bank balance on its due date | Two figures need explaining |
| Replay saved synthetic answers offline (121–122) | Everyday tests run without keys or charges | Measuring accuracy still needs a live run |

## Not doing / risks

- Chat and the web app follow in Milestone 3. The setup interview follows in Milestone 4.
- Missing history can make a figure unreliable. Budgie shows the gap and withholds affected recommendations.
- The owner measures categorisation accuracy on unseen synthetic cases before setting a target. Live model behaviour still needs checking.

[Full spec →](https://github.com/Alfie728/Budgie/issues/10)
