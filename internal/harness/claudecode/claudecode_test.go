package claudecode

import (
	"fmt"
	"strings"
	"testing"

	"github.com/morzecrew/telltale/internal/core"
)

func TestStopUnpinnedSaysNothing(t *testing.T) {
	out, s := Stop(Repo{}, Session{Blocks: 2}, false)
	if out != (StopOutput{}) || s.Blocks != 0 {
		t.Fatalf("out %+v session %+v", out, s)
	}
}

func TestStopBlocksWithoutARunOnThisTree(t *testing.T) {
	out, s := Stop(Repo{Approved: core.ApprovedByPin, Tree: "t1"}, Session{}, true)
	if out.Decision != "block" || !strings.Contains(out.Reason, "Run `telltale verify`") || s.Blocks != 1 {
		t.Fatalf("out %+v session %+v", out, s)
	}
}

func TestStopBlocksOnFailureThenGivesUp(t *testing.T) {
	repo := Repo{Approved: core.ApprovedByPin, Ran: true, Record: core.RunRecord{Exit: 1, Summary: "R-2 FAIL expect: x → y"}}
	s := Session{}
	for i := 1; i <= MaxBlocks; i++ {
		var out StopOutput
		repo.Tree = fmt.Sprintf("t%d", i) // the session changed something each time
		out, s = Stop(repo, s, true)
		if out.Decision != "block" || !strings.Contains(out.Reason, "R-2 FAIL expect: x → y") || s.Blocks != i {
			t.Fatalf("try %d: out %+v session %+v", i, out, s)
		}
	}
	repo.Tree = "t-last"
	out, s := Stop(repo, s, true)
	if out.Decision != "" || !strings.Contains(out.SystemMessage, "checks still not passing") || s.Blocks != 0 {
		t.Fatalf("after the cap: out %+v session %+v", out, s)
	}
}

func TestStopLetsAnUnchangedTreeStop(t *testing.T) {
	repo := Repo{Approved: core.ApprovedByPin, Tree: "t1", Ran: true, Record: core.RunRecord{Exit: 1, Summary: "R-1 FAIL expect: x → y"}}
	out, s := Stop(repo, Session{}, true)
	if out.Decision != "block" || s.BlockedTree != "t1" {
		t.Fatalf("first refusal: out %+v session %+v", out, s)
	}
	out, s = Stop(repo, s, true)
	if out.Decision != "" || !strings.Contains(out.SystemMessage, "without changing the working tree") || s.Blocks != 0 || s.BlockedTree != "" {
		t.Fatalf("same tree again: out %+v session %+v", out, s)
	}
	// A fresh prompt starts over, even on the same tree.
	out, s = Stop(repo, Session{Blocks: 1, BlockedTree: "t1"}, false)
	if out.Decision != "block" || s.Blocks != 1 {
		t.Fatalf("fresh prompt: out %+v session %+v", out, s)
	}
}

func TestStopAsksForTheCriticOnceThenReports(t *testing.T) {
	repo := Repo{Approved: core.ApprovedByPin, Tree: "t1", Ran: true, Record: core.RunRecord{Exit: 0, Checks: 9}}
	out, s := Stop(repo, Session{Blocks: 2}, true)
	if out.Decision != "block" || !strings.Contains(out.Reason, "telltale:critic") || !s.CriticAsked || s.Blocks != 0 {
		t.Fatalf("first green: out %+v session %+v", out, s)
	}
	// The session stopped before the critic reported: sent back once more.
	out, s = Stop(repo, s, true)
	if out.Decision != "block" || !strings.Contains(out.Reason, "has not reported") || !s.CriticWaited {
		t.Fatalf("second green, no verdict: out %+v session %+v", out, s)
	}
	out, _ = Stop(repo, s, true)
	if out.Decision != "" || out.SystemMessage != "telltale: 9/9 checks pass. The critic did not report." {
		t.Fatalf("third green, still no verdict: %+v", out)
	}
	s.CriticRan = true
	if out, _ = Stop(repo, s, true); out.SystemMessage != "telltale: 9/9 checks pass." {
		t.Fatalf("critic reported: %+v", out)
	}
	// A critic that already ran is not asked for again.
	out, _ = Stop(repo, Session{CriticRan: true}, true)
	if out.Decision != "" {
		t.Fatalf("critic ran, still blocked: %+v", out)
	}
}

func TestStopReportsDrift(t *testing.T) {
	repo := Repo{Approved: core.ApprovedByPin, Ran: true, Record: core.RunRecord{Exit: 2, Checks: 3, Drifted: []string{"init"}}}
	out, _ := Stop(repo, Session{CriticRan: true}, true)
	if out.Decision != "" || !strings.Contains(out.SystemMessage, "traces drifted in init") {
		t.Fatalf("out %+v", out)
	}
}

func tool(name, path, command string) ToolInput {
	in := ToolInput{Cwd: "/repo/sub", ToolName: name}
	in.ToolInput.FilePath = path
	in.ToolInput.Command = command
	return in
}

