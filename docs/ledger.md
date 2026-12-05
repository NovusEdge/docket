# Ledger reference

Docket writes schema 3 records as append-only JSONL. Each non-empty line
contains one JSON object. Reads validate the complete file, so Docket reports
an invalid line or relation instead of silently dropping it.

## Record types

Every record has these required fields:

- `schema`: the schema number, which is `3` for this format.
- `kind`: `claim`, `decision`, or `question`.
- `id`: a type-prefixed record ID numbered within its kind.
- `text`: the proposition, commitment, or inquiry.
- `state`: the record's recorded workflow state.
- `ts`: the record timestamp string.
- `author`: the person or agent that recorded it.
- `session`: the recording session identifier, when available.
- `branch`: the repository branch, when available.

| Kind | Meaning | Recorded states | Type-specific fields |
|---|---|---|---|
| `claim` | A scoped proposition | `unassessed`, `accepted`, `disputed`, `rejected` | none |
| `decision` | A commitment to a choice | `adopted`, `revoked` | `choice`, `alternatives`, optional `decided_by` |
| `question` | An unanswered inquiry | `open` | none |

A claim's or decision's `text` must be a statement. Recording rejects text
that ends in `?` and tells you to use a question record. Link a decision to
the question it answers with `--answers`.

`alternatives` holds the options considered but not chosen. It can be empty
when there were no competing options. Recording rejects a list that only
repeats the choice, a `rationale` that restates the choice or the text, and a
decision `text` that restates the
choice. Empty `scope`, `alternatives`, `rationale`, and `cost_if_wrong` fields
produce a hint but do not prevent recording.
[Recording](recording.md) covers both tiers.

These checks run at write time. Reading a ledger checks structure alone, so
older records remain readable. For example, this project's ledger contains
81 decisions phrased as questions that predate the rule.

IDs use the type prefix and a positive number that counts within the kind: `c1`, `d1`, and `q1` are the first claim, decision, and question. Each kind counts on its own, and gaps are allowed.

A question's recorded state remains `open`. A current accepted claim or
applicable adopted decision linked to it through `answers` gives it effective
state `resolved` in a derived view.

### Recorded, effective, and current state

- Recorded state is the value stored on the append-only line.
- Effective state changes from `open` to `resolved` for a question with a
  current accepted claim or applicable adopted decision answering it.
- Decision applicability is a separate derived result, exposed through
  `applicable` and `blocked_by`. The decision keeps its recorded state.
- Currentness identifies whether a later same-kind record supersedes the
  record. A superseded record remains available with its original line, state,
  and provenance, but it is not current support.

One line carries one recorded state. The other two readings are derived at read
time, and they can disagree with each other:

```mermaid
flowchart LR
    line[("d7 · decision<br/>state: adopted")]

    rec["Recorded state<br/>adopted"]
    eff["Effective state<br/>blocked by a prerequisite"]
    cur["Superseded by d9<br/>readable, not support"]

    line --> rec
    line --> eff
    line --> cur

    classDef stored fill:#dbeafe,stroke:#1d4ed8,color:#000
    classDef derived fill:#f3e8ff,stroke:#7e22ce,color:#000
    class rec stored
    class eff,cur derived
```

{% hint style="warning" %}
Acceptance and adoption are workflow statuses. Their values do not establish
that a claim is true or a decision is correct. Evidence supplies provenance;
the ledger does not guarantee its freshness or truth.
{% endhint %}

## Common fields

All records also contain these fields. Docket supplies empty strings or lists
when their CLI options are omitted, and sets `pinned` to `false`:

- `scope`: path patterns or component names used for context selection.
- `rationale`: the reasoning recorded with the record.
- `supports`: alternative sets of claims or decisions that support the record.
- `depends_on`: decision prerequisites.
- `answers`: declared links from a claim or decision to questions; a link
  resolves its target only when the source is current and is either an
  accepted claim or an applicable adopted decision.
- `supersedes`: same-kind records retired by this record.
- `supersede_reason`: optional, `restate`, `revise`, or `reverse`; valid only
  with `supersedes`. Absent reads as `revise`. See
  [Supersession reason](definitions.md).
- `evidence`: provenance objects attached to the record.
- `revisit`: a note about when or why to revisit the record.
- `cost_if_wrong`: the stated cost if the record is wrong.
- `pinned`: whether the record scores a fixed bonus in every briefing; defaults
  to `false`. A pin no longer outranks a better scope match.
