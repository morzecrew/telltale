package gitstate

import (
	"crypto/sha256"
	"encoding/hex"
	"maps"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/morzecrew/telltale/internal/core"
)

func repo(t *testing.T) string {
	t.Helper()
	root := t.TempDir()
	run(t, root, "init", "-q", "-b", "main")
	return root
}

func run(t *testing.T, root string, args ...string) string {
	t.Helper()
	cmd := exec.Command("git", append([]string{"-c", "user.name=t", "-c", "user.email=t@example.com"}, args...)...)
	cmd.Dir = root
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("git %v: %v\n%s", args, err, out)
	}
	return string(out)
}

func write(t *testing.T, root, rel, body string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(filepath.Join(root, rel)), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, rel), []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func state(root string) Git {
	return Git{Root: root, Cache: filepath.Join(root, ".telltale", "cache")}
}

func TestPinRoundTripPerBranch(t *testing.T) {
	root := repo(t)
	g := state(root)
	if _, ok, err := g.Pin(); ok || err != nil {
		t.Fatalf("fresh repo pinned: ok=%v err=%v", ok, err)
	}
	if err := g.SavePin(core.Pin{Branch: "main", Files: map[string]string{"intent/a.md": "1"}}); err != nil {
		t.Fatal(err)
	}
	pin, ok, err := g.Pin()
	if !ok || err != nil || pin.Files["intent/a.md"] != "1" {
		t.Fatalf("pin %+v ok=%v err=%v", pin, ok, err)
	}

	write(t, root, "f", "x")
	run(t, root, "add", "f")
	run(t, root, "commit", "-q", "-m", "c")
	run(t, root, "switch", "-q", "-c", "feat/other")
	if _, ok, _ := g.Pin(); ok {
		t.Fatal("a pin leaked to another branch")
	}
	run(t, root, "switch", "-q", "--detach", "main")
	if _, ok, err := g.Pin(); ok || err != nil {
		t.Fatalf("detached HEAD: ok=%v err=%v", ok, err)
	}
	if err := g.SavePin(core.Pin{}); err == nil {
		t.Fatal("pinned a detached HEAD")
	}
	run(t, root, "switch", "-q", "main")
	if err := g.RemovePin(); err != nil {
		t.Fatal(err)
	}
	if _, ok, _ := g.Pin(); ok {
		t.Fatal("pin survived removal")
	}
}

func TestTreeFollowsContentNotIndex(t *testing.T) {
	root := repo(t)
	g := state(root)
	write(t, root, ".gitignore", "build/\n")
	write(t, root, "a.go", "package a\n")
	run(t, root, "add", ".")
	run(t, root, "commit", "-q", "-m", "c")

	first, err := g.Tree()
	if err != nil {
		t.Fatal(err)
	}
	os.MkdirAll(filepath.Join(root, "build"), 0o755)
	write(t, root, "build/out", "ignored")
	if same, _ := g.Tree(); same != first {
		t.Fatal("an ignored file changed the tree")
	}
	if err := g.SaveRecord(core.RunRecord{Tree: first}); err != nil {
		t.Fatal(err)
	}
	if same, _ := g.Tree(); same != first {
		t.Fatal("a run record changed the tree")
	}

	write(t, root, "new.go", "package a\n") // untracked counts
	withNew, _ := g.Tree()
	if withNew == first {
		t.Fatal("an untracked file did not change the tree")
	}
	if status := run(t, root, "status", "--porcelain"); status != "?? new.go\n" {
		t.Fatalf("the real index moved: %q", status)
	}
	run(t, root, "add", "new.go")
	if staged, _ := g.Tree(); staged != withNew {
		t.Fatal("staging changed the tree")
	}
	run(t, root, "commit", "-q", "-m", "c2")
	if committed, _ := g.Tree(); committed != withNew {
		t.Fatal("committing changed the tree")
	}

	write(t, root, "a.go", "package b\n") // an edit counts
	edited, _ := g.Tree()
	if edited == withNew {
		t.Fatal("an edit did not change the tree")
	}
	os.Remove(filepath.Join(root, "a.go")) // so does a deletion
	if deleted, _ := g.Tree(); deleted == edited || deleted == withNew {
		t.Fatal("a deletion did not change the tree")
	}
	write(t, root, "a.go", "package a\n")
	if back, _ := g.Tree(); back != withNew {
		t.Fatal("equal content, different tree")
	}
}

func TestSessionRoundTrip(t *testing.T) {
	g := state(repo(t))
	var got struct{ Blocks int }
	if ok, err := g.LoadSession("../x", &got); ok || err != nil {
		t.Fatalf("ok=%v err=%v", ok, err)
	}
	if err := g.SaveSession("../x", struct{ Blocks int }{2}); err != nil {
		t.Fatal(err)
	}
	if ok, err := g.LoadSession("../x", &got); !ok || err != nil || got.Blocks != 2 {
		t.Fatalf("got %+v ok=%v err=%v", got, ok, err)
	}
	if _, err := os.Stat(filepath.Join(g.Cache, "sessions", "..%2Fx.json")); err != nil {
		t.Fatalf("session id not escaped: %v", err)
	}
}

func TestRecordRoundTrip(t *testing.T) {
	g := state(repo(t))
	if _, ok, err := g.Record("abc"); ok || err != nil {
		t.Fatalf("ok=%v err=%v", ok, err)
	}
	if err := g.SaveRecord(core.RunRecord{Tree: "abc", Exit: 1, Summary: "R-1 FAIL"}); err != nil {
		t.Fatal(err)
	}
	r, ok, err := g.Record("abc")
	if !ok || err != nil || r.Exit != 1 || r.Summary != "R-1 FAIL" {
		t.Fatalf("record %+v ok=%v err=%v", r, ok, err)
	}
}

