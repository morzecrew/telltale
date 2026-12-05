package core

import (
	"context"
	"slices"
	"strings"
	"testing"
)

type fakeState struct {
	pin     *Pin
	tree    string
	records map[string]RunRecord
}

func (s *fakeState) Pin() (Pin, bool, error) {
	if s.pin == nil {
		return Pin{}, false, nil
	}
	return *s.pin, true, nil
}
func (s *fakeState) SavePin(p Pin) error { s.pin = &p; return nil }
func (s *fakeState) RemovePin() error    { s.pin = nil; return nil }
func (s *fakeState) Tree() (string, error) {
	return s.tree, nil
}
func (s *fakeState) SaveRecord(r RunRecord) error { s.records[r.Tree] = r; return nil }
func (s *fakeState) Record(tree string) (RunRecord, bool, error) {
	r, ok := s.records[tree]
	return r, ok, nil
}

func TestPinChanged(t *testing.T) {
	pin := Pin{Files: map[string]string{"intent/a.md": "1", "scenarios/s.sh": "2", "traces/s.trace": "3"}}
	got := pin.Changed(map[string]string{"intent/a.md": "1", "scenarios/s.sh": "9", "ignore": "4"})
	if want := []string{"ignore", "scenarios/s.sh", "traces/s.trace"}; !slices.Equal(got, want) {
		t.Fatalf("got %q want %q", got, want)
	}
}

func pinned(t *testing.T, runs fakeRunner) (*fakeWorkspace, *fakeState, Deps) {
	t.Helper()
	ws, deps := setup(t, runs)
	ws.digests = map[string]string{"intent/0001.md": "a", "traces/dry-run.trace": "t"}
	st := &fakeState{
		pin:     &Pin{Branch: "feat/x", Files: map[string]string{"intent/0001.md": "a", "traces/dry-run.trace": "t"}},
		tree:    "tree1",
		records: map[string]RunRecord{},
	}
	deps.State = st
	return ws, st, deps
}

func TestVerifyRecordsFullRunsOnTheirTree(t *testing.T) {
	_, st, deps := pinned(t, good)
	if _, err := Verify(context.Background(), deps, Options{Only: []string{"broken"}}); err != nil {
		t.Fatal(err)
	}
	if len(st.records) != 0 {
		t.Fatalf("a partial run left a record: %+v", st.records)
	}
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil {
		t.Fatal(err)
	}
	r, ok := st.records["tree1"]
	if !ok || r.Exit != 0 || r.Checks != 3 || !rep.Pinned {
		t.Fatalf("record %+v ok=%v report %+v", r, ok, rep)
	}
}

func TestVerifyFailsOnTamperedPin(t *testing.T) {
	ws, st, deps := pinned(t, good)
	ws.digests["intent/0001.md"] = "edited"
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if rep.ExitCode() != 1 || !slices.Equal(rep.Tampered, []string{"intent/0001.md"}) {
		t.Fatalf("report %+v", rep)
	}
	r := st.records["tree1"]
	if r.Exit != 1 || !strings.Contains(r.Summary, "pinned files changed since the lock: intent/0001.md") {
		t.Fatalf("record %+v", r)
	}
}

func TestAcceptOverPin(t *testing.T) {
	ws, st, deps := pinned(t, good)
	ws.digests["traces/dry-run.trace"] = "new" // only a baseline changed: the person accepts it
	if _, err := Verify(context.Background(), deps, Options{Accept: true}); err != nil {
		t.Fatal(err)
	}
	if st.pin.Files["traces/dry-run.trace"] != "new" || len(st.records) != 0 {
		t.Fatalf("pin %+v records %+v", st.pin, st.records)
	}

	ws.digests["intent/0001.md"] = "edited" // a requirement changed: accepting must not bless it
	_, err := Verify(context.Background(), deps, Options{Accept: true})
	if err == nil || !strings.Contains(err.Error(), "intent/0001.md") {
		t.Fatalf("err %v", err)
	}
}

func TestSummaryNamesFailures(t *testing.T) {
	_, deps := setup(t, fakeRunner{
		"dry-run": {Output: []byte(`{"kind":"plan","dry_run":false}` + "\n")},
		"broken":  {Exit: 2},
	})
	rep, _ := Verify(context.Background(), deps, Options{})
	got := Summary(rep)
	for _, want := range []string{"R-1 FAIL expect: dry-run → plan{dry_run=true}", "trace: plan dry_run=false", "2/3 checks pass"} {
		if !strings.Contains(got, want) {
			t.Errorf("summary lacks %q:\n%s", want, got)
		}
	}
}
