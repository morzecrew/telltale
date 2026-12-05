package main

import (
	"encoding/json"
	"fmt"
	"io"

	"github.com/morzecrew/telltale/internal/adapters/gitstate"
	"github.com/morzecrew/telltale/internal/adapters/workspace"
	"github.com/morzecrew/telltale/internal/harness/claudecode"
)

// claudeHook answers one Claude Code hook event. It always exits 0: a
// decision travels in the JSON, and an error becomes a message to the user
// rather than a hook failure on every tool call.
func claudeHook(cwd, event string, stdin io.Reader, stdout, stderr io.Writer) int {
	raw, err := io.ReadAll(stdin)
	if err != nil {
		fmt.Fprintln(stderr, "telltale:", err)
		return 0
	}
	var out any
	switch event {
	case "stop":
		out = claudeStop(cwd, raw)
	case "guard":
		if g := claudeGuard(cwd, raw); g != nil {
			out = g
		}
	case "subagent-stop":
		claudeSubagentStop(cwd, raw)
	default:
		fmt.Fprintln(stderr, usage)
		return exitError
	}
	if out != nil {
		if err := json.NewEncoder(stdout).Encode(out); err != nil {
			fmt.Fprintln(stderr, "telltale:", err)
		}
	}
	return 0
}

func claudeStop(cwd string, raw []byte) claudecode.StopOutput {
	failed := func(err error) claudecode.StopOutput {
		return claudecode.StopOutput{SystemMessage: "telltale: the stop hook could not judge this tree: " + err.Error()}
	}
	var in claudecode.StopInput
	if err := json.Unmarshal(raw, &in); err != nil {
		return failed(err)
	}
	if in.Cwd != "" {
		cwd = in.Cwd
	}
	root, git, inGit := locate(cwd)
	if !inGit {
		return claudecode.StopOutput{}
	}
	repo, err := claudeRepo(root, git)
	if err != nil {
		return failed(err)
	}
	if !repo.Pinned {
		return claudecode.StopOutput{} // nothing pinned: write no state either
	}
	var s claudecode.Session
	if _, err := git.LoadSession(in.SessionID, &s); err != nil {
		return failed(err)
	}
	out, s := claudecode.Stop(repo, s, in.StopHookActive)
	if err := git.SaveSession(in.SessionID, s); err != nil {
		return failed(err)
	}
	return out
}

func claudeRepo(root string, git gitstate.Git) (claudecode.Repo, error) {
	var repo claudecode.Repo
	pin, pinned, err := git.Pin()
	if err != nil || !pinned {
		return repo, err
	}
	digests, err := workspace.FS{Root: root}.Digests()
	if err != nil {
		return repo, err
	}
	tree, err := git.Tree()
	if err != nil {
		return repo, err
	}
	rec, ran, err := git.Record(tree)
	if err != nil {
		return repo, err
	}
	return claudecode.Repo{Pinned: true, Tampered: pin.Changed(digests), Tree: tree, Record: rec, Ran: ran}, nil
}

// claudeGuard fails open: a call it cannot judge goes ahead, and the Stop
// hook's pin check catches whatever reached .telltale/ anyway.
//
// shortcut: paths are compared as given, so a path into .telltale/ through a
// symlink passes here; the Stop hook catches the change it makes.
func claudeGuard(cwd string, raw []byte) *claudecode.GuardOutput {
	var in claudecode.ToolInput
	if err := json.Unmarshal(raw, &in); err != nil {
		return nil
	}
	if in.Cwd == "" {
		in.Cwd = cwd
	}
	root, git, inGit := locate(in.Cwd)
	if !inGit {
		return claudecode.Guard(in, root, "", false)
	}
	dir, _ := git.Dir()
	_, pinned, _ := git.Pin()
	return claudecode.Guard(in, root, dir, pinned)
}

func claudeSubagentStop(cwd string, raw []byte) {
	var in claudecode.SubagentStopInput
	if json.Unmarshal(raw, &in) != nil {
		return
	}
	if in.Cwd != "" {
		cwd = in.Cwd
	}
	_, git, inGit := locate(cwd)
	if !inGit {
		return
	}
	if _, pinned, err := git.Pin(); err != nil || !pinned {
		return
	}
	var s claudecode.Session
	if _, err := git.LoadSession(in.SessionID, &s); err != nil {
		return
	}
	_ = git.SaveSession(in.SessionID, claudecode.SubagentStop(in, s))
}
