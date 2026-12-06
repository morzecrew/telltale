package core

import (
	"context"
	"fmt"
	"path/filepath"
	"slices"
	"strings"
)

// Deps are the adapters a verify run drives.
type Deps struct {
	Workspace Workspace
	Runner    Runner
	Decoder   Decoder
	State     State // optional: pins and run records; nil skips both
}

// Options choose what a verify run does.
type Options struct {
	Accept bool     // write each scenario's trace as its new baseline
	Only   []string // scenario names; empty means all
}

// Report is what a run found. The exit code derives from it.
type Report struct {
	Scenarios []ScenarioReport `json:"scenarios"`
	Checks    int              `json:"checks"`
	Failed    int              `json:"failed"`
	Drifted   []string         `json:"drifted,omitempty"`
	// Approved says how the workspace was approved: ApprovedByPin,
	// ApprovedByBase, or empty when nothing is.
	Approved    string   `json:"approved,omitempty"`
	Tampered    []string `json:"tampered,omitempty"` // approved files changed since the approval
	Drafts      []string `json:"drafts,omitempty"`   // new files under intent/ and scenarios/
	DraftFailed int      `json:"draft_failed,omitempty"`
	// Cites lists each requirement that cites the decision it comes from.
	Cites []Citation `json:"cites,omitempty"`
}

// ScenarioReport is one scenario's run, its checks and its drift.
type ScenarioReport struct {
	Name     string        `json:"name"`
	Seconds  float64       `json:"seconds"`
	Exit     int           `json:"exit"`
	Events   int           `json:"events"`
	Results  []CheckResult `json:"results,omitempty"`
	Uncited  []string      `json:"uncited,omitempty"`
	Baseline string        `json:"baseline"` // matched, drifted, missing or written
	Drift    []DiffLine    `json:"drift,omitempty"`
}

// CheckResult is one check's verdict and the trace lines that explain it.
type CheckResult struct {
	Requirement string   `json:"requirement"`
	Text        string   `json:"text"`
	Check       string   `json:"check"`
	Pass        bool     `json:"pass"`
	Draft       bool     `json:"draft,omitempty"` // the requirement is in a draft file
	Evidence    []string `json:"evidence,omitempty"`
}

// Exit codes: 0 every check passes and no trace drifted; 1 a check failed or
// a pinned file changed; 2 only drift. 3, could not run, belongs to the caller.
func (r Report) ExitCode() int {
	switch {
	case r.Failed > 0, len(r.Tampered) > 0:
		return 1
	case len(r.Drifted) > 0:
		return 2
	}
	return 0
}

const evidenceLimit = 5

