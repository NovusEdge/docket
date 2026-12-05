package main

import (
	"errors"
	"io/fs"
	"strings"
	"syscall"
	"testing"
)

func testEnv(files map[string]string, existing ...string) Environment {
	present := map[string]bool{}
	for _, p := range existing {
		present[p] = true
	}
	return Environment{
		Home: "/home/a", Cwd: "/work/project", GOOS: "linux", Shell: "/bin/bash",
		Python: "/usr/bin/python3", Checkout: "/src/docket", DefaultPrefix: "/home/a/.local/bin",
		Path:   []string{"/usr/bin"},
		Exists: func(p string) bool { return present[p] },
		ReadFile: func(p string) ([]byte, error) {
			if s, ok := files[p]; ok {
				return []byte(s), nil
			}
			return nil, fs.ErrNotExist
		},
		Readlink: func(p string) (string, error) { return "", fs.ErrNotExist },
		Getenv:   func(string) string { return "" },
	}
}

func TestInstallWritesTheManagedMarker(t *testing.T) {
	env := testEnv(nil)
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	var found bool
	for _, action := range plan.Actions {
		if action.Path == "/src/docket/.docket-managed" {
			found = true
			if !strings.Contains(action.Text, "/home/a/.local/bin") {
				t.Fatalf("marker omits the prefix: %q", action.Text)
			}
		}
	}
	if !found {
		t.Fatalf("no marker action in plan: %#v", plan.Actions)
	}
}

func TestUninstallRemovesTheManagedMarker(t *testing.T) {
	env := testEnv(map[string]string{
		"/src/docket/.docket-managed": `{"prefix":"/home/a/.local/bin"}`,
	}, "/src/docket/.docket-managed")
	plan, err := BuildPlan(env, Options{Uninstall: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	var found bool
	for _, action := range plan.Actions {
		if action.Kind == "remove" && action.Path == "/src/docket/.docket-managed" {
			found = true
		}
	}
	if !found {
		t.Fatalf("marker not removed: %#v", plan.Actions)
	}
}

func TestUninstallRemovesTheStateDirectoryAsATree(t *testing.T) {
	env := testEnv(nil)
	plan, err := BuildPlan(env, Options{Uninstall: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	action, ok := findAction(plan.Actions, "remove-tree", "/home/a/.local/state/docket")
	if !ok {
		t.Fatalf("no state removal in plan: %#v", plan.Actions)
	}
	if action.Kind != "remove-tree" {
		t.Fatalf("state removal uses %q, which fails on a non-empty directory", action.Kind)
	}
}

func TestSourceModeInstallWritesNoManagedMarker(t *testing.T) {
	env := testEnv(nil)
	env.Checkout = ""
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/home/a/.local/bin", Checkout: "/src/docket"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	for _, action := range plan.Actions {
		if strings.HasSuffix(action.Path, ".docket-managed") {
			t.Fatalf("source-mode install wrote a managed marker: %#v", action)
		}
	}
}

func TestReadErrorsNeverProduceAWritePlan(t *testing.T) {
	tests := []struct {
		name, denied string
		opts         Options
	}{
		{"shell rc", "/home/a/.bashrc", Options{Harness: []string{}, Prefix: "/home/a/.local/bin"}},
		{"JSON config", "/home/a/.gemini/settings.json", Options{Harness: []string{"gemini"}, Prefix: "/usr/bin"}},
		{"OpenCode plugin", "/home/a/.config/opencode/plugins/docket/index.ts", Options{Harness: []string{"opencode"}, Prefix: "/usr/bin"}},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			env := testEnv(nil)
			env.ReadFile = func(p string) ([]byte, error) {
				if p == tt.denied {
					return nil, fs.ErrPermission
				}
				return nil, fs.ErrNotExist
			}
			plan, err := BuildPlan(env, tt.opts)
			if !errors.Is(err, fs.ErrPermission) {
				t.Fatalf("error = %v", err)
			}
			if len(plan.Actions) != 0 || len(plan.Notes) != 0 {
				t.Fatalf("non-empty plan on read error: %#v", plan)
			}
		})
	}
	env := testEnv(nil)
	env.Readlink = func(string) (string, error) { return "", fs.ErrPermission }
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/usr/bin"})
	if !errors.Is(err, fs.ErrPermission) {
		t.Fatalf("readlink error = %v", err)
	}
	if len(plan.Actions) != 0 {
		t.Fatalf("non-empty plan on readlink error: %#v", plan)
	}
}

func TestRegularFilesAtLinkTargetsArePreserved(t *testing.T) {
	env := testEnv(nil, "/usr/bin/docket", "/home/a/.claude/skills/docket")
	env.Readlink = func(string) (string, error) { return "", syscall.EINVAL }
	plan, err := BuildPlan(env, Options{Harness: []string{"claude-code"}, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "link", "/usr/bin/docket"); ok {
		t.Fatal("unrelated regular command would be overwritten")
	}
	if _, ok := findAction(plan.Actions, "link", "/home/a/.claude/skills/docket"); ok {
		t.Fatal("unrelated regular Claude file would be overwritten")
	}
}

func TestWindowsNonReparsePointAtClaudeTargetIsPreserved(t *testing.T) {
	env := testEnv(nil, `C:\Users\A\.claude\skills\docket`)
	env.GOOS, env.Home, env.Checkout, env.Python = "windows", `C:\Users\A`, `C:\src\docket`, `C:\Python\python.exe`
	env.Readlink = func(string) (string, error) { return "", syscall.Errno(4390) }
	plan, err := BuildPlan(env, Options{Harness: []string{"claude-code"}, Prefix: `C:\Tools`})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "link", `C:\Users\A\.claude\skills\docket`); ok {
		t.Fatal("normal Windows directory would be overwritten")
	}
}

func findAction(actions []Action, kind, path string) (Action, bool) {
	for _, a := range actions {
		if a.Kind == kind && a.Path == path {
			return a, true
		}
	}
	return Action{}, false
}

func TestExplicitEmptyHarnessSelectionStillInstallsCommandOnly(t *testing.T) {
	env := testEnv(map[string]string{"/home/a/.bashrc": "export EDITOR=vim\n"}, "/home/a/.claude")
	plan, err := BuildPlan(env, Options{Prefix: "/home/a/.local/bin", Harness: []string{}})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "link", "/home/a/.local/bin/docket"); !ok {
		t.Fatal("missing command link")
	}
	if _, ok := findAction(plan.Actions, "link", "/home/a/.claude/skills/docket"); ok {
		t.Fatal("explicit empty selection configured Claude")
	}
	for _, a := range plan.Actions {
		if a.Kind == "command" {
			t.Fatalf("unexpected harness command: %#v", a)
		}
	}
}