func TestDetachedNamesTheBranch(t *testing.T) {
	root := repo(t)
	write(t, root, "f", "x")
	run(t, root, "add", "f")
	run(t, root, "commit", "-q", "-m", "c")
	g := state(root)
	g.Detached = "sandbox"
	if b, err := g.Branch(); err != nil || b != "main" {
		t.Fatalf("a checked-out branch was renamed: %q %v", b, err)
	}
	run(t, root, "switch", "-q", "--detach", "main")
	if b, err := g.Branch(); err != nil || b != "sandbox" {
		t.Fatalf("detached branch %q err %v", b, err)
	}
	if err := g.SavePin(core.Pin{Branch: "sandbox", Files: map[string]string{"a": "1"}}); err != nil {
		t.Fatal(err)
	}
	if _, ok, err := g.Pin(); !ok || err != nil {
		t.Fatalf("pin under the named branch: ok=%v err=%v", ok, err)
	}
	if _, ok, _ := state(root).Pin(); ok {
		t.Fatal("a detached HEAD read a pin without a branch named")
	}
}

func TestPinDirReplacesTheGitDirectory(t *testing.T) {
	root := repo(t)
	g := state(root)
	g.PinDir = filepath.Join(t.TempDir(), "pins-here")
	if dir, err := g.Dir(); err != nil || dir != g.PinDir {
		t.Fatalf("dir %q err %v", dir, err)
	}
	if err := g.SavePin(core.Pin{Branch: "main", Files: map[string]string{"a": "1"}}); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(g.PinDir, "pins", "main.json")); err != nil {
		t.Fatalf("pin not under PinDir: %v", err)
	}
	if _, err := os.Stat(filepath.Join(root, ".git", "telltale")); !os.IsNotExist(err) {
		t.Fatalf("the git directory was written: %v", err)
	}
	if _, ok, _ := state(root).Pin(); ok {
		t.Fatal("a pin under PinDir was read without it")
	}
}

func TestBaseIsTheMergeBaseWithTheRemote(t *testing.T) {
	root := repo(t)
	g := state(root)
	write(t, root, ".telltale/intent/0001-a.yaml", "approved\n")
	write(t, root, ".telltale/cache/runs/x.json", "{}\n")
	run(t, root, "add", "-f", ".")
	run(t, root, "commit", "-q", "-m", "merged")
	if base, err := g.Base(); err != nil || base != "" {
		t.Fatalf("no remote yet, base %q err %v", base, err)
	}
	merged := strings.TrimSpace(run(t, root, "rev-parse", "HEAD"))
	run(t, root, "update-ref", "refs/remotes/origin/main", "HEAD")
	run(t, root, "switch", "-q", "-c", "feat")
	write(t, root, ".telltale/intent/0001-a.yaml", "edited on the branch\n")
	run(t, root, "commit", "-qam", "a session's commit is no base")
	if base, err := g.Base(); err != nil || base != merged {
		t.Fatalf("base %q want %q err %v", base, merged, err)
	}
	ref, files, ok, err := g.BaseFiles()
	if err != nil || !ok || ref != merged || len(files) != 1 {
		t.Fatalf("ref %q files %v ok %v err %v", ref, files, ok, err)
	}
	run(t, root, "checkout", "-q", merged, "--", ".telltale/intent/0001-a.yaml")
	digests := map[string]string{}
	sum := sha256.Sum256([]byte("approved\n"))
	digests["intent/0001-a.yaml"] = hex.EncodeToString(sum[:])
	if !maps.Equal(files, digests) {
		t.Fatalf("base files %v, want the workspace's own digests %v", files, digests)
	}

	g.BaseRef = "HEAD"
	if base, _ := g.Base(); base == merged {
		t.Fatal("BaseRef ignored")
	}
}

func TestPristine(t *testing.T) {
	root := repo(t)
	g := state(root)
	write(t, root, "f", "x")
	run(t, root, "add", "f")
	run(t, root, "commit", "-q", "-m", "c")
	head := strings.TrimSpace(run(t, root, "rev-parse", "HEAD"))
	if ok, err := g.Pristine(head); !ok || err != nil {
		t.Fatalf("clean tree at its base: %v %v", ok, err)
	}
	write(t, root, "g", "untracked")
	if ok, _ := g.Pristine(head); ok {
		t.Fatal("an untracked file left the tree pristine")
	}
	if ok, _ := g.Pristine("0000000000000000000000000000000000000000"); ok {
		t.Fatal("a tree off its base was pristine")
	}
}

func TestFileAt(t *testing.T) {
	root := repo(t)
	g := state(root)
	write(t, root, "docs/d.md", "then\n")
	run(t, root, "add", ".")
	run(t, root, "commit", "-q", "-m", "c")
	head := strings.TrimSpace(run(t, root, "rev-parse", "HEAD"))
	write(t, root, "docs/d.md", "now\n")
	if raw, ok, err := g.FileAt(head, "docs/d.md"); !ok || err != nil || string(raw) != "then\n" {
		t.Fatalf("file at head: %q %v %v", raw, ok, err)
	}
	if _, ok, err := g.FileAt(head, "docs/none.md"); ok || err != nil {
		t.Fatalf("missing file: %v %v", ok, err)
	}
}