// Verify runs the scenarios, judges every check against its scenario's trace,
// and diffs each trace against its accepted baseline.
func Verify(ctx context.Context, d Deps, opt Options) (Report, error) {
	var rep Report
	reqs, err := d.Workspace.Requirements()
	if err != nil {
		return rep, err
	}
	scenarios, err := d.Workspace.Scenarios()
	if err != nil {
		return rep, err
	}
	if err := checkScenariosExist(reqs, scenarios, opt.Only); err != nil {
		return rep, err
	}
	ignore, err := d.Workspace.Ignore()
	if err != nil {
		return rep, err
	}
	approval, err := checkApproval(d, opt, &rep)
	if err != nil {
		return rep, err
	}
	draft := draftRequirements(reqs, rep.Drafts)
	var approvedCites map[string]string
	if rep.Cites, approvedCites, err = citations(d, reqs, approval, draft); err != nil {
		return rep, err
	}

	for _, s := range scenarios {
		if len(opt.Only) > 0 && !slices.Contains(opt.Only, s.Name) {
			continue
		}
		run, err := d.Runner.Run(ctx, s)
		if err != nil {
			return rep, fmt.Errorf("scenario %s: %w", s.Name, err)
		}
		events := Normalize(d.Decoder.Decode(run.Output), run.TmpDir, ignore)
		// The exit is part of the trace: a refusal is behaviour too.
		events = append(events, Event{Marker: "scenario.exit", Fields: map[string]string{"code": fmt.Sprint(run.Exit)}})

		sr := ScenarioReport{Name: s.Name, Seconds: run.Took.Seconds(), Exit: run.Exit, Events: len(events)}
		sr.Results = judge(s.Name, reqs, events)
		for i, r := range sr.Results {
			sr.Results[i].Draft = draft[r.Requirement]
			rep.Checks++
			if !r.Pass {
				rep.Failed++
				if draft[r.Requirement] {
					rep.DraftFailed++
				}
			}
		}
		sr.Uncited = uncited(s.Name, reqs, events)

		lines := Lines(events)
		switch old, ok, err := d.Workspace.Baseline(s.Name); {
		case err != nil:
			return rep, err
		case opt.Accept:
			if err := d.Workspace.WriteBaseline(s.Name, lines); err != nil {
				return rep, err
			}
			sr.Baseline = "written"
		case !ok:
			sr.Baseline = "missing"
		default:
			sr.Baseline = "matched"
			for _, op := range Diff(old, lines) {
				if op.Op == " " {
					continue
				}
				op.Reqs = governedBy(s.Name, op.Line, reqs)
				sr.Drift = append(sr.Drift, op)
			}
			if len(sr.Drift) > 0 {
				sr.Baseline = "drifted"
				rep.Drifted = append(rep.Drifted, s.Name)
			}
		}
		rep.Scenarios = append(rep.Scenarios, sr)
	}

	switch {
	case d.State == nil:
	case opt.Accept && rep.Approved != "":
		// Accepting is the person's act: the new baselines join what they
		// approved, as a pin on this branch. Drafts stay drafts.
		digests, err := d.Workspace.Digests()
		if err != nil {
			return rep, err
		}
		if err := d.State.SavePin(Pin{Files: withBaselines(approval.Files, digests), Cites: approvedCites}); err != nil {
			return rep, err
		}
	case !opt.Accept && len(opt.Only) == 0:
		// Only a full run speaks for the tree: a hook reads this record.
		if err := record(d.State, rep); err != nil {
			return rep, err
		}
	}
	return rep, nil
}

// checkApproval compares the workspace with what a person approved.
// Accepting over an approval refuses when anything but a baseline changed:
// that change needs a person's review and a lock, not a side effect of
// accepting traces.
func checkApproval(d Deps, opt Options, rep *Report) (Approval, error) {
	if d.State == nil {
		return Approval{}, nil
	}
	a, ok, err := Approved(d.State)
	if err != nil || !ok {
		return a, err
	}
	rep.Approved = a.By
	digests, err := d.Workspace.Digests()
	if err != nil {
		return a, err
	}
	changed := a.Changed(digests)
	rep.Drafts = a.Drafts(digests)
	if !opt.Accept {
		rep.Tampered = changed
		return a, nil
	}
	var beyond []string
	for _, path := range changed {
		if !strings.HasPrefix(path, "traces/") {
			beyond = append(beyond, path)
		}
	}
	if len(beyond) > 0 {
		return a, fmt.Errorf("approved files changed: %s; review them, then run `telltale lock` before accepting", strings.Join(beyond, ", "))
	}
	return a, nil
}

// withBaselines is approved with every baseline replaced by the current one.
func withBaselines(approved, current map[string]string) map[string]string {
	out := map[string]string{}
	for path, sum := range approved {
		if !strings.HasPrefix(path, "traces/") {
			out[path] = sum
		}
	}
	for path, sum := range current {
		if strings.HasPrefix(path, "traces/") {
			out[path] = sum
		}
	}
	return out
}

// draftRequirements are the ids of the requirements written in draft files.
func draftRequirements(reqs []Requirement, drafts []string) map[string]bool {
	out := map[string]bool{}
	for _, r := range reqs {
		if slices.ContainsFunc(drafts, func(d string) bool { return strings.HasSuffix(filepath.ToSlash(r.Source), "/"+d) }) {
			out[r.ID] = true
		}
	}
	return out
}

func record(st State, rep Report) error {
	tree, err := st.Tree()
	if err != nil {
		return err
	}
	return st.SaveRecord(RunRecord{
		Tree: tree, Exit: rep.ExitCode(), Checks: rep.Checks, Failed: rep.Failed,
		Drifted: rep.Drifted, Tampered: rep.Tampered, Summary: Summary(rep),
		Drafts: rep.Drafts, DraftFailed: rep.DraftFailed, Stale: stale(rep.Cites),
	})
}

