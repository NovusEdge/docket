package main

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"syscall"
	"testing"
	"time"
	"unicode"

	tea "charm.land/bubbletea/v2"
	"charm.land/lipgloss/v2"
	"github.com/charmbracelet/x/ansi"
)

func testData() GraphData {
	return GraphData{Version: 2, Entries: []Entry{
		{ID: "d1", Kind: "decision", State: "adopted", RecordedState: "adopted", Applicable: true, Question: "Root", Answer: "Use the root", Sets: [][]string{{}}, Supports: []string{}},
		{ID: "d2", Kind: "decision", State: "adopted", RecordedState: "adopted", Applicable: true, Question: "Child", Answer: "Use child", Sets: [][]string{{"d1"}}, Supports: []string{"d1"}},
		{ID: "d3", Kind: "claim", State: "rejected", RecordedState: "rejected", Question: "Both", Answer: "No", Sets: [][]string{{"d1", "d2"}, {"d4"}}, Supports: []string{"d1", "d2", "d4"}, RetiredBy: "d5"},
		{ID: "d4", Kind: "decision", State: "adopted", RecordedState: "adopted", Question: "Other", Answer: "Alternative", Sets: [][]string{{}}, Supports: []string{}},
	}}
}

func TestBuildTreeShowsEveryEntryOnceAndKeepsGroups(t *testing.T) {
	m := NewModel(testData())
	if got := len(m.rows); got != len(testData().Entries) {
		t.Fatalf("rows = %d, want %d", got, len(testData().Entries))
	}
	seen := map[string]bool{}
	for _, row := range m.rows {
		if seen[row.id] {
			t.Fatalf("entry %q appears more than once", row.id)
		}
		seen[row.id] = true
	}
	detail := ansi.Strip(m.detailText(m.rows[2].id))
	for _, want := range []string{"AND", "OR", "d1", "d2", "d4", "Retired by: d5", "first-support tree"} {
		if !strings.Contains(detail, want) {
			t.Errorf("detail missing %q: %s", want, detail)
		}
	}
}

func TestCyclesStillProduceOneRowPerEntry(t *testing.T) {
	d := GraphData{Version: 2, Entries: []Entry{
		{ID: "a", Question: "A", Sets: [][]string{{"b"}}, Supports: []string{"b"}},
		{ID: "b", Question: "B", Sets: [][]string{{"a"}}, Supports: []string{"a"}},
		{ID: "c", Question: "C", Sets: [][]string{{"b"}}, Supports: []string{"b"}},
	}}
	m := NewModel(d)
	if len(m.rows) != 3 {
		t.Fatalf("cycle rows = %d, want 3", len(m.rows))
	}
}

func TestSelectionCollapseSearchAndDetailNavigation(t *testing.T) {
	m := NewModel(testData())
	if m.selectedID() != "d1" {
		t.Fatalf("initial selection = %q", m.selectedID())
	}
	m, _ = updateModel(m, keyMsg('j'))
	if m.selectedID() != "d2" {
		t.Fatalf("j selection = %q", m.selectedID())
	}
	m, _ = updateModel(m, keyMsg('k'))
	m, _ = updateModel(m, keyMsg(' '))
	if len(m.visibleRows()) >= len(m.rows) {
		t.Fatal("collapse did not hide descendants")
	}
	m, _ = updateModel(m, keyMsg('/'))
	m.searchInput.SetValue("other")
	m, _ = updateModel(m, keyMsg('\r'))
	if len(m.visibleRows()) != 1 || m.visibleRows()[0].id != "d4" {
		t.Fatalf("search rows = %#v", m.visibleRows())
	}
	m, _ = updateModel(m, keyMsg('\t'))
	if !m.detailFocus {
		t.Fatal("tab did not focus detail pane")
	}
	before := m.detail.YOffset()
	m, _ = updateModel(m, keyMsg('j'))
	if m.detail.YOffset() <= before && !m.detail.AtBottom() {
		t.Fatal("detail j did not scroll")
	}
}

func TestSearchAcceptsQAsInputAndSelectionStaysVisible(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, keyMsg('/'))
	m, _ = updateModel(m, tea.KeyPressMsg(tea.Key{Code: 'q', Text: "q"}))
	if !m.searching || m.searchInput.Value() != "q" {
		t.Fatalf("q was treated as quit while searching: active=%v value=%q", m.searching, m.searchInput.Value())
	}
	m, _ = updateModel(m, keyMsg('\r'))
	if m.query != "q" {
		t.Fatalf("search query = %q", m.query)
	}

	d := GraphData{Version: 2}
	for i := 0; i < 14; i++ {
		d.Entries = append(d.Entries, Entry{ID: fmt.Sprintf("d%02d", i), Question: "entry"})
	}
	m = NewModel(d)
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 8})
	for i := 0; i < 12; i++ {
		m, _ = updateModel(m, keyMsg('j'))
	}
	if !strings.Contains(ansi.Strip(m.View().Content), "d12") {
		t.Fatalf("selected row was scrolled out of view: %s", ansi.Strip(m.View().Content))
	}
	m = NewModel(d)
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 40, Height: 10})
	for i := 0; i < 10; i++ {
		m, _ = updateModel(m, keyMsg('j'))
	}
	if !strings.Contains(ansi.Strip(m.View().Content), "d10") {
		t.Fatalf("narrow selected row was scrolled out of view: %s", ansi.Strip(m.View().Content))
	}
}

func TestViewFitsNarrowUnicodeWidthAndSanitizesContent(t *testing.T) {
	d := GraphData{Version: 2, Entries: []Entry{{ID: "日本", Kind: "claim", State: "accepted", RecordedState: "accepted", Question: "bad\x1b[2J wide", Answer: "内容"}}}
	m := NewModel(d)
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 24, Height: 12})
	view := m.View().Content
	if strings.Contains(ansi.Strip(view), "\x1b[2J") || strings.Contains(view, "\x1b[2J") {
		t.Fatalf("control sequence leaked into view: %q", view)
	}
	for _, line := range strings.Split(view, "\n") {
		if lipgloss.Width(line) > 24 {
			t.Fatalf("line width %d exceeds 24: %q", lipgloss.Width(line), line)
		}
	}
}

