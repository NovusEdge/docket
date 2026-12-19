# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.0.1] - 2026-12-19

### Changed

- The web graph's Organic layout uses ForceAtlas2 forces, as in Gephi, so clusters spread out with a clear gap around every card instead of clumping. With Organic chosen, the settings show Spacing and Gravity sliders, saved in the page link.
- This repository's own ledger is consolidated: restated groups merged, stale records retired, and missing links backfilled.

## [1.0.0] - 2026-12-19

### Added

- `docket retire ID --reason TEXT` takes a record out of the current view without superseding it. Citers through `supports` or `depends_on` are flagged `because: retired`.
- Questions with more than one current answer read `conflicted`. `docket resolve QUESTION --keep ID` retires the other answers, `where is:conflicted` lists them, and `docket check` prints them as warnings without changing its exit code.
- `docket decision --built/--not-built` and a `built` field in `docket record` batches mark a decision designed but not implemented. `where is:unbuilt` selects them, and viewers and `export` show "adopted, not built".
- `docket record` batches accept correction, review and retirement lines.
- `docket show` takes several IDs and `--fields` with `--json`: one ID prints one object, several print an array, and an unknown ID goes to stderr with exit 1 while the others print.
- `docket list --count` and `--count-by FIELD` count matching records instead of printing them.
- `--where` accepts `cites:ID`, `supports:ID`, `depends:ID`, `answers:ID`, `supersedes:ID`, `is:cited` and `is:orphan` in `list`, `graph` and `export`.
- A decision written with a scope and no links gets a stderr note naming up to three current decisions with overlapping scope. It never refuses the write.

### Changed

- A decision is refused when any alternative equals its choice, not only when all do.
- An older docket (0.25.0 and later) skips retire lines with a warning and shows the target as current; `docket update` fixes this.
- `docket graph --web` opens on a new Graph view: a full-window canvas centred on one record that draws every record within 1 to 5 links of it, every record linked to it (All) or the whole ledger (Ledger), as concentric rings by hop or as an organic layout, with curved or straight links. Hovering fades everything a card or link does not touch, typing in the search box fades the cards that do not match, links to the centre record carry moving dashes, and cards glide to their new places when the centre changes. Layout runs off the main thread.
- The web view's controls are one floating toolbar (search, view, hops, fit, filters, settings, details), and record details open in a drawer that overlays the page instead of narrowing it. Layout, link style and theme sit under the settings button; export and copy link are commands in the search box.

### Removed

- The web view's Flow, Time and Organic ELK arrangements and their direction switch, lineage mode, the column of unlinked records, the graph legend and the `elkjs` dependency. Links that name a lineage open the Graph centred on that record.

## [0.33.0] - 2026-12-05

### Changed

- `docket graph --web` has a new look: warm paper and ink colours in light and dark, self-hosted Atkinson Hyperlegible type, and colour kept for claims, questions and records that need attention.
- The timeline lists records newest first under day headers that stay in view, and names each row's relations after its text.
- The text filter hides rows that do not match and marks the matches. The top bar counts what is shown, gives each kind button its count, and says when the server stops answering.
- The Graph view opens centred on the selected record or on the newest linked records, packs to the window, shows less detail on cards as you zoom out, and lists unlinked records in a column beside the canvas. One toolbar holds direction, zoom, fit, export and an edge legend.
- The record panel shows every field the ledger holds, including alternatives, evidence and revisit, and lists related records with their text and date.
- ⌘K ranks exact id matches first, matches only records that contain every word typed, and lists commands.

### Added

- Graph arrangements: Flow (layered, as before), Time (along a date axis) and Organic (related records clustered).
- A Needs attention filter for open questions and records that are disputed, unassessed, unsupported or owe a review.
- Keyboard navigation in the timeline (`j`, `k`, arrows, Enter, `l` for lineage, `g` then `t` or `g` to switch view, `?` for the key list), and Back returns to the record opened before.
- Loading, empty and unreachable-server states that say what to do next.

## [0.32.1] - 2026-12-05

### Fixed

- `docket update` no longer stops when one plugin marketplace fails to refresh, for example a private marketplace without credentials. It finishes the other Claude Code and Codex plugin updates and then reports the failure.

## [0.32.0] - 2026-12-05

### Changed

- The plugin's read hook names the records governing a file when the agent reads it, not only when it edits it, with each decision's choice. Each record is shown once per session and once per subagent, five at a time, and compaction resets the set.
- Under the plugin's SessionStart hook, the briefing replaces the index lines of records the read hook delivers with one count line by directory. Other harnesses, Codex included, keep the full index.
- Recording refuses a decision without `--cost` and a claim or decision without `--scope`. `--cost none` and `--scope .` state that nothing breaks on reversal or that the record governs the whole repository, and store empty values. Claim and decision text needs at least four words. `docket construct accept`, `migrate` and `rebase` are unaffected.
- `docket correct --cost none` and `--scope .` clear the field instead of storing the literal.
- `--scope a,b` and comma-joined scopes already in a ledger read as separate entries.

### Added

- `docket record` batch lines accept the flag spellings `cost`, `alternative` and `pin`, a plain string for list fields, comma strings for ID lists and `supports`, and one object for `evidence`.

## [0.31.2] - 2026-11-09

### Fixed

- `docket feature start` records the freshest fork point as `base`. It took the merge base with the local `main`, which goes stale in clones that branch from `origin/main`, so `feature done` reported every file the default branch had gained since as unintentional. It now compares `origin/HEAD`, `origin/main`, `origin/master`, `main` and `master` and keeps the newest merge base, preferring the remote one when they diverge.

## [0.31.1] - 2026-11-03

### Fixed

- The merge driver no longer renumbers records that are already on the default branch. When `git merge` brings the default branch into a branch that has not reached it, the branch's new ledger records and feature events take the fresh ids and the default branch's keep theirs, so citations of them elsewhere stay correct. With no default branch to find (`origin/HEAD`, `origin/main`, `origin/master`, `main` or `master`), or under `rebase`, `cherry-pick` and octopus merges, the current side still keeps its ids.

## [0.31.0] - 2026-10-28

### Added

- `DOCKET_HOOKS=off` silences the pre-edit hook and the session briefing's feature, update and merge notices. The briefing still prints the ledger.

## [0.30.0] - 2026-10-21

### Changed

- The pre-edit hook tells the agent to start a feature when a session edits its third distinct file outside `.docket/` and no feature is open, once per session.
- The docket-feature skill triggers before a change reaches its third file, and finishing within the turn no longer exempts a change from a feature.
- The no-feature briefing hint says to start a feature before editing further, instead of only when the work continues past the session.