// Summary is the report's failures in a few lines: what a hook hands back to
// the session when it refuses to let it stop.
func stale(cites []Citation) []string {
	var out []string
	for _, c := range cites {
		if c.Stale != "" {
			out = append(out, fmt.Sprintf("%s (%s: %s)", c.Requirement, c.Cites, c.Stale))
		}
	}
	return out
}

func Summary(rep Report) string {
	var b strings.Builder
	if len(rep.Tampered) > 0 {
		fmt.Fprintf(&b, "approved files changed: %s\n", strings.Join(rep.Tampered, ", "))
	}
	for _, s := range rep.Scenarios {
		for _, r := range s.Results {
			if r.Pass {
				continue
			}
			draft := ""
			if r.Draft {
				draft = " (draft)"
			}
			fmt.Fprintf(&b, "%s FAIL%s %s — %s\n", r.Requirement, draft, r.Check, r.Text)
			for _, e := range r.Evidence {
				fmt.Fprintf(&b, "    trace: %s\n", e)
			}
		}
	}
	if len(rep.Drifted) > 0 {
		fmt.Fprintf(&b, "trace drift in: %s\n", strings.Join(rep.Drifted, ", "))
	}
	for _, c := range rep.Cites {
		if c.Stale != "" {
			fmt.Fprintf(&b, "%s cites %s: %s\n", c.Requirement, c.Cites, c.Stale)
		}
	}
	fmt.Fprintf(&b, "%d/%d checks pass", rep.Checks-rep.Failed, rep.Checks)
	return b.String()
}

func checkScenariosExist(reqs []Requirement, scenarios []Scenario, only []string) error {
	known := map[string]bool{}
	for _, s := range scenarios {
		known[s.Name] = true
	}
	for _, r := range reqs {
		for _, c := range r.Checks {
			if !known[c.Scenario] {
				return fmt.Errorf("%s:%d: %s names scenario %q, which does not exist", r.Source, c.Line, r.ID, c.Scenario)
			}
		}
	}
	for _, name := range only {
		if !known[name] {
			return fmt.Errorf("no scenario %q", name)
		}
	}
	return nil
}

func judge(scenario string, reqs []Requirement, events []Event) []CheckResult {
	var out []CheckResult
	for _, r := range reqs {
		for _, c := range r.Checks {
			if c.Scenario != scenario {
				continue
			}
			var hits, near []string
			for _, e := range events {
				switch {
				case c.Matches(e):
					hits = append(hits, e.String())
				case e.Marker == c.Marker:
					near = append(near, e.String())
				}
			}
			res := CheckResult{Requirement: r.ID, Text: r.Text, Check: c.String()}
			res.Pass = len(hits) > 0 != c.Absent
			switch {
			case res.Pass:
			case c.Absent:
				res.Evidence = first(hits, evidenceLimit)
			case len(near) == 0:
				res.Evidence = []string{"no " + c.Marker + " line in the trace"}
			default:
				res.Evidence = first(near, evidenceLimit)
			}
			out = append(out, res)
		}
	}
	return out
}

// uncited names the markers a scenario emitted that no requirement checks:
// behaviour nobody asked for, or a requirement nobody wrote down.
func uncited(scenario string, reqs []Requirement, events []Event) []string {
	cited := map[string]bool{"scenario.exit": true}
	for _, r := range reqs {
		for _, c := range r.Checks {
			if c.Scenario == scenario {
				cited[c.Marker] = true
			}
		}
	}
	var loose []string
	for _, e := range events {
		if !cited[e.Marker] && !slices.Contains(loose, e.Marker) {
			loose = append(loose, e.Marker)
		}
	}
	return loose
}

// governedBy names the requirements whose checks read the marker on a line.
func governedBy(scenario, line string, reqs []Requirement) []string {
	marker := line
	for i, ch := range line {
		if ch == ' ' {
			marker = line[:i]
			break
		}
	}
	var ids []string
	for _, r := range reqs {
		for _, c := range r.Checks {
			if c.Scenario == scenario && c.Marker == marker && !slices.Contains(ids, r.ID) {
				ids = append(ids, r.ID)
			}
		}
	}
	return ids
}

func first[T any](s []T, n int) []T {
	return s[:min(n, len(s))]
}
