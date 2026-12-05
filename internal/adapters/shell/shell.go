// Package shell runs a scenario as a bash script on the host, in the
// repository root, with a fresh scratch directory it removes afterwards.
//
// Isolation is the harness's: under Claude Code the command runs inside its
// sandbox. This adapter adds none of its own.
package shell

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"time"

	"github.com/morzecrew/telltale/internal/core"
)

// DefaultTimeout bounds one scenario.
const DefaultTimeout = 10 * time.Minute

// Runner implements core.Runner.
type Runner struct {
	Root    string
	Timeout time.Duration
}

func (r Runner) Run(ctx context.Context, s core.Scenario) (core.Run, error) {
	tmp, err := os.MkdirTemp("", "telltale-")
	if err != nil {
		return core.Run{}, err
	}
	defer os.RemoveAll(tmp)

	timeout := r.Timeout
	if timeout == 0 {
		timeout = DefaultTimeout
	}
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()

	var out bytes.Buffer
	cmd := exec.CommandContext(ctx, "bash", s.Path)
	cmd.Dir = r.Root
	cmd.Env = append(os.Environ(), "TELLTALE_TMP="+tmp, "TELLTALE_ROOT="+r.Root)
	cmd.Stdout, cmd.Stderr = &out, &out // one writer keeps the two streams' order
	ownGroup(cmd)
	cmd.WaitDelay = 5 * time.Second
	start := time.Now()
	runErr := cmd.Run()
	run := core.Run{Output: out.Bytes(), TmpDir: tmp, Took: time.Since(start)}

	if ctx.Err() != nil {
		return run, fmt.Errorf("timed out after %s", timeout)
	}
	var exitErr *exec.ExitError
	switch {
	case errors.As(runErr, &exitErr):
		run.Exit = exitErr.ExitCode()
	case runErr != nil:
		return run, runErr
	}
	return run, nil
}
