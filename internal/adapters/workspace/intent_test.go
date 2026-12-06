package workspace

import (
	"strings"
	"testing"
)

const intentYAML = `# yaml-language-server: whole-line comments are fine
title: Greeting
context: |
  Prose for people. Issue #42 stays whole in a block.
requirements:
  - id: R-1
    text: The app greets the world.
    expect:
      - hello → greet{who=world, tone~warm}
    absent:
      - hello -> error
  - id: R-2
    text: "It exits cleanly: code 0."
    expect: hello → scenario.exit{code=0}
`

func TestDecodeIntent(t *testing.T) {
	reqs, err := decodeIntent([]byte(intentYAML), "0001.yaml", "0001")
	if err != nil {
		t.Fatal(err)
	}
	if len(reqs) != 2 || reqs[0].ID != "0001/R-1" || reqs[1].Text != "It exits cleanly: code 0." || reqs[1].Source != "0001.yaml" {
		t.Fatalf("requirements %+v", reqs)
	}
	got := []string{}
	for _, r := range reqs {
		for _, c := range r.Checks {
			got = append(got, c.String())
		}
	}
	want := "expect: hello → greet{who=world, tone~warm}|absent: hello → error|expect: hello → scenario.exit{code=0}"
	if strings.Join(got, "|") != want {
		t.Fatalf("checks %q", got)
	}
	if line := reqs[0].Checks[1].Line; line != 11 {
		t.Fatalf("absent check on line %d, want 11", line)
	}
}

// Each mistake once dropped a requirement or a check without an error under
// the markdown format; each must stop the run, naming where.
func TestDecodeIntentRefuses(t *testing.T) {
	cases := map[string]struct{ from, to, want string }{
		"misspelt key":       {"    expect:\n      - hello → greet", "    expct:\n      - hello → greet", "line 8: key expct is not a known key"},
		"capitalised key":    {"    absent:", "    Absent:", "key Absent is not a known key"},
		"id without hyphen":  {"id: R-2", "id: R2", `id "R2" is not R-n`},
		"duplicate id":       {"id: R-2", "id: R-1", "R-1: the id is used twice"},
		"no checks":          {"    expect: hello → scenario.exit{code=0}\n", "", "R-2: no checks"},
		"no text":            {`    text: "It exits cleanly: code 0."`, `    text: ""`, "R-2: no text"},
		"malformed check":    {"hello -> error", "hello error", "line 11: check"},
		"trailing comment":   {"text: The app greets the world.", "text: The app greets #1 world.", "line 7: a trailing comment"},
		"unquoted colon":     {`text: "It exits cleanly: code 0."`, `text: It exits cleanly: code 0.`, "line 13: mapping values are not allowed in this context; quote a value"},
		"check as a mapping": {"      - hello -> error", "      - {hello: error}", "a check is one string"},
		"backtick start":     {"text: The app greets the world.", "text: `hello` greets the world.", "line 7: found character that cannot start any token; quote a value that starts with a backtick"},
		"no title":           {"title: Greeting", "title: ''", "no title"},
		"two documents":      {"title: Greeting", "title: Greeting\n---\ntitle: Other", "one document per file"},
	}
	for name, tc := range cases {
		body := strings.Replace(intentYAML, tc.from, tc.to, 1)
		if body == intentYAML {
			t.Fatalf("%s: the mistake was not applied", name)
		}
		_, err := decodeIntent([]byte(body), "0001.yaml", "0001")
		if err == nil || !strings.Contains(err.Error(), tc.want) || !strings.HasPrefix(err.Error(), "0001.yaml: ") {
			t.Errorf("%s: err %v, want %q", name, err, tc.want)
		}
	}
	if _, err := decodeIntent([]byte("\n"), "0001.yaml", "0001"); err == nil || !strings.Contains(err.Error(), "empty") {
		t.Errorf("empty file: %v", err)
	}
}

func TestRequirementsRefuseOtherFiles(t *testing.T) {
	for _, name := range []string{"0001-a.md", "0001-a.yml", "0001.yaml", "1-a.yaml", "0001-A.yaml", "greeting.yaml"} {
		root := t.TempDir()
		write(t, root, "intent/"+name, "title: x\n")
		if _, err := (FS{Root: root}).Requirements(); err == nil || !strings.Contains(err.Error(), "named NNNN-slug.yaml") {
			t.Errorf("%s: %v", name, err)
		}
	}
	root0 := t.TempDir()
	write(t, root0, "intent/0001-a.yaml", intentYAML)
	write(t, root0, "intent/0001-b.yaml", intentYAML)
	if _, err := (FS{Root: root0}).Requirements(); err == nil || !strings.Contains(err.Error(), "number 0001 is taken by 0001-a.yaml") {
		t.Errorf("duplicate number: %v", err)
	}
	root := t.TempDir()
	write(t, root, "intent/.DS_Store", "junk")
	if reqs, err := (FS{Root: root}).Requirements(); err != nil || len(reqs) != 0 {
		t.Errorf("dotfile: %v %v", reqs, err)
	}
}

func TestDecodeCites(t *testing.T) {
	body := `title: Stock
cites: docs/orders.md#stock-limits
requirements:
  - id: R-1
    text: Over-stock is refused.
    expect: reserve → refused
  - id: R-2
    text: Sessions survive a restart.
    cites: .torve/specs/S-0003/decisions.yaml#D-1
    expect: restart → session.kept
`
	reqs, err := decodeIntent([]byte(body), "0001.yaml", "0001")
	if err != nil {
		t.Fatal(err)
	}
	if reqs[0].Cites != "docs/orders.md#stock-limits" || reqs[1].Cites != ".torve/specs/S-0003/decisions.yaml#D-1" {
		t.Fatalf("cites %q %q", reqs[0].Cites, reqs[1].Cites)
	}
	for _, bad := range []string{"/etc/passwd", "../other/design.md", "#anchor-only", "docs/a b.md"} {
		body := "title: T\nrequirements:\n  - id: R-1\n    text: x\n    cites: \"" + bad + "\"\n    expect: a → b\n"
		if _, err := decodeIntent([]byte(body), "0001.yaml", "0001"); err == nil || !strings.Contains(err.Error(), "R-1: cites") {
			t.Errorf("cites %q: %v", bad, err)
		}
	}
}
