package core

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"maps"
	"slices"
	"strings"
	"testing"
)

type fakeWorkspace struct {
	reqs      []Requirement
	scenarios []Scenario
	baselines map[string][]string
	digests   map[string]string
	repo      map[string]string // repository files by path, for citations
}

func (w *fakeWorkspace) Digests() (map[string]string, error) { return maps.Clone(w.digests), nil }
func (w *fakeWorkspace) RepoFile(path string) ([]byte, bool, error) {
	s, ok := w.repo[path]
	return []byte(s), ok, nil
}

func (w *fakeWorkspace) Requirements() ([]Requirement, error) { return w.reqs, nil }
func (w *fakeWorkspace) Scenarios() ([]Scenario, error)       { return w.scenarios, nil }
func (w *fakeWorkspace) Ignore() (Ignore, error)              { return Ignore{}, nil }
func (w *fakeWorkspace) Baseline(s string) ([]string, bool, error) {
	b, ok := w.baselines[s]
	return b, ok, nil
}
func (w *fakeWorkspace) WriteBaseline(s string, lines []string) error {
	w.baselines[s] = lines
	return nil
}

// fakeRunner prints a scenario's canned output and exits with its code.
type fakeRunner map[string]Run

func (r fakeRunner) Run(_ context.Context, s Scenario) (Run, error) { return r[s.Name], nil }

type lineDecoder struct{}

func (lineDecoder) Decode(out []byte) []Record {
	var recs []Record
	sc := bufio.NewScanner(bytes.NewReader(out))
	for sc.Scan() {
		var r Record
		if json.Unmarshal(sc.Bytes(), &r) == nil {
			recs = append(recs, r)
		}
	}
	return recs
}

func check(t *testing.T, absent bool, s string) Check {
	t.Helper()
	c, err := ParseCheck(s)
	if err != nil {
		t.Fatal(err)
	}
	c.Absent = absent
	return c
}

func setup(t *testing.T, runs fakeRunner) (*fakeWorkspace, Deps) {
	t.Helper()
	reqs := []Requirement{
		{ID: "R-1", Text: "A dry run plans and runs nothing.", Source: "0001.yaml", Checks: []Check{
			check(t, false, "dry-run → plan{dry_run=true}"),
			check(t, true, "dry-run → step.started"),
		}},
		{ID: "R-2", Text: "A broken manifest is refused.", Source: "0001.yaml", Checks: []Check{
			check(t, false, "broken → scenario.exit{code=2}"),
		}},
	}
	ws := &fakeWorkspace{
		reqs:      reqs,
		scenarios: []Scenario{{Name: "broken"}, {Name: "dry-run"}},
		baselines: map[string][]string{},
	}
	return ws, Deps{Workspace: ws, Runner: runs, Decoder: lineDecoder{}}
}

var good = fakeRunner{
	"dry-run": {Output: []byte("plain text\n{\"kind\":\"plan\",\"dry_run\":true}\n")},
	"broken":  {Output: []byte("error: bad manifest\n"), Exit: 2},
}

func TestVerifyPassesWithoutBaseline(t *testing.T) {
	_, deps := setup(t, good)
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if rep.ExitCode() != 0 || rep.Checks != 3 || rep.Failed != 0 {
		t.Fatalf("report %+v", rep)
	}
	for _, s := range rep.Scenarios {
		if s.Baseline != "missing" {
			t.Fatalf("%s baseline %q", s.Name, s.Baseline)
		}
	}
}

func TestVerifyAcceptThenMatch(t *testing.T) {
	ws, deps := setup(t, good)
	if _, err := Verify(context.Background(), deps, Options{Accept: true}); err != nil {
		t.Fatal(err)
	}
	if got := ws.baselines["dry-run"]; !slices.Equal(got, []string{"plan dry_run=true", "scenario.exit code=0"}) {
		t.Fatalf("baseline %q", got)
	}
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil || rep.ExitCode() != 0 || len(rep.Drifted) != 0 {
		t.Fatalf("second run %+v %v", rep, err)
	}
}

func TestVerifyFailsWithEvidence(t *testing.T) {
	_, deps := setup(t, fakeRunner{
		"dry-run": {Output: []byte(`{"kind":"plan","dry_run":false}` + "\n" + `{"kind":"step.started","step_id":"migrate"}` + "\n")},
		"broken":  {Exit: 1},
	})
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if rep.ExitCode() != 1 || rep.Failed != 3 {
		t.Fatalf("report %+v", rep)
	}
	evidence := map[string][]string{}
	for _, s := range rep.Scenarios {
		for _, r := range s.Results {
			evidence[r.Check] = r.Evidence
		}
	}
	for check, want := range map[string]string{
		"expect: dry-run → plan{dry_run=true}":   "plan dry_run=false",           // the nearest line
		"absent: dry-run → step.started":         "step.started step_id=migrate", // the offending line
		"expect: broken → scenario.exit{code=2}": "scenario.exit code=1",         // the exit seen
	} {
		if got := evidence[check]; len(got) != 1 || got[0] != want {
			t.Errorf("%s: evidence %q, want %q", check, got, want)
		}
	}
}

func TestVerifyDriftOnlyNamesRequirements(t *testing.T) {
	ws, deps := setup(t, good)
	ws.baselines["dry-run"] = []string{"plan dry_run=true", "message text=hello", "scenario.exit code=0"}
	ws.baselines["broken"] = []string{"scenario.exit code=2"}
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if rep.ExitCode() != 2 || !slices.Equal(rep.Drifted, []string{"dry-run"}) {
		t.Fatalf("report %+v", rep)
	}
	var drift []DiffLine
	for _, s := range rep.Scenarios {
		drift = append(drift, s.Drift...)
	}
	if len(drift) != 1 || drift[0].Op != "-" || drift[0].Line != "message text=hello" || len(drift[0].Reqs) != 0 {
		t.Fatalf("drift %+v", drift)
	}

	ws.baselines["broken"] = []string{"scenario.exit code=0"}
	rep, _ = Verify(context.Background(), deps, Options{Only: []string{"broken"}})
	for _, d := range rep.Scenarios[0].Drift {
		if !slices.Equal(d.Reqs, []string{"R-2"}) {
			t.Fatalf("a governed line is not attributed: %+v", d)
		}
	}
}

func TestVerifyUncited(t *testing.T) {
	_, deps := setup(t, fakeRunner{
		"dry-run": {Output: []byte(`{"kind":"plan","dry_run":true}` + "\n" + `{"kind":"check","id":"x"}` + "\n")},
		"broken":  {Exit: 2},
	})
	rep, _ := Verify(context.Background(), deps, Options{Only: []string{"dry-run"}})
	if got := rep.Scenarios[0].Uncited; !slices.Equal(got, []string{"check"}) {
		t.Fatalf("uncited %q", got)
	}
}

func TestVerifyRefusesUnknownScenarios(t *testing.T) {
	_, deps := setup(t, good)
	ws := deps.Workspace.(*fakeWorkspace)
	if _, err := Verify(context.Background(), deps, Options{Only: []string{"nope"}}); err == nil {
		t.Error("an unknown --only scenario ran")
	}
	ws.scenarios = ws.scenarios[:1] // drop dry-run, which R-1 names
	if _, err := Verify(context.Background(), deps, Options{}); err == nil || !strings.Contains(err.Error(), `"dry-run"`) {
		t.Errorf("a check naming a missing scenario: %v", err)
	}
}