func TestDetailScrollResetsOnlyWhenSelectionChanges(t *testing.T) {
	long := strings.Repeat("x", 140) + " " + strings.Repeat("word ", 80)
	m := NewModel(GraphData{Version: 2, Entries: []Entry{
		{ID: "d1", Question: "first", Answer: long},
		{ID: "d2", Question: "second", Answer: long},
	}})
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 8})
	m.detail.ScrollDown(4)
	m.detail.ScrollRight(24)
	if m.detail.YOffset() == 0 || m.detail.XOffset() == 0 {
		t.Fatal("fixture did not create a scroll position")
	}
	m, _ = updateModel(m, keyMsg('j'))
	if m.detailID != "d2" || m.detail.YOffset() != 0 || m.detail.XOffset() != 0 {
		t.Fatalf("selection change retained detail scroll: id=%q y=%d x=%d", m.detailID, m.detail.YOffset(), m.detail.XOffset())
	}
	m.detail.ScrollDown(1)
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 10})
	if m.detail.YOffset() == 0 {
		t.Fatal("resize incorrectly reset detail scroll for same selection")
	}
}

func TestSanitizeRemovesC0C1AndTerminalSequences(t *testing.T) {
	got := sanitize("ok\x1b[2J\u009b31mred\u009dtitle\u0007\u0085done")
	for _, r := range got {
		if unicode.IsControl(r) {
			t.Fatalf("control rune U+%04X survived sanitization in %q", r, got)
		}
	}
	if !strings.Contains(got, "ok") || !strings.Contains(got, "red") || !strings.Contains(got, "done") {
		t.Fatalf("sanitization discarded printable content: %q", got)
	}
}

func TestProjectedConnectorsAndLeafCollapse(t *testing.T) {
	d := GraphData{Version: 2, Entries: []Entry{
		{ID: "a", Supports: nil},
		{ID: "a1", Supports: []string{"a"}},
		{ID: "a2", Supports: []string{"a1"}},
		{ID: "b", Supports: nil},
		{ID: "b1", Supports: []string{"b"}},
		{ID: "b2", Supports: []string{"b1"}},
	}}
	view := ansi.Strip(NewModel(d).View().Content)
	var a2Line string
	for _, line := range strings.Split(view, "\n") {
		if strings.Contains(line, "a2") {
			a2Line = line
			break
		}
	}
	if !strings.Contains(a2Line, "  └─") || strings.Contains(a2Line, "│ └─") {
		t.Fatalf("rendered a2 connector = %q, want immediate-parent last-child branch", a2Line)
	}
	leaf := NewModel(GraphData{Version: 2, Entries: []Entry{{ID: "leaf"}}})
	leaf, _ = updateModel(leaf, keyMsg(' '))
	if leaf.collapsed["leaf"] || strings.Contains(ansi.Strip(leaf.View().Content), "▹") {
		t.Fatal("leaf collapse created a false collapsed marker")
	}
}

func TestRetiredEntryIsMarkedRetiredInOverview(t *testing.T) {
	m := NewModel(GraphData{Version: 2, Entries: []Entry{{ID: "d15", Kind: "question", State: "open", RecordedState: "open", Question: "historical", RetiredBy: "d16"}}})
	view := ansi.Strip(m.View().Content)
	if !strings.Contains(view, "d15  question  retired") || strings.Contains(view, "[open]") {
		t.Fatalf("retired overview state was ambiguous: %q", view)
	}
	detail := ansi.Strip(m.detailText("d15"))
	if !strings.Contains(detail, "open") || !strings.Contains(detail, "Retired by: d16") {
		t.Fatal("detail lost original state or retirement relationship")
	}
}

func TestTinyViewsAndFooterKeepBoundsAndEssentialControls(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 10, Height: 3})
	view := m.View().Content
	if lipgloss.Height(view) > 3 {
		t.Fatalf("tiny view height = %d", lipgloss.Height(view))
	}
	for _, line := range strings.Split(view, "\n") {
		if lipgloss.Width(line) > 10 {
			t.Fatalf("tiny line width = %d: %q", lipgloss.Width(line), line)
		}
	}
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 60, Height: 20})
	footer := ansi.Strip(m.footer())
	for _, want := range []string{"/", "q"} {
		if !strings.Contains(footer, want) {
			t.Errorf("overview footer missing %q: %q", want, footer)
		}
	}
	m.detailFocus = true
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 20})
	footer = ansi.Strip(m.footer())
	for _, want := range []string{"tab", "q", "pgup", "pgdn"} {
		if !strings.Contains(footer, want) {
			t.Errorf("detail footer missing %q: %q", want, footer)
		}
	}
}

