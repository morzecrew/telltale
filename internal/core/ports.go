package core

import (
	"context"
	"time"
)

// Scenario is a command that drives one behaviour and prints its log.
type Scenario struct {
	Name string
	Path string
}

// Run is what one scenario run produced.
type Run struct {
	Output []byte        // stdout and stderr, in the order they were written
	Exit   int           // the scenario's exit code
	TmpDir string        // the scratch directory the run was given
	Took   time.Duration //
}

// Runner executes a scenario. Adapters decide where: a host shell inside the
// harness's sandbox today, a devcontainer or a docker run later.
type Runner interface {
	Run(ctx context.Context, s Scenario) (Run, error)
}

// Decoder turns a scenario's output into log records, skipping every line
// that is not one. JSON lines today; logfmt or OTLP are further adapters.
type Decoder interface {
	Decode(output []byte) []Record
}

// Workspace holds the repository's intent files, scenarios, ignore rules and
// accepted baselines.
type Workspace interface {
	Requirements() ([]Requirement, error)
	Scenarios() ([]Scenario, error)
	Ignore() (Ignore, error)
	// Baseline returns the accepted trace, and false when none is accepted yet.
	Baseline(scenario string) ([]string, bool, error)
	WriteBaseline(scenario string, lines []string) error
}
