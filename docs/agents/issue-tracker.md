# Issue tracker: GitHub

Specs and tickets for this repo live as GitHub issues. Use the `gh` CLI for all operations. Run inside a clone, `gh` infers the repo from the remote.

## Conventions

- **Create an issue**: `gh issue create --title "..." --body-file <file>`.
- **Read an issue**: `gh issue view <number> --comments`, also fetching labels.
- **List issues**: `gh issue list --state open --json number,title,body,labels,comments --jq '[.[] | {number, title, body, labels: [.labels[].name], comments: [.comments[].body]}]'` with appropriate `--label` and `--state` filters.
- **Comment on an issue**: `gh issue comment <number> --body "..."`
- **Apply / remove labels**: `gh issue edit <number> --add-label "..."` / `--remove-label "..."`
- **Close**: `gh issue close <number> --comment "..."`

## Where each planning document goes

| Document | Where | Title |
|---|---|---|
| Spec (`to-spec`) | One issue, labelled `ready-for-agent` | `Spec: <feature>` |
| Design brief (`to-design-brief`) | A file, `docs/briefs/<feature-slug>.md`, linked from the spec issue in a comment. GitHub renders its Mermaid diagrams. | `Design brief: <feature>` |
| Tickets (`to-tickets`) | Sub-issues of the spec issue, with native blocked-by edges | The ticket's own title |

- **Source ticket**: the spec issue. A skill that asks for "the source ticket's Agent spec" reads that issue's body.
- **Fetch the relevant ticket**: `gh issue view <number> --comments`.

## Sub-issues and blocking

Both take the other issue's numeric **database id**, not its `#number` or `node_id`: `gh api repos/<owner>/<repo>/issues/<n> --jq .id`.

- **Sub-issue**: `gh api --method POST repos/<owner>/<repo>/issues/<parent>/sub_issues -F sub_issue_id=<child-db-id>`
- **Blocked by**: `gh api --method POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`
- **Unblocked** means every blocker is closed. GitHub reports open blockers as `issue_dependencies_summary.blocked_by`.
- **Frontier**: the spec issue's open sub-issues with no open blocker and no assignee. Claim one with `gh issue edit <n> --add-assignee @me` before starting.

## Pull requests as a triage surface

**PRs as a request surface: no.** _(Set to `yes` if this repo treats external PRs as feature requests; `/triage` reads this flag.)_

GitHub shares one number space across issues and PRs, so a bare `#42` may be either: resolve with `gh pr view 42` and fall back to `gh issue view 42`.