func TestReadDataRequiresWireVersionTwo(t *testing.T) {
	path := t.TempDir() + "/graph.json"
	if err := os.WriteFile(path, []byte(`{"version":1,"entries":[]}`), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := readData(path); err == nil || !strings.Contains(err.Error(), "version 1") || !strings.Contains(err.Error(), "version 2") {
		t.Fatalf("readData error = %v, want an actionable version 1 to version 2 refusal", err)
	}
}

func TestReadDataDecodesTypedWireFields(t *testing.T) {
	path := t.TempDir() + "/graph.json"
	const payload = `{"version":2,"entries":[{"id":"d1","kind":"decision","state":"adopted","recorded_state":"adopted","question":"text","choice":"choice","answer":"choice","cost":"risk","sets":[["c1"]],"supports":["c1"],"depends_on":["c2"],"answers":["q1"],"supersedes":["d0"],"retired_by":"d2","resolved_by":["c3"],"applicable":false,"blocked_by":["c2"],"decided_by":"alice","scope":["graph"],"rationale":"why","alternatives":["choice"],"evidence":[{"ref":"README.md","checked_at":"today","commit":"abc"}],"revisit":"later","author":"bob","ts":"now","branch":"main","session":"s1","pinned":true}]}`
	if err := os.WriteFile(path, []byte(payload), 0o600); err != nil {
		t.Fatal(err)
	}
	data, err := readData(path)
	if err != nil {
		t.Fatal(err)
	}
	e := data.Entries[0]
	if e.Kind != "decision" || e.RecordedState != "adopted" || e.State != "adopted" || e.Answer != "choice" || e.Choice != "choice" || !e.Pinned || e.DecidedBy != "alice" || e.Applicable {
		t.Fatalf("typed scalar fields decoded incorrectly: %+v", e)
	}
	if len(e.Supersedes) != 1 || e.Supersedes[0] != "d0" || len(e.BlockedBy) != 1 || e.BlockedBy[0] != "c2" {
		t.Fatalf("typed relationships decoded incorrectly: %+v", e)
	}
	if len(e.Evidence) != 1 || e.Evidence[0].Ref != "README.md" || e.Evidence[0].CheckedAt != "today" || e.Evidence[0].Commit != "abc" {
		t.Fatalf("typed evidence decoded incorrectly: %+v", e.Evidence)
	}
	detail := NewModel(data).detailText("d1")
	plain := ansi.Strip(detail)
	if strings.Count(plain, "\nChoice\n") != 1 || strings.Contains(plain, "\nAnswer\n") || strings.Count(plain, "\nRationale\n") != 1 {
		t.Fatalf("decision detail duplicated or mislabeled mapped fields: %s", detail)
	}
}

func TestMappedClaimAndQuestionAnswerRendersRationaleOnce(t *testing.T) {
	path := t.TempDir() + "/graph.json"
	const payload = `{"version":2,"entries":[{"id":"c1","kind":"claim","state":"accepted","recorded_state":"accepted","question":"claim text","answer":"claim rationale","rationale":"claim rationale"},{"id":"q1","kind":"question","state":"open","recorded_state":"open","question":"question text","answer":"question rationale","rationale":"question rationale"}]}`
	if err := os.WriteFile(path, []byte(payload), 0o600); err != nil {
		t.Fatal(err)
	}
	data, err := readData(path)
	if err != nil {
		t.Fatal(err)
	}
	for _, id := range []string{"c1", "q1"} {
		detail := NewModel(data).detailText(id)
		plain := ansi.Strip(detail)
		if strings.Count(plain, "\nRationale\n") != 1 || strings.Contains(plain, "\nAnswer\n") {
			t.Errorf("%s detail duplicated or mislabeled mapped fields: %s", id, detail)
		}
	}
}

func TestTypedDetailShowsKindStateAndRelationshipMetadata(t *testing.T) {
	m := NewModel(GraphData{Version: 2, Entries: []Entry{{
		ID: "d7", Kind: "decision", State: "adopted", RecordedState: "revoked", Choice: "blue",
		Question: "Choose a path", Answer: "blue", Cost: "restart",
		Sets: [][]string{{"c1", "d2"}, {"q3"}}, Supports: []string{"c1", "d2", "q3"},
		DependsOn: []string{"d4"}, Answers: []string{"q3"}, ResolvedBy: []string{"d7"},
		Supersedes: []string{"d5"}, Applicable: false, BlockedBy: []string{"d4"}, DecidedBy: "bob", Scope: []string{"graph/*", "model"}, Rationale: "safer",
		Alternatives: []string{"blue", "green"}, Evidence: []Evidence{{Ref: "docs/a.md", CheckedAt: "2026-09-12", Commit: "abc123"}},
		Revisit: "after beta", Author: "alice", TS: "2026-09-12T00:00:00Z", Branch: "feature/x", Session: "s1", Pinned: true,
	}}})
	detail := m.detailText("d7")
	plain := ansi.Strip(detail)
	if strings.Count(plain, "\nChoice\n") != 1 || strings.Contains(plain, "\nAnswer\n") || strings.Count(plain, "\nRationale\n") != 1 {
		t.Fatalf("decision detail duplicated or mislabeled mapped fields: %s", detail)
	}
	for _, want := range []string{
		"decision", "adopted", "Recorded: revoked", "Text", "blue", "restart",
		"Supports", "Depends on", "Answers", "Resolved by", "Supersedes", "Applicable", "blocked", "Blocked by", "d4", "Decided by", "bob", "Scope",
		"Rationale", "Alternatives", "docs/a.md", "Checked at", "Commit", "Revisit",
		"Author", "Timestamp", "Branch", "Session", "Pinned",
	} {
		if !strings.Contains(plain, want) {
			t.Errorf("typed detail missing %q: %s", want, plain)
		}
	}
}

func TestDetailUsesReadableSectionsAndCompactOverviewIdentity(t *testing.T) {
	m := newModel(GraphData{Version: 2, Entries: []Entry{
		{ID: "d7", Kind: "decision", State: "adopted", RecordedState: "revoked", Choice: "blue", Question: "Choose a path", Answer: "blue", Cost: "restart", Sets: [][]string{{"c1", "d2"}, {"q3"}}, Supports: []string{"c1", "d2", "q3"}, Applicable: false, BlockedBy: []string{"d4"}, Alternatives: []string{"blue", "green"}, Rationale: "safer", Revisit: "after beta", Author: "alice", Branch: "feature/x", Session: "s1", Pinned: true},
	}}, false)
	detail := m.detailText("d7")
	for _, want := range []string{"Text\n", "Choice\n", "Rationale\n", "Cost\n", "Revisit\n", "Relationships\n", "Metadata\n", "Recorded: revoked", "Applicable: false", "Blocked by: d4", "Supports: (c1 AND d2) OR (q3)", "Alternatives: green", "Author: alice", "Branch: feature/x", "Session: s1", "Pinned: true", "Tree: first-support tree projection"} {
		if !strings.Contains(detail, want) {
			t.Errorf("detail missing %q: %s", want, ansi.Strip(detail))
		}
	}
	if strings.Contains(detail, "Supports union") || strings.Contains(detail, "Alternatives: blue") {
		t.Fatalf("detail retained redundant relationship data: %s", ansi.Strip(detail))
	}

	view := ansi.Strip(m.View().Content)
	if strings.Contains(view, "[decision]") || !strings.Contains(view, "d7") || !strings.Contains(view, "adopted  blocked") {
		t.Fatalf("overview identity was not compacted: %q", view)
	}
}

func TestDetailWrapKeepsBodyGutter(t *testing.T) {
	m := newModel(GraphData{Version: 2, Entries: []Entry{{ID: "d1", Question: "one two three four five six seven"}}}, false)
	m.detail.SetWidth(12)
	m.refreshDetail()
	lines := strings.Split(m.detail.View(), "\n")
	for i, line := range lines {
		if strings.Contains(line, "three") {
			if i == 0 || !strings.HasPrefix(line, "  ") {
				t.Fatalf("wrapped body lost its gutter: lines=%q", lines)
			}
			return
		}
	}
	t.Fatalf("wrapped body did not contain continuation line: %q", lines)
}

func TestPlainOverviewShowsKindAndEffectiveState(t *testing.T) {
	var b strings.Builder
	if err := renderPlain(&b, GraphData{Version: 2, Entries: []Entry{
		{ID: "d1", Kind: "decision", State: "adopted", RecordedState: "adopted", Applicable: false, BlockedBy: []string{"c1", "c2"}, Question: "blocked decision"},
		{ID: "d2", Kind: "decision", State: "adopted", RecordedState: "adopted", Applicable: true, Question: "applicable decision"},
		{ID: "c1", Kind: "claim", State: "accepted", RecordedState: "accepted", Question: "A claim"},
	}}); err != nil {
		t.Fatal(err)
	}
	got := b.String()
	for _, want := range []string{"[decision: adopted, blocked by c1, c2]", "[decision: adopted, applicable]", "[claim: accepted]"} {
		if !strings.Contains(got, want) {
			t.Errorf("plain overview = %q, missing %q", got, want)
		}
	}
}

func TestTreeStartsOnTheFirstRowAndBlockedStyle(t *testing.T) {
	m := NewModel(testData())
	view := ansi.Strip(m.View().Content)
	if strings.Contains(view, "LEDGER GRAPH") || !strings.Contains(strings.Split(view, "\n")[0], "d1") {
		t.Fatalf("the tree does not start on the first row: %q", view)
	}
	blocked := newModel(GraphData{Version: 2, Entries: []Entry{{ID: "d1", Kind: "decision", State: "adopted", Applicable: false}}}, true).stateStyle("blocked").Render("state")
	adopted := newModel(GraphData{Version: 2, Entries: []Entry{{ID: "d1", Kind: "decision", State: "adopted", Applicable: true}}}, true).stateStyle("adopted").Render("state")
	if blocked == adopted {
		t.Fatalf("blocked style reused adopted style: blocked=%q adopted=%q", blocked, adopted)
	}
}

func TestConflictedAndUnbuiltStates(t *testing.T) {
	m := newModel(GraphData{Version: 2, Entries: []Entry{{ID: "q1", Kind: "question", State: "conflicted"}}}, true)
	if m.stateStyle("conflicted").Render("s") != m.stateStyle("disputed").Render("s") {
		t.Fatal("conflicted does not use the danger colour")
	}
	notBuilt := false
	unbuilt := Entry{ID: "d1", Kind: "decision", State: "adopted", Built: &notBuilt}
	if got := decisionConditions(unbuilt); !slices.Equal(got, []string{"not built", "blocked"}) {
		t.Fatalf("decisionConditions = %q, want not built and blocked", got)
	}
	unbuilt.Applicable = true
	if got := decisionConditions(unbuilt); !slices.Equal(got, []string{"not built", "applicable"}) {
		t.Fatalf("decisionConditions = %q, want not built and applicable", got)
	}
	unbuilt.Applicable = false
	m = newModel(GraphData{Version: 2, Entries: []Entry{unbuilt}}, true)
	if view := ansi.Strip(m.View().Content); !strings.Contains(view, "not built") || !strings.Contains(view, "blocked") {
		t.Fatalf("tree row hides a tag: %q", view)
	}
	var b strings.Builder
	if err := renderPlain(&b, GraphData{Version: 2, Entries: []Entry{unbuilt}}); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(b.String(), "[decision: adopted, not built, blocked]") {
		t.Fatalf("plain overview = %q", b.String())
	}
}

func TestVimJumpsLandOnFirstAndLastRow(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, keyMsg('G'))
	last := m.visibleRows()[len(m.visibleRows())-1].id
	if m.selectedID() != last || m.detailID != last {
		t.Fatalf("G selection = %q, want %q", m.selectedID(), last)
	}
	m, _ = updateModel(m, keyMsg('g'))
	if m.selectedID() != last {
		t.Fatalf("pending g moved the selection to %q", m.selectedID())
	}
	m, _ = updateModel(m, keyMsg('g'))
	if m.selectedID() != m.visibleRows()[0].id || m.selected != 0 {
		t.Fatalf("gg selection = %q at index %d", m.selectedID(), m.selected)
	}
}