## [0.29.0] - 2026-10-16

### Changed

- `docket context` exits 0 on an unreadable ledger and prints the error with a pointer to `docket check`, so the session hook still tells the agent something. Every other command keeps exiting nonzero.
- `--evidence` accepts a value that parses as non-object JSON, such as an issue number, as a plain reference.
- `docket construct` retries 429, 5xx, timeouts and connection errors by status code and exception class, honours `Retry-After` up to 60 seconds, and no longer stacks SDK retries on its own. Schema violations and truncated output are not retried.
- `docket construct` skips a document over 200,000 characters with a message naming it, reports truncated model output as its own error, and fences the document body in the prompt as data.
- `docket construct` dates a document from git before its own `Date:` line or filename; `--review` marks dates that did not come from git.
- The installer writes the PATH line to the first existing of `~/.bash_profile`, `~/.bash_login` and `~/.profile` for bash on macOS, honours `ZDOTDIR` for zsh, and appends the line at apply time instead of rewriting the file.
- Uninstall removes only Cursor and Copilot hook entries whose command equals the one the installer writes. Entries an older release wrote with a different command string are left in place.
- The launcher resolves the latest release tag once and downloads the checksums and installer from it, with a 30-second socket timeout.
- The ledger guard hook follows a plain `cd DIR` through a command chain, treats globs under `.docket/` that could match a docket file as the ledger, and no longer asks on `>/dev/null` or `2>&1` redirects.
- The docket skill marks more than one `--supports` set, `--depends-on` and the derived blocked state as experimental.
- `docket` imports a subcommand's module only when that subcommand runs.

### Fixed

- A record containing U+2028, U+2029 or U+0085 made every later read of the ledger or feature store fail. Every JSONL reader now splits on newline only.
- `--dry-run` no longer creates the ledger lock file or its directory.
- `docket construct` reports a provider response with no text block as an error instead of crashing.

## [0.28.0] - 2026-10-16

### Changed

- `docket graph --web` is a new page with two views. Timeline, the default, lists records by time with git branches drawn as lanes and link chips in place of arrows; pills at the top and bottom edge point to linked records scrolled out of view. Graph draws readable cards laid out by ELK, with right-angled edges, and lists records with no relation beside the canvas. "Show lineage" opens one record's supersession chain and direct links as a fitted subgraph.
- The page searches all records with ⌘K or Ctrl+K, keeps the view, lineage, selection, direction and filters in the URL, and has light, dark and system themes.

### Removed

- The web view's Force, Radial and Circular engines, its grouping, and its focus and hops controls; lineage replaces focus. `docket export` keeps `--group`, `--focus`, `--hops` and `--include-orphans`.
- `/api/graph` no longer returns DOT and ignores query parameters. The vendored Graphviz WASM is no longer shipped.

## [0.27.0] - 2026-10-07

### Added

- `docket context` prints a one-line hint above the records when no feature is open and the working tree has uncommitted changes outside `.docket/`. The hint tells the agent to load the docket-feature skill if the work continues past the session. A clean tree, changes only under `.docket/`, or any git failure prints nothing.

### Changed

- The docket-feature skill description now names its triggers (work that outlasts the session or goes to another agent, resuming such work, closing it), and the docket skill points to it.

## [0.26.0] - 2026-10-07

### Changed

- **Breaking:** schema 3 numbers each kind on its own, so claims are `c1…`, decisions `d1…` and questions `q1…`. Every record in an existing ledger is renumbered once, retired records included, and keeps its schema 2 ID in `migrated_from`. Old IDs stay searchable and no command resolves them. Every collaborator must upgrade docket and the plugin before merging a migrated ledger, because 0.25.x cannot read schema 3 and its session hook reports an error. Each project runs `docket migrate` once and commits the result.
- Each branch migrates itself before it merges. The merge driver refuses a ledger or features side that is still at an older schema, names the branch to migrate, and leaves conflict markers; abort the merge, migrate that branch, commit, and merge again.
- A merge or `docket rebase` now rewrites `c`, `d` and `q` IDs mentioned in a record's prose along with its relations, and matching ignores those IDs so a record merged under a new number is not appended twice.
- `docket migrate` runs every step from the ledger's schema to the current one, so a schema 1 ledger reaches schema 3 in one run. It prints a summary by default and, with `--dry-run`, the per-record report, every prose field it would rewrite and every ID it would leave as written. It keeps the original at `ledger.jsonl.schemaN`, where N is the starting schema. `--map` and `--emit-map` apply to schema 1 only.
- The migration rewrites `.docket/features.jsonl` and `.docket/archive/features-*.jsonl` to the new IDs and moves their schema to 2.
- `docket check` compares ID order per kind, and on a ledger older than the running docket prints the migrate instruction once.
- The pre-edit hook asks before an edit to any `ledger.jsonl.schemaN` backup, not only `.schema1`.

### Added

- `docket migrate --rewrite FILE...` rewrites ID citations in the named files in the same run. Each file must be tracked by git and have no uncommitted changes. With `--dry-run` it lists the files and counts and writes nothing. It is refused on a ledger already at schema 3.
- `docket list --where was:ID` finds a record by the ID it had before a migration, and `docket show ID` names that command for an ID that no longer exists.
- `list --json` and `show --json` drop `migrated_from` along with `legacy` unless `--legacy` is passed.
- The session hook prints the migrate instruction on stdout, with exit 0, when the ledger is older than the running docket, so the agent sees it. Any other ledger error still prints on stderr with exit 1.

## [0.25.1] - 2026-10-05

### Fixed

- The 0.25.0 release build failed on a terminal banner test that assumed colour was off, so 0.25.0 was tagged but never published. 0.25.1 is the first release carrying the 0.25.0 changes.

## [0.25.0] - 2026-10-05

### Added

- `docket export --include-orphans` also draws records with no relation, in all three formats.
- `docket record [FILE|-]` appends a JSONL batch of records, validating every line before writing any. An ID written `@N` names the Nth record of the batch.
- `claim`, `decision` and `question` take `--dry-run`, which validates against the ledger and prints the record without writing, and `--json`.
- The pre-edit hook names the records whose exact file scope, or a directory scope at least two levels deep, covers the file being edited, once per file per session.
- `docket context --explain` prints each record's `selection:` score line, which the briefing now leaves out by default.
- `docket list --json --fields CSV` keeps only the named fields. `--legacy` on `list` and `show` brings back the migration audit block.
- `features.jsonl` merges through the docket merge driver, which renumbers the other branch's colliding feature IDs. `docket init` adds the attribute.
- Feature events store a key for each ledger ID they cite. The brief follows the key when a ledger merge renumbered the record, `docket check` reports such IDs, and `docket feature remap` with no map file repoints them.

