# Domain docs

How the engineering skills consume this repo's domain documentation. Single-context: one glossary, one design document.

## Before exploring, read these

- **`GLOSSARY.md`** at the repo root.
- **`docs/design.md`**: the sections for the area you are about to work in, and the decisions they cite.

## The decision log is this repo's ADR record

Decisions live as numbered entries under "Decision log" in `docs/design.md`. There is no `docs/adr/`.

- **Cite a decision by its number**: "decision 63".
- **A new decision is appended with the next number**, giving the choice, the alternatives and why.
- **Entries are never deleted or rewritten.** An entry that changes an earlier one says so, and the earlier one gets a note pointing at it.

## Use the glossary's vocabulary

When your output names a domain concept (in an issue title, a refactor proposal, a hypothesis, a test name), use the term as defined in `GLOSSARY.md`.

If the concept you need is missing from the glossary, either you are inventing language the project does not use (reconsider) or there is a real gap (note it for `/domain-modeling`).

## Flag decision conflicts

If your output contradicts a logged decision, surface it explicitly:

> _Contradicts decision 63 (one-to-one identity matching), but worth reopening because…_