func TestForeignKeyCancelsTheGPrefix(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, keyMsg('G'))
	last := m.selected
	m, _ = updateModel(m, keyMsg('g'))
	m, _ = updateModel(m, keyMsg('x'))
	if m.pendingG || m.selected != last {
		t.Fatalf("x did not cancel the g prefix: pending=%v selected=%d", m.pendingG, m.selected)
	}
	m, _ = updateModel(m, keyMsg('g'))
	if m.selected != last {
		t.Fatalf("a lone g after the cancelled prefix jumped to %d", m.selected)
	}
}

func TestSortReordersRootsAndKeepsSubtreesContiguous(t *testing.T) {
	m := NewModel(GraphData{Version: 2, Entries: []Entry{
		{ID: "a", Kind: "claim", TS: "2026-01-02"},
		{ID: "a1", Kind: "claim", TS: "2026-01-03", Supports: []string{"a"}},
		{ID: "a2", Kind: "claim", TS: "2026-01-04", Supports: []string{"a1"}},
		{ID: "b", Kind: "decision", TS: "2026-01-01", Supports: nil},
		{ID: "b1", Kind: "decision", TS: "2026-01-05", Supports: []string{"b"}},
	}})
	m, _ = updateModel(m, keyMsg('s'))
	if m.sortBy != sortID {
		t.Fatalf("one s gave sort field %v, want id", m.sortBy)
	}
	m, _ = updateModel(m, keyMsg('r'))
	if !m.sortDesc {
		t.Fatal("r did not reverse the direction")
	}
	assertRowOrder(t, m, "b", "b1", "a", "a1", "a2")
	assertTreeIntact(t, m)
	if !strings.Contains(ansi.Strip(m.statusLine()), "sort id desc") {
		t.Fatalf("status line hid the active sort: %q", ansi.Strip(m.statusLine()))
	}

	m, _ = updateModel(m, keyMsg('r'))
	m, _ = updateModel(m, keyMsg('s'))
	if m.sortBy != sortTimestamp {
		t.Fatalf("two s gave sort field %v, want timestamp", m.sortBy)
	}
	assertRowOrder(t, m, "b", "b1", "a", "a1", "a2")
	assertTreeIntact(t, m)
}

// assertTreeIntact fails when a child no longer sits under its own parent,
// which is what a sort that flattened the traversal would produce.
func assertTreeIntact(t *testing.T, m model) {
	t.Helper()
	open := map[int]string{}
	for _, row := range m.rows {
		open[row.depth] = row.id
		if row.depth == 0 {
			continue
		}
		want := m.entries[row.id].Supports[0]
		if open[row.depth-1] != want {
			t.Fatalf("row %q sits under %q, want %q", row.id, open[row.depth-1], want)
		}
	}
}

func assertRowOrder(t *testing.T, m model, want ...string) {
	t.Helper()
	got := make([]string, 0, len(m.rows))
	for _, row := range m.rows {
		got = append(got, row.id)
	}
	if strings.Join(got, ",") != strings.Join(want, ",") {
		t.Fatalf("rows = %v, want %v", got, want)
	}
}

func TestSelectionFollowsTheRecordAcrossASort(t *testing.T) {
	m := NewModel(testData())
	for m.selectedID() != "d4" {
		m, _ = updateModel(m, keyMsg('j'))
	}
	before := m.selected
	m, _ = updateModel(m, keyMsg('s'))
	m, _ = updateModel(m, keyMsg('r'))
	if m.selectedID() != "d4" || m.detailID != "d4" {
		t.Fatalf("selection = %q after re-sort, want d4", m.selectedID())
	}
	if m.selected == before {
		t.Fatalf("fixture did not move d4 to a different row index (%d)", before)
	}
	m, _ = updateModel(m, keyMsg('r'))
	if m.selectedID() != "d4" {
		t.Fatalf("selection = %q after a direction flip, want d4", m.selectedID())
	}
}