func TestGuard(t *testing.T) {
	const root, state = "/repo", "/repo/.git/telltale"
	approved := core.Approval{Files: map[string]string{"intent/0001.md": "a", "traces/a.trace": "b"}}.Protects
	cases := []struct {
		name     string
		in       ToolInput
		approved bool
		deny     bool
	}{
		{"edit approved intent", tool("Write", "/repo/.telltale/intent/0001.md", ""), true, true},
		{"relative path to a baseline", tool("Edit", "../.telltale/traces/a.trace", ""), true, true},
		{"new requirement file", tool("Write", "/repo/.telltale/intent/0002.md", ""), true, false},
		{"new scenario file", tool("Write", "/repo/.telltale/scenarios/new.sh", ""), true, false},
		{"new ignore file", tool("Write", "/repo/.telltale/ignore", ""), true, true},
		{"new baseline", tool("Write", "/repo/.telltale/traces/new.trace", ""), true, true},
		{"edit with nothing approved", tool("Write", "/repo/.telltale/intent/0001.md", ""), false, false},
		{"edit code", tool("Edit", "/repo/main.go", ""), true, false},
		{"lookalike directory", tool("Edit", "/repo/.telltale-notes/x.md", ""), true, false},
		{"edit state", tool("Write", "/repo/.git/telltale/pins/main.json", ""), false, true},
		{"agent accepts", tool("Bash", "", "cd x && telltale accept init"), false, true},
		{"agent locks", tool("Bash", "", "telltale  lock"), false, true},
		{"agent verifies", tool("Bash", "", "telltale verify --json"), true, false},
		{"read tool", tool("Read", "/repo/.telltale/intent/0001.md", ""), true, false},
	}
	for _, tc := range cases {
		protects := approved
		if !tc.approved {
			protects = nil
		}
		out := Guard(tc.in, root, state, protects)
		if (out != nil) != tc.deny {
			t.Errorf("%s: deny=%v, want %v", tc.name, out != nil, tc.deny)
		}
		if out != nil && (out.HookSpecificOutput.PermissionDecision != "deny" || out.HookSpecificOutput.HookEventName != "PreToolUse") {
			t.Errorf("%s: malformed output %+v", tc.name, out)
		}
	}
}

func TestSubagentStopRecordsTheCritic(t *testing.T) {
	if s := SubagentStop(SubagentStopInput{AgentType: "telltale:critic"}, Session{}); !s.CriticRan {
		t.Fatal("critic not recorded")
	}
	if s := SubagentStop(SubagentStopInput{AgentType: "Explore"}, Session{}); s.CriticRan {
		t.Fatal("another agent counted as the critic")
	}
}

func TestStopBlocksOnTamperingFirst(t *testing.T) {
	repo := Repo{Approved: core.ApprovedByPin, Tampered: []string{"intent/0001.md"}, Ran: true, Record: core.RunRecord{Exit: 0, Checks: 3}}
	out, _ := Stop(repo, Session{CriticRan: true}, false)
	if out.Decision != "block" || !strings.Contains(out.Reason, "approved files changed: intent/0001.md") {
		t.Fatalf("out %+v", out)
	}
}

func TestStopCountsRefusalsPerTurn(t *testing.T) {
	repo := Repo{Approved: core.ApprovedByPin, Ran: true, Record: core.RunRecord{Exit: 1}}
	_, s := Stop(repo, Session{Blocks: MaxBlocks}, false) // a new turn: the old count is gone
	if s.Blocks != 1 {
		t.Fatalf("session %+v", s)
	}
}

func TestStopLetsDraftsWaitForTheUser(t *testing.T) {
	drafts := Repo{Approved: core.ApprovedByBase, Tree: "t1", Ran: true, Drafts: []string{"intent/0002-new.yaml"},
		Record: core.RunRecord{Exit: 1, Checks: 4, Failed: 2, DraftFailed: 2}}
	out, s := Stop(drafts, Session{}, false)
	if out.Decision != "" || !strings.Contains(out.SystemMessage, "2 checks of draft requirements fail (intent/0002-new.yaml)") ||
		s.CriticAsked {
		t.Fatalf("drafts only: out %+v session %+v", out, s)
	}
	approvedToo := drafts
	approvedToo.Record.Failed = 3
	if out, _ := Stop(approvedToo, Session{}, false); out.Decision != "block" {
		t.Fatalf("an approved check fails too: %+v", out)
	}
}

func TestGreenStopNamesStaleCitations(t *testing.T) {
	repo := Repo{Approved: core.ApprovedByBase, Tree: "t1", Ran: true,
		Record: core.RunRecord{Exit: 0, Checks: 2, Stale: []string{"0001/R-1 (docs/d.md#a: changed since approved)"}}}
	out, _ := Stop(repo, Session{CriticRan: true}, false)
	if out.Decision != "" || !strings.Contains(out.SystemMessage, "no longer match what was approved for 0001/R-1 (docs/d.md#a: changed since approved)") {
		t.Fatalf("out %+v", out)
	}
}