- `migrated_from`: on a record the schema 3 migration renumbered, the ID it had at schema 2. Records created since never carry it. `list --json` and `show --json` omit it unless you pass `--legacy`, and `docket list --where was:ID` finds a record by it, or by the schema 1 ID kept in `legacy.source_id`.

Path scopes use normalized repository-relative paths. A scope containing a
slash or glob metacharacters uses `fnmatch`; a literal directory scope also
matches its descendants. A bare component name matches query text only and
does not create an implicit component-to-file mapping. A comma in a scope
separates entries except inside `[...]`, so a file whose name contains a comma
cannot be scoped exactly.

`evidence` is a list of objects. Each object requires a non-empty `ref` and may
include `checked_at` and `commit` strings. `author` identifies the recorder.
For decisions, `decided_by` can attribute the commitment to another person or
agent. Both values are self-reported; Docket does not authenticate these
identities.

## Correction lines

A correction line fixes the wording or metadata of an earlier record. The
record keeps its ID, so relations, feature includes, and citations that name
it stay valid.

    {"schema":2,"kind":"correction","id":"d12.1","corrects":"d12",
     "fields":{"scope":["docket/env.py"]},"reason":"scope named the old path",
     "ts":"...","author":"...","session":"...","branch":"..."}

| Field | Meaning |
|---|---|
| `id` | `<record id>.<n>`; `n` counts that record's corrections from 1 and must increase |
| `corrects` | the record id; must equal the id's base and name an earlier record |
| `fields` | replacement values; each replaces the corresponding field in full |
| `reason` | why the record was wrong; may be empty |

A correction may replace `text`, `rationale`, `scope`, `cost_if_wrong`,
`evidence`, `revisit`, and `pinned`, and on a decision also `alternatives`
and `decided_by`. It may not replace `choice`, the state, a relation, the
kind, or provenance: those change what the record commits to, so record a
restatement with `--supersedes` instead.

Nothing may point at a correction id. Commands that read the ledger apply
corrections in file order; `docket show ID --json` carries `corrections` and
`original`, the values before the first correction.

Docket releases from before corrections were introduced cannot read a ledger
containing a correction line.

## Review lines

A review line records that someone checked a record against the current head of each ground it owns a flag for: a revised, unassessed, disputed or circular ground. It clears the flag for exactly those heads, so a later revision of the same chain raises the flag again. A flag inherited from a ground that is itself flagged or blocked is not the reviewed record's to clear; it clears by reviewing or fixing that ground, and a stored pin that names such a ground is ignored.

    {"schema":2,"kind":"review","id":"d72.r1","reviews":"d72",
     "grounds":{"d21":"d93"},
     "note":"d93 tightened the refusal rules; the docs-style choice still stands",
     "ts":"...","author":"...","session":"...","branch":"..."}

| Field | Meaning |
|---|---|
| `id` | `<record id>.r<n>`; `n` counts that record's reviews from 1 and must increase, gaps allowed |
| `reviews` | the record id; must equal the id's base and name an earlier record |
| `grounds` | a non-empty object from each reviewed ground id to the head id it resolved to when reviewed; both must be earlier records |
| `note` | what the reviewer concluded; may be empty |

A review line carries no other keys, no `supersedes`, and nothing may point at it. `docket review` refuses a record that owes nothing, or owes only inherited flags. Reading checks only shape and references, so a review stays readable after the ledger moves on. Commands fold review lines into each record as a derived `reviews` list.

Docket 0.20.x and older cannot read a ledger that contains a `supersede_reason`, a correction of one, or a review line. Upgrade every machine and plugin cache that reads the ledger before the first such line is written.

## Relations

### Supports

`supports` is a list of non-empty ID lists:

```json
"supports": [["c1", "c2"], ["c3"]]
```

IDs in one inner list are conjunctive AND requirements. Inner lists are
alternative OR sets, so the example means `(c1 AND c2) OR c3`. These are
declared grounds. Docket does not verify the corresponding logical implications.
Only claims and decisions can be support targets.

### Decision prerequisites

`depends_on` is an operational relation for decisions. Its targets are claims
or decisions, and it has no OR interpretation.

A prerequisite is followed through restatements and revisions to the head of its chain. A current adopted decision is applicable when all of these conditions hold:

- the head of each claim prerequisite is accepted;
- the head of each decision prerequisite is adopted and applicable.

A reversal, or a rejected or revoked head, blocks the decision. Otherwise the projected record contains `applicable: false` and `blocked_by`
with the unavailable prerequisites. Its recorded choice remains adopted, and a
blocked decision does not resolve a question.

### Answers and supersession

`answers` links a claim or decision to a question. A current accepted claim or
applicable adopted decision resolves its target in the projected view.

`supersedes` retires same-kind records. Docket rejects self-links, unknown or
later IDs, cross-kind supersession, and supersession of an already retired
record.

## Derived views

The validator preserves the original record. `project` adds:

- `recorded_state`;
- effective `state` for resolved questions;
- `retired_by` and `resolved_by`;
- `applicable` and `blocked_by` for decisions;
- `support`, `review_owed`, `lost_grounds` and `reviews` for claims and decisions.

Retiring a record preserves its recorded state and the recorded states of
dependent decisions. Their applicability is recalculated, and any older
predecessor stays retired.

`show --json` exposes the original record and derived fields. `list --json`
returns machine-readable projected records. `graph` sends a version 2 projection
to the native viewer.

The graph projection keeps the legacy renderer keys `question`, `answer`,
`cost`, `sets`, and the deduplicated `supports` union, while adding typed
metadata and relation fields. `sets` preserves the complete AND/OR formula;
the union serves the renderer as a convenience.

## Bounded context

`docket context` renders projected records for a harness.

Current records are presented in two tiers when space permits. The full-text
tier holds complete record blocks. The index tier lists remaining records with
one line per record: ID, kind, state, and clipped text. Higher-scoring records
receive longer index lines. The index names at most `index.max_lines` records,
40 by default, in score order, and closes
with a count and `docket list` for the remainder.

- The budget target is 8,000 characters.
- A record matching the task scope or query renders in full even past the
  target, up to three times it.
- `--max-chars` sets a hard ceiling instead, with a minimum of 512 characters.
- The budget includes the header, record blocks, index lines, warnings, and the
  retrieval footer.
- Docket keeps propositions and negations whole. Over the ceiling it shortens
  index lines, then trims the lowest-scoring ones, then lists bare IDs.

Under the plugin's SessionStart hook (`docket context --from-hook`), a record
whose every scope entry is an existing file or an existing directory at least
two levels deep leaves the index, because the read hook names it when the agent
opens a file it governs. One header line counts those records by top-level
directory. A task match among them still renders in full. Every other
invocation keeps them in the index.

Records rank by an integer score over scope match strength, query term rarity,
position in the record sequence, pinning, and how many records point at the
record. An exact path scope outranks an explicit `--query`, and a query outranks
a glob or directory scope. An explicit query describes the task directly;
scope derived from the working tree is an estimate. Each full-text record
prints its score and components.

A blocked decision prints one `blocked:` line for each chain of prerequisites.
The line names every step and the reason the last one is unavailable, which the
projection cannot supply: `blocked_by` flattens a chain into one list, so it
cannot tell a two-step chain from two direct prerequisites. Each record on such
a chain enters the full-text tier directly after the decision, under the label
`blocking prerequisite`.

Docket then adds related records in both directions: grounds, prerequisites,
dependents, questions, and their answers. A related record inherits half its
parent's score per hop, and expansion stops when that falls under the floor.
`--all` asks for every record in the full-text tier, subject to the budget. A
record that does not fit still falls to an index line.

With no `--query`, `--file`, or `--all`, Docket derives file scope from the working
tree's changed and untracked files. `--no-auto-scope` disables that, and
`--auto-scope` forces it alongside an explicit query. A clean tree scopes from
the paths the last commit touched, because that is the likeliest starting point
for the next piece of work. A repository with no commits stays unscoped.

The header includes ledger identity, a deterministic revision, and the latest
record as `ID@DIGEST`. A file scope too long to print whole is named by its own
digest and a count, so the briefing stays reproducible from its header. The
footer reports tier counts, incomplete relation coverage, prerequisite coverage,
evidence-provenance limits, and a `docket show ID --json` retrieval command.

The coverage line measures the caller's task matches and their prerequisite
closure. It reports either that all of them reached the full-text tier, or how
many stayed in the index. Indexed records remain retrievable by the IDs and
retrieval command in the briefing.

