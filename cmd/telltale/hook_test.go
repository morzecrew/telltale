package main

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func gitRepo(t *testing.T, root string) {
	t.Helper()
	for _, args := range [][]string{
		{"init", "-q", "-b", "main"},
		{"add", "."},
		{"-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "fixture"},
	} {
		cmd := exec.Command("git", args...)
		cmd.Dir = root
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
	}
}

func cli(t *testing.T, root string, stdin any, args ...string) (int, string) {
	t.Helper()
	var in []byte
	if stdin != nil {
		in, _ = json.Marshal(stdin)
	}
	var out, errs bytes.Buffer
	code := run(context.Background(), root, args, bytes.NewReader(in), &out, &errs)
	return code, out.String() + errs.String()
}

func stop(t *testing.T, root string, active bool) string {
	t.Helper()
	_, out := cli(t, root, map[string]any{"session_id": "s1", "cwd": root, "stop_hook_active": active}, "hook", "claude-code", "stop")
	return out
}

func TestClaudeCodeHooks(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"world"}`)
	gitRepo(t, root)
	intent := filepath.Join(root, ".telltale", "intent", "0001-greeting.yaml")

	if out := stop(t, root, false); strings.TrimSpace(out) != "{}" {
		t.Fatalf("unpinned stop: %s", out)
	}
	if code, out := cli(t, root, nil, "lock"); code != 0 || !strings.Contains(out, "pinned 2 files of .telltale/ on main") {
		t.Fatalf("lock: %d %s", code, out)
	}

	guard := func(tool string, input map[string]string) string {
		_, out := cli(t, root, map[string]any{"cwd": root, "tool_name": tool, "tool_input": input}, "hook", "claude-code", "guard")
		return out
	}
	if out := guard("Write", map[string]string{"file_path": intent}); !strings.Contains(out, `"permissionDecision":"deny"`) {
		t.Fatalf("write to pinned intent: %q", out)
	}
	if out := guard("Bash", map[string]string{"command": "telltale accept"}); !strings.Contains(out, "deny") {
		t.Fatalf("agent accept: %q", out)
	}
	if out := guard("Write", map[string]string{"file_path": filepath.Join(root, "main.go")}); out != "" {
		t.Fatalf("write to code: %q", out)
	}

	if out := stop(t, root, false); !strings.Contains(out, `"decision":"block"`) || !strings.Contains(out, "Run `telltale verify`") {
		t.Fatalf("stop before verify: %s", out)
	}
	if code, out := cli(t, root, nil, "verify"); code != 0 {
		t.Fatalf("verify: %d %s", code, out)
	}
	cmd := exec.Command("git", "status", "--porcelain")
	cmd.Dir = root
	if out, _ := cmd.Output(); len(out) != 0 {
		t.Fatalf("verify left files git sees: %s", out)
	}
	if out := stop(t, root, true); !strings.Contains(out, "telltale:critic") {
		t.Fatalf("first green stop: %s", out)
	}
	if out := stop(t, root, true); !strings.Contains(out, "the critic has not reported") {
		t.Fatalf("stop before the critic reported: %s", out)
	}
	cli(t, root, map[string]any{"session_id": "s1", "cwd": root, "agent_type": "telltale:critic"}, "hook", "claude-code", "subagent-stop")
	if out := stop(t, root, true); !strings.Contains(out, `"systemMessage":"telltale: 1/1 checks pass."`) || strings.Contains(out, "block") {
		t.Fatalf("stop after the critic reported: %s", out)
	}

	if err := os.WriteFile(intent, []byte("title: Greeting\nrequirements:\n  - id: R-1\n    text: The app greets.\n    expect: hello → greet\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if out := stop(t, root, false); !strings.Contains(out, "approved files changed: intent/0001-greeting.yaml") {
		t.Fatalf("stop after tampering: %s", out)
	}
	if _, out := cli(t, root, nil, "status"); !strings.Contains(out, "main: pinned, 2 files") || !strings.Contains(out, "intent/0001-greeting.yaml") {
		t.Fatalf("status: %s", out)
	}
	if code, out := cli(t, root, nil, "verify"); code != 1 || !strings.Contains(out, "approved files changed") {
		t.Fatalf("verify after tampering: %d %s", code, out)
	}

	if code, _ := cli(t, root, nil, "unlock"); code != 0 {
		t.Fatal("unlock failed")
	}
	if out := stop(t, root, false); strings.TrimSpace(out) != "{}" {
		t.Fatalf("stop after unlock: %s", out)
	}
}

func TestLockRefusesWithoutGit(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"world"}`)
	if code, out := cli(t, root, nil, "lock"); code != exitError || !strings.Contains(out, "git repository") {
		t.Fatalf("lock outside git: %d %s", code, out)
	}
}