// tokenizerCase and the JSON fixture keep the field names Python's
// tests/test_where.py reads under json.load, unlike filterTerm's Go-only names.
type tokenizerCase struct {
	Input string `json:"input"`
	Terms []struct {
		Field   string `json:"field"`
		Value   string `json:"value"`
		Negated bool   `json:"negated"`
	} `json:"terms"`
}

func TestFilterTokenizerMatchesPython(t *testing.T) {
	// tests/test_where.py reads the same fixture.
	data, err := os.ReadFile("testdata/tokenizer_cases.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []tokenizerCase
	if err := json.Unmarshal(data, &cases); err != nil {
		t.Fatal(err)
	}
	for _, c := range cases {
		var want []filterTerm
		for _, term := range c.Terms {
			want = append(want, filterTerm{term.Field, term.Value, term.Negated})
		}
		if got := parseFilter(c.Input).terms; fmt.Sprint(got) != fmt.Sprint(want) {
			t.Errorf("parseFilter(%q) = %v, want %v", c.Input, got, want)
		}
	}
}

func TestTextTermsSearchIDTextChoiceAndRationale(t *testing.T) {
	e := Entry{ID: "d9", Kind: "decision", Question: "The cache lives in Redis.", Choice: "Redis", Rationale: "Latency.", Author: "alice"}
	for query, want := range map[string]bool{
		"d9": true, "cache": true, "REDIS": true, "latency": true, "alice": false, "decision": false,
		"cache redis": true, "cache postgres": false, "-postgres": true, "-redis": false,
		`"in redis"`: true, `"redis in"`: false,
	} {
		if got := parseFilter(query).textMatches(e); got != want {
			t.Errorf("textMatches(%q) = %v, want %v", query, got, want)
		}
	}
	if !parseFilter("kind:decision").hasFields() || parseFilter(`"kind:decision"`).hasFields() {
		t.Fatal("hasFields misread a field term or a quoted term")
	}
}

func TestLivePreviewAndsWordsAndHonoursNegation(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, keyMsg('/'))
	m = typeText(m, "o -root")
	if !m.searching {
		t.Fatal("typing closed the filter input")
	}
	if got := visibleIDs(m); got != "d3,d4" {
		t.Fatalf("live preview rows = %q, want d3,d4", got)
	}
}

func TestEnterAppliesTextAndEmptyEnterClears(t *testing.T) {
	m := applyFilter(NewModel(testData()), "other")
	if m.searching || m.query != "other" || visibleIDs(m) != "d4" {
		t.Fatalf("text filter: searching=%v query=%q rows=%q", m.searching, m.query, visibleIDs(m))
	}
	m = applyFilter(m, "")
	if m.query != "" || visibleIDs(m) != "d1,d2,d3,d4" {
		t.Fatalf("empty enter did not clear: query=%q rows=%q", m.query, visibleIDs(m))
	}
}

func TestEscRestoresTheRowsBeforeTheEdit(t *testing.T) {
	m := applyFilter(NewModel(testData()), "other")
	m, _ = updateModel(m, keyMsg('/'))
	m = typeText(m, "zzz")
	if got := visibleIDs(m); got != "" {
		t.Fatalf("preview rows = %q, want none", got)
	}
	m, _ = updateModel(m, keyMsg(0x1b))
	if m.searching || m.query != "other" || visibleIDs(m) != "d4" {
		t.Fatalf("esc: searching=%v query=%q rows=%q", m.searching, m.query, visibleIDs(m))
	}
}

func TestTabIsIgnoredWhileEditing(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, keyMsg('/'))
	m, _ = updateModel(m, keyMsg('\t'))
	if !m.searching || m.detailFocus {
		t.Fatalf("tab while editing: searching=%v detailFocus=%v", m.searching, m.detailFocus)
	}
}

func TestSelectionStaysOnTheRecordAcrossAFilterChange(t *testing.T) {
	m := NewModel(testData())
	for m.selectedID() != "d4" {
		m, _ = updateModel(m, keyMsg('j'))
	}
	m = applyFilter(m, "o")
	if m.selectedID() != "d4" || m.detailID != "d4" {
		t.Fatalf("selection = %q after a filter that keeps d4", m.selectedID())
	}
	m = applyFilter(m, "child")
	if m.selectedID() != "d2" || m.selected != 0 {
		t.Fatalf("selection = %q at %d, want the first row d2", m.selectedID(), m.selected)
	}
}

func TestFieldTermsWithoutAFilterCommandApplyOnlyTheText(t *testing.T) {
	m := applyFilter(NewModel(testData()), "kind:decision other")
	if got := visibleIDs(m); got != "d4" {
		t.Fatalf("rows = %q, want the text term's d4", got)
	}
	if m.status != "field filters need docket" || !m.statusErr || m.query != "kind:decision other" {
		t.Fatalf("status=%q err=%v query=%q", m.status, m.statusErr, m.query)
	}
}

func typeText(m model, text string) model {
	for _, r := range text {
		m, _ = updateModel(m, tea.KeyPressMsg(tea.Key{Code: r, Text: string(r)}))
	}
	return m
}

func applyFilter(m model, query string) model {
	m, _ = updateModel(m, keyMsg('/'))
	m.searchInput.SetValue(query)
	m, _ = updateModel(m, keyMsg('\r'))
	return m
}

func visibleIDs(m model) string {
	ids := make([]string, 0, len(m.rows))
	for _, row := range m.visibleRows() {
		ids = append(ids, row.id)
	}
	return strings.Join(ids, ",")
}

func TestPayloadFilterAppliesAtStartup(t *testing.T) {
	path := t.TempDir() + "/graph.json"
	const payload = `{"version":2,"entries":[{"id":"d1","question":"Root"},{"id":"d2","question":"Child","supports":["d1"]},{"id":"d3","question":"Other"}],"filter":{"query":"kind:decision","ids":["d1","d3"]}}`
	if err := os.WriteFile(path, []byte(payload), 0o600); err != nil {
		t.Fatal(err)
	}
	data, err := readData(path)
	if err != nil {
		t.Fatal(err)
	}
	m := NewModel(data)
	if m.query != "kind:decision" || visibleIDs(m) != "d1,d3" || m.selectedID() != "d1" {
		t.Fatalf("startup filter: query=%q rows=%q selected=%q", m.query, visibleIDs(m), m.selectedID())
	}
}