Weights, budget, index detail, expansion decay, and the auto-scope cap come from
`.docket/config.toml` when it exists. See [the annotated example](config.example.toml).
A briefing rendered with tuned settings names them in its header, so its
ordering stays reproducible.

```sh
docket context
docket context --query "cache invalidation" --file src/cache.py --max-chars 4000
docket context --all --max-chars 12000
```

The renderer does not fetch evidence, call a tokenizer, infer truth, or
propagate state. Re-run the briefing after compaction or resume through the
harness's existing hook surface.

## Reading history from a point

`docket context --since RECORD_ID` reports what changed after that record: the
records added since, and the records that lost availability since. A record that
was already unavailable at the baseline is not a change and does not appear.

`--since` accepts `ID` or the `ID@DIGEST` pair the header prints. The digest
covers the history up to and including that record. `docket rebase` renumbers a
tail, so an ID alone can name a different record after a rebase. The digest
catches that case and refuses the baseline. An unknown or stale baseline prints
a note on stderr, then a full briefing. Nothing calls `--since` automatically.
The session hooks fire on startup, resume, clear, and compact only.

`docket show ID --at RECORD_ID` projects the ledger prefix that ends at the
named record, so a supersession or an answer recorded later does not appear. An
unknown baseline exits 1.

```sh
docket context --since d40
docket context --since d40@7f3a9c21e0b4
docket show c12 --at d40
```

## Sharing a ledger

`append` allocates the record ID, validates, and writes while holding an
exclusive lock on `ledger.jsonl.lock`. This prevents concurrent writers on
one host from allocating the same ID twice. Readers take a shared lock
on the same file so they do not read a partially written line.

Two branches that both record append different lines after the same last line. `docket init` adds `.docket/ledger.jsonl merge=docket` and `.docket/features.jsonl merge=docket` to `.gitattributes` and registers `docket merge-driver` in the clone's git config, after which `git merge`, `git rebase` and `git cherry-pick` merge the ledger themselves: records on both sides are kept, the other side's new records take fresh IDs, and references follow. Git invokes `merge-driver`; it is not a command you run.

The driver recognises a record it already merged, even under its new ID, so merging the same branches again in either direction adds nothing twice. An incoming record that is found in the common ancestor but is no longer on our side was removed or rewritten by us, so it stays out; this is why a cherry-pick brings only the picked commit's records.

The driver needs `docket` on PATH. `init` registers nothing when it is absent and says so, and the session briefing prints a one-line notice in a clone where the attribute is set but the driver is not. Re-run `docket init` in a fresh clone to register it. A clone without the driver registered gets an ordinary git conflict on the ledger.

When the driver cannot merge, git reports an ordinary conflict. This happens when both sides superseded one record, when a cherry-picked record cites one the target lacks, or when a file does not read. The driver always leaves conflict markers in the file and exits non-zero, falling back to one whole-file block when `git merge-file` cannot produce them. Resolve it with `docket rebase`, not by hand: recover each side's complete ledger without conflict markers. The active ledger must contain a valid version from one side. Keep the other side's valid file separately, then run:

```sh
docket rebase ../other-branch/.docket/ledger.jsonl --dry-run
docket rebase ../other-branch/.docket/ledger.jsonl
```

Rebase finds the prefix both files share, then appends the other file's
remaining records under fresh IDs. References inside that tail follow the
renaming. References into the shared prefix stay valid, because prefix IDs never
move, and no prefix record can point into the tail: validation forbids forward
references. `--dry-run` prints the ID map and writes nothing.

Resolving the conflict by hand can silently change a reference. If you keep
branch A's `c46` and branch B's `d47`, a reference from `d47` to `c46` now
targets A's record. Validation passes because the target exists and has the
right kind, even though it is not the record B cited. Use `docket rebase` to
preserve these references.

Both sides of a merge or `docket rebase` must be at the same schema. A branch still at an older schema runs `docket migrate` and commits first; the merge driver refuses otherwise and names the side that is behind, and `docket rebase` stops at the first file it reads that is behind.

Never use a union merge driver on the ledger. It keeps both branches' tails, which leaves two records holding one ID, and every command then fails, including the session hook.

When a ledger stops reading, run `docket check`. It reports every malformed,
duplicate, out-of-order, and invalid record with its line number, where a normal
read stops at the first fault.

