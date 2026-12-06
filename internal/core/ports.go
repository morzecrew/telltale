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
	// Digests returns a sha256 for every file in the workspace, keyed by its
	// workspace-relative path: what a pin records and later compares.
	Digests() (map[string]string, error)
	// RepoFile reads a file of the repository the workspace is in, by its
	// path from the repository root, and false when there is none.
	RepoFile(path string) ([]byte, bool, error)
}

// State is where a repository keeps what is not committed: the pin a person
// approved for the current branch, and the record of each verify run.
type State interface {
	// Pin returns the current branch's pin, and false when it has none.
	Pin() (Pin, bool, error)
	SavePin(Pin) error
	RemovePin() error
	// BaseFiles returns the commit the branch was cut from and the workspace
	// files on it, and false when there is no base or it has none.
	BaseFiles() (string, map[string]string, bool, error)
	// FileAt reads a repository file as a commit holds it, and false when it
	// holds none.
	FileAt(ref, path string) ([]byte, bool, error)
	// Tree names the working tree's content: equal trees, equal names.
	Tree() (string, error)
	SaveRecord(RunRecord) error
	// Record returns the last verify run on a tree, and false when none ran.
	Record(tree string) (RunRecord, bool, error)
}

// RunRecord is what a verify run left for a hook to read: on which tree it
// ran and what it found.
type RunRecord struct {
	Tree     string   `json:"tree"`
	Exit     int      `json:"exit"`
	Checks   int      `json:"checks"`
	Failed   int      `json:"failed"`
	Drifted  []string `json:"drifted,omitempty"`
	Tampered []string `json:"tampered,omitempty"`
	// Drafts are the workspace files nobody approved yet; DraftFailed counts
	// the failing checks of the requirements they hold.
	Drafts      []string `json:"drafts,omitempty"`
	DraftFailed int      `json:"draft_failed,omitempty"`
	// Stale names each requirement whose cited decision no longer backs it.
	Stale   []string `json:"stale,omitempty"`
	Summary string   `json:"summary"` // the failing checks, for a hook to quote
}