func TestPinDirFromTheEnvironment(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"world"}`)
	gitRepo(t, root)
	dir := t.TempDir()
	t.Setenv("TELLTALE_PIN_DIR", dir)
	if code, out := cli(t, root, nil, "lock"); code != 0 {
		t.Fatalf("lock: %s", out)
	}
	if _, err := os.Stat(filepath.Join(dir, "pins", "main.json")); err != nil {
		t.Fatalf("pin not in TELLTALE_PIN_DIR: %v", err)
	}
	_, out := cli(t, root, map[string]any{"cwd": root, "tool_name": "Write", "tool_input": map[string]string{"file_path": filepath.Join(dir, "pins", "main.json")}}, "hook", "claude-code", "guard")
	if !strings.Contains(out, "deny") {
		t.Fatalf("an edit to the pin directory was allowed: %q", out)
	}
}

func TestBranchFromTheEnvironment(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"world"}`)
	gitRepo(t, root)
	detach := exec.Command("git", "switch", "-q", "--detach", "main")
	detach.Dir = root
	if out, err := detach.CombinedOutput(); err != nil {
		t.Fatalf("detach: %v %s", err, out)
	}
	if code, out := cli(t, root, nil, "lock"); code != exitError || !strings.Contains(out, "detached") {
		t.Fatalf("lock on a detached HEAD: %d %s", code, out)
	}
	t.Setenv("TELLTALE_BRANCH", "sandbox")
	if code, out := cli(t, root, nil, "lock"); code != 0 {
		t.Fatalf("lock: %s", out)
	}
	if code, out := cli(t, root, nil, "status"); code != 0 || !strings.Contains(out, "sandbox: pinned") {
		t.Fatalf("status: %d %s", code, out)
	}
}

func TestMergedIntentStaysApproved(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"world"}`)
	gitRepo(t, root)
	git := func(args ...string) {
		t.Helper()
		cmd := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.com"}, args...)...)
		cmd.Dir = root
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
	}
	file := func(rel, body string) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(root, rel), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	git("update-ref", "refs/remotes/origin/main", "HEAD") // the fixture's intent is merged

	if _, out := cli(t, root, nil, "status"); !strings.Contains(out, "main: not pinned; 2 files approved on the base") {
		t.Fatalf("status: %s", out)
	}
	if out := stop(t, root, false); strings.TrimSpace(out) != "{}" {
		t.Fatalf("a session that changed nothing was held: %s", out)
	}

	git("switch", "-q", "-c", "feat/farewell")
	file("main.go", "package main\n")
	if out := stop(t, root, false); !strings.Contains(out, "Run `telltale verify`") {
		t.Fatalf("a changed tree was not asked to verify: %s", out)
	}

	guard := func(rel string) string {
		_, out := cli(t, root, map[string]any{"cwd": root, "tool_name": "Write",
			"tool_input": map[string]string{"file_path": filepath.Join(root, ".telltale", rel)}}, "hook", "claude-code", "guard")
		return out
	}
	if !strings.Contains(guard("intent/0001-greeting.yaml"), "deny") || !strings.Contains(guard("ignore"), "deny") {
		t.Fatal("an approved file or a new ignore file was writable")
	}
	if out := guard("intent/0002-farewell.yaml"); out != "" {
		t.Fatalf("a new requirement file was refused: %s", out)
	}

	// A requirement for this change, written before its code: a draft.
	file(".telltale/intent/0002-farewell.yaml", "title: Farewell\nrequirements:\n  - id: R-1\n    text: The app says goodbye.\n    expect: hello → farewell\n")
	if code, out := cli(t, root, nil, "verify"); code != 1 || !strings.Contains(out, "0002/R-1") {
		t.Fatalf("verify with a draft: %d %s", code, out)
	}
	if out := stop(t, root, true); strings.Contains(out, "block") || !strings.Contains(out, "draft requirements fail (intent/0002-farewell.yaml)") {
		t.Fatalf("stop on a failing draft: %s", out)
	}

	file(".telltale/intent/0001-greeting.yaml", "title: Greeting\nrequirements:\n  - id: R-1\n    text: The app greets.\n    expect: hello → greet\n")
	if out := stop(t, root, false); !strings.Contains(out, `"decision":"block"`) || !strings.Contains(out, "approved files changed: intent/0001-greeting.yaml") {
		t.Fatalf("stop after editing merged intent: %s", out)
	}
}

func TestCitedDecisions(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"world"}`)
	file := func(rel, body string) {
		t.Helper()
		if err := os.MkdirAll(filepath.Dir(filepath.Join(root, rel)), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(root, rel), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	file("docs/design.md", "# Design\n\n## Greeting\n\ngrade: LOCKED\n\nThe app greets the world.\n")
	file(".telltale/intent/0001-greeting.yaml", "title: Greeting\ncites: docs/design.md#greeting\nrequirements:\n  - id: R-1\n    text: The app greets.\n    expect: hello → greet{who=world}\n")
	gitRepo(t, root)
	if code, out := cli(t, root, nil, "lock"); code != 0 {
		t.Fatalf("lock: %d %s", code, out)
	}
	if code, out := cli(t, root, nil, "verify"); code != 0 || !strings.Contains(out, "0001/R-1   docs/design.md#greeting  LOCKED") || strings.Contains(out, "STALE") {
		t.Fatalf("verify: %d %s", code, out)
	}

	file("docs/design.md", "# Design\n\n## Greeting\n\ngrade: LOCKED\n\nThe app greets whoever logs in.\n")
	if code, out := cli(t, root, nil, "verify"); code != 0 || !strings.Contains(out, "STALE changed since approved") {
		t.Fatalf("verify after the decision changed: %d %s", code, out)
	}

	file(".telltale/intent/0002-farewell.yaml", "title: Farewell\nrequirements:\n  - id: R-1\n    text: The app says goodbye.\n    cites: docs/design.md#farewell\n    expect: hello → greet\n")
	if code, out := cli(t, root, nil, "lock"); code != exitError || !strings.Contains(out, "0002/R-1 cites docs/design.md#farewell, not found: docs/design.md has no #farewell") {
		t.Fatalf("lock over a citation that names nothing: %d %s", code, out)
	}
}
