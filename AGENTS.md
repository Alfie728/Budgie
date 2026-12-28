# Budgie

A personal finance agent for one person running their own copy.

## Design

`docs/design.md` is the settled design: scope, architecture, a numbered decision log, open questions and milestones. Read the sections for the area you are working in before changing it, and cite decisions by number ("decision 63").

## Hard rules

- **This repo is public, and everything in it is synthetic.** Fixtures, tests, examples, issues, pull requests and commit messages carry invented rows and figures only. Real bank files stay in the gitignored `data/`, and results from real data are reported as pass or fail.
- **The owner writes the agent graph and the tools by hand.** Agents scaffold and review there, and build everything else. The eval logic is the owner's too, except for ticket #14, the judge ticket and the private check, where agents write it by the owner's choice (decisions 140 and 142). For Milestone 3, agents write all of it, including the agent and the tools (decision 161).

## Agent skills

### Issue tracker

Specs and tickets are GitHub issues on this repo, through the `gh` CLI. Design briefs are files in `docs/briefs/`. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` at the root, and the decision log in `docs/design.md` in place of ADRs. See `docs/agents/domain.md`.
