# Command reference

Ledger commands use the file that `docket where` reports. Run
`docket COMMAND --help` for a command's flags. For a walkthrough, start with
[Your first decision](quickstart.md).

| Command | What it does |
|---|---|
| `docket claim TEXT` | Record a proposition |
| `docket decision QUESTION --choice C` | Record a commitment |
| `docket question TEXT` | Record an open question |
| `docket list` | List current records |
| `docket show ID` | Print one record in full |
| `docket graph` | Browse how records connect |
| `docket export` | Write the relation graph as mermaid, graphviz DOT or Gephi CSV |
| `docket context` | Print the briefing an agent reads |
| `docket where` | Print which ledger file is in use |
| `docket check` | Report what makes the ledger unreadable |
| `docket feature ...` | Track a piece of work in flight; see below |
| `docket init` | Create a project ledger and copy any existing private records into it. It also adds the ledger merge driver to `.gitattributes` and, when `docket` is on PATH, registers it in the clone's git config; git invokes the driver during merges. Re-running it repairs a fresh clone |
| `docket migrate` | Convert an older ledger to the current schema |
| `docket rebase` | Renumber another branch's records onto this ledger |
| `docket update` | Update this Docket installation; `--check` reports without changing anything |
| `docket completion SHELL` | Print a shell completion script |

## Recording

`claim`, `decision`, and `question` share most of their flags.

| Flag | Applies to | Effect |
|---|---|---|
| `--choice C` | decision | The choice made. Required. |
| `--alternative A` | decision | An option considered but not chosen |
| `--decided-by WHO` | decision | Who made the decision |
| `--not-built` | decision | The decision is designed but not implemented yet |
| `--built` | decision | Required, or `--not-built`, when superseding an unbuilt decision; this one is built |
| `--state S` | claim, decision | `unassessed`, `accepted`, `disputed`, `rejected` for a claim; `adopted` or `revoked` for a decision |
| `--scope GLOB` | all | Files the record applies to. Required for claims and decisions; `.` means the whole repository. A comma list is split into entries. |
| `--rationale TEXT` | all | The reason for the claim, decision, or question |
| `--cost TEXT` | all | Consequences if the record is wrong. Required for decisions; `none` means reversal costs nothing beyond the edit. |
| `--evidence REF` | all | A reference to evidence for the record |
| `--revisit TEXT` | all | A condition that calls for reviewing the record |
| `--supports IDS` | all | Earlier claims or decisions given as grounds |
| `--depends-on IDS` | decision | Claims or decisions required for this decision to apply |
| `--answers IDS` | claim, decision | Questions this record settles |
| `--supersedes IDS` | all | Same-kind records this one retires |
| `--supersede-reason R` | all | `restate`, `revise`, or `reverse`. Refused without `--supersedes`. Omitting it with `--supersedes` prints a hint and reads as `revise`. |
| `--pin` | all | Add a ranking bonus in briefings; inclusion is not guaranteed |
| `--dry-run` | all | Validate against the ledger and print the record as JSON; write nothing |
| `--json` | all | Print the written record as JSON |

Every ID flag takes a comma-separated list and may be repeated; `--depends-on c1 --depends-on c2,c3` collects all three. `--supports` is the exception: each occurrence is one AND set, so `--supports c1,c2 --supports c3` means `(c1 AND c2) OR c3`. Repeat `--scope`, `--evidence`, or `--alternative` for more than one value. A flag the kind cannot carry, such as `--depends-on` on a claim, is a usage error.

A claim or decision needs at least four words of text. Questions are exempt from that and from the scope and cost requirements.

A decision with a scope and no `--supports`, `--depends-on`, `--supersedes` or `--answers` gets a stderr note, from `decision` and `record` alike, naming up to three current decisions whose scope overlaps, when the command runs inside a git checkout; it never refuses the write or changes the exit code, and prints nothing on `--dry-run`.

`docket record [FILE] [--dry-run] [--json]`

