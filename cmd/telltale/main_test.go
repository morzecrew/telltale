package main

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// fixture is a repository whose one scenario prints a JSON log line, and
// whose intent requires it.
func fixture(t *testing.T, logLine string) string {
	t.Helper()
	root := t.TempDir()
	files := map[string]string{
		".telltale/intent/0001-greeting.yaml": "title: Greeting\nrequirements:\n  - id: R-1\n    text: The app greets.\n    expect: hello → greet{who=world}\n",
		".telltale/scenarios/hello.sh":        "echo 'starting'\necho '" + logLine + "'\n",
	}
	for rel, body := range files {
		path := filepath.Join(root, rel)
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	return root
}

func TestVerifyAcceptAndDrift(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"world","time":"now"}`)
	var out, errs bytes.Buffer
	if code := run(context.Background(), root, []string{"verify"}, nil, &out, &errs); code != 0 {
		t.Fatalf("verify exit %d\n%s%s", code, out.String(), errs.String())
	}
	if !strings.Contains(out.String(), "0001/R-1   PASS") || !strings.Contains(out.String(), "no baseline yet") {
		t.Fatalf("output:\n%s", out.String())
	}
	if code := run(context.Background(), root, []string{"accept"}, nil, &out, &errs); code != 0 {
		t.Fatalf("accept exit %d", code)
	}
	trace, _ := os.ReadFile(filepath.Join(root, ".telltale/traces/hello.trace"))
	if string(trace) != "greet who=world\nscenario.exit code=0\n" {
		t.Fatalf("baseline %q", trace)
	}

	// The same requirement still holds, but the line gained a field: drift only.
	os.WriteFile(filepath.Join(root, ".telltale/scenarios/hello.sh"), []byte(`echo '{"msg":"greet","who":"world","loud":true}'`+"\n"), 0o644)
	out.Reset()
	if code := run(context.Background(), root, []string{"verify", "--json"}, nil, &out, &errs); code != 2 {
		t.Fatalf("drift exit %d\n%s", code, out.String())
	}
	var rep struct {
		Exit    int      `json:"exit"`
		Drifted []string `json:"drifted"`
	}
	if err := json.Unmarshal(out.Bytes(), &rep); err != nil || rep.Exit != 2 || len(rep.Drifted) != 1 {
		t.Fatalf("json %+v %v\n%s", rep, err, out.String())
	}
}

func TestVerifyFails(t *testing.T) {
	root := fixture(t, `{"msg":"greet","who":"nobody"}`)
	var out, errs bytes.Buffer
	if code := run(context.Background(), root, []string{"verify"}, nil, &out, &errs); code != 1 {
		t.Fatalf("exit %d\n%s", code, out.String())
	}
	if !strings.Contains(out.String(), "trace: greet who=nobody") {
		t.Fatalf("no evidence in:\n%s", out.String())
	}
}

func TestUsageErrors(t *testing.T) {
	var out, errs bytes.Buffer
	for name, args := range map[string][]string{
		"no verb":      nil,
		"unknown verb": {"check"},
		"unknown flag": {"verify", "--fast"},
	} {
		if code := run(context.Background(), t.TempDir(), args, nil, &out, &errs); code != exitError {
			t.Errorf("%s: exit %d", name, code)
		}
	}
	if code := run(context.Background(), t.TempDir(), []string{"verify"}, nil, &out, &errs); code != exitError || !strings.Contains(errs.String(), "no .telltale/") {
		t.Errorf("no workspace: exit %d, %s", code, errs.String())
	}
}