### Changed

- Every ID flag on `claim`, `decision` and `question` accepts repeats and comma lists. A flag the kind cannot carry, such as `--depends-on` on a claim, is a usage error. Every record flag has help text.
- The briefing stays within its target unless an exact path scope or a query hit needs more room; a glob or directory scope no longer unlocks the overflow. Index lines keep their ID, kind, state and headline. Records drop the `role`, `provenance`, true `applicable` and repeated evidence lines, and the header names the docket command path.
- `list` and `show` JSON leave out the `legacy` migration audit block unless `--legacy` is passed.
- A ledger line written by a newer docket, with a kind or field this version does not know, is skipped or stripped with a warning on read. Writing to such a ledger asks for `docket update`.
- The `legacy` audit block is validated only as an object, and a rebase carries it through unchanged.
- The docket skill says when to load it and links to the docs for scoring, export, ledger location, migration and repair.

- `docket graph --web` run in a terminal no longer opens a browser on its own. It prints the URL and waits for `o` and Enter to open one, or `q` and Enter to quit. The terminal viewer's `w` key still opens a browser.
- The `docket graph --web` page draws every current record, including records with no relation. Its `orphans` chip hides those and lays the graph out again without them.
- With `--group kind` or `--group scope`, DOT output lays the unconnected records in each box out in rows instead of one tall column.
- Fitting the web view to the window keeps the graph clear of the toolbar.
- DOT output packs the largest components first (`packmode="array"`), so related records lead and records with no relation trail.

### Fixed

- The web view's Radial and Circular engines no longer accept a grouping. Graphviz draws no boxes for them and spread the grouped records out along spokes.
- A crash midway through an append no longer leaves the ledger unreadable. Reads skip the torn final line and the next append removes it.
- A repeated `--depends-on`, `--answers` or `--supersedes` kept only its last value.
- `docket init` copies the global ledger under its lock and through an atomic replace.
- A nested repository or submodule without its own `.docket` no longer writes into its parent project's ledger.
- The web view and `docket export` drew no node for a current record whose only relations pointed at retired records, such as a record that superseded another and had no other link.

### Removed

- The ledger backups and v0.8 migration map in `.docket/`, and `scripts/migrate_ledger.py`, `scripts/rescope_ledger.py` and `scripts/declarative_ledger.py`. `docket migrate` and `docket correct` replace the scripts.

## [0.24.0] - 2026-10-03

### Added

- `docket graph --web` serves a live, localhost-only browser view of the relation graph, with `--port N` to pick the port.
- The `w` key in the terminal graph viewer opens the web view for the current filter.
- `docket export --group none|kind|scope` draws boxes around records, and `--focus ID --hops N` draws only a record and the records within N relation steps of it.
- The `docket graph --web` page has a Layout popover for engine, direction and grouping, and a "Focus here" control in the record drawer. Layout state is kept in the URL query string.

### Changed

- `docket export --format dot` packs disconnected clusters into a grid and tags nodes and edges with `class` attributes.

## [0.23.0] - 2026-10-03

### Changed

- `docket export` replaces `docket graph --format`, which is removed with no alias. `--format` defaults to `mermaid`, and `--out`, `--detail`, `--direction` and `--superseded` moved with it. `graph` is now only the viewer and the text renderer.

## [0.22.1] - 2026-10-03

### Changed

- The user guides cover 0.21 and 0.22: supersession reasons in Recording decisions, a "Records that need review" section and the export borders in Reading your ledger, and the merge driver in Sharing and maintenance.

## [0.22.0] - 2026-10-02

### Added

- `docket graph --format mermaid|dot` draws a flagged record with a dashed border and an unsupported one with a dotted border. The csv node table gains a `support` column.
- A git merge driver for `.docket/ledger.jsonl`. Branches that both recorded merge without a conflict: the other side's new records take fresh IDs, references follow, and a record already merged is not added twice. When it cannot merge it leaves conflict markers. `docket init` now adds `.docket/ledger.jsonl merge=docket` to `.gitattributes` and, when `docket` is on PATH, registers the driver in the clone's git config; re-run it in a fresh clone. The session briefing notes a clone where the attribute is set but the driver is not.

### Fixed

- This repository's `.gitattributes` no longer applies a union merge to the ledger, which produced duplicate IDs.
- `docket rebase` no longer appends a tail it has already absorbed.

## [0.21.0] - 2026-10-02

### Added

- A supersession can carry `--supersede-reason restate|revise|reverse`, and every claim and decision derives `support` (`clean`, `flagged` or `unsupported`) with `review_owed` and `lost_grounds`. A citation follows supersessions to the head of its chain: a restatement keeps the citing record clean, a revision flags it, a reversal removes the ground. `unassessed`, `disputed` and blocked grounds flag; `rejected` and `revoked` grounds are lost. Support that is circular and never grounded is flagged with `because: circular` rather than lost.
- `docket review ID [--note TEXT]` acknowledges a record's own revised, unassessed, disputed or circular grounds against the heads it was reviewed against. A later revision of the same chain raises the flag again. A flag inherited from a flagged or blocked ground clears by reviewing or fixing that ground; `docket review` refuses a record that owes only those, and review the frontier first.
- `docket correct ID --supersede-reason VALUE` relabels a supersession. `--where` takes `is:flagged` and `is:unsupported`. `show --json` and `list --json` carry `support`, `review_owed`, `lost_grounds` and `reviews`.

### Changed

- A prerequisite in `depends_on` now follows restatements and revisions to the head of its chain instead of blocking the decision; only a reversal, or a rejected or revoked head, blocks. A `--since` token minted before the upgrade still matches unless a decision's applicability changed under the new prerequisite rule; then it prints a full briefing.
- Every supersession recorded before this release reads as `revise`, so records citing a superseded record owe review after upgrading. Relabel restatements with `docket correct ID --supersede-reason restate`.
- A ledger with any `supersede_reason`, a correction of one, or a review line cannot be read by docket 0.20.x or older. Upgrade every machine and plugin cache that reads the ledger first.

## [0.20.2] - 2026-10-02

### Fixed

