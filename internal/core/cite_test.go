package core

import (
	"context"
	"strings"
	"testing"
)

const design = `# Reservations

Intro.

## Stock limits

**Grade:** LOCKED

An order over stock is refused.

` + "```md\n# not a heading\n```" + `

### Why

Overselling costs refunds.

## Stock limits

A second section with the same title.

## Payments
`

func TestMarkdownSection(t *testing.T) {
	sec, err := Section("docs/design.md", []byte(design), "stock-limits")
	if err != nil {
		t.Fatal(err)
	}
	got := string(sec)
	if !strings.HasPrefix(got, "## Stock limits") || !strings.Contains(got, "### Why") || strings.Contains(got, "second section") {
		t.Fatalf("section:\n%s", got)
	}
	if Grade(sec) != "LOCKED" {
		t.Fatalf("grade %q", Grade(sec))
	}
	second, _ := Section("docs/design.md", []byte(design), "stock-limits-1")
	if !strings.Contains(string(second), "second section") || strings.Contains(string(second), "Payments") {
		t.Fatalf("duplicate heading:\n%s", second)
	}
	if _, err := Section("docs/design.md", []byte(design), "not-a-heading"); err == nil {
		t.Fatal("a heading inside a code fence resolved")
	}
	if _, err := Section("docs/design.md", []byte(design), "refunds"); err == nil || !strings.Contains(err.Error(), "has no #refunds") {
		t.Fatalf("missing anchor: %v", err)
	}
}

const decisions = `decisions:
  - id: D-1
    grade: ASSUMED
    text: Sessions in Redis.
    paths:
      - api/session/**

  - id: D-2
    grade: open
    text: Cache size.
other:
  id: D-3
  text: a mapping, not a list item
  nested:
    deep: true
next: value
`

func TestYAMLEntry(t *testing.T) {
	for anchor, want := range map[string]struct{ has, lacks, grade string }{
		"D-1": {"api/session/**", "D-2", "ASSUMED"},
		"D-2": {"Cache size.", "other:", "OPEN"},
		"D-3": {"deep: true", "next:", ""},
	} {
		sec, err := Section("specs/decisions.yaml", []byte(decisions), anchor)
		if err != nil {
			t.Fatal(err)
		}
		got := string(sec)
		if !strings.Contains(got, want.has) || strings.Contains(got, want.lacks) || Grade(sec) != want.grade {
			t.Errorf("%s: grade %q, section:\n%s", anchor, Grade(sec), got)
		}
	}
	if _, err := Section("notes.txt", []byte("x"), "a"); err == nil {
		t.Fatal("an anchor in a plain file resolved")
	}
	if sec, err := Section("notes.txt", []byte("x"), ""); err != nil || string(sec) != "x" {
		t.Fatalf("whole file: %q %v", sec, err)
	}
}

func TestSlug(t *testing.T) {
	for heading, want := range map[string]string{
		"Stock limits":          "stock-limits",
		"D-7: `lock` refuses!":  "d-7-lock-refuses",
		"Über die Grenze (v2)":  "über-die-grenze-v2",
		"snake_case and  space": "snake_case-and--space",
	} {
		if got := Slug(heading); got != want {
			t.Errorf("Slug(%q) = %q, want %q", heading, got, want)
		}
	}
}

func TestSectionDigestIgnoresEdges(t *testing.T) {
	if SectionDigest([]byte("\n## A\ntext  \n\n")) != SectionDigest([]byte("## A\ntext")) {
		t.Fatal("trailing whitespace or blank edges changed the digest")
	}
	if SectionDigest([]byte("## A\ntext")) == SectionDigest([]byte("## A\nother")) {
		t.Fatal("a changed line kept the digest")
	}
}

const decision = "## Stock\n\ngrade: LOCKED\n\nAn order over stock is refused.\n"

