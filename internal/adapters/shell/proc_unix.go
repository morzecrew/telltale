//go:build unix

package shell

import (
	"os/exec"
	"syscall"
)

// ownGroup runs the scenario in its own process group, so a timeout kills
// every process it started: a child left holding the output pipe would
// otherwise keep Wait blocked until it exits on its own.
func ownGroup(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	cmd.Cancel = func() error { return syscall.Kill(-cmd.Process.Pid, syscall.SIGKILL) }
}