- The ledger guard no longer asks before `git add`, `git stage` or `git commit` on a ledger, and no longer treats a quoted-heredoc commit message (`-F - <<'EOF'` or `-m "$(cat <<'EOF' ...)"`) as an opaque command. An unquoted heredoc, a command after the message, and every other git subcommand that rewrites the file still ask.

## [0.20.1] - 2026-09-24

### Added

- Docket is released under the MIT license, in `LICENSE` and in both plugin manifests.
- `PRIVACY.md` states what Docket stores and when it makes network requests.

### Changed

- A pushed `v*` tag now publishes the release. The Release workflow tests the tagged tree, builds the installer and graph viewer binaries, and creates the GitHub release with its changelog notes. `just release` stops after it pushes the tag, and no longer needs `gh`.

## [0.20.0] - 2026-09-23

### Added

- `docket list --where` and `docket graph --where` take a query language: plain words, `kind:`, `state:`, `scope:PATH`, `is:pinned|corrected|retired|blocked`, `author:`, `branch:`, `after:`, and `before:`, with `-` to negate a term. `docs/commands.md` lists the rules.
- The graph viewer filters with the same language. It previews text terms as you type and asks the CLI about field terms when you press `Enter`. A bottom pane shows the filter, the match count, the sort, and the key hints, and `?` opens a help overlay.

### Changed

- The graph viewer's `/` searches the id, text, choice, and rationale, and ANDs its words. Before, it matched one substring across every field. The `LEDGER GRAPH` title and the separate search line are gone.

## [0.19.0] - 2026-09-23

### Added

- `docket correct` fixes a record's wording or metadata while it keeps its id. Corrections are ledger lines, `docket show` lists them, and briefings tag corrected records. A ledger that holds a correction needs this release or later to read.

### Changed

- `docket claim` and `docket decision` refuse a text that ends in `?`. A
  decision states the commitment; the question it settled goes in `docket
  question` and links back with `--answers`. 81 of this project's first 82
  decisions were recorded as the question, which left the graph viewer
  labelling every commitment as an open inquiry.
- `docket decision` refuses a text that only restates `--choice`.
- `docket construct` refuses a question-shaped proposal when it stages one,
  rather than at append time. `construct accept` writes each record as it goes,
  so a refusal raised mid-loop left the run half-applied.
- Record ordering keys off a record's position in the ledger file instead of
  its ID number. No output changes: the two orders are identical while IDs
  allocate from a shared counter. This is what lets per-kind IDs land without
  re-ranking every briefing.

Reading is unaffected. Every check runs at write time, so a ledger recorded
under the old rules still reads and `docket rebase` still merges a branch that
predates them.

### Changed

- 0.17.1 shipped `docket graph --format csv` under a patch number, which
  understates it. This release carries the same feature under a minor version,
  so a reader comparing version numbers is not misled about what changed.

### Fixed

- A rolled changelog heading got two blank lines under it, because the captured
  section already opens with the blank line that followed `## [Unreleased]`.
- `just release` restores VERSION, the changelog and both plugin manifests when
  it aborts. The bump has to precede the test, because a test compares the
  running `--version` against VERSION, so a failing test left a half-applied
  bump behind with nothing saying how to undo it.

### Documentation

- The `docket` skill now covers `graph --format`: the three shapes, what each
  one is for, and the flags that narrow all of them.

## [0.17.1] - 2026-09-19

### Added

- `docket graph --format csv --out DIR` writes `nodes.csv` and `edges.csv` for
  Gephi, or for anything else that reads a node table and an edge table. Two
  files, because Gephi imports each separately. Nodes carry `kind`, `state`,
  `retired`, `scope` and the full text as attributes, so a partition or a
  filter works on the imported graph. Edges name the relation in `Label`. The
  `set` join node for a record with more than one support set appears here
  too, carrying `kind` `set`.

### Fixed

