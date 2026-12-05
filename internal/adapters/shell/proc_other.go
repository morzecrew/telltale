//go:build !unix

package shell

import "os/exec"

// ownGroup is a no-op where process groups are not available; WaitDelay
// still bounds how long a lingering child can hold the run open.
func ownGroup(*exec.Cmd) {}
