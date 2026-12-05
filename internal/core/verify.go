package core

import (
	"context"
	"fmt"
	"slices"
)

// Deps are the adapters a verify run drives.
type Deps struct {
	Workspace Workspace
	Runner    Runner
	Decoder   Decoder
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
	Evidence    []string `json:"evidence,omitempty"`
}

// Exit codes: 0 every check passes and no trace drifted; 1 a check failed;
// 2 only drift. 3, could not run, belongs to the caller.
func (r Report) ExitCode() int {
	switch {
	case r.Failed > 0:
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
		for _, r := range sr.Results {
			rep.Checks++
			if !r.Pass {
				rep.Failed++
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
	return rep, nil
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