- `just release` now rolls the changelog, and refuses to release while
  `## [Unreleased]` is empty. 0.13.0 shipped with its entry still under that
  heading and nothing reported it. `scripts/roll_changelog.py` moves the
  section under a dated version heading and moves the compare links with it.
  (#20)
- `just release` now publishes the GitHub release as well, through a new
  `just publish` it calls at the end. A tag alone reaches nobody: `docket
  update` reads `releases/latest`, and v0.16.0 was tagged and pushed while
  every installed copy was still offered 0.15.0. The release body comes from
  the changelog section, so the page and the file never disagree.

### Documentation

- `docs/recording.md` and `docs/ledger.md` now state the two tiers 0.14.0
  introduced: a repeated `--alternative` or a restated `--rationale` is
  refused, four reasoning fields hint and record anyway, and both checks run
  at write time so an older ledger still reads. (#18)
- `docs/north-star.md`, `docs/agent-context-goals.md` and `docs/definitions.md`
  now separate the exercised parts of the schema from the provisional ones,
  with the counts from this ledger. No decision has ever derived as blocked,
  one record carries more than one support set, and nine declare a
  prerequisite. (#19)
- `docs/installation.md` covers running setup again on a machine that already
  has Docket, which is how a second harness or a construct provider gets
  added. It names what carries forward, what must be repeated, and what
  `--dry-run` shows. (#21)

## [0.17.0] - 2026-09-19

### Added

- `docket graph --format mermaid` and `--format dot` print the relation graph
  as text. Mermaid renders in GitHub, GitLab and GitBook with nothing
  installed; DOT lays out a large graph better and gives real SVG through
  `dot -Tsvg`, and the reader needs graphviz for it. The `--kind`, `--state`
  and `--find` filters narrow either one, `--superseded` adds the retired
  records and their retire edges, `--detail N` sets the text per node, and
  `--direction` sets the layout. Each relation reads apart without a legend,
  the record kind picks the node shape, and a record carrying more than one
  support set gets a join node per set, so the diagram never draws it as
  needing every premise at once. DOT wraps a label over several lines, because
  a hexagon or an ellipse grows sideways to hold its text and one long line
  turns a question into a lozenge wider than the rest of the graph.
- `docket feature amend --clear FIELD` empties a declared list: `include`,
  `exclude` or `intends`. Each of those flags replaces the whole list, so a
  wrongly added override could be changed but never removed. `paths` is not
  clearable, because `start` requires at least one.
- `docket check` now reads `.docket/archive/` as well. The archive holds the
  only copy of the events `gc` moved, and a fault in it surfaced from
  `docket feature show` instead.

### Fixed

- `docket check` built its known-ID set with the strict reader, so one bad
  ledger line aborted the command that exists to report every bad line, and
  the `include`/`exclude` validation never ran. It now reads the IDs it
  already collected.
- `docket feature brief` matched declared paths against the tracked tree with
  its own case-sensitive matcher, while `done` classifies with a matcher that
  casefolds. A declared path holding an uppercase letter put files in the
  brief that the intentional set then rejected. Both now call one matcher.
- Bash completion offered nothing for the word `feature` itself, because the
  feature branch ran while the cursor was still on that word. It also offered
  no flags inside the group.
- A session start read and projected the ledger twice, once for the records
  and once for the feature brief. It now reads it once.
- `.docket/` counted as realized work. A commit that recorded a decision
  landed in a feature's unintentional set, and the claim prompt then asked
  about claims scoped to `ledger.jsonl`. The change set excludes it, matching
  what the dirty-tree check already did.
- The feature brief's budget footer told the reader to run
  `docket feature show`, which prints a feature and never its attached
  records. It now names `--detail` and the declared paths.

### Changed

- Every module in `docket/` and `docket/cli/` that carried two jobs is split
  so each file holds one, and none of the four named in review exceeds 300
  lines. `docket/context.py` becomes `context_model`, `context_select`,
  `context_render`, `context_budget`, `context_degrade` and `context_delta`.
  `docket context` moves out of `docket/cli/query.py`, the completion scripts
  and `docket update` out of `docket/cli/admin.py`. Every public name still
  imports from the module it did before, so no caller changes.

## [0.16.0] - 2026-09-19

### Added

- `docket feature`, a work-tracking store kept beside the decision ledger in
  `.docket/features.jsonl`. `start`, `list`, `show`, `note`, `amend`, `done`
  and `abandon` record a named piece of work, its declared paths, and its
  lifecycle. `done` classifies the branch's realized change set against the
  declared paths and closes the feature; `docket check` reports corruption in
  the feature store alongside the ledger. The feature store never reads or
  writes a ledger record.
- `docket feature brief` derives which ledger records govern a feature from
  its declared paths and prints them strongest first, each with the strength,
  specificity, and match count that ranked it. `feature amend --include` and
  `--exclude` correct the derived set by ID, and `docket check` validates
  every ID named there against the ledger.
- `feature list` and `feature show` report `blocked` in place of the declared
  status when an attached decision derives as blocked, the same prerequisite
  relation `docket context` computes for `docket decision`. An open question
  in the feature's scope never blocks it.
- `feature done --held CSV` and `--failed CSV` record a verdict on a claim the
  realized change set touched; an attached claim with no verdict is recorded
  `unanswered`. A `--failed` claim prints the `docket claim --supersedes`
  command that would record the correction and stops. The feature store
  still never writes to the ledger. `done` also prints an advisory naming
  another open feature whose declared paths overlap the realized change set.
- `.gitattributes` marks `.docket/*.jsonl` `merge=union`, so two branches'
  ledgers or feature stores merge by keeping every line from both sides.
  `docket feature remap MAPFILE` and `docket rebase --emit-map PATH` repoint
  a feature's `include`/`exclude` lists through the ID map a rebase produces,
  each correction a new append-only `amend` event.
- `docket feature gc --expire DAYS` archives closed features
  into `.docket/archive/features-<revision>.jsonl`, following d96's
  mechanism: a record count never triggers the move, only invoking `gc`
  does. `docket feature show` reads the archive when a slug or ID misses in
  the live store.
- `docket context` names the active feature above the record selection: its
  slug, state, declared intent, and highest-ranked attached records, taking
  a bounded share of the same character budget. A repository with no
  feature store, no git, or a store that fails to read produces no header.
- `skills/docket-feature/SKILL.md`, a second skill covering when to start a
  feature, resuming with `docket feature brief`, and closing with `docket
  feature done`. `skills/docket/SKILL.md` stays about recording.

## [0.15.0] - 2026-09-16

### Added

- `gg` and `G` jump the graph viewer to the first and last record. `g` is a
  prefix key, and any other key clears it and then runs normally.
- `s` cycles the graph viewer's sort field through ledger order, id, timestamp,
  kind and state, and `r` reverses the direction. A sort reorders roots only and
  each subtree moves with its root, so a support tree stays readable. The
  selection follows the record across a re-sort, and the footer names the active
  field and direction.

## [0.14.0] - 2026-09-15

### Added

- Recording hints on stderr when `--scope`, `--alternative`, `--rationale` or
  `--cost` is empty, and records the entry anyway. Each field is legitimately
  empty for some records. Scope leads the list, because a record with no scope
  competes for room in every briefing.

### Changed

- Recording refuses a decision whose `alternatives` only repeat the choice, and
  one whose `rationale` restates the choice or the question. The old rule
  required the choice to appear in `alternatives`, which made a one-element list
  the shortest valid answer; 38 of the first 90 records took it. An empty
  `alternatives` list is legal, so no recorder needs to invent a contender that
  never existed. The checks run when a record is written. Validation on read
  still checks structure alone, so an existing ledger reads unchanged.

### Fixed

- A reinstall over an existing checkout failed. The installer refused to swap
  when both the old tree and the staged clone held `.docket`, which every clone
  has carried since the repository began tracking its own ledger. The installed
  ledger now replaces the clone's outright.
- The ledger guard hook let `git restore`, `git checkout --`, `find -delete`,
  `sort -o`, `sort -uo` and `uniq IN OUT` through. Those four programs sat on
  the reader allowlist by name, and their arguments went unread.
- `docket migrate` folded the choice into `alternatives` for every decision. A
  schema 1 ledger records no alternatives, so the result was a one-element list
  carrying nothing. Migrated decisions now get an empty list.
- `docket update` lost a custom installation. It passed only `--update` to the
  downloaded launcher, which runs outside the checkout and could resolve neither
  the checkout nor the recorded prefix.

## [0.13.0] - 2026-09-14

### Added

- `docket construct` reaches OpenAI and Anthropic directly, alongside OpenRouter
  and Gemini. `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` select them, and
  `DOCKET_CONSTRUCT_PROVIDER` names one when several keys are set.
  An Anthropic key needs the `anthropic` SDK rather than `openai`. Anthropic's
  OpenAI-compatible layer ignores `response_format`, so a Claude key reached
  that way returns prose and every record fails the schema check.
- `docket construct --install-sdk PROVIDER` puts that provider's SDK in a
  virtualenv under the global store, and `--remove-sdk` deletes it. Nobody types
  a `pip install` any more. The installer offers the step during setup and takes
  `--construct PROVIDER` unattended; it records the choice in `.docket-managed`,
  so `--update` refreshes the SDK and uninstall removes it. The step needs `uv`,
  and a missing `uv` is a note rather than a failed install. A package already
  importable in your environment still wins over the virtualenv.
- `just fmt` and `just lint` format, lint and type check both languages, and CI
  runs the same commands at the same pinned versions. Python uses `ruff` and
  `pyrefly`, configured in `ruff.toml` and `pyrefly.toml`; Go uses
  `golangci-lint`, configured in `.golangci.yml`. Everything runs through `uvx`
  and `go run`, so none of it is an install requirement.

### Fixed

- `atomicInstallViewer` dropped the error from `Close()` on the temporary file
  it had just written. Buffered writes flush at close, so a full disk could lose
  the graph viewer binary and report success.

## [0.12.0] - 2026-09-14

### Added

- `docket construct PATHS` reads a project's written history and stages ledger
  proposals from it, so a project with years of documents does not start from an
  empty ledger. It never writes to the ledger: `--review` prints the proposals
  with the source line each one quotes, and `--accept` appends the ones marked
  accepted. Acceptance is the approval the ledger records.
  Every record carries a verbatim anchor, which keys it across runs and gives a
  reviewer a line to open. Scope and dates resolve locally, and a date comes from
  the document, then its filename, then git. A second pass proposes support,
  supersession and contradiction between records; a contradiction becomes a
  question naming both, never a silent supersession.
  The command needs the `openai` SDK and an `OPENROUTER_API_KEY` or
  `GEMINI_API_KEY`. It is the only command with a dependency: every other
  command, and the SessionStart hook, run without one.

### Changed

- The modules under `lib/` are now the `docket` package, and `bin/docket` is a
  launcher. Every import is absolute against one canonical name, which removed
  two `try/except ImportError` pairs and two runtime `importlib` calls that
  mutated `sys.path`. Code importing `lib.docket_ledger` or `docket_ledger`
  imports `docket.ledger` instead.

## [0.11.0] - 2026-09-13

### Added

- `docket update` refreshes an installer-managed checkout, or prints the
  plugin manager command for a plugin-only install. `installer/install.py
  --update` now refreshes an installed Claude Code or Codex plugin as well,
  instead of leaving harness configuration untouched.
- `docket` checks for a newer release once a day, in a detached background
  process, and prints a notice above the context briefing when one is
  available. `DOCKET_NO_UPDATE_CHECK=1` disables the check and the notice.

## [0.10.0] - 2026-09-13

### Added

- `docket check` reports every fault in a ledger with its line number:
  malformed, duplicate, out-of-order, and invalid records. A normal read stops
  at the first fault, which hides the rest of the damage a bad merge did.
- `docket rebase OTHER` appends the records `OTHER` holds past the shared
  prefix, each under a fresh ID, and rewrites the references inside that tail.
  Use it to resolve the git conflict two recording branches produce. `--dry-run`
  prints the ID map and writes nothing.
- `docket init` writes `.docket/.gitignore` with `*.lock`, so a team that
  commits `.docket/` does not commit the append lock. An existing file is left
  alone.
- `docket migrate` converts a pre-0.8 ledger to schema 2. It derives the record
  kinds from the old state field, keeps the original at `ledger.jsonl.schema1`,
  and accepts a hand-edited classification map through `--emit-map` and `--map`.
  It rewrites a `supersedes` edge into a question as an `answers` edge, and
  drops a support edge into a question, warning about both on stderr.
- `docket context` explains a blocked decision. Each chain of prerequisites
  prints as one `blocked:` line that names every step and the reason the last
  one is unavailable. `blocked_by` flattens a chain into one list, so it could
  not tell a two-step chain from two direct prerequisites. A record on such a
  chain joins the full-text tier directly after the decision it blocks.
- `docket context` closes with a coverage line. It reports whether the task
  matches and their prerequisites all reached the full-text tier, or how many
  stayed in the index.
- `docket context --since RECORD_ID` reports what changed after a baseline
  record: the records added since, and the records that lost availability since.
  The header now prints `latest: ID@DIGEST`, and `--since` accepts that pair.
  `docket rebase` renumbers a tail, so the digest catches a baseline ID that now
  names a different record. An unknown or stale baseline falls back to a full
  briefing.
- `docket show ID --at RECORD_ID` prints the record as history stood at that
  record. A supersession or an answer recorded later does not appear.
- `experiments/context-format/` and `experiments/context-scale/` measure what a
  briefing costs, by format and by ledger size.

### Changed

- `docket context` caps the index at `index.max_lines` records, 40 by default,
  and closes it with a count and `docket list`. A thousand-record ledger listed
  a thousand identifiers, which no agent can act on.
- An explicit `--query` now outranks a glob or directory file scope. An exact
  path scope still wins. A query states the task, and a scope derived from the
  working tree guesses at it.
- `docket context` scopes from the last commit when the working tree is clean.
  The first briefing of a session followed a commit, so it carried no file scope
  at the moment an agent was about to continue that work. A repository with no
  commits stays unscoped.
- A file scope too long for the header prints as a count and a digest, so a
  briefing scoped by more than about six paths stays reproducible from its own
  header.

### Fixed

- A briefing past about 1100 records carried no record content at all. The
  budget gate charged one bare name for every current record before admitting
  anything, and those names exceeded the target on their own, so every record
  was refused. A 3000-record ledger rendered 3000 IDs and no records.
- Reads hold a shared lock on the ledger, so a reader no longer sees a
  half-written line and fails on invalid JSON. Writers already held an exclusive
  lock.
- `docket context` is linear in ledger size. Four separate paths cost O(n
  squared): the in-degree scan, the per-record re-derivation of the validation
  prefix, the admission trial that rendered the whole briefing per candidate,
  and the per-candidate copies of the footer sets. A 1000-record ledger took
  5.8s and a 10000-record ledger did not finish inside 562s; they now take 0.3s
  and 1.8s. `docket check` shed the same prefix rebuild.
- Every command that meets a legacy ledger now names `docket migrate` instead
  of a script path that an installed Docket does not ship.

## [0.9.0] - 2026-09-12

### Added

- `docket context` prints a second tier that names every current record the
  full-text tier could not fit. Each unrendered record gets one index line, so
  an agent sees what exists and can retrieve it by ID. A budgeted briefing
  previously reported only a count of what it dropped.
- `docket context` derives file scope from git when you supply no `--query` and
  no `--file`: changed files plus untracked files, capped at the configured
  `auto_scope.limit` and 50 by default. Session
  hooks call `context` with no arguments, so an installed hook picks this up
  without a reinstall. `--no-auto-scope` disables it. `--auto-scope` forces it
  alongside an explicit query or file, unioning with any `--file` values.
- Query terms score by inverse document frequency over the current records. A
  term that appears in every record scores zero and drops out, so one common
  word no longer selects the whole ledger.
- `.docket/config.toml` sets the relevance weights, budget, index detail,
  expansion decay, and auto-scope cap that were constants in the source. Copy
  `docs/config.example.toml` to start. An unknown section or key is an error.
  Tuned settings change the order of a briefing, so the briefing header prints a
  fingerprint of them; a file that restates the defaults reports `default`.

### Changed

- **Docket requires Python 3.11 or later.** The previous floor was 3.10.
  Settings parsing uses the standard library `tomllib`, which arrived in 3.11.
  Upgrade your interpreter before upgrading Docket.
- `docket context` ranks records by an integer relevance score. Scope grades
  exact path above glob above directory prefix, and recency, relation degree,
  and pinning each contribute a weight. Scope outranks query text. The record ID
  breaks ties, so a briefing is byte-identical at one ledger revision. Ordering
  previously fell through to file position whenever two records both matched.
- The default character budget is a target. A record that matches the task scope
  or query renders in full past the target, bounded at three times it. An
  explicit `--max-chars` remains a hard ceiling.
- The briefing keeps naming records as the budget tightens. Over the ceiling it
  degrades in order: flat minimum index detail, then bare record names, then
  fewer names. The top-scoring record renders in full whenever any record fits.
  A ledger of 34 records is still named in full at the 512-character minimum.
  A budget below what the names alone cost drops the lowest-scoring ones, and
  the footer reports how many.
- Index lines carry between 40 and 140 characters of record text in proportion
  to the record's score, so a near miss says more than a distant record.
- Related-record expansion follows the score. A neighbour inherits half its
  parent's score per hop, and expansion stops when the inherited score falls
  under the floor. Traversal previously walked adjacency order and stopped at a
  flat cap of 64 records.
- The briefing header names the latest record ID and describes the selection
  that ran.

## [0.8.1] - 2026-09-12

### Changed

- `docket graph` styles the detail pane and makes the overview easier to read.
- The README drops detail that belongs in the reference documents, and
  `docs/definitions.md` states the formal definitions in their own section.

## [0.8.0] - 2026-09-12

This release changes the ledger format and replaces the recording commands. Read
the breaking-change notes before upgrading.

### Added

- Three typed record commands replace one generic one: `docket claim` records a
  proposition, `docket decision` records a commitment with its `--choice`, and
  `docket question` records an unresolved inquiry. IDs carry the type prefix and
  a shared sequence number: `c1`, `d2`, `q3`.
- Records carry typed relations: `supports` (alternative support sets),
  `depends_on` (decision prerequisites), `answers` (a claim or decision that
  resolves a question), and `supersedes`.
- Records carry a `scope` of path patterns or component names, a `rationale`,
  and a `pinned` flag.
- `docket context` selects records for a task: `--query` matches text, `--file`
  matches scope, `--max-chars` bounds the output at 8000 characters by default,
  and `--all` prints everything.
- `docket list --json` prints projected records. `docket list --kind` and
  `docket graph --kind` filter by record type.
- `docket graph` opens a native interactive viewer with a selectable tree,
  search, and a detail pane when it runs on a terminal. `--no-interactive`
  forces the static text renderer and `--interactive` forces the viewer. Piped
  output stays plain text. The viewer shows typed relations and marks a decision
  blocked by an unmet prerequisite.
- `scripts/migrate_ledger.py` converts a schema-1 ledger to schema 2 against a
  classification map you write. It validates every source relation and every
  mapped record before creating the destination, never overwrites the source or
  an existing destination, and records the original text and relation treatment
  in `legacy` metadata.
- The installer ships as a native binary for Linux, macOS, and Windows on amd64
  and arm64. `install.py` downloads the release binary for your platform,
  verifies its checksum, and runs it.

### Changed

- The ledger format is schema 2, written as append-only JSONL. Reads validate
  the whole file, so Docket reports an invalid line or relation instead of
  dropping it.
- States are per kind. A claim is `unassessed`, `accepted`, `disputed`, or
  `rejected`. A decision is `adopted` or `revoked`. A question is `open`.
  `--state` accepts these values.
- A question's recorded state stays `open`. A current accepted claim or
  applicable adopted decision linked through `answers` gives it the effective
  state `resolved` in derived views.
- `docket graph --style` has no default. The command picks the interactive
  viewer or the text renderer first, and `--style` applies to the text renderer.

### Removed

- `docket add`, `docket ruled-out`, and `docket open`. Use `docket claim`,
  `docket decision`, and `docket question`.
- The states `settled` and `ruled-out`.

### Breaking changes

- An existing schema-1 ledger fails to read, with an error naming the migration
  path. Migration is a separate, explicit operation: write a classification map
  that assigns a `kind`, `state`, and `text` to every source ID, run
  `scripts/migrate_ledger.py` with a new destination, check the record and
  relation counts, then switch the active ledger. Docket does not infer a record
  type from prose. See
  [the migration guide](docs/ledger.md#explicit-migration-from-schema-1).
- Scripts that call `docket add`, `docket ruled-out`, or `docket open` stop
  working. Move them to the typed commands.
- Scripts that pass `--state settled` or `--state ruled-out` stop working. Map
  them to the per-kind states above.

## [0.7.0] - 2026-09-12

### Added

- An installer. `python3 install.py` asks where the command goes, which
  harnesses to wire, and whether to touch your shell rc, then prints the whole
  plan and waits for one confirmation before writing anything. It detects Claude
  Code, Codex, Gemini CLI, Cursor, GitHub Copilot CLI, and OpenCode, and
  pre-selects the ones it finds. You can also select a harness it did not
  detect. `--yes`, `--no-tty`, `--dry-run`, `--uninstall`, and `--harness` skip
  the prompts. Uninstall keeps your ledgers.
- Running the installer again updates the checkout. It stages the new tree in a
  temporary directory and swaps it into place, keeping `.git`. The previous tree
  moves back if the swap fails. Updating previously ran `git pull --ff-only`,
  which failed outright when the install directory had local modifications.
- `docket graph` draws the support graph for a person. `--style forest` is the
  default; `--style rail` and `--style compact` are alternatives. `--state` and
  `--find` filter it. The graph includes retired entries, which `list` omits,
  so a support edge into a retired entry does not dangle.
- `docket context --for gemini|copilot|cursor` wraps the ledger in that
  harness's own hook JSON envelope, so a hook is one command.
- `docket --version` reads the new `VERSION` file, which both plugin manifests
  now track. The Codex manifest had drifted to 0.6.0 while the Claude one
  reached 0.6.3.
- `docket completion` prints a bash, zsh, or fish script that completes
  subcommands, flags, states, and entry IDs.
- `docket add` takes the answer positionally. `--answer` still works.
- `docket ruled-out` and `docket open` record an entry with the state fixed.
- `docket list --oneline` prints one truncated line per entry, so the mode pipes
  into grep.
- `docket show --json` prints the entry as JSON.
- A `justfile` with the build and test recipes.

### Changed

- `docket list` wraps to the terminal width and colours the ID and state. Five
  answers in this project's own ledger exceed 360 characters and previously
  printed on one line. The structure of the output is unchanged.
- Colour turns off when any agent environment variable is set, even on a
  terminal. Cursor, GitHub Copilot in VS Code, and Windsurf run agent commands
  over a pty, so a terminal check alone reports a person. `--plain` and
  `--pretty` force it either way.
- `docket show` prints a labelled, wrapped entry and resolves each cited ID to
  its question. **Anything parsing the old output must move to `--json`,** which
  reproduces the previous output byte for byte.
- Hooks no longer append `2>/dev/null || exit 0` to the command. That is sh
  syntax, and Claude Code runs hooks under PowerShell when Git Bash is absent.
  `context` already exits 0 and prints nothing for an empty ledger.
- Hook commands spell out the interpreter path on Windows, where `bin/docket`
  has no extension and no usable shebang.

## [0.6.3] - 2026-09-07

### Added

- `--supersedes` names the IDs an entry retires. The ledger is append-only, so
  an entry kept the state it was written with: a question recorded as open
  stayed open in `list --state open` and in the injected context even after a
  later entry answered it.
- `docket list --superseded` shows retired entries again, each marked with the
  ID that replaced it.

### Changed

- `docket list` and `docket context` drop a retired entry. `docket show` still
  reaches it directly, so the history stays readable.
- An unparseable `supersedes` is skipped with a warning to stderr, matching how
  a malformed `because` already degrades.

## [0.6.2] - 2026-09-07

### Changed

- The Lean experiment runs with `autoImplicit` off and binds its type variables
  explicitly. The CLI and the hook are unchanged from 0.6.1.

## [0.6.1] - 2026-09-07

### Added

- `docs/definitions.md` cites de Kleer on assumption-based truth maintenance and
  records the label-growth risk.
- A Lean experiment checks the outcome formalism, and a second one proves the
  parallel repair rather than restating it.

### Fixed

- `docket list` no longer crashes on a `because` field that mixes shapes, such
  as `["d1", ["d2", "d3"]]`. Only the first element was checked to decide
  between the flat and nested forms, and the mixed case reached a join with a
  list in it. Docket now validates the whole list against both known shapes and
  warns to stderr for anything else, naming the entry.

Versions before 0.6.1 carry no git tag. Their history is in the commit log.

[Unreleased]: https://github.com/NovusEdge/docket/compare/v1.0.1...HEAD
[1.0.1]: https://github.com/NovusEdge/docket/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/NovusEdge/docket/compare/v0.33.0...v1.0.0
[0.33.0]: https://github.com/NovusEdge/docket/compare/v0.32.1...v0.33.0
[0.32.1]: https://github.com/NovusEdge/docket/compare/v0.32.0...v0.32.1
[0.32.0]: https://github.com/NovusEdge/docket/compare/v0.31.2...v0.32.0
[0.31.2]: https://github.com/NovusEdge/docket/compare/v0.31.1...v0.31.2
[0.31.1]: https://github.com/NovusEdge/docket/compare/v0.31.0...v0.31.1
[0.31.0]: https://github.com/NovusEdge/docket/compare/v0.30.0...v0.31.0
[0.30.0]: https://github.com/NovusEdge/docket/compare/v0.29.0...v0.30.0
[0.29.0]: https://github.com/NovusEdge/docket/compare/v0.28.0...v0.29.0
[0.28.0]: https://github.com/NovusEdge/docket/compare/v0.27.0...v0.28.0
[0.27.0]: https://github.com/NovusEdge/docket/compare/v0.26.0...v0.27.0
[0.26.0]: https://github.com/NovusEdge/docket/compare/v0.25.1...v0.26.0
[0.25.1]: https://github.com/NovusEdge/docket/compare/v0.25.0...v0.25.1
[0.25.0]: https://github.com/NovusEdge/docket/compare/v0.24.0...v0.25.0
[0.24.0]: https://github.com/NovusEdge/docket/compare/v0.23.0...v0.24.0
[0.23.0]: https://github.com/NovusEdge/docket/compare/v0.22.1...v0.23.0
[0.22.1]: https://github.com/NovusEdge/docket/compare/v0.22.0...v0.22.1
[0.22.0]: https://github.com/NovusEdge/docket/compare/v0.21.0...v0.22.0
[0.21.0]: https://github.com/NovusEdge/docket/compare/v0.20.2...v0.21.0
[0.20.2]: https://github.com/NovusEdge/docket/compare/v0.20.1...v0.20.2
[0.20.1]: https://github.com/NovusEdge/docket/compare/v0.20.0...v0.20.1
[0.20.0]: https://github.com/NovusEdge/docket/compare/v0.19.0...v0.20.0
[0.19.0]: https://github.com/NovusEdge/docket/compare/v0.18.0...v0.19.0
[0.18.0]: https://github.com/NovusEdge/docket/compare/v0.17.1...v0.18.0
[0.17.1]: https://github.com/NovusEdge/docket/compare/v0.17.0...v0.17.1
[0.17.0]: https://github.com/NovusEdge/docket/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/NovusEdge/docket/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/NovusEdge/docket/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/NovusEdge/docket/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/NovusEdge/docket/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/NovusEdge/docket/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/NovusEdge/docket/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/NovusEdge/docket/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/NovusEdge/docket/compare/v0.8.1...v0.9.0
[0.8.1]: https://github.com/NovusEdge/docket/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/NovusEdge/docket/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/NovusEdge/docket/compare/v0.6.3...v0.7.0
[0.6.3]: https://github.com/NovusEdge/docket/compare/v0.6.2...v0.6.3
[0.6.2]: https://github.com/NovusEdge/docket/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/NovusEdge/docket/releases/tag/v0.6.1
