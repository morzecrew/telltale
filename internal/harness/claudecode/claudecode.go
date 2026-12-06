// Package claudecode is telltale's Claude Code adapter: the decisions behind
// its Stop, PreToolUse and SubagentStop hooks, and the JSON they speak.
//
// Hooks run outside Claude Code's sandbox with the user's full access, so no
// hook here runs a scenario. The session runs `telltale verify` through its
// own Bash tool, under its sandbox and permissions; verify leaves a record
// keyed by the working tree, and the Stop hook only reads that record.
package claudecode

import (
	"fmt"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/morzecrew/telltale/internal/core"
)

// MaxBlocks is how many times in a row the Stop hook refuses before it lets
// the session stop with a warning to the user instead. Claude Code has its
// own cap; this one is lower, because a session that cannot make a check
// pass in three tries needs the person, not a fourth try.
const MaxBlocks = 3

// CriticAgents are the agent types SubagentStop reports for the critic.
var CriticAgents = []string{"telltale:critic", "critic"}

// StopInput is the part of the Stop hook's stdin this adapter reads.
type StopInput struct {
	SessionID      string `json:"session_id"`
	Cwd            string `json:"cwd"`
	StopHookActive bool   `json:"stop_hook_active"`
}

// ToolInput is the part of the PreToolUse hook's stdin this adapter reads.
type ToolInput struct {
	SessionID string `json:"session_id"`
	Cwd       string `json:"cwd"`
	ToolName  string `json:"tool_name"`
	ToolInput struct {
		FilePath     string `json:"file_path"`
		NotebookPath string `json:"notebook_path"`
		Command      string `json:"command"`
	} `json:"tool_input"`
}

// SubagentStopInput is the part of the SubagentStop hook's stdin read here.
type SubagentStopInput struct {
	SessionID string `json:"session_id"`
	Cwd       string `json:"cwd"`
	AgentType string `json:"agent_type"`
}

// Session is what the hooks remember about one session.
type Session struct {
	Blocks      int    `json:"blocks"`                 // consecutive Stop refusals
	BlockedTree string `json:"blocked_tree,omitempty"` // the working tree the last refusal saw
	CriticAsked bool   `json:"critic_asked"`           // the Stop hook asked for the critic once
	CriticRan   bool   `json:"critic_ran"`             // the critic subagent finished in this session
	// CriticWaited: the Stop hook sent the session back once more because
	// the critic it asked for had not reported, as when it ran in the
	// background and the session stopped before its verdict.
	CriticWaited bool `json:"critic_waited,omitempty"`
}

// StopOutput is the Stop hook's JSON. An empty one means: stop, say nothing.
type StopOutput struct {
	Decision      string `json:"decision,omitempty"`
	Reason        string `json:"reason,omitempty"`
	SystemMessage string `json:"systemMessage,omitempty"`
}

// Repo is what the Stop hook knows about the repository when it decides.
type Repo struct {
	Approved string   // core.ApprovedByPin or core.ApprovedByBase; empty when nothing is enforced
	Tampered []string // approved files that differ now
	Drafts   []string // new requirement and scenario files nobody approved yet
	Tree     string
	Record   core.RunRecord
	Ran      bool // a verify run is recorded for Tree
}

// Stop decides whether the session may stop. continuing is the hook input's
// stop_hook_active: false starts a fresh count of refusals. A session that
// stops again on the tree it was sent back on changed nothing, so a second
// refusal would only repeat the first: it stops, and the user is told. It
// returns the hook's output and the session state to keep.
func Stop(repo Repo, s Session, continuing bool) (StopOutput, Session) {
	if !continuing {
		s.Blocks, s.BlockedTree = 0, ""
	}
	if repo.Approved == "" {
		return StopOutput{}, s
	}

	var reason string
	switch {
	case len(repo.Tampered) > 0:
		reason = "telltale: approved files changed: " + strings.Join(repo.Tampered, ", ") + ". " +
			"Only the user changes approved requirements, scenarios and baselines. Restore these files from git; " +
			"if the user changed them, they run `telltale lock`."
	case !repo.Ran:
		reason = "telltale: the working tree changed since `telltale verify` last ran on it. " +
			"Run `telltale verify` and make every check pass before you finish. " +
			"If it cannot run, tell the user why instead of retrying."
	case repo.Record.Exit == 1 && !onlyDraftsFail(repo.Record):
		reason = "telltale: `telltale verify` fails on this tree:\n" + repo.Record.Summary + "\n\n" +
			"Fix the code, not the approved files. If an approved requirement or scenario is wrong, stop and ask " +
			"the user: only they change it."
	}
	if reason != "" {
		switch {
		case s.Blocks >= MaxBlocks:
			s.Blocks, s.BlockedTree = 0, ""
			return StopOutput{SystemMessage: fmt.Sprintf(
				"telltale: the session stopped after %d reminders with checks still not passing on this tree. Run `telltale verify` to see what fails.",
				MaxBlocks)}, s
		case s.Blocks > 0 && repo.Tree == s.BlockedTree:
			s.Blocks, s.BlockedTree = 0, ""
			return StopOutput{SystemMessage: "telltale: the session stopped again without changing the working tree, " +
				"with checks still not passing. Run `telltale verify` to see what fails. If an approved requirement or " +
				"scenario is wrong, correct it and run `telltale lock`; on a pinned branch, `telltale unlock` first " +
				"lets the session correct it."}, s
		}
		s.Blocks++
		s.BlockedTree = repo.Tree
		return StopOutput{Decision: "block", Reason: reason}, s
	}

	s.Blocks, s.BlockedTree = 0, ""
	if repo.Record.Exit == 1 {
		// Only drafts fail (onlyDraftsFail): requirements written for this
		// change, waiting for the user to approve them before the code exists.
		return StopOutput{SystemMessage: fmt.Sprintf("telltale: every approved check passes; %d checks of draft "+
			"requirements fail (%s). Review the drafts and run `telltale lock` to approve them.",
			repo.Record.DraftFailed, strings.Join(repo.Drafts, ", "))}, s
	}
	switch {
	case !s.CriticAsked && !s.CriticRan:
		s.CriticAsked = true
		return StopOutput{Decision: "block", Reason: "telltale: every check passes. Before you finish, run the " +
			"`telltale:critic` subagent on this change (Agent tool, subagent_type `telltale:critic`) and wait for its " +
			"verdict. Fix what it reports at blocker or major, and run `telltale verify` again."}, s
	case !s.CriticRan && !s.CriticWaited:
		s.CriticWaited = true
		return StopOutput{Decision: "block", Reason: "telltale: the critic has not reported on this change. If it is " +
			"still running, wait for its verdict; if it never ran, run it now. Fix what it reports at blocker or " +
			"major, and run `telltale verify` again."}, s
	}
	msg := fmt.Sprintf("telltale: %d/%d checks pass.", repo.Record.Checks-repo.Record.Failed, repo.Record.Checks)
	if repo.Record.Exit == 2 {
		msg = fmt.Sprintf("telltale: every check passes, but traces drifted in %s. Review the drift and run `telltale accept` if it is intended.",
			strings.Join(repo.Record.Drifted, ", "))
	}
	if !s.CriticRan {
		msg += " The critic did not report."
	}
	if len(repo.Record.Stale) > 0 {
		msg += " Their cited decisions no longer match what was approved for " + strings.Join(repo.Record.Stale, "; ") +
			": check those requirements still hold."
	}
	return StopOutput{SystemMessage: msg}, s
}