Append a batch of records from JSONL, one record per line, read from FILE or stdin. Each line holds a record's own fields: `kind`, `text`, and any of `state`, `choice`, `alternatives`, `scope`, `rationale`, `supports`, `depends_on`, `answers`, `supersedes`, `supersede_reason`, `evidence`, `revisit`, `cost_if_wrong`, `pinned`, `decided_by`, and `built` (a boolean). A line may also use `cost`, `alternative` and `pin`, a string for any list field, a comma string for ID lists and `supports`, and one object for `evidence`; a line that gives both an alias and its stored name is refused. An ID written `@N` names the Nth record of the batch, counted from 1. Every line is validated before any is written, so one bad line writes nothing.

A batch may also carry correction, review and retirement lines, applied in order, so a cleanup lands in one all-or-nothing append. These lines go through the same validation as `docket correct`, `docket review` and `docket retire`. A line that carries an `id` is refused, a review must come after the line that creates its flag, and a failure names the line number.

```jsonl
{"kind": "question", "text": "Which cache should we use?"}
{"kind": "claim", "text": "Redis already runs in production", "state": "accepted", "scope": "."}
{"kind": "decision", "text": "Sessions live in Redis.", "choice": "Redis", "scope": "src/session.py", "cost": "A later move needs a data migration.", "supports": [["@2"]], "answers": ["@1"]}
```

