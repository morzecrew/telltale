// Command telltale judges requirements against the log traces of scenarios.
//
//	telltale verify [--json] [scenario...]   run, check requirements, diff traces
//	telltale accept [scenario...]            run and write traces as baselines
//
// Exit: 0 all checks pass and nothing drifted, 1 a check failed, 2 only trace
// drift, 3 could not run.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"slices"

	"github.com/morzecrew/telltale/internal/adapters/jsonl"
	"github.com/morzecrew/telltale/internal/adapters/shell"
	"github.com/morzecrew/telltale/internal/adapters/workspace"
	"github.com/morzecrew/telltale/internal/core"
)

const usage = `usage:
  telltale verify [--json] [scenario...]   run scenarios, check requirements, diff traces
  telltale accept [scenario...]            run scenarios and write their traces as baselines

exit: 0 pass, 1 a check failed, 2 only trace drift, 3 could not run`

const exitError = 3

func main() {
	root, err := os.Getwd()
	if err != nil {
		fmt.Fprintln(os.Stderr, "telltale:", err)
		os.Exit(exitError)
	}
	os.Exit(run(context.Background(), root, os.Args[1:], os.Stdout, os.Stderr))
}

func run(ctx context.Context, root string, args []string, stdout, stderr io.Writer) int {
	if len(args) == 0 || (args[0] != "verify" && args[0] != "accept") {
		fmt.Fprintln(stderr, usage)
		return exitError
	}
	verb, rest := args[0], args[1:]
	asJSON := slices.Contains(rest, "--json")
	rest = slices.DeleteFunc(rest, func(a string) bool { return a == "--json" })
	for _, a := range rest {
		if len(a) > 0 && a[0] == '-' {
			fmt.Fprintf(stderr, "telltale: unknown flag %s\n%s\n", a, usage)
			return exitError
		}
	}
	if _, err := os.Stat(filepath.Join(root, workspace.Dir)); errors.Is(err, os.ErrNotExist) {
		fmt.Fprintf(stderr, "telltale: no %s/ in %s\n", workspace.Dir, root)
		return exitError
	}

	rep, err := core.Verify(ctx, core.Deps{
		Workspace: workspace.FS{Root: root},
		Runner:    shell.Runner{Root: root},
		Decoder:   jsonl.Decoder{},
	}, core.Options{Accept: verb == "accept", Only: rest})
	if err != nil {
		fmt.Fprintln(stderr, "telltale:", err)
		return exitError
	}

	if asJSON {
		enc := json.NewEncoder(stdout)
		enc.SetIndent("", "  ")
		if err := enc.Encode(struct {
			core.Report
			Exit int `json:"exit"`
		}{rep, rep.ExitCode()}); err != nil {
			fmt.Fprintln(stderr, "telltale:", err)
			return exitError
		}
	} else {
		render(stdout, rep)
	}
	return rep.ExitCode()
}
