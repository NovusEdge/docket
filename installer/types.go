package main

import "context"

type Options struct {
	Dir, Prefix, Checkout, Construct               string
	Harness                                        []string // nil selects detected defaults; empty means explicitly none.
	Project, Yes, NoTTY, Uninstall, DryRun, Update bool
	Version                                        bool
}

type Environment struct {
	Home, Cwd, GOOS, Shell, Python, Checkout, DefaultDir, DefaultPrefix string
	Path                                                                []string
	LookPath                                                            func(string) (string, error)
	ReadFile                                                            func(string) ([]byte, error)
	Readlink                                                            func(string) (string, error)
	Exists                                                              func(string) bool
	CodexInstalled                                                      func() (bool, error)
	Getenv                                                              func(string) string
}

type Harness struct {
	Name     string
	Detected bool
	Detail   string
}

// Every persistent operation appears in the reviewed plan, including commands.
type Action struct {
	Kind                      string // write, link, remove, remove-tree, command, path-add, path-remove, checkout, checkout-update, viewer
	Path, Source, Text, Label string
	Args                      []string
	// Append makes a "write" add Text to the end of Path at apply time instead
	// of replacing the file, and do nothing if Text's last line is already there.
	Append bool
	// Group marks actions that nothing outside the group depends on, such as
	// one harness's plugin from one marketplace. A failure skips the rest of
	// its group and the plan carries on. An ungrouped failure stops the plan,
	// because later actions may need what it was doing.
	Group string
}

type Plan struct {
	Actions []Action
	Notes   []string
}

type Progress struct {
	Index  int
	Action Action
	Err    error
}

type Executor func(context.Context, Plan, func(Progress)) error