func TestParseFilterCmd(t *testing.T) {
	argv, err := parseFilterCmd(`["/usr/bin/python3","/x/bin/docket","_filter-ids","--"]`)
	if err != nil || len(argv) != 4 || argv[3] != "--" {
		t.Fatalf("argv=%q err=%v", argv, err)
	}
	if argv, err := parseFilterCmd(""); argv != nil || err != nil {
		t.Fatalf("empty flag: argv=%q err=%v", argv, err)
	}
	for _, bad := range []string{"[]", "not json", `{"a":1}`, `[1,2]`} {
		if _, err := parseFilterCmd(bad); err == nil {
			t.Errorf("parseFilterCmd(%q) accepted a bad value", bad)
		}
	}
}

func TestFieldQueryRunsTheCommandAndKeepsTheReturnedIDs(t *testing.T) {
	argv, dir := writeFilterScript(t, `printf '%s\n' "$@" > "$(dirname "$0")/args"
printf 'd1\nd4\n'
`)
	m := newModelWithFilter(testData(), false, argv)
	m, cmd := submit(m, "kind:decision is:pinned")
	if m.status != "filtering…" || m.statusErr {
		t.Fatalf("status while filtering = %q", m.status)
	}
	m = runFilter(t, m, cmd)
	if got := visibleIDs(m); got != "d1,d4" {
		t.Fatalf("rows = %q, want d1,d4", got)
	}
	if m.status != "" || m.query != "kind:decision is:pinned" {
		t.Fatalf("status=%q query=%q", m.status, m.query)
	}
	args, err := os.ReadFile(filepath.Join(dir, "args"))
	if err != nil || string(args) != "--\nkind:decision is:pinned\n" {
		t.Fatalf("command args = %q, err %v; want the query as one argument after --", args, err)
	}
}

func TestTextOnlyEnterRunsNoCommand(t *testing.T) {
	argv, dir := writeFilterScript(t, `touch "$(dirname "$0")/ran"
`)
	m := newModelWithFilter(testData(), false, argv)
	m, cmd := submit(m, "other -root")
	if cmd != nil {
		t.Fatal("a text-only query returned a command")
	}
	if visibleIDs(m) != "d4" || m.status != "" {
		t.Fatalf("rows=%q status=%q", visibleIDs(m), m.status)
	}
	if _, err := os.Stat(filepath.Join(dir, "ran")); err == nil {
		t.Fatal("a text-only query ran the filter command")
	}
}

func TestFailingFilterCommandKeepsRowsAndShowsTheLastStderrLine(t *testing.T) {
	argv, _ := writeFilterScript(t, `echo "Traceback (most recent call last):" >&2
echo "docket: where: kind:nope: unknown kind nope; use claim, decision, question" >&2
echo "" >&2
exit 1
`)
	m := newModelWithFilter(testData(), false, argv)
	m, _ = submit(m, "other")
	m, cmd := submit(m, "kind:nope")
	m = runFilter(t, m, cmd)
	if visibleIDs(m) != "d4" || m.query != "other" {
		t.Fatalf("a failed filter changed the view: rows=%q query=%q", visibleIDs(m), m.query)
	}
	if m.status != "docket: where: kind:nope: unknown kind nope; use claim, decision, question" || !m.statusErr {
		t.Fatalf("status = %q, err %v", m.status, m.statusErr)
	}
}

func TestFailedCallbackDuringEditRestoresTheAppliedState(t *testing.T) {
	argv, _ := writeFilterScript(t, `echo "docket: where: kind:nope: unknown kind nope; use claim, decision, question" >&2
exit 1
`)
	m := newModelWithFilter(testData(), false, argv)
	m = applyFilter(m, "other")
	m, cmd := submit(m, "kind:nope root")
	m, _ = updateModel(m, keyMsg('/'))
	m = runFilter(t, m, cmd)
	m, _ = updateModel(m, keyMsg(0x1b))
	if visibleIDs(m) != "d4" || m.query != "other" {
		t.Fatalf("after esc: rows=%q query=%q, want d4 and other", visibleIDs(m), m.query)
	}
}

func TestFailedSecondQueryRestoresLastAppliedNotAsPreview(t *testing.T) {
	argv, _ := writeFilterScript(t, `case "$2" in
*first*) printf 'd1\n' ;;
*) exit 1 ;;
esac
`)
	m := newModelWithFilter(testData(), false, argv)
	m, first := submit(m, "kind:decision first")
	m, second := submit(m, "kind:decision second")
	m = runFilter(t, m, second)
	m = runFilter(t, m, first)
	if visibleIDs(m) != "d1,d2,d3,d4" || m.query != "" {
		t.Fatalf("after failing B: rows=%q query=%q, want the untouched initial state", visibleIDs(m), m.query)
	}
}

func TestCallbackTimeoutKeepsRowsAndReportsIt(t *testing.T) {
	argv, _ := writeFilterScript(t, `sleep 2
printf 'd1\n'
`)
	old := filterTimeout
	filterTimeout = 50 * time.Millisecond
	defer func() { filterTimeout = old }()
	m := newModelWithFilter(testData(), false, argv)
	m = applyFilter(m, "other")
	m, cmd := submit(m, "kind:decision second")
	m = runFilter(t, m, cmd)
	if visibleIDs(m) != "d4" || m.query != "other" {
		t.Fatalf("rows=%q query=%q, want the last applied filter kept", visibleIDs(m), m.query)
	}
	if !m.statusErr || !strings.Contains(m.status, "timed out") {
		t.Fatalf("status = %q err=%v, want a timeout error", m.status, m.statusErr)
	}
}

func TestStaleFilterResultIsDropped(t *testing.T) {
	argv, _ := writeFilterScript(t, `case "$2" in
*first*) printf 'd1\n' ;;
*) printf 'd4\n' ;;
esac
`)
	m := newModelWithFilter(testData(), false, argv)
	m, first := submit(m, "kind:decision first")
	m, second := submit(m, "kind:decision second")
	m = runFilter(t, m, second)
	m = runFilter(t, m, first)
	if visibleIDs(m) != "d4" || m.query != "kind:decision second" {
		t.Fatalf("a stale result replaced the latest: rows=%q query=%q", visibleIDs(m), m.query)
	}
}

