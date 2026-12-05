package main

import (
	"fmt"
	"io"
	"strings"

	"github.com/morzecrew/telltale/internal/core"
)

// render writes the report for a person, or for a session reading a hook's
// output: verdicts first, the evidence under each failure, drift last.
func render(w io.Writer, rep core.Report) {
	if len(rep.Tampered) > 0 {
		fmt.Fprintf(w, "FAIL pinned files changed since the lock: %s\n     only the person who locked them changes them; they run `telltale lock` again\n\n",
			strings.Join(rep.Tampered, ", "))
	}
	for _, s := range rep.Scenarios {
		fmt.Fprintf(w, "scenario %s  %.1fs  exit %d  %d events\n", s.Name, s.Seconds, s.Exit, s.Events)
		for _, r := range s.Results {
			verdict := "PASS"
			if !r.Pass {
				verdict = "FAIL"
			}
			fmt.Fprintf(w, "  %-10s %s  %s\n", r.Requirement, verdict, r.Check)
			if r.Pass {
				continue
			}
			fmt.Fprintf(w, "        %s\n", r.Text)
			for _, e := range r.Evidence {
				fmt.Fprintf(w, "        trace: %s\n", e)
			}
		}
		if len(s.Uncited) > 0 {
			fmt.Fprintf(w, "        uncited markers: %s\n", strings.Join(s.Uncited, ", "))
		}
		switch s.Baseline {
		case "missing":
			fmt.Fprintln(w, "        no baseline yet: `telltale accept` writes one")
		case "written":
			fmt.Fprintln(w, "        baseline written")
		case "drifted":
			fmt.Fprintln(w, "        trace drifted from its baseline:")
			for _, d := range s.Drift {
				governed := ""
				if len(d.Reqs) > 0 {
					governed = "   [" + strings.Join(d.Reqs, ", ") + "]"
				}
				fmt.Fprintf(w, "        %s %s%s\n", d.Op, d.Line, governed)
			}
		}
	}
	fmt.Fprintf(w, "\n%d/%d checks pass", rep.Checks-rep.Failed, rep.Checks)
	if len(rep.Drifted) > 0 {
		fmt.Fprintf(w, ", trace drift in: %s", strings.Join(rep.Drifted, ", "))
	}
	fmt.Fprintln(w)
}