// cited is onBase with R-1 citing docs/d.md#stock and R-2 citing a section
// that never existed.
func cited(t *testing.T) (*fakeWorkspace, *fakeState, Deps) {
	t.Helper()
	ws, st, deps := onBase(t, good)
	ws.reqs[0].Cites = "docs/d.md#stock"
	ws.reqs[1].Cites = "docs/d.md#gone"
	ws.repo = map[string]string{"docs/d.md": decision}
	st.baseRepo = map[string]string{"docs/d.md": decision}
	return ws, st, deps
}

func TestCitationsAgainstTheBase(t *testing.T) {
	ws, _, deps := cited(t)
	rep, err := Verify(context.Background(), deps, Options{})
	if err != nil {
		t.Fatal(err)
	}
	if len(rep.Cites) != 2 || rep.Cites[0].Grade != "LOCKED" || rep.Cites[0].Stale != "" ||
		!strings.HasPrefix(rep.Cites[1].Stale, "not found: docs/d.md has no #gone") || rep.ExitCode() != 0 {
		t.Fatalf("cites %+v exit %d", rep.Cites, rep.ExitCode())
	}

	ws.repo["docs/d.md"] = strings.Replace(decision, "refused", "back-ordered", 1)
	rep, _ = Verify(context.Background(), deps, Options{})
	if rep.Cites[0].Stale != StaleChanged || !strings.Contains(Summary(rep), "R-1 cites docs/d.md#stock: changed since approved") {
		t.Fatalf("cites %+v\n%s", rep.Cites, Summary(rep))
	}
	if rep.ExitCode() != 0 {
		t.Fatal("a stale citation failed the run")
	}
}

func TestDraftCitationsAreNeverStale(t *testing.T) {
	ws, _, deps := cited(t)
	ws.digests["intent/0002.md"] = "draft"
	ws.reqs[0].Source = ".telltale/intent/0002.md"
	ws.repo["docs/d.md"] = strings.Replace(decision, "refused", "back-ordered", 1)
	rep, _ := Verify(context.Background(), deps, Options{})
	if rep.Cites[0].Stale != "" {
		t.Fatalf("a draft written against the new decision was stale: %+v", rep.Cites[0])
	}
}

func TestPinnedCitations(t *testing.T) {
	ws, st, deps := cited(t)
	ws.reqs[1].Cites = ""
	digests, err := CiteDigests(ws, ws.reqs)
	if err != nil || len(digests) != 1 {
		t.Fatalf("digests %v err %v", digests, err)
	}
	st.pin = &Pin{Branch: "feat", Files: ws.digests, Cites: digests}
	ws.repo["docs/d.md"] = strings.Replace(decision, "LOCKED", "ASSUMED", 1)
	rep, _ := Verify(context.Background(), deps, Options{})
	if rep.Approved != ApprovedByPin || rep.Cites[0].Stale != StaleChanged || rep.Cites[0].Grade != "ASSUMED" {
		t.Fatalf("cites %+v", rep.Cites)
	}

	ws.reqs[1].Cites = "docs/d.md#gone"
	if _, err := CiteDigests(ws, ws.reqs); err == nil || !strings.Contains(err.Error(), "R-2 cites docs/d.md#gone") {
		t.Fatalf("lock over a citation that names nothing: %v", err)
	}
}

func TestAcceptKeepsTheApprovedCitations(t *testing.T) {
	ws, st, deps := cited(t)
	ws.digests["traces/dry-run.trace"] = "new"
	ws.repo["docs/d.md"] = strings.Replace(decision, "refused", "back-ordered", 1)
	if _, err := Verify(context.Background(), deps, Options{Accept: true}); err != nil {
		t.Fatal(err)
	}
	if st.pin == nil || st.pin.Cites["docs/d.md#stock"] != SectionDigest([]byte(decision)) {
		t.Fatalf("pin %+v", st.pin)
	}
	rep, _ := Verify(context.Background(), deps, Options{})
	if rep.Cites[0].Stale != StaleChanged {
		t.Fatalf("accepting a baseline approved the changed decision: %+v", rep.Cites[0])
	}
}
