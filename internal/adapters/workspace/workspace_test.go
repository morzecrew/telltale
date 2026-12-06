package workspace

import (
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func write(t *testing.T, root, rel, body string) {
	t.Helper()
	path := filepath.Join(root, Dir, rel)
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestReadsIntentScenariosAndIgnore(t *testing.T) {
	root := t.TempDir()
	write(t, root, "intent/0001-a.yaml", "title: a\nrequirements:\n  - id: R-1\n    text: x\n    expect: [s → m]\n")
	write(t, root, "intent/0002-b.yaml", "title: b\nrequirements:\n  - id: R-2\n    text: y\n    absent: s → n\n")
	write(t, root, "scenarios/s.sh", "true\n")
	write(t, root, "ignore", "# comment\nmarker step.progress\nfield host\n")
	w := FS{Root: root}

	reqs, err := w.Requirements()
	if err != nil || len(reqs) != 2 || reqs[0].Source != filepath.Join(Dir, "intent", "0001-a.yaml") || reqs[1].ID != "0002/R-2" {
		t.Fatalf("requirements %+v %v", reqs, err)
	}
	sc, err := w.Scenarios()
	if err != nil || len(sc) != 1 || sc[0].Name != "s" {
		t.Fatalf("scenarios %+v %v", sc, err)
	}
	ig, err := w.Ignore()
	if err != nil || !slices.Equal(ig.Markers, []string{"step.progress"}) || !slices.Equal(ig.Fields, []string{"host"}) {
		t.Fatalf("ignore %+v %v", ig, err)
	}
}

func TestIgnoreRefusesUnknownLines(t *testing.T) {
	root := t.TempDir()
	write(t, root, "ignore", "markers step.progress\n")
	if _, err := (FS{Root: root}).Ignore(); err == nil {
		t.Fatal("a misspelt ignore line was accepted")
	}
}

func TestBaselineRoundTrip(t *testing.T) {
	w := FS{Root: t.TempDir()}
	if _, ok, err := w.Baseline("s"); ok || err != nil {
		t.Fatalf("missing baseline: ok=%v err=%v", ok, err)
	}
	want := []string{"plan dry_run=true", "scenario.exit code=0"}
	if err := w.WriteBaseline("s", want); err != nil {
		t.Fatal(err)
	}
	got, ok, err := w.Baseline("s")
	if !ok || err != nil || !slices.Equal(got, want) {
		t.Fatalf("got %q ok=%v err=%v", got, ok, err)
	}
}

func TestDigestsSkipTheCache(t *testing.T) {
	root := t.TempDir()
	for rel, body := range map[string]string{
		"intent/a.md":      "- R-1 x\n",
		"cache/runs/x":     "{}",
		"cache/.gitignore": "*\n",
	} {
		path := filepath.Join(root, Dir, rel)
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	got, err := FS{Root: root}.Digests()
	if err != nil {
		t.Fatal(err)
	}
	if len(got) != 1 || got["intent/a.md"] == "" {
		t.Fatalf("digests %v", got)
	}
}

func TestRepoFile(t *testing.T) {
	root := t.TempDir()
	if err := os.MkdirAll(filepath.Join(root, "docs"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "docs", "d.md"), []byte("# D\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	w := FS{Root: root}
	if raw, ok, err := w.RepoFile("docs/d.md"); !ok || err != nil || string(raw) != "# D\n" {
		t.Fatalf("read %q %v %v", raw, ok, err)
	}
	if _, ok, err := w.RepoFile("docs/none.md"); ok || err != nil {
		t.Fatalf("missing file: %v %v", ok, err)
	}
	if _, _, err := w.RepoFile("../outside.md"); err == nil {
		t.Fatal("read outside the repository")
	}
}