func TestNilSelectionDetectsHarnessesAndKeepsClaudeDefault(t *testing.T) {
	env := testEnv(map[string]string{}, "/home/a/.gemini")
	plan, err := BuildPlan(env, Options{Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "link", "/home/a/.claude/skills/docket"); !ok {
		t.Fatal("Claude is the legacy default")
	}
	if _, ok := findAction(plan.Actions, "write", "/home/a/.gemini/settings.json"); !ok {
		t.Fatal("detected Gemini was not configured")
	}
	if _, ok := findAction(plan.Actions, "write", "/home/a/.cursor/hooks.json"); ok {
		t.Fatal("undetected Cursor was configured")
	}
}

func TestUnknownHarnessIsRejected(t *testing.T) {
	_, err := BuildPlan(testEnv(nil), Options{Harness: []string{"unknown"}})
	if err == nil || !strings.Contains(err.Error(), "unknown harness") {
		t.Fatalf("got %v", err)
	}
}

func TestMalformedSelectedHarnessJSONIsRejected(t *testing.T) {
	env := testEnv(map[string]string{"/home/a/.gemini/settings.json": "{"}, "/home/a/.gemini")
	_, err := BuildPlan(env, Options{Harness: []string{"gemini"}})
	if err == nil || !strings.Contains(err.Error(), "/home/a/.gemini/settings.json") {
		t.Fatalf("got %v", err)
	}
}

func TestGeminiMergePreservesUnrelatedConfigurationAndIsIdempotent(t *testing.T) {
	original := `{"theme":"dark","hooks":{"SessionStart":[{"name":"other","hooks":[]}]}}`
	env := testEnv(map[string]string{"/home/a/.gemini/settings.json": original}, "/home/a/.gemini")
	plan, err := BuildPlan(env, Options{Harness: []string{"gemini"}, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	a, ok := findAction(plan.Actions, "write", "/home/a/.gemini/settings.json")
	if !ok || !strings.Contains(a.Text, `"theme": "dark"`) || !strings.Contains(a.Text, `"name": "other"`) || !strings.Contains(a.Text, `"name": "docket"`) {
		t.Fatalf("bad merge: %#v", a)
	}
	env2 := testEnv(map[string]string{"/home/a/.gemini/settings.json": a.Text}, "/home/a/.gemini")
	second, err := BuildPlan(env2, Options{Harness: []string{"gemini"}, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(second.Actions, "write", "/home/a/.gemini/settings.json"); ok {
		t.Fatal("idempotent plan rewrote Gemini settings")
	}
}

func TestCodexCommandsAreReviewableActions(t *testing.T) {
	env := testEnv(nil)
	env.LookPath = func(name string) (string, error) { return "/usr/bin/codex", nil }
	plan, err := BuildPlan(env, Options{Harness: []string{"codex"}, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	commands := []Action{}
	for _, action := range plan.Actions {
		if action.Kind == "command" {
			commands = append(commands, action)
		}
	}
	if len(commands) != 2 {
		t.Fatalf("actions = %#v", plan.Actions)
	}
	if got := strings.Join(commands[0].Args, "|"); got != "codex|plugin|marketplace|add|/src/docket" {
		t.Fatalf("first command = %q", got)
	}
	if got := strings.Join(commands[1].Args, "|"); got != "codex|plugin|add|docket@NovusEdge" {
		t.Fatalf("second command = %q", got)
	}
}

func TestExplicitCodexRequiresTheCLI(t *testing.T) {
	_, err := BuildPlan(testEnv(nil), Options{Harness: []string{"codex"}, Prefix: "/usr/bin"})
	if err == nil || !strings.Contains(err.Error(), "codex") || !strings.Contains(err.Error(), "PATH") {
		t.Fatalf("got %v", err)
	}
}

func TestCodexUninstallUsesInstalledDiscovery(t *testing.T) {
	env := testEnv(nil)
	env.LookPath = func(string) (string, error) { return "/usr/bin/codex", nil }
	env.CodexInstalled = func() (bool, error) { return true, nil }
	plan, err := BuildPlan(env, Options{Prefix: "/usr/bin", Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "command", ""); !ok {
		t.Fatal("legacy installed Codex plugin was not removed")
	}

	env.CodexInstalled = func() (bool, error) { return false, nil }
	plan, err = BuildPlan(env, Options{Prefix: "/usr/bin", Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	for _, action := range plan.Actions {
		if action.Kind == "command" && action.Label == "codex" {
			t.Fatal("absent Codex plugin removal was planned")
		}
	}

	env.CodexInstalled = func() (bool, error) { return false, fs.ErrPermission }
	plan, err = BuildPlan(env, Options{Prefix: "/usr/bin", Uninstall: true})
	if !errors.Is(err, fs.ErrPermission) || len(plan.Actions) != 0 {
		t.Fatalf("plan=%#v err=%v", plan, err)
	}
}

func TestWindowsUsesCmdShimAndRegistryPathAction(t *testing.T) {
	env := testEnv(nil)
	env.GOOS, env.Home, env.Checkout, env.Python, env.Path = "windows", `C:\Users\A`, `C:\Source Folder\docket`, `C:\Python 3\python.exe`, nil
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: `C:\Tools Folder`})
	if err != nil {
		t.Fatal(err)
	}
	shim, ok := findAction(plan.Actions, "write", `C:\Tools Folder\docket.cmd`)
	if !ok || shim.Text != "@echo off\r\n\"C:\\Python 3\\python.exe\" \"C:\\Source Folder\\docket\\bin\\docket\" %*\r\n" {
		t.Fatalf("shim = %#v", shim)
	}
	pathAction, ok := findAction(plan.Actions, "path-add", `C:\Tools Folder`)
	if !ok {
		t.Fatalf("missing Windows path action: %#v", plan.Actions)
	}
	if pathAction.Source != `C:\Tools Folder\.docket-path.json` || !strings.Contains(pathAction.Text, `"checkout": "C:\\Source Folder\\docket"`) {
		t.Fatalf("PATH receipt metadata missing: %#v", pathAction)
	}
	for _, action := range plan.Actions {
		if action.Kind == "write" && action.Path == pathAction.Source {
			t.Fatal("receipt must be coupled to path-add")
		}
	}
	for _, a := range plan.Actions {
		if strings.HasSuffix(a.Path, ".bashrc") {
			t.Fatal("Windows plan touched shell rc")
		}
	}
}

func TestUninstallRemovesOnlyOwnedArtifactsAndPreservesLedger(t *testing.T) {
	files := map[string]string{
		"/home/a/.bashrc": "keep\n# added by the docket installer\nexport PATH='/home/a/.local/bin':\"$PATH\"\n",
		"/home/a/.config/opencode/plugins/docket/index.ts": "user file",
	}
	env := testEnv(files, "/home/a/.local/bin/docket", "/home/a/.claude/skills/docket", "/home/a/.config/opencode/plugins/docket/index.ts", "/work/project/.docket/ledger.jsonl")
	env.Readlink = func(p string) (string, error) {
		if p == "/home/a/.local/bin/docket" {
			return "/some/other/tool", nil
		}
		if p == "/home/a/.claude/skills/docket" {
			return "/src/docket", nil
		}
		return "", fs.ErrNotExist
	}
	plan, err := BuildPlan(env, Options{Prefix: "/home/a/.local/bin", Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "remove", "/home/a/.local/bin/docket"); ok {
		t.Fatal("removed an unowned command")
	}
	if _, ok := findAction(plan.Actions, "remove", "/home/a/.claude/skills/docket"); !ok {
		t.Fatal("did not remove owned Claude link")
	}
	if _, ok := findAction(plan.Actions, "remove", "/home/a/.config/opencode/plugins/docket/index.ts"); ok {
		t.Fatal("removed unowned OpenCode file")
	}
	for _, a := range plan.Actions {
		if strings.Contains(a.Path, "ledger") {
			t.Fatalf("ledger action: %#v", a)
		}
	}
}

func TestProjectUninstallRemovesOwnedCursorRule(t *testing.T) {
	rule := "/work/project/.cursor/rules/docket.mdc"
	text := "---\nalwaysApply: true\n---\n\nSee docket's skill for when and how to record a decision.\n"
	env := testEnv(map[string]string{rule: text})
	plan, err := BuildPlan(env, Options{Prefix: "/usr/bin", Project: true, Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "remove", rule); !ok {
		t.Fatalf("owned project rule was retained: %#v", plan.Actions)
	}
}

func TestUninstallOwnershipDoesNotRequirePythonDiscovery(t *testing.T) {
	installed := testEnv(nil)
	installed.GOOS, installed.Home, installed.Checkout, installed.Python = "windows", `C:\Users\A`, `C:\src\docket`, `C:\Python\python.exe`
	shim := "@echo off\r\n\"C:\\Python\\python.exe\" \"C:\\src\\docket\\bin\\docket\" %*\r\n"
	plugin := openCodeSource(installed)
	installed.Python = ""
	installed.ReadFile = func(p string) ([]byte, error) {
		switch p {
		case `C:\Tools\docket.cmd`:
			return []byte(shim), nil
		case `C:\Users\A\.config\opencode\plugins\docket\index.ts`:
			return []byte(plugin), nil
		}
		return nil, fs.ErrNotExist
	}
	plan, err := BuildPlan(installed, Options{Prefix: `C:\Tools`, Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "remove", `C:\Tools\docket.cmd`); !ok {
		t.Fatal("owned shim was not recognized")
	}
	if _, ok := findAction(plan.Actions, "remove", `C:\Users\A\.config\opencode\plugins\docket\index.ts`); !ok {
		t.Fatal("owned plugin was not recognized")
	}
}

func TestWindowsPathRemovalRequiresInstallerReceipt(t *testing.T) {
	env := testEnv(nil)
	env.GOOS, env.Home, env.Checkout, env.Path = "windows", `C:\Users\A`, `C:\src\docket`, []string{`C:\Tools`}
	without, err := BuildPlan(env, Options{Prefix: `C:\Tools`, Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(without.Actions, "path-remove", `C:\Tools`); ok {
		t.Fatal("removed PATH entry without ownership receipt")
	}
	receipt := "{\n  \"checkout\": \"C:\\\\src\\\\docket\",\n  \"directory\": \"C:\\\\Tools\"\n}\n"
	env.ReadFile = func(p string) ([]byte, error) {
		if p == `C:\Tools\.docket-path.json` {
			return []byte(receipt), nil
		}
		return nil, fs.ErrNotExist
	}
	with, err := BuildPlan(env, Options{Prefix: `C:\Tools`, Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(with.Actions, "path-remove", `C:\Tools`); !ok {
		t.Fatal("matching receipt did not authorize PATH removal")
	}
	if _, ok := findAction(with.Actions, "remove", `C:\Tools\.docket-path.json`); !ok {
		t.Fatal("receipt was not cleaned up")
	}
}

func TestShellPathRemovalRequiresAdjacentOwnershipMarker(t *testing.T) {
	line := "export PATH='/home/a/.local/bin':\"$PATH\""
	env := testEnv(map[string]string{"/home/a/.bashrc": line + "\n# added by the docket installer\nkeep\n"})
	plan, err := BuildPlan(env, Options{Prefix: "/home/a/.local/bin", Uninstall: true})
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := findAction(plan.Actions, "write", "/home/a/.bashrc"); ok {
		t.Fatal("removed an unpaired user PATH line")
	}
}

func TestShellHelpersQuoteSpacesAndComparePathEntries(t *testing.T) {
	if got := ShellRC(Environment{Home: "/home/a", Shell: "/bin/fish"}); got != "/home/a/.config/fish/config.fish" {
		t.Fatal(got)
	}
	if got := RCLine("/bin/bash", "/home/a/My Bin"); got != "export PATH='/home/a/My Bin':\"$PATH\"" {
		t.Fatal(got)
	}
	if !PathContains([]string{"/x", "/home/a/My Bin/"}, "/home/a/My Bin", "linux") {
		t.Fatal("path entry not matched")
	}
	if PathContains([]string{"/home/a/My Binx"}, "/home/a/My Bin", "linux") {
		t.Fatal("substring matched")
	}
	if !PathContains([]string{`c:\TOOLS\`}, `C:\Tools`, "windows") {
		t.Fatal("Windows comparison should fold case")
	}
}

func TestUpdateRefreshesAClaudePluginInstall(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.claude/plugins/installed_plugins.json":  `{"plugins":{"docket@NovusEdge":[{"version":"0.8.0"}]}}`,
		"/home/a/.claude/plugins/known_marketplaces.json": `{"NovusEdge":{"source":{"source":"github","repo":"NovusEdge/docket"}}}`,
	})
	env.Path = []string{"/usr/bin"}
	env.Exists = func(p string) bool { return p == "/usr/bin/claude" }
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	got := commandArgs(plan)
	want := [][]string{
		{"claude", "plugin", "marketplace", "update", "NovusEdge"},
		{"claude", "plugin", "update", "docket@NovusEdge", "-y"},
	}
	if len(got) != len(want) {
		t.Fatalf("actions = %#v", got)
	}
	for i := range want {
		if strings.Join(got[i], " ") != strings.Join(want[i], " ") {
			t.Fatalf("action %d = %v, want %v", i, got[i], want[i])
		}
	}
}

func TestUpdateRefreshesEveryClaudeMarketplaceInOrder(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.claude/plugins/installed_plugins.json":  `{"plugins":{"docket@NovusEdge":[{"version":"0.8.0"}],"docket@dev":[{"version":"0.9.0"}],"docket@":[{"version":"0.1.0"}]}}`,
		"/home/a/.claude/plugins/known_marketplaces.json": `{"NovusEdge":{"source":{"source":"github","repo":"NovusEdge/docket"}}}`,
	})
	env.Path = []string{"/usr/bin"}
	env.Exists = func(p string) bool { return p == "/usr/bin/claude" }
	// Map iteration is randomized, so the same input must plan the same way
	// every run. A degenerate "docket@" key names no marketplace and is dropped.
	for i := 0; i < 20; i++ {
		plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
		if err != nil {
			t.Fatalf("BuildPlan: %v", err)
		}
		want := []string{
			"claude plugin marketplace update NovusEdge",
			"claude plugin update docket@NovusEdge -y",
			"claude plugin update docket@dev -y",
		}
		got := commandArgs(plan)
		if len(got) != len(want) {
			t.Fatalf("actions = %#v", got)
		}
		for j := range want {
			if strings.Join(got[j], " ") != want[j] {
				t.Fatalf("action %d = %v, want %q", j, got[j], want[j])
			}
		}
	}
}

func TestUpdateGroupsEachPluginRefreshOnItsOwn(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.claude/plugins/installed_plugins.json":  `{"plugins":{"docket@NovusEdge":[{"version":"0.8.0"}],"docket@private":[{"version":"0.8.0"}]}}`,
		"/home/a/.claude/plugins/known_marketplaces.json": `{"NovusEdge":{"source":{"source":"github"}},"private":{"source":{"source":"github"}}}`,
		"/home/a/.local/bin/.docket-codex.json":           codexReceipt(testEnv(nil)),
		"/src/docket/.agents/plugins/marketplace.json":    `{"name":"NovusEdge"}`,
	}, "/home/a/.local/bin/.docket-codex.json", "/usr/bin/codex", "/usr/bin/claude")
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	groups := map[string]string{}
	for _, action := range plan.Actions {
		if action.Kind == "command" && action.Label != "construct" {
			groups[strings.Join(action.Args, " ")] = action.Group
		}
	}
	want := map[string]string{
		"claude plugin marketplace update NovusEdge": "claude-code:NovusEdge",
		"claude plugin update docket@NovusEdge -y":   "claude-code:NovusEdge",
		"claude plugin marketplace update private":   "claude-code:private",
		"claude plugin update docket@private -y":     "claude-code:private",
		"codex plugin remove docket@NovusEdge":       "codex:NovusEdge",
		"codex plugin add docket@NovusEdge":          "codex:NovusEdge",
	}
	if len(groups) != len(want) {
		t.Fatalf("commands = %#v", groups)
	}
	for command, group := range want {
		if groups[command] != group {
			t.Fatalf("%q in group %q, want %q", command, groups[command], group)
		}
	}
}

func TestUpdateWritesTheManagedMarker(t *testing.T) {
	env := testEnv(nil)
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	if _, ok := findAction(plan.Actions, "write", "/src/docket/.docket-managed"); !ok {
		t.Fatalf("no marker action in update plan: %#v", plan.Actions)
	}
}

func TestUpdateInSourceModeWritesNoManagedMarker(t *testing.T) {
	env := testEnv(nil)
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin", Checkout: "/src/docket"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	for _, action := range plan.Actions {
		if strings.HasSuffix(action.Path, ".docket-managed") {
			t.Fatalf("source-mode update wrote a managed marker: %#v", action)
		}
	}
}

func TestUpdateReinstallsTheCodexPlugin(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.local/bin/.docket-codex.json":        codexReceipt(testEnv(nil)),
		"/src/docket/.agents/plugins/marketplace.json": `{"name":"NovusEdge"}`,
	}, "/home/a/.local/bin/.docket-codex.json", "/usr/bin/codex")
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	got := commandArgs(plan)
	if len(got) != 2 ||
		strings.Join(got[0], " ") != "codex plugin remove docket@NovusEdge" ||
		strings.Join(got[1], " ") != "codex plugin add docket@NovusEdge" {
		t.Fatalf("actions = %#v", got)
	}
}

func TestUpdateReinstallsTheCodexPluginUnderItsOwnMarketplaceName(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.local/bin/.docket-codex.json":                `{"checkout":"/opt/local-personal"}`,
		"/opt/local-personal/.agents/plugins/marketplace.json": `{"name":"local-personal"}`,
	}, "/home/a/.local/bin/.docket-codex.json", "/usr/bin/codex")
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	got := commandArgs(plan)
	if len(got) != 2 ||
		strings.Join(got[0], " ") != "codex plugin remove docket@local-personal" ||
		strings.Join(got[1], " ") != "codex plugin add docket@local-personal" {
		t.Fatalf("actions = %#v", got)
	}
}

func TestOpenCodePluginLandsWhereTheLoaderGlobLooks(t *testing.T) {
	env := testEnv(nil)
	plan, err := BuildPlan(env, Options{Harness: []string{"opencode"}, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	// The loader globs {plugin,plugins}/*.{ts,js} with include:"file", so a
	// nested docket/index.ts is never discovered.
	if _, ok := findAction(plan.Actions, "write", "/home/a/.config/opencode/plugins/docket.ts"); !ok {
		t.Fatalf("no write to plugins/docket.ts: %#v", plan.Actions)
	}
	for _, action := range plan.Actions {
		if strings.HasSuffix(action.Path, "/docket/index.ts") && action.Kind == "write" {
			t.Fatalf("still writing the nested path: %#v", action)
		}
	}
}

func TestOpenCodeInstallRemovesTheUndiscoverableNestedPlugin(t *testing.T) {
	nested := "/home/a/.config/opencode/plugins/docket/index.ts"
	env := testEnv(map[string]string{nested: openCodeSource(testEnv(nil))}, nested)
	plan, err := BuildPlan(env, Options{Harness: []string{"opencode"}, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	if _, ok := findAction(plan.Actions, "remove", nested); !ok {
		t.Fatalf("pre-0.11.0 plugin not removed: %#v", plan.Actions)
	}
}

func TestUpdatePrefersTheCodexPluginActuallyInstalled(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.local/bin/.docket-codex.json":        codexReceipt(testEnv(nil)),
		"/src/docket/.agents/plugins/marketplace.json": `{"name":"NovusEdge"}`,
		"/home/a/.codex/config.toml": "[plugins.\"codex-rg-guard@local-personal\"]\nenabled = true\n\n" +
			"[plugins.\"docket@local-personal\"]\nenabled = true\n",
	}, "/home/a/.local/bin/.docket-codex.json", "/usr/bin/codex")
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	got := commandArgs(plan)
	if len(got) != 2 ||
		strings.Join(got[0], " ") != "codex plugin remove docket@local-personal" ||
		strings.Join(got[1], " ") != "codex plugin add docket@local-personal" {
		t.Fatalf("actions = %#v", got)
	}
}

func TestUpdateSkipsMarketplaceUpdateForLocalSource(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.claude/plugins/installed_plugins.json":  `{"plugins":{"docket@local-personal":[{"version":"0.8.0"}]}}`,
		"/home/a/.claude/plugins/known_marketplaces.json": `{"local-personal":{"source":{"source":"local","path":"/opt/local-personal"}}}`,
	})
	env.Path = []string{"/usr/bin"}
	env.Exists = func(p string) bool { return p == "/usr/bin/claude" }
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	got := commandArgs(plan)
	if len(got) != 1 || strings.Join(got[0], " ") != "claude plugin update docket@local-personal -y" {
		t.Fatalf("actions = %#v", got)
	}
}

func TestUpdateLeavesANoRegistrationInstallAlone(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.claude/plugins/installed_plugins.json": `{"plugins":{"other@Someone":[{"version":"1.0.0"}]}}`,
	})
	env.Readlink = func(p string) (string, error) {
		if p == "/home/a/.claude/skills/docket" {
			return "/src/docket", nil
		}
		return "", fs.ErrNotExist
	}
	env.Path = []string{"/usr/bin"}
	env.Exists = func(p string) bool { return p == "/usr/bin/claude" }
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	if got := commandArgs(plan); len(got) != 0 {
		t.Fatalf("non-docket registration produced harness commands: %#v", got)
	}
}

func TestUpdateNotesAnAbsentHarnessCommand(t *testing.T) {
	env := testEnv(map[string]string{
		"/home/a/.claude/plugins/installed_plugins.json":  `{"plugins":{"docket@NovusEdge":[{"version":"0.8.0"}]}}`,
		"/home/a/.claude/plugins/known_marketplaces.json": `{"NovusEdge":{"source":{"source":"github","repo":"NovusEdge/docket"}}}`,
	})
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatalf("BuildPlan: %v", err)
	}
	if got := commandArgs(plan); len(got) != 0 {
		t.Fatalf("harness commands without claude on PATH: %#v", got)
	}
	if len(plan.Notes) != 1 || !strings.Contains(plan.Notes[0], "claude") {
		t.Fatalf("notes = %#v", plan.Notes)
	}
}

func commandArgs(p Plan) [][]string {
	var out [][]string
	for _, action := range p.Actions {
		if action.Kind == "command" {
			out = append(out, action.Args)
		}
	}
	return out
}

func constructArgs(p Plan) []string {
	for _, action := range p.Actions {
		if action.Kind == "command" && action.Label == "construct" {
			return action.Args
		}
	}
	return nil
}

func TestNoConstructProviderPlansNoSDKStep(t *testing.T) {
	env := testEnv(nil)
	env.LookPath = func(string) (string, error) { return "/usr/bin/uv", nil }
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	if args := constructArgs(plan); args != nil {
		t.Fatalf("planned a construct step nobody asked for: %v", args)
	}
}

func TestConstructDelegatesTheSDKInstallToDocket(t *testing.T) {
	// Python owns where the virtualenv goes and which package each provider
	// needs. Go only names the provider.
	env := testEnv(nil)
	env.LookPath = func(string) (string, error) { return "/usr/bin/uv", nil }
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/usr/bin", Construct: "anthropic"})
	if err != nil {
		t.Fatal(err)
	}
	want := "/usr/bin/python3|/src/docket/bin/docket|construct|--install-sdk|anthropic"
	if got := strings.Join(constructArgs(plan), "|"); got != want {
		t.Fatalf("construct args = %q", got)
	}
}

func TestAnUnknownConstructProviderIsRefused(t *testing.T) {
	env := testEnv(nil)
	if _, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/usr/bin", Construct: "grok"}); err == nil {
		t.Fatal("expected an error naming the real providers")
	}
}

func TestAMissingUVIsANoteRatherThanAFailedInstall(t *testing.T) {
	// Construct is optional, and the command prints the same advice itself.
	env := testEnv(nil)
	env.LookPath = func(string) (string, error) { return "", fs.ErrNotExist }
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/usr/bin", Construct: "openai"})
	if err != nil {
		t.Fatal(err)
	}
	if args := constructArgs(plan); args != nil {
		t.Fatalf("planned an install without uv: %v", args)
	}
	if len(plan.Notes) == 0 || !strings.Contains(strings.Join(plan.Notes, " "), "uv") {
		t.Fatalf("notes = %v", plan.Notes)
	}
}

func TestTheChosenProviderIsRecordedInTheMarker(t *testing.T) {
	env := testEnv(nil)
	env.LookPath = func(string) (string, error) { return "/usr/bin/uv", nil }
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/usr/bin", Construct: "gemini"})
	if err != nil {
		t.Fatal(err)
	}
	marker, ok := findAction(plan.Actions, "write", "/src/docket/.docket-managed")
	if !ok {
		t.Fatalf("actions = %#v", plan.Actions)
	}
	if !strings.Contains(marker.Text, `"construct": "gemini"`) {
		t.Fatalf("marker = %q", marker.Text)
	}
}

func TestUpdateRefreshesTheRecordedConstructSDK(t *testing.T) {
	// --update takes no provider argument, so a stale SDK would survive every
	// release unless the marker carries the choice forward.
	env := testEnv(map[string]string{
		"/src/docket/.docket-managed": `{"prefix":"/home/a/.local/bin","construct":"anthropic"}`,
	})
	env.LookPath = func(string) (string, error) { return "/usr/bin/uv", nil }
	plan, err := BuildPlan(env, Options{Update: true, Prefix: "/home/a/.local/bin"})
	if err != nil {
		t.Fatal(err)
	}
	want := "/usr/bin/python3|/src/docket/bin/docket|construct|--install-sdk|anthropic"
	if got := strings.Join(constructArgs(plan), "|"); got != want {
		t.Fatalf("construct args = %q", got)
	}
}

func TestAReinstallKeepsTheRecordedProvider(t *testing.T) {
	env := testEnv(map[string]string{
		"/src/docket/.docket-managed": `{"prefix":"/usr/bin","construct":"openrouter"}`,
	})
	env.LookPath = func(string) (string, error) { return "/usr/bin/uv", nil }
	plan, err := BuildPlan(env, Options{Harness: []string{}, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	if got := strings.Join(constructArgs(plan), "|"); !strings.HasSuffix(got, "openrouter") {
		t.Fatalf("construct args = %q", got)
	}
}

func TestUninstallRemovesTheConstructSDK(t *testing.T) {
	env := testEnv(map[string]string{
		"/src/docket/.docket-managed": `{"prefix":"/usr/bin","construct":"openai"}`,
	})
	plan, err := BuildPlan(env, Options{Uninstall: true, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	want := "/usr/bin/python3|/src/docket/bin/docket|construct|--remove-sdk"
	if got := strings.Join(constructArgs(plan), "|"); got != want {
		t.Fatalf("construct args = %q", got)
	}
}

func TestUninstallWithoutPythonSaysHowToRemoveTheSDK(t *testing.T) {
	// Uninstall must work on a machine whose Python has gone since install.
	env := testEnv(map[string]string{
		"/src/docket/.docket-managed": `{"prefix":"/usr/bin","construct":"openai"}`,
	})
	env.Python = ""
	plan, err := BuildPlan(env, Options{Uninstall: true, Prefix: "/usr/bin"})
	if err != nil {
		t.Fatal(err)
	}
	if args := constructArgs(plan); args != nil {
		t.Fatalf("planned a command with no interpreter: %v", args)
	}
	if !strings.Contains(strings.Join(plan.Notes, " "), "--remove-sdk") {
		t.Fatalf("notes = %v", plan.Notes)
	}
}
