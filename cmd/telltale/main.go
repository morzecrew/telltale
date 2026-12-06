// Command telltale judges requirements against the log traces of scenarios.
//
//	telltale verify [--json] [scenario...]   run, check requirements, diff traces
//	telltale accept [scenario...]            run and write traces as baselines
//	telltale lock | unlock | status          pin .telltale/ on this branch
//	telltale hook claude-code EVENT          Claude Code hook handlers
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
	"strings"

	"github.com/morzecrew/telltale/internal/adapters/gitstate"
	"github.com/morzecrew/telltale/internal/adapters/jsonl"
	"github.com/morzecrew/telltale/internal/adapters/shell"
	"github.com/morzecrew/telltale/internal/adapters/workspace"
	"github.com/morzecrew/telltale/internal/core"
)

const usage = `usage:
  telltale verify [--json] [scenario...]   run scenarios, check requirements, diff traces
  telltale accept [scenario...]            run scenarios and write their traces as baselines
  telltale lock                            pin .telltale/ on this branch: from now on only you change it
  telltale unlock                          remove this branch's pin
  telltale status                          show the pin and the last verify run on this tree
  telltale hook claude-code stop|guard|subagent-stop
                                           Claude Code hook handlers: JSON on stdin and stdout

exit: 0 pass, 1 a check failed, 2 only trace drift, 3 could not run`

const exitError = 3

func main() {
	cwd, err := os.Getwd()
	if err != nil {
		fmt.Fprintln(os.Stderr, "telltale:", err)
		os.Exit(exitError)
	}
	os.Exit(run(context.Background(), cwd, os.Args[1:], os.Stdin, os.Stdout, os.Stderr))
}

func run(ctx context.Context, cwd string, args []string, stdin io.Reader, stdout, stderr io.Writer) int {
	if len(args) == 0 {
		fmt.Fprintln(stderr, usage)
		return exitError
	}
	switch args[0] {
	case "verify", "accept":
		return verify(ctx, cwd, args[0], args[1:], stdout, stderr)
	case "lock", "unlock", "status":
		if len(args) > 1 {
			break
		}
		return pinVerb(cwd, args[0], stdout, stderr)
	case "hook":
		if len(args) == 3 && args[1] == "claude-code" {
			return claudeHook(cwd, args[2], stdin, stdout, stderr)
		}
	}
	fmt.Fprintln(stderr, usage)
	return exitError
}

// locate finds the repository root: the git top level when cwd is in a git
// repository, else cwd itself, with no state to keep.
func locate(cwd string) (string, gitstate.Git, bool) {
	top, err := gitstate.TopLevel(cwd)
	if err != nil {
		return cwd, gitstate.Git{}, false
	}
	return top, gitstate.Git{
		Root:      top,
		Cache:     filepath.Join(top, workspace.Dir, workspace.Cache),
		PinDir:    os.Getenv("TELLTALE_PIN_DIR"),
		Detached:  os.Getenv("TELLTALE_BRANCH"),
		Workspace: workspace.Dir,
		BaseRef:   os.Getenv("TELLTALE_BASE"),
	}, true
}

func verify(ctx context.Context, cwd, verb string, rest []string, stdout, stderr io.Writer) int {
	asJSON := slices.Contains(rest, "--json")
	rest = slices.DeleteFunc(rest, func(a string) bool { return a == "--json" })
	for _, a := range rest {
		if len(a) > 0 && a[0] == '-' {
			fmt.Fprintf(stderr, "telltale: unknown flag %s\n%s\n", a, usage)
			return exitError
		}
	}
	root, git, inGit := locate(cwd)
	if _, err := os.Stat(filepath.Join(root, workspace.Dir)); errors.Is(err, os.ErrNotExist) {
		fmt.Fprintf(stderr, "telltale: no %s/ in %s\n", workspace.Dir, root)
		return exitError
	}

	deps := core.Deps{
		Workspace: workspace.FS{Root: root},
		Runner:    shell.Runner{Root: root},
		Decoder:   jsonl.Decoder{},
	}
	if inGit {
		deps.State = git
	}
	rep, err := core.Verify(ctx, deps, core.Options{Accept: verb == "accept", Only: rest})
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

// pinVerb runs lock, unlock or status: the person's view of the pin.
func pinVerb(cwd, verb string, stdout, stderr io.Writer) int {
	fail := func(err error) int {
		fmt.Fprintln(stderr, "telltale:", err)
		return exitError
	}
	root, git, inGit := locate(cwd)
	if !inGit {
		return fail(errors.New("pinning needs a git repository"))
	}
	branch, err := git.Branch()
	if err != nil {
		return fail(err)
	}
	ws := workspace.FS{Root: root}

	switch verb {
	case "lock":
		// A pin over intent that does not parse would protect nothing.
		reqs, err := ws.Requirements()
		if err != nil {
			return fail(err)
		}
		cites, err := core.CiteDigests(ws, reqs)
		if err != nil {
			return fail(err)
		}
		if _, err := ws.Ignore(); err != nil {
			return fail(err)
		}
		digests, err := ws.Digests()
		if err != nil {
			return fail(err)
		}
		if len(digests) == 0 {
			return fail(fmt.Errorf("nothing to pin: %s/ is empty or missing", workspace.Dir))
		}
		if err := git.SavePin(core.Pin{Branch: branch, Files: digests, Cites: cites}); err != nil {
			return fail(err)
		}
		fmt.Fprintf(stdout, "telltale: pinned %d files of %s/ on %s\n", len(digests), workspace.Dir, branch)
	case "unlock":
		if err := git.RemovePin(); err != nil {
			return fail(err)
		}
		fmt.Fprintf(stdout, "telltale: %s is not pinned\n", branch)
	case "status":
		a, ok, err := core.Approved(git)
		if err != nil {
			return fail(err)
		}
		switch {
		case !ok:
			fmt.Fprintf(stdout, "%s: not pinned\n", branch)
		case a.By == core.ApprovedByPin:
			fmt.Fprintf(stdout, "%s: pinned, %d files\n", branch, len(a.Files))
		default:
			fmt.Fprintf(stdout, "%s: not pinned; %d files approved on the base %.12s\n", branch, len(a.Files), a.Ref)
		}
		if ok {
			digests, err := ws.Digests()
			if err != nil {
				return fail(err)
			}
			if changed := a.Changed(digests); len(changed) > 0 {
				fmt.Fprintf(stdout, "changed since approved: %s\n", strings.Join(changed, ", "))
			}
			if drafts := a.Drafts(digests); len(drafts) > 0 {
				fmt.Fprintf(stdout, "drafts, not approved: %s\n", strings.Join(drafts, ", "))
			}
		}
		tree, err := git.Tree()
		if err != nil {
			return fail(err)
		}
		switch rec, ok, err := git.Record(tree); {
		case err != nil:
			return fail(err)
		case !ok:
			fmt.Fprintln(stdout, "no verify run on this tree")
		default:
			fmt.Fprintf(stdout, "last verify on this tree: exit %d, %d/%d checks pass\n", rec.Exit, rec.Checks-rec.Failed, rec.Checks)
		}
	}
	return 0
}