A prerequisite is followed through restatements and revisions to the head of
its chain. That head must be adopted and applicable for a decision, or accepted
for a claim. A reversal, or a rejected or revoked head, blocks. A decision with missing prerequisites
remains recorded as adopted but reports that it is blocked. See the
[relationship reference](ledger.md#relations).

`docket correct ID`

| Flag | Effect |
|---|---|
| `--text T`, `--rationale R` | Replace the record's text or rationale |
| `--scope PATH` | Replace the scope list. Repeat for more than one value. `.` clears it. |
| `--evidence REF` | Replace the evidence list. Repeat for more than one value. |
| `--revisit R`, `--cost C` | Replace the revisit note or cost-if-wrong; `none` clears the cost. |
| `--pin`, `--unpin` | Replace the pinned flag |
| `--alternative A` | Decision only. Replace the alternatives list. Repeat for more. |
| `--decided-by WHO` | Decision only. Replace who made the call. |
| `--clear scope\|evidence\|alternatives` | Empty a list instead of replacing it. Repeat for more than one field. |
| `--supersede-reason R` | Relabel a supersession as `restate`, `revise`, or `reverse`. The record must have `supersedes`. |
| `--reason R` | Why the record was wrong |

Correct a record's wording or metadata. The record keeps its ID, and a
repeated flag replaces the whole list it names. The command refuses
`--choice`, `--state`, and the relation flags; supersede the record instead
to change those. `docket show ID` lists a record's corrections, and `docket
show ID.N` prints one correction with the values it replaced.

`docket review ID [--note TEXT]`

Record that you checked a claim or decision whose grounds changed. It appends a review line pinning each of the record's own revised, unassessed, disputed or circular grounds to that ground's current head. A flag inherited from a flagged or blocked ground is not pinned; it clears by reviewing or fixing that ground, so review the frontier first. The command refuses with "nothing to review" when no ground is owed, and with "its flags come from ..." when only inherited flags remain. A later revision of the same chain raises the flag again. See [review lines](ledger.md#review-lines).

`docket retire ID --reason TEXT`

Take a record out of the current view without superseding it. The reason is required. The command prints the current records that cite the target and the questions it stops answering. It refuses a record that is already retired or superseded. See [retirement](definitions.md#recorded-state-effective-state-and-currentness).

`docket resolve QUESTION --keep ID`

Resolve a `conflicted` question. ID must be a current answer to it; every other current answer is retired with the reason "conflict on QUESTION resolved for ID", in one append. To merge two answers, record a new answer that supersedes the same-kind ones, then run `resolve --keep` on it to retire the answers of the other kind.

## Reading

`docket list`

| Flag | Effect |
|---|---|
| `--kind K` | Only `claim`, `decision`, or `question` |
| `--state S` | Only records in that state |
| `--find TEXT` | Match record text or a decision's choice, ignoring case |
| `--where QUERY` | Filter with the [query language](#query-language); ANDs with the other flags |
| `--superseded` | Include records a later one retired |
| `--oneline` | One line per record |
| `--json` | Print records as a bare JSON array; see [JSON shapes](#json-shapes) |
| `--count` | Print how many records match, as one integer; with `--json`, `{"count": N}` |
| `--count-by FIELD` | Print `value<TAB>count` lines, most common first. A list field such as `scope` or `supports` counts each item once per record, and a record without the field counts as `(none)`. With `--json`, an object of value to count. |
| `--fields CSV` | With `--json`, keep only the named fields, such as `id,kind,state,text`. An unknown name is an error that lists the valid ones. |
| `--legacy` | With `--json`, keep the `legacy` audit field a schema 1 migration left on a record. Omitted by default. |
| `--plain`, `--pretty` | Force colour off or on |

`docket show ID [ID ...]`

| Flag | Effect |
|---|---|
| `--json` | Print every field except `legacy`. One ID prints one bare object; several print an array in argument order. |
| `--fields CSV` | With `--json`, keep only the named record fields, as in `list`. Without `--json` it is an error. |
| `--legacy` | With `--json`, keep `legacy` |
| `--at ID` | Show the record as history stood at that record |

An unknown ID goes to stderr and the exit code is 1, but the known IDs still print.

`docket graph`

| Flag | Effect |
|---|---|
| `--style forest\|rail\|compact` | Static layout |
| `--kind`, `--state`, `--find` | Filter, as in `list` |
| `--where QUERY` | Filter with the [query language](#query-language). In the viewer it is the initial filter, and clearing it shows every record. |
| `--interactive`, `--no-interactive` | Require or refuse the native viewer |
| `--plain`, `--pretty` | Force colour off or on |
| `--web` | Serve a live view to the browser on localhost until Ctrl-C. In a terminal it prints the URL; type `o` and Enter to open a browser, `q` and Enter to quit. With stdout piped it prints the bare URL and opens a browser itself. |
| `--port N` | Port for `--web`. Default 7347, or a free one if taken |

`docket export`

| Flag | Effect |
|---|---|
| `--format mermaid\|dot\|csv` | A mermaid flowchart, a graphviz digraph, or Gephi tables. Default `mermaid`. |
| `--kind`, `--state`, `--find`, `--where` | Filter, as in `list` |
| `--superseded` | Include retired records and the retire edges |
| `--include-orphans` | Also draw records with no relation in the selection. The `--web` page shows them by default; its `orphans` chip hides them. |
| `--out DIR` | Required by `--format csv`, which writes `nodes.csv` and `edges.csv` there |
| `--detail N` | Characters of text per node. Default 40, `0` for IDs alone. |
| `--direction LR\|TD\|RL\|BT` | With `mermaid` or `dot`, the layout direction. Default `LR`. |
| `--group none\|kind\|scope` | With `mermaid` or `dot`, draw boxes around records by kind or by shared scope directory. Default `none`. |
| `--focus ID` | Draw only the record and the records within `--hops` relation steps of it; a record with no relations draws alone. Exits 1 if `ID` is not in the selection. |
| `--hops N` | Steps from the focused record, 1 to 4. Default 2. Requires `--focus`. |

DOT output packs separate clusters into a grid and tags nodes and edges with `class` attributes.

Claims and decisions carry three derived fields in `--json` output and in `show`:

| Field | Meaning |
|---|---|
| `support` | `clean`, `flagged` (a ground changed or is unsettled and the record has not been reviewed against it), or `unsupported` (no complete set of grounds survives) |
| `review_owed` | a list of `{ground, head, because}`, one per ground to review; `docket review` clears them |
| `lost_grounds` | a list of `{ground, because}` for grounds an unsupported record lost |

`context` prints `review_owed:` and `lost:` lines under an affected record and ends with `# owe review: N; docket list --where is:flagged`. `context --since` adds ", N newly owe review" to its summary and counts a newly unsupported record as no longer available. `show` prints "Review owed" and "Lost grounds" sections, and the text `graph` marks records `? review` or `! lost`. `export` draws a flagged record with a dashed border and an unsupported one with a dotted border, and the csv node table carries a `support` column.

A decision's `depends_on` follows restatements and revisions to the head of the chain. A reversal, or a rejected or revoked head, blocks the decision; a revised prerequisite flags it. An unsupported prerequisite does not block.

### JSON shapes

`list --json` prints an array of the records below and `show --json` prints one. A field appears only when the record has it. For a ledger of a few hundred records the full array runs to hundreds of kilobytes; pass `--fields` to read only what the task needs. `scope` is shown split on commas outside brackets, so a stored `"a.py,b.py"` reads as two entries.

Every record has `schema`, `kind`, `id`, `text`, `state`, `ts`, `author`, `session`, `branch`, `scope`, `rationale`, `supports` (a list of AND sets), `depends_on`, `answers`, `supersedes`, `evidence`, `revisit`, `cost_if_wrong`, and `pinned`. `supersede_reason` appears on a record that supersedes another.

A decision adds `choice`, `alternatives`, and `decided_by`.

The projection adds derived fields. They are never stored in the ledger.

| Field | On | Meaning |
|---|---|---|
| `state` | all | Effective state. For a question, `resolved` once a current accepted claim or applicable adopted decision answers it. |
| `recorded_state` | all | The state as written on the record's line |
| `retired_by` | all | ID of the record that superseded this one; present only on a retired record |
| `resolved_by` | questions | IDs of the records that answer it |
| `applicable` | decisions | `false` when the decision is retired, revoked, or blocked by a prerequisite |
| `blocked_by` | decisions | IDs of the records that make it inapplicable. A retired or revoked decision lists its own ID, so test `applicable` rather than `blocked_by` to find a blocked adopted decision. |
| `support`, `review_owed`, `lost_grounds` | claims, decisions | The support status fields in the table above |
| `corrections`, `original` | corrected records | Correction IDs, and the values the corrections replaced |
| `reviews` | records with review lines | Review lines recorded against the record |

### Query language

`--where` takes one query. The graph viewer's `/` input takes the same one.

    docket list --where 'kind:decision -is:retired scope:docket/ledger.py cache'

| Term | Matches when |
|---|---|
| `word` | the id, text, choice, or rationale contains it |
| `kind:K` | the kind is `claim`, `decision`, or `question` |
| `state:S` | the effective state is S; `state:resolved` finds answered questions |
| `scope:PATH` | a scope entry governs the file PATH, as `docket context --file` scores it |
| `scope:DIR/` | a scope entry starts with `DIR/`, or governs the directory |
| `is:pinned`, `is:corrected`, `is:retired`, `is:blocked` | the record is pinned, corrected, or retired, or is a blocked decision |
| `is:unbuilt`, `is:conflicted` | the record is an adopted decision recorded as not built, or a question with more than one current answer, and each of those answers |
| `is:flagged`, `is:unsupported` | the record is a current accepted claim or adopted decision whose derived `support` is `flagged` or `unsupported` |
| `author:A`, `branch:B` | the author or the branch contains the value |
| `was:ID` | the record carried ID before a migration: its `migrated_from` or its schema 1 `legacy.source_id` is ID. Matches exactly, and a merge across the migration can leave two records with one old ID |
| `after:D`, `before:D` | the record's UTC date is on or after D, or before D; D is `YYYY-MM-DD` |
| `cites:ID` | the record leans on ID through `supports`, `depends_on` or `answers` |
| `supports:ID`, `depends:ID`, `answers:ID`, `supersedes:ID` | the record names ID in that one link field |
| `is:cited` | a current record leans on this one through `supports`, `depends_on` or `answers` |
| `is:orphan` | the record links to nothing and no current record links to it (a retired record's links are ignored), counting all four link fields including `supersedes` |

- Spaces separate terms. Double quotes hold spaces: `author:"a teammate"`.
- A quoted term is always text: `"d12:"` searches for the characters `d12:`.
- A leading `-` negates one term.
- Text terms AND each other, and `is:` terms AND each other. Repeats of any
  other field OR each other: `kind:claim kind:decision`. The groups AND.
- Case is ignored. An empty query matches everything.
- `scope:` takes a path, not a pattern. `scope:graph/**` asks which records
  govern a file named `graph/**`. Use `scope:graph/` for a directory.
- A retired record keeps its state, so `state:adopted` includes superseded
  decisions. `list` hides retired records unless you give `--superseded` or
  the query contains `is:retired`.
- A query that starts with `-` needs `=`: `--where=-kind:question`. argparse
  reads a separate `-kind:question` as an option.
- An export draws only records linked to another record in the selection. A
  narrow query can leave none, and the command then prints `no record in this
  selection carries a relation`.
- An unknown field or value, or a malformed date, exits 1 with a message that
  lists the valid values.

`docket context`

| Flag | Effect |
|---|---|
| `--query TEXT` | Aim the briefing at a task |
| `--file PATH` | Aim it at a file. Repeat for more. |
| `--max-chars N` | Set a hard character ceiling. The default minimum is 512. |
| `--all` | Drop relevance filtering, keep the budget |
| `--auto-scope`, `--no-auto-scope` | Derive scope from the working tree, or never |
| `--since ID` | Report changes after that record; also accepts `ID@DIGEST` from a briefing |
| `--for gemini\|copilot\|cursor` | Wrap the output in that tool's hook format |
| `--from-hook` | Read a SessionStart hook payload on stdin. On `compact` and `clear` it resets which records the read hook has shown, and the index leaves out records the read hook delivers. The plugin's hook passes it; a terminal on stdin is not read. |

## Feature tracking

```
docket feature start <slug> --text TEXT --path GLOB [--path GLOB] [--intends TEXT]
docket feature list [--state STATE] [--json]
docket feature show <slug|id> [--json]
docket feature note <slug> TEXT
docket feature amend <slug> [--status STATUS] [--path GLOB] [--intends TEXT] [--include CSV] [--exclude CSV] [--clear FIELD]
docket feature done <slug> [--held CSV] [--failed CSV]
docket feature abandon <slug> --text REASON
docket feature brief [<slug|id>]
docket feature remap [MAPFILE]
docket feature gc [--expire DAYS]
```

`status` for `start` and `amend` is one of `active`, `paused`, `review`.
`done` and `abandon` close a feature and cannot be reopened under the same
ID; `start` a new one to resume the slug. `--include` and `--exclude` correct
which ledger records a feature's brief attaches, by ID. Each one replaces the
whole list, so `--clear include`, `--clear exclude` or `--clear intends`
empties a list that a later amend must not carry forward. `--held` and
`--failed` on `done` record a verdict on a claim the realized change set
touched; anything attached but unanswered comes back `unanswered`. `brief`
prints the ledger records governing a feature, strongest first; `remap`
repoints `include`/`exclude` IDs that a ledger merge renumbered, following
the record keys each feature stored, or through the ID map `docket rebase
--emit-map` writes when given one. `gc` moves closed, unreferenced features into
`.docket/archive/`; `--expire DAYS` narrows which closed features qualify
and never triggers a move by itself. See [Feature tracking](features.md).

## Maintenance

`docket check` prints the record count when the ledger reads cleanly, and names
the bad line or relation when it does not.

`docket rebase OTHER` renumbers the records in `OTHER` onto the end of this
ledger. Use `--dry-run` to see the ID map first.

`docket migrate` converts an older ledger to the current schema: schema 1 and schema 2 both end at schema 3 in one run. It prints a summary of what it renumbered and keeps the original at `ledger.jsonl.schemaN`. Use `--dry-run` to see the per-record report, every prose rewrite and every unmapped ID, and write nothing. `--rewrite FILE...` rewrites ID citations in the named files in the same run; each file must be tracked and clean, and with `--dry-run` it lists the files and counts instead. `--rewrite` needs a ledger that is about to migrate. `--emit-map PATH` writes the derived classification map and `--map PATH` applies one you edited; both apply to a schema 1 ledger only.

See [Maintenance](maintenance.md) for repair and migration procedures.

## Constructing

`docket construct PATHS` reads the markdown under `PATHS` and stages ledger
proposals in `.docket/proposed.jsonl`. It writes nothing to the ledger.
`--dry-run` lists the documents without API calls. `--jobs N` sets how many
documents are read at once.

`docket construct --review` prints the staged proposals with the source line
each one quotes.

`docket construct --accept` appends the proposals you marked `accepted`.
`--source PATH` takes one document's records and leaves the rest staged.

This command needs the `openai` SDK and an API key. See [Constructing on existing
projects](construct.md) and [Environment variables](environment.md).