// writeFilterScript stands in for `docket _filter-ids`, so these tests never
// need Python.
func writeFilterScript(t *testing.T, body string) ([]string, string) {
	t.Helper()
	if runtime.GOOS == "windows" {
		t.Skip("the filter command fixture is a POSIX shell script")
	}
	dir := t.TempDir()
	script := filepath.Join(dir, "filter.sh")
	if err := os.WriteFile(script, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	return []string{"/bin/sh", script, "--"}, dir
}

func submit(m model, query string) (model, tea.Cmd) {
	m, _ = updateModel(m, keyMsg('/'))
	m.searchInput.SetValue(query)
	return updateModel(m, keyMsg('\r'))
}

func runFilter(t *testing.T, m model, cmd tea.Cmd) model {
	t.Helper()
	if cmd == nil {
		t.Fatal("a field query returned no command")
	}
	m, _ = updateModel(m, cmd())
	return m
}

func TestBottomPaneAtEightyAndFiftyEightColumns(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 24})
	assertPane(t, m, "filter: none", "4/4 match · sort ledger asc", "/ filter  s sort  w web  tab detail  ? help  q quit")
	m, _ = updateModel(m, keyMsg(' '))
	assertPane(t, m, "filter: none", "4/4 match · 2 shown · sort ledger asc", "/ filter  s sort  w web  tab detail  ? help  q quit")
	m, _ = updateModel(m, keyMsg(' '))
	m = applyFilter(m, "other")
	assertPane(t, m, "filter: other", "1/4 match · sort ledger asc", "/ filter  s sort  w web  tab detail  ? help  q quit")
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 58, Height: 24})
	assertPane(t, m, "filter: other", "1/4 match · sort ledger asc", "? help  q quit")
}

func TestHeightsFourSixAndEight(t *testing.T) {
	for _, height := range []int{4, 6} {
		m := NewModel(testData())
		m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: height})
		lines := viewLines(m)
		if len(lines) != height || !strings.Contains(lines[0], "d1") {
			t.Fatalf("height %d: %d lines, first %q", height, len(lines), lines[0])
		}
		if got := lines[height-1]; got != "? help  4/4 match · sort ledger asc" {
			t.Fatalf("height %d: pane line = %q", height, got)
		}
		m, _ = updateModel(m, keyMsg('/'))
		m = typeText(m, "ot")
		if got := viewLines(m)[height-1]; !strings.HasPrefix(got, "filter: ot") {
			t.Fatalf("height %d: editing pane line = %q", height, got)
		}
	}
	m := NewModel(testData())
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 8})
	if lines := viewLines(m); len(lines) != 8 || lines[5] != "filter: none" || !strings.Contains(lines[0], "d1") {
		t.Fatalf("height 8: %q", lines)
	}

	m = NewModel(testData())
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 3})
	m, _ = updateModel(m, keyMsg('/'))
	m = typeText(m, "ot")
	if got := viewLines(m)[1]; !strings.HasPrefix(got, "filter: ot") {
		t.Fatalf("height 3: editing second line = %q", got)
	}
}

func TestHelpStaysVisibleAtHeightFiveWithALongStatus(t *testing.T) {
	argv, _ := writeFilterScript(t, `echo "docket: where: kind:nope: unknown kind nope; use claim, decision, question" >&2
exit 1
`)
	m := newModelWithFilter(testData(), false, argv)
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 40, Height: 5})
	m, cmd := submit(m, "kind:nope")
	m = runFilter(t, m, cmd)
	if got := viewLines(m)[4]; !strings.Contains(got, "? help") {
		t.Fatalf("status line = %q, want ? help visible at width 40", got)
	}
}

func TestTreeKeepsARowAtEveryHeightFromFour(t *testing.T) {
	for _, width := range []int{40, 80} {
		for height := 4; height <= 30; height++ {
			m := NewModel(testData())
			m, _ = updateModel(m, tea.WindowSizeMsg{Width: width, Height: height})
			lines := viewLines(m)
			if len(lines) != height || !strings.Contains(lines[0], "d1") {
				t.Fatalf("%dx%d: %d lines, first %q", width, height, len(lines), lines[0])
			}
		}
	}
}

func TestHelpOverlayOpensFromDetailFocusAndAnyKeyClosesIt(t *testing.T) {
	m := NewModel(testData())
	m, _ = updateModel(m, tea.WindowSizeMsg{Width: 80, Height: 24})
	m, _ = updateModel(m, keyMsg('\t'))
	m, _ = updateModel(m, keyMsg('?'))
	if !m.helpOpen {
		t.Fatal("? in detail focus did not open the help overlay")
	}
	view := strings.Join(viewLines(m), "\n")
	for _, want := range []string{"move", "fold", "detail", "sort", "filter", "scope:PATH", "scope:DIR/"} {
		if !strings.Contains(view, want) {
			t.Errorf("help overlay missing %q:\n%s", want, view)
		}
	}
	before := m.detail.YOffset()
	m, _ = updateModel(m, keyMsg('j'))
	if m.helpOpen || !m.detailFocus || m.detail.YOffset() != before {
		t.Fatalf("j did not only close the overlay: open=%v focus=%v y=%d", m.helpOpen, m.detailFocus, m.detail.YOffset())
	}
	m, _ = updateModel(m, keyMsg('?'))
	m, cmd := updateModel(m, keyMsg('q'))
	if m.helpOpen || cmd != nil {
		t.Fatal("q closed the overlay and also quit")
	}
}

func assertPane(t *testing.T, m model, want ...string) {
	t.Helper()
	lines := viewLines(m)
	got := lines[len(lines)-len(want):]
	if strings.Join(got, "\n") != strings.Join(want, "\n") {
		t.Fatalf("bottom pane = %q, want %q", got, want)
	}
}

func viewLines(m model) []string {
	lines := strings.Split(ansi.Strip(m.View().Content), "\n")
	for i, line := range lines {
		lines[i] = strings.TrimRight(line, " ")
	}
	return lines
}

func keyMsg(k rune) tea.KeyPressMsg { return tea.KeyPressMsg(tea.Key{Code: k}) }

func updateModel(m model, msg tea.Msg) (model, tea.Cmd) {
	next, cmd := m.Update(msg)
	return next.(model), cmd
}

func TestWebKeyStartsTheCommandWithTheAppliedFilter(t *testing.T) {
	var got []string
	old := startWeb
	startWeb = func(argv []string, l *webLaunch) tea.Cmd {
		got = argv
		return func() tea.Msg { return webStartedMsg{launch: l, url: "http://127.0.0.1:7347/"} }
	}
	defer func() { startWeb = old }()
	m := newModelWithFilter(testData(), false, nil)
	m.webCmd = []string{"py", "docket", "graph", "--web"}
	m = applyFilter(m, "other")
	m, cmd := updateModel(m, keyMsg('w'))
	if want := "py docket graph --web --where=other"; strings.Join(got, " ") != want {
		t.Fatalf("argv = %q, want %q", got, want)
	}
	m, _ = updateModel(m, cmd())
	if m.status != "web: http://127.0.0.1:7347/" {
		t.Fatalf("status = %q", m.status)
	}
}

func TestWebArgvKeepsANegatedFilterAsOneElement(t *testing.T) {
	got := webArgv([]string{"py", "--web"}, "-kind:claim")
	if want := []string{"py", "--web", "--where=-kind:claim"}; !slices.Equal(got, want) {
		t.Fatalf("argv = %q, want %q", got, want)
	}
	if got := webArgv([]string{"py"}, "  "); len(got) != 1 {
		t.Fatalf("blank query argv = %q", got)
	}
}