Docket does not merge divergent decision trees semantically. Two branches that
decided the same question differently produce two adopted decisions after a
rebase. A person resolves that by superseding one of them. Two branches that both correct one record keep both corrections, and the later-numbered one wins on any field both set.

## Migrating a schema-1 ledger

A schema-1 ledger typed a `settled`, `ruled-out`, or `open` state instead of a
`kind` and `state` pair. Every command that reads such a ledger fails with an
actionable error. Run `docket migrate` to convert it in place.

```sh
docket migrate
```

The command derives a classification map from the old state field alone:

| Schema 1 state | Kind | State |
| --- | --- | --- |
| `settled` | decision | adopted |
| `ruled-out` | decision | adopted |
| `open` | question | open |

`ruled-out` maps to an adopted decision, not a revoked one: it commits to not
doing something, and that commitment still applies. A revoked decision renders
as unavailable support, which would tell an agent to ignore a live constraint.

Migration keeps the original. The converted ledger replaces `ledger.jsonl`, and the untouched file survives at `ledger.jsonl.schemaN`, where N is the schema the ledger started at. A ledger already at the current schema stays unchanged, and any features file still at schema 1 is remapped. `--dry-run` prints the per-record conversion and writes nothing. A schema-1 ledger goes straight to schema 3 in one run.

Migration handles two common legacy relationships automatically:

- A `supersedes` edge that points at a question becomes an `answers` edge.
  Schema 2 does not let a question carry `answers`.
- A `because` edge that points at a question is dropped. Schema 2 has no
  relation for this. The old edge still shows up in `legacy` metadata.

The command prints a warning line for each fix.

One case still stops the migration: a `settled` or `ruled-out` record with no
answer. There is no text to build a `choice` from. It prints the affected
records and a recovery: derive a map to a file, edit it, then apply it
explicitly.

```sh
docket migrate --emit-map map.json
# edit map.json by hand
docket migrate --map map.json
```

## Migrating to schema 3

[Schema versions](schemas.md) gives the full upgrade procedure, including branches and interrupted runs.

Schema 3 numbers each kind on its own: the first claim is `c1`, the first decision `d1`, the first question `q1`. A schema 2 ledger fails to read until you run `docket migrate`, which renumbers every record, retired ones included, in one pass and keeps each record's schema 2 ID in `migrated_from`.

    docket migrate --dry-run
    docket migrate

The first prints the per-record report, then every prose field it would rewrite and every ID token it would leave as written, and writes nothing. The second prints a summary: records renumbered per kind, prose fields rewritten, features events rewritten, and files rewritten. It also renumbers corrections and reviews with their targets, rewrites `.docket/features.jsonl` and `.docket/archive/features-*.jsonl` to the new IDs, and keeps the original at `ledger.jsonl.schema2`. Commit `ledger.jsonl` and the features files, and do not commit the `ledger.jsonl.schemaN` backup: two migrated branches that both commit it conflict on merge, and an uncommitted one left by another branch blocks the next migration until you delete or move it.

`--rewrite FILE...` rewrites ID citations in the files you name, in the same run and with the same rule: each `c`, `d` or `q` token that names a renumbered record is replaced once, so `d4` becoming `d2` never feeds `d2` becoming `d1`. A file with nothing to rewrite is left alone, and `--dry-run` lists the files and counts without writing. Each file must be tracked and have no uncommitted changes, so git holds the old text and an interrupted run shows up as a modified file to restore with `git checkout -- FILE` before you rerun. Name files that cite real records; documents full of illustrative IDs such as `d2` would be rewritten wrongly. `--rewrite` is refused on a ledger already at schema 3, and `--map` and `--emit-map` are refused on a schema 2 ledger.

Old IDs stay searchable and stop resolving. `docket list --where was:ID` finds the record that carried an old ID, and `docket show ID` for an ID that no longer exists names that command. If the old ID is also a current ID, `show` resolves to the current record without comment.

Each branch migrates itself before it merges. The merge driver refuses to merge a ledger or features file whose side is still at an older schema, says which branch to migrate, and leaves the usual conflict markers so the file cannot be committed by accident. Abort the merge, rebase or cherry-pick in progress, migrate the branch that is behind, commit, and merge again. A collaborator on 0.25.x cannot read schema 3, so everyone upgrades docket and the plugin before a migrated ledger is merged.
