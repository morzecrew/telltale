package core

import (
	"context"
	"maps"
	"slices"
	"strings"
	"testing"
)

type fakeState struct {
	pin       *Pin
	base      string
	baseFiles map[string]string
	baseRepo  map[string]string // repository files on the base, for citations
	tree      string
	records   map[string]RunRecord
}

func (s *fakeState) Pin() (Pin, bool, error) {
	if s.pin == nil {
		return Pin{}, false, nil
	}
	return *s.pin, true, nil
}
func (s *fakeState) SavePin(p Pin) error { s.pin = &p; return nil }
func (s *fakeState) RemovePin() error    { s.pin = nil; return nil }
func (s *fakeState) BaseFiles() (string, map[string]string, bool, error) {
	return s.base, s.baseFiles, len(s.baseFiles) > 0, nil
}
func (s *fakeState) FileAt(ref, path string) ([]byte, bool, error) {
	f, ok := s.baseRepo[path]
	return []byte(f), ok && ref == s.base, nil
}
func (s *fakeState) Tree() (string, error) {
	return s.tree, nil
}
func (s *fakeState) SaveRecord(r RunRecord) error { s.records[r.Tree] = r; return nil }
func (s *fakeState) Record(tree string) (RunRecord, bool, error) {
	r, ok := s.records[tree]
	return r, ok, nil
}

func TestApprovalChangedAndDrafts(t *testing.T) {
	a := Approval{Files: map[string]string{"intent/a.md": "1", "scenarios/s.sh": "2", "traces/s.trace": "3"}}
	now := map[string]string{"intent/a.md": "1", "scenarios/s.sh": "9", "ignore": "4",
		"intent/b.md": "5", "scenarios/new.sh": "6", "traces/new.trace": "7"}
	// A new ignore file or baseline changes how approved checks are judged; a
	// new requirement or scenario file is a draft.
	if got, want := a.Changed(now), []string{"ignore", "scenarios/s.sh", "traces/new.trace", "traces/s.trace"}; !slices.Equal(got, want) {
		t.Fatalf("changed %q want %q", got, want)
	}
	if got, want := a.Drafts(now), []string{"intent/b.md", "scenarios/new.sh"}; !slices.Equal(got, want) {
		t.Fatalf("drafts %q want %q", got, want)
	}
	for path, want := range map[string]bool{"intent/a.md": true, "intent/b.md": false, "ignore": true, "traces/x.trace": true, "cache/runs/x.json": true} {
		if a.Protects(path) != want {
			t.Errorf("Protects(%s) = %v", path, !want)
		}
	}
}

func TestApprovedPrefersThePin(t *testing.T) {
	st := &fakeState{base: "b1", baseFiles: map[string]string{"intent/a.md": "1"}}
	if a, ok, _ := Approved(st); !ok || a.By != ApprovedByBase || a.Ref != "b1" {
		t.Fatalf("base: %+v %v", a, ok)
	}
	st.pin = &Pin{Branch: "feat", Files: map[string]string{"intent/a.md": "2"}}
	if a, ok, _ := Approved(st); !ok || a.By != ApprovedByPin || a.Files["intent/a.md"] != "2" {
		t.Fatalf("pin: %+v %v", a, ok)
	}
	if _, ok, _ := Approved(&fakeState{}); ok {
		t.Fatal("approved with neither a pin nor a base")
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
	if !ok || r.Exit != 0 || r.Checks != 3 || rep.Approved != ApprovedByPin {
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
	if r.Exit != 1 || !strings.Contains(r.Summary, "approved files changed: intent/0001.md") {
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

// onBase is setup with the requirements in intent/0001.md approved on the
// base and nothing pinned.
func onBase(t *testing.T, runs fakeRunner) (*fakeWorkspace, *fakeState, Deps) {
	t.Helper()
	ws, deps := setup(t, runs)
	ws.digests = map[string]string{"intent/0001.md": "a", "traces/dry-run.trace": "t"}
	st := &fakeState{base: "b1", baseFiles: maps.Clone(ws.digests), tree: "tree1", records: map[string]RunRecord{}}
	deps.State = st
	return ws, st, deps
}

func TestVerifyMarksDraftFailures(t *testing.T) {
	ws, st, deps := onBase(t, fakeRunner{
		"dry-run": {Output: []byte(`{"kind":"plan","dry_run":false}` + "\n")},
		"broken":  {Exit: 2},
	})
	ws.digests["intent/0002.md"] = "draft"
	for i := range ws.reqs {
		if ws.reqs[i].ID == "R-1" {
			ws.reqs[i].Source = ".telltale/intent/0002.md" // the failing requirement is the draft's
		}
	}
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil {
		t.Fatal(err)
	}
	r := st.records["tree1"]
	if rep.Approved != ApprovedByBase || !slices.Equal(rep.Drafts, []string{"intent/0002.md"}) ||
		r.Failed != 1 || r.DraftFailed != 1 || !strings.Contains(r.Summary, "R-1 FAIL (draft)") {
		t.Fatalf("report %+v record %+v", rep, r)
	}
}

func TestAcceptOverTheBasePinsBaselinesNotDrafts(t *testing.T) {
	ws, st, deps := onBase(t, good)
	ws.digests["traces/dry-run.trace"] = "new"
	ws.digests["intent/0002.md"] = "draft"
	if _, err := Verify(context.Background(), deps, Options{Accept: true}); err != nil {
		t.Fatal(err)
	}
	if st.pin == nil || st.pin.Files["traces/dry-run.trace"] != "new" || st.pin.Files["intent/0001.md"] != "a" {
		t.Fatalf("pin %+v", st.pin)
	}
	if _, ok := st.pin.Files["intent/0002.md"]; ok {
		t.Fatal("accepting baselines approved a draft")
	}
}
