package claudecode

import (
	"fmt"
	"strings"
	"testing"

	"github.com/morzecrew/telltale/internal/core"
)

func TestStopUnpinnedSaysNothing(t *testing.T) {
	out, s := Stop(Repo{Pinned: false}, Session{Blocks: 2}, false)
	if out != (StopOutput{}) || s.Blocks != 0 {
		t.Fatalf("out %+v session %+v", out, s)
	}
}

func TestStopBlocksWithoutARunOnThisTree(t *testing.T) {
	out, s := Stop(Repo{Pinned: true, Tree: "t1"}, Session{}, true)
	if out.Decision != "block" || !strings.Contains(out.Reason, "Run `telltale verify`") || s.Blocks != 1 {
		t.Fatalf("out %+v session %+v", out, s)
	}
}

func TestStopBlocksOnFailureThenGivesUp(t *testing.T) {
	repo := Repo{Pinned: true, Ran: true, Record: core.RunRecord{Exit: 1, Summary: "R-2 FAIL expect: x → y"}}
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
	repo := Repo{Pinned: true, Tree: "t1", Ran: true, Record: core.RunRecord{Exit: 1, Summary: "R-1 FAIL expect: x → y"}}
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
	repo := Repo{Pinned: true, Tree: "t1", Ran: true, Record: core.RunRecord{Exit: 0, Checks: 9}}
	out, s := Stop(repo, Session{Blocks: 2}, true)
	if out.Decision != "block" || !strings.Contains(out.Reason, "telltale:critic") || !s.CriticAsked || s.Blocks != 0 {
		t.Fatalf("first green: out %+v session %+v", out, s)
	}
	out, _ = Stop(repo, s, true)
	if out.Decision != "" || out.SystemMessage != "telltale: 9/9 checks pass." {
		t.Fatalf("second green: %+v", out)
	}
	// A critic that already ran is not asked for again.
	out, _ = Stop(repo, Session{CriticRan: true}, true)
	if out.Decision != "" {
		t.Fatalf("critic ran, still blocked: %+v", out)
	}
}

func TestStopReportsDrift(t *testing.T) {
	repo := Repo{Pinned: true, Ran: true, Record: core.RunRecord{Exit: 2, Checks: 3, Drifted: []string{"init"}}}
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
	cases := []struct {
		name   string
		in     ToolInput
		pinned bool
		deny   bool
	}{
		{"edit pinned intent", tool("Write", "/repo/.telltale/intent/0001.md", ""), true, true},
		{"relative path into the pin", tool("Edit", "../.telltale/traces/a.trace", ""), true, true},
		{"edit before the pin", tool("Write", "/repo/.telltale/intent/0001.md", ""), false, false},
		{"edit code while pinned", tool("Edit", "/repo/main.go", ""), true, false},
		{"lookalike directory", tool("Edit", "/repo/.telltale-notes/x.md", ""), true, false},
		{"edit state", tool("Write", "/repo/.git/telltale/pins/main.json", ""), false, true},
		{"agent accepts", tool("Bash", "", "cd x && telltale accept init"), false, true},
		{"agent locks", tool("Bash", "", "telltale  lock"), false, true},
		{"agent verifies", tool("Bash", "", "telltale verify --json"), true, false},
		{"read tool", tool("Read", "/repo/.telltale/intent/0001.md", ""), true, false},
	}
	for _, tc := range cases {
		out := Guard(tc.in, root, state, tc.pinned)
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
	repo := Repo{Pinned: true, Tampered: []string{"intent/0001.md"}, Ran: true, Record: core.RunRecord{Exit: 0, Checks: 3}}
	out, _ := Stop(repo, Session{CriticRan: true}, false)
	if out.Decision != "block" || !strings.Contains(out.Reason, "changed since the lock: intent/0001.md") {
		t.Fatalf("out %+v", out)
	}
}

func TestStopCountsRefusalsPerTurn(t *testing.T) {
	repo := Repo{Pinned: true, Ran: true, Record: core.RunRecord{Exit: 1}}
	_, s := Stop(repo, Session{Blocks: MaxBlocks}, false) // a new turn: the old count is gone
	if s.Blocks != 1 {
		t.Fatalf("session %+v", s)
	}
}