func TestWebKeyWithoutTheVariableSaysUnavailable(t *testing.T) {
	m := newModelWithFilter(testData(), false, nil)
	m, cmd := updateModel(m, keyMsg('w'))
	if cmd != nil || m.status != "web view unavailable" || !m.statusErr {
		t.Fatalf("status=%q err=%v cmd=%v", m.status, m.statusErr, cmd != nil)
	}
}

func TestPressingWAgainStopsThePreviousChild(t *testing.T) {
	sleeper := exec.Command("sleep", "30")
	if err := sleeper.Start(); err != nil {
		t.Skip("no sleep binary")
	}
	old := startWeb
	startWeb = func(argv []string, l *webLaunch) tea.Cmd {
		return func() tea.Msg { return webStartedMsg{launch: l, url: "http://127.0.0.1:1/"} }
	}
	defer func() { startWeb = old }()
	m := newModelWithFilter(testData(), false, nil)
	m.webCmd = []string{"x"}
	m.web = &webProc{cmd: sleeper}
	m, _ = updateModel(m, keyMsg('w'))
	if sleeper.ProcessState == nil {
		t.Fatal("the previous web child is still running")
	}
}

func TestQuitStopsTheWebChild(t *testing.T) {
	sleeper := exec.Command("sleep", "30")
	if err := sleeper.Start(); err != nil {
		t.Skip("no sleep binary")
	}
	m := newModelWithFilter(testData(), false, nil)
	m.web = &webProc{cmd: sleeper}
	updateModel(m, keyMsg('q'))
	if sleeper.ProcessState == nil {
		t.Fatal("quit left the web child running")
	}
}

func TestStartWebReadsTheURLAndStopKillsTheChild(t *testing.T) {
	argv, _ := writeFilterScript(t, "echo http://127.0.0.1:9/\nexec sleep 30\n")
	msg, ok := startWeb(argv[:2], &webLaunch{})().(webStartedMsg)
	if !ok || msg.err != "" || msg.url != "http://127.0.0.1:9/" || msg.proc == nil {
		t.Fatalf("msg = %+v", msg)
	}
	msg.proc.stop()
	if msg.proc.cmd.ProcessState == nil {
		t.Fatal("stop left the child running")
	}
}

func TestStartWebReportsAChildThatExitsSilently(t *testing.T) {
	argv, _ := writeFilterScript(t, "echo boom >&2\nexit 3\n")
	msg := startWeb(argv[:2], &webLaunch{})().(webStartedMsg)
	if msg.proc != nil || msg.err != "boom" {
		t.Fatalf("msg = %+v", msg)
	}
}

func TestStartWebGivesUpOnAChildThatNeverPrints(t *testing.T) {
	old := webStartTimeout
	webStartTimeout = 100 * time.Millisecond
	defer func() { webStartTimeout = old }()
	argv, _ := writeFilterScript(t, "exec sleep 30\n")
	msg := startWeb(argv[:2], &webLaunch{})().(webStartedMsg)
	if msg.proc != nil || msg.err != "web view did not start within 100ms" {
		t.Fatalf("msg = %+v", msg)
	}
}

func startSleeper(t *testing.T) *exec.Cmd {
	t.Helper()
	c := exec.Command("sleep", "30")
	if err := c.Start(); err != nil {
		t.Skip("no sleep binary")
	}
	t.Cleanup(func() { _ = c.Process.Kill(); _ = c.Wait() })
	return c
}

func TestTwoWPressesKeepExactlyOneChildInEitherDeliveryOrder(t *testing.T) {
	for _, reversed := range []bool{false, true} {
		first, second := startSleeper(t), startSleeper(t)
		procs := []*webProc{{cmd: first}, {cmd: second}}
		var launches []*webLaunch
		old := startWeb
		startWeb = func(argv []string, l *webLaunch) tea.Cmd {
			i := len(launches)
			launches = append(launches, l)
			return func() tea.Msg { return webStartedMsg{launch: l, proc: procs[i], url: fmt.Sprint("http://x/", i)} }
		}
		m := newModelWithFilter(testData(), false, nil)
		m.webCmd = []string{"x"}
		m, c1 := updateModel(m, keyMsg('w'))
		m, c2 := updateModel(m, keyMsg('w'))
		order := []tea.Cmd{c1, c2}
		if reversed {
			order = []tea.Cmd{c2, c1}
		}
		for _, c := range order {
			m, _ = updateModel(m, c())
		}
		startWeb = old
		if m.web != procs[1] || m.status != "web: http://x/1" {
			t.Fatalf("reversed=%v: web=%v status=%q", reversed, m.web, m.status)
		}
		if first.ProcessState == nil {
			t.Fatalf("reversed=%v: the first child is still running", reversed)
		}
		if second.ProcessState != nil {
			t.Fatalf("reversed=%v: the latest child was stopped", reversed)
		}
	}
}

// The child never prints a URL, so the command goroutine stays blocked. The
// real program exits without awaiting it, so quit itself must kill the child.
func TestQuitDuringStartupKillsTheChildBeforeUpdateReturns(t *testing.T) {
	argv, dir := writeFilterScript(t, "echo $$ > \"$(dirname \"$0\")/pid\"\nexec sleep 30\n")
	m := newModelWithFilter(testData(), false, nil)
	m.webCmd = argv[:2]
	m, cmd := updateModel(m, keyMsg('w'))
	result := make(chan tea.Msg, 1)
	go func() { result <- cmd() }()
	pid := 0
	for deadline := time.Now().Add(5 * time.Second); pid == 0 && time.Now().Before(deadline); time.Sleep(10 * time.Millisecond) {
		if raw, err := os.ReadFile(filepath.Join(dir, "pid")); err == nil {
			pid, _ = strconv.Atoi(strings.TrimSpace(string(raw)))
		}
	}
	if pid == 0 {
		t.Fatal("the child never started")
	}
	updateModel(m, keyMsg('q'))
	proc, _ := os.FindProcess(pid)
	if proc.Signal(syscall.Signal(0)) == nil {
		t.Fatal("quit left the starting child running")
	}
	if msg := (<-result).(webStartedMsg); msg.proc != nil || msg.url != "" {
		t.Fatalf("a cancelled launch reported a child: %+v", msg)
	}
}

func TestCancelBeforeStartReturnsKillsTheChildItself(t *testing.T) {
	argv, _ := writeFilterScript(t, "exec sleep 30\n")
	launch := &webLaunch{}
	launch.cancel()
	msg := startWeb(argv[:2], launch)().(webStartedMsg)
	if msg.proc != nil || msg.url != "" || msg.err != "" {
		t.Fatalf("msg = %+v", msg)
	}
}
