package shell

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/morzecrew/telltale/internal/core"
)

func script(t *testing.T, body string) core.Scenario {
	t.Helper()
	path := filepath.Join(t.TempDir(), "s.sh")
	if err := os.WriteFile(path, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
	return core.Scenario{Name: "s", Path: path}
}

func TestRunKeepsOrderExitAndScratch(t *testing.T) {
	root := t.TempDir()
	s := script(t, `echo one; echo two >&2; echo "$TELLTALE_TMP" > "$TELLTALE_TMP/seen"; pwd; echo "$TELLTALE_TMP"; exit 3`)
	run, err := Runner{Root: root}.Run(context.Background(), s)
	if err != nil {
		t.Fatal(err)
	}
	lines := strings.Split(strings.TrimSpace(string(run.Output)), "\n")
	if len(lines) != 4 || lines[0] != "one" || lines[1] != "two" || lines[2] != root || lines[3] != run.TmpDir {
		t.Fatalf("output %q (tmp %s)", lines, run.TmpDir)
	}
	if run.Exit != 3 {
		t.Fatalf("exit %d", run.Exit)
	}
	if _, err := os.Stat(run.TmpDir); !os.IsNotExist(err) {
		t.Fatalf("scratch dir left behind: %v", err)
	}
}

func TestRunTimesOut(t *testing.T) {
	_, err := Runner{Root: t.TempDir(), Timeout: 200 * time.Millisecond}.Run(context.Background(), script(t, "sleep 5"))
	if err == nil || !strings.Contains(err.Error(), "timed out") {
		t.Fatalf("err %v", err)
	}
}
