# Design brief: Milestone 1, skeleton and import

Budgie holds no money data yet: the repo is documents only. This milestone gives it a database, tests, and an importer that takes the two files the bank provides. The NetBank export creates transactions. The statement PDF adds the day each purchase was really made. A generator writes made-up bank files, so anyone can run all of it without real data.

## What users will notice

- Nothing runs → one command starts a database, and one runs the tests.
- No way to load bank files → one command imports a file and prints counts.
- Weekly exports overlap → importing them adds only the new rows.
- Missing rows go unseen → every import names the two dates that rows are missing between.
- Card purchases show only the day the bank recorded them → a statement adds the purchase day.
- No data to try it with → one command writes a made-up two-year history.

## How the architecture changes

Four pieces are added: settings, the database with its migrations, the ledger importer and the synthetic generator. A small command line is the only way in. There is no API, web app or agent yet. Statement text is extracted in memory, so an uploaded file never reaches the disk.

**Before**

```mermaid
flowchart TB
  accTitle: Before Milestone 1
  accDescr: The owner downloads bank files and nothing reads them.
  Owner["Owner"] --> BankFiles["Export and statement PDFs"]
```

**After**

```mermaid
flowchart TB
  accTitle: After Milestone 1
  accDescr: A command line passes real or synthetic bank files to the ledger importer, which writes to Postgres.
  Owner["Owner"] --> BankFiles["Export and statement PDFs"]
  Synth["🆕 Synthetic generator"] -.-> SynthFiles["🆕 Synthetic files and answer key"]
  BankFiles -.-> Cli["🆕 Command line"]
  SynthFiles -.-> Cli
  Cli -.-> Ledger["🆕 Ledger importer"]
  Ledger -.-> Pdf["🆕 pdftotext, in memory"]
  Ledger -.-> Db[("🆕 Postgres: accounts, imports, transactions")]
  Profile["🆕 Profile switch"] -. "synthetic or real" .-> Db
  class Synth,SynthFiles,Cli,Ledger,Pdf,Db,Profile added
  classDef added stroke-width:3px
```

Legend: 🆕 added · dashed edge = new flow

## Key decisions

| Decision | Why | What we gave up |
|---|---|---|
| The export creates rows and a statement only enriches them (2) | Statements arrive too rarely to drive a weekly review | Statements as a source of rows |
| Same transaction = same account, amount and balance within 3 days, matched one to one (3, 63) | The two files word the same purchase differently | A database unique rule, which would drop a real row |
| Gaps are found by lining up each day's balances (64) | It catches a hole between two exports | Storing the bank's row order |
| Files are imported whole, in memory (61, 62) | Nothing to delete, no half-imported file | Keeping the readable rows of a bad file |
| A statement must match 95% of its rows (33) | It proves the account without storing its number | Keeping the account number to compare |
| Synthetic statements are real PDFs (69) | They take the same path as real ones | A PDF library, or a text shortcut |

## Not doing / risks

- No merchants, categories or budgets: Milestone 2.
- CommBank only. A change to the bank's layout breaks the statement rules, and the statement is then refused, not misread.
- The check on the real export is the owner's, recorded as pass or fail only.

[Full spec →](https://github.com/Alfie728/Budgie/issues/1)