// onlyDraftsFail: every failing check belongs to a draft requirement, and no
// approved file changed.
func onlyDraftsFail(r core.RunRecord) bool {
	return r.DraftFailed > 0 && r.Failed == r.DraftFailed && len(r.Tampered) == 0
}

// GuardOutput is the PreToolUse hook's JSON. A nil one means: no opinion.
type GuardOutput struct {
	HookSpecificOutput struct {
		HookEventName            string `json:"hookEventName"`
		PermissionDecision       string `json:"permissionDecision"`
		PermissionDecisionReason string `json:"permissionDecisionReason"`
	} `json:"hookSpecificOutput"`
}

func deny(reason string) *GuardOutput {
	out := &GuardOutput{}
	out.HookSpecificOutput.HookEventName = "PreToolUse"
	out.HookSpecificOutput.PermissionDecision = "deny"
	out.HookSpecificOutput.PermissionDecisionReason = reason
	return out
}

// personsVerbs are the commands that approve requirements and baselines.
var personsVerbs = regexp.MustCompile(`\btelltale\s+(lock|unlock|accept)\b`)

var editTools = map[string]bool{"Edit": true, "Write": true, "MultiEdit": true, "NotebookEdit": true}

// Guard decides on one tool call. root is the repository's top level, stateDir
// the directory telltale keeps its uncommitted state in.
//
// protects reports whether a path relative to the workspace is approved; nil
// means nothing is.
func Guard(in ToolInput, root, stateDir string, protects func(rel string) bool) *GuardOutput {
	if in.ToolName == "Bash" {
		if m := personsVerbs.FindStringSubmatch(in.ToolInput.Command); m != nil {
			return deny(fmt.Sprintf("telltale: `telltale %s` is the user's to run: it approves requirements or baselines. "+
				"Ask the user to run it in their terminal.", m[1]))
		}
		return nil
	}
	if !editTools[in.ToolName] {
		return nil
	}
	path := in.ToolInput.FilePath
	if path == "" {
		path = in.ToolInput.NotebookPath
	}
	if path == "" {
		return nil
	}
	if !filepath.IsAbs(path) {
		path = filepath.Join(in.Cwd, path)
	}
	path = filepath.Clean(path)
	if stateDir != "" && within(path, stateDir) {
		return deny("telltale: its state under the git directory is not for editing.")
	}
	ws := filepath.Join(root, ".telltale")
	if protects != nil && within(path, ws) {
		rel, _ := filepath.Rel(ws, path)
		if protects(filepath.ToSlash(rel)) {
			return deny("telltale: .telltale/" + filepath.ToSlash(rel) + " is approved. Only the user changes approved " +
				"requirements, scenarios and baselines; a new requirement goes in a new file under .telltale/intent/, " +
				"with its scenarios in new files under .telltale/scenarios/. If an approved one looks wrong, stop and ask them.")
		}
	}
	return nil
}

func within(path, dir string) bool {
	rel, err := filepath.Rel(filepath.Clean(dir), path)
	return err == nil && rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator))
}

// SubagentStop records that the critic ran.
func SubagentStop(in SubagentStopInput, s Session) Session {
	for _, a := range CriticAgents {
		if in.AgentType == a {
			s.CriticRan = true
		}
	}
	return s
}
