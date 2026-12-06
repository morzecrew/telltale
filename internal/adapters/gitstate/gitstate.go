// Package gitstate keeps telltale's uncommitted state for a git repository.
//
// A pin is written by a person, outside any sandbox, so it lives in the git
// directory shared by every worktree of the repository, out of a sandboxed
// session's reach where the sandbox allows writes to the worktree only:
//
//	<git-common-dir>/telltale/pins/<branch>.json
//
// Run records are written by `telltale verify`, which a session runs inside
// its sandbox, so they live in the worktree, in a cache directory that
// ignores itself:
//
//	<Cache>/runs/<tree>.json
//	<Cache>/sessions/<id>.json
//
// The workspace files on the base a branch was cut from were approved when
// they were merged; they are read from git, never written.
package gitstate

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"

	"github.com/morzecrew/telltale/internal/core"
)

// Git implements core.State for the repository whose top level is Root.
type Git struct {
	Root  string
	Cache string // the self-ignoring directory for run records and sessions
	// PinDir, when set, holds this repository's pins in place of the git
	// directory: for a git directory telltale cannot write, as in a sandbox
	// that mounts it read-only.
	PinDir string
	// Detached, when set, is the branch a detached HEAD pins under: for a
	// sandbox or a CI job that checks out a commit rather than a branch. A
	// checked-out branch is never renamed by it.
	Detached string
	// Workspace is the workspace directory relative to Root.
	Workspace string
	// BaseRef, when set, names the base commit instead of the merge base with
	// the remote's default branch: for a checkout with no remote.
	BaseRef string
}

// TopLevel is the top level of the git repository dir is in.
func TopLevel(dir string) (string, error) {
	return Git{Root: dir}.git("", "rev-parse", "--show-toplevel")
}

func (g Git) git(stdin string, args ...string) (string, error) {
	out, err := g.gitBytes(stdin, args...)
	return strings.TrimRight(string(out), "\n"), err
}

func (g Git) gitBytes(stdin string, args ...string) ([]byte, error) {
	cmd := exec.Command("git", args...)
	cmd.Dir = g.Root
	// Reading state must not take the index lock a concurrent git holds.
	cmd.Env = append(os.Environ(), "GIT_OPTIONAL_LOCKS=0")
	cmd.Stdin = strings.NewReader(stdin)
	var out, errb bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &errb
	if err := cmd.Run(); err != nil {
		return nil, fmt.Errorf("git %s: %v: %s", strings.Join(args, " "), err, strings.TrimSpace(errb.String()))
	}
	return out.Bytes(), nil
}

// Dir is where pins live. A session's file tools have no business there.
func (g Git) Dir() (string, error) {
	if g.PinDir != "" {
		return g.PinDir, nil
	}
	common, err := g.git("", "rev-parse", "--git-common-dir")
	if err != nil {
		return "", err
	}
	if !filepath.IsAbs(common) {
		common = filepath.Join(g.Root, common)
	}
	return filepath.Join(common, "telltale"), nil
}

// ErrDetached is returned for a detached HEAD with no Detached branch named.
var ErrDetached = errors.New("HEAD is detached: pinning needs a branch")

// Branch is the checked-out branch, unborn ones included.
func (g Git) Branch() (string, error) {
	b, err := g.git("", "symbolic-ref", "--short", "-q", "HEAD")
	if err != nil || b == "" {
		if _, rerr := g.git("", "rev-parse", "--git-dir"); rerr != nil {
			return "", rerr // not a repository at all
		}
		if g.Detached != "" {
			return g.Detached, nil
		}
		return "", ErrDetached
	}
	return b, nil
}

func (g Git) pinPath() (string, error) {
	branch, err := g.Branch()
	if err != nil {
		return "", err
	}
	dir, err := g.Dir()
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, "pins", url.PathEscape(branch)+".json"), nil
}

func (g Git) Pin() (core.Pin, bool, error) {
	var pin core.Pin
	path, err := g.pinPath()
	if errors.Is(err, ErrDetached) {
		return pin, false, nil // a detached HEAD is never pinned
	}
	if err != nil {
		return pin, false, err
	}
	ok, err := readJSON(path, &pin)
	return pin, ok, err
}

func (g Git) SavePin(pin core.Pin) error {
	path, err := g.pinPath()
	if err != nil {
		return err
	}
	if pin.Branch == "" {
		pin.Branch, _ = g.Branch()
	}
	return writeJSON(path, pin)
}

func (g Git) RemovePin() error {
	path, err := g.pinPath()
	if err != nil {
		return err
	}
	if err := os.Remove(path); err != nil && !errors.Is(err, os.ErrNotExist) {
		return err
	}
	return nil
}

// Tree names the working tree's content: the paths git tracks or would add,
// each with its blob id. Committing or staging does not change the name;
// editing, adding or deleting a file does. It writes nothing, not even an
// object, so it works where a sandbox keeps the git directory read-only.
//
// shortcut: file modes are not part of the name, so a chmod alone does not
// ask for a new verify run; include them if a scenario ever depends on one.
func (g Git) Tree() (string, error) {
	staged, err := g.git("", "ls-files", "-s", "-z")
	if err != nil {
		return "", err
	}
	ids := map[string]string{}
	for _, rec := range strings.Split(staged, "\x00") {
		meta, path, ok := strings.Cut(rec, "\t") // "<mode> <oid> <stage>\t<path>"
		if f := strings.Fields(meta); ok && len(f) == 3 {
			ids[path] = f[1]
		}
	}

	status, err := g.git("", "status", "--porcelain=v2", "-z", "--untracked-files=all", "--no-renames")
	if err != nil {
		return "", err
	}
	var dirty []string
	for _, rec := range strings.Split(status, "\x00") {
		var path string
		switch {
		case strings.HasPrefix(rec, "1 "): // 1 XY sub mH mI mW hH hI path
			f := strings.SplitN(rec, " ", 9)
			if len(f) < 9 || f[1][1] == '.' {
				continue // the worktree matches the index
			}
			path = f[8]
		case strings.HasPrefix(rec, "u "): // u XY sub m1 m2 m3 mW h1 h2 h3 path
			if f := strings.SplitN(rec, " ", 11); len(f) == 11 {
				path = f[10]
			}
		case strings.HasPrefix(rec, "? "):
			path = rec[2:]
		}
		if path == "" {
			continue
		}
		switch info, err := os.Lstat(filepath.Join(g.Root, path)); {
		case errors.Is(err, os.ErrNotExist):
			delete(ids, path)
		case err != nil:
			return "", err
		case info.Mode().IsRegular() && !strings.Contains(path, "\n"):
			dirty = append(dirty, path)
		}
	}
	if len(dirty) > 0 {
		// Without -w, hash-object computes ids and stores nothing.
		out, err := g.git(strings.Join(dirty, "\n")+"\n", "hash-object", "--stdin-paths")
		if err != nil {
			return "", err
		}
		oids := strings.Split(out, "\n")
		if len(oids) != len(dirty) {
			return "", fmt.Errorf("git hash-object: %d ids for %d paths", len(oids), len(dirty))
		}
		for i, path := range dirty {
			ids[path] = oids[i]
		}
	}

	paths := make([]string, 0, len(ids))
	for p := range ids {
		paths = append(paths, p)
	}
	slices.Sort(paths)
	h := sha256.New()
	for _, p := range paths {
		fmt.Fprintf(h, "%s\x00%s\x00", p, ids[p])
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// shortcut: one record per tree, never pruned; prune by age once a
// repository's cache grows past a few hundred files.
func (g Git) SaveRecord(r core.RunRecord) error {
	if err := g.ensureCache(); err != nil {
		return err
	}
	return writeJSON(filepath.Join(g.Cache, "runs", r.Tree+".json"), r)
}

func (g Git) Record(tree string) (core.RunRecord, bool, error) {
	var r core.RunRecord
	ok, err := readJSON(filepath.Join(g.Cache, "runs", tree+".json"), &r)
	return r, ok, err
}

// LoadSession reads what a harness remembered about one of its sessions.
func (g Git) LoadSession(id string, v any) (bool, error) {
	return readJSON(g.sessionPath(id), v)
}

func (g Git) SaveSession(id string, v any) error {
	if err := g.ensureCache(); err != nil {
		return err
	}
	return writeJSON(g.sessionPath(id), v)
}

func (g Git) sessionPath(id string) string {
	if id == "" {
		id = "unknown"
	}
	return filepath.Join(g.Cache, "sessions", url.PathEscape(id)+".json")
}

// ensureCache makes the cache directory ignore itself before anything is
// written to it, so its files never change a tree's name.
func (g Git) ensureCache() error {
	if g.Cache == "" {
		return errors.New("gitstate: no cache directory")
	}
	if err := os.MkdirAll(g.Cache, 0o755); err != nil {
		return err
	}
	ignore := filepath.Join(g.Cache, ".gitignore")
	if _, err := os.Stat(ignore); err == nil {
		return nil
	}
	return os.WriteFile(ignore, []byte("*\n"), 0o644)
}

func readJSON(path string, v any) (bool, error) {
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	if err := json.Unmarshal(raw, v); err != nil {
		return false, fmt.Errorf("%s: %w", path, err)
	}
	return true, nil
}

func writeJSON(path string, v any) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	raw, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, append(raw, '\n'), 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// Base is the commit the branch was cut from: BaseRef when set, else the merge
// base of HEAD with the remote's default branch. A local branch is never the
// base, since a session can commit to one. Empty when there is none.
func (g Git) Base() (string, error) {
	if g.BaseRef != "" {
		return g.git("", "rev-parse", "--verify", "-q", g.BaseRef+"^{commit}")
	}
	remote := g.defaultRemote()
	if remote == "" {
		return "", nil
	}
	base, err := g.git("", "merge-base", "HEAD", remote)
	if err != nil {
		return "", nil // no HEAD yet, or no history in common
	}
	return base, nil
}

func (g Git) defaultRemote() string {
	if ref, err := g.git("", "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"); err == nil && ref != "" {
		return ref
	}
	for _, ref := range []string{"origin/main", "origin/master"} {
		if _, err := g.git("", "rev-parse", "--verify", "-q", "refs/remotes/"+ref); err == nil {
			return ref
		}
	}
	return ""
}

func (g Git) workspace() string {
	if g.Workspace == "" {
		return ".telltale"
	}
	return g.Workspace
}

// BaseFiles returns the base commit and a sha256 for every workspace file on
// it, the cache excepted, keyed like the workspace's own digests.
func (g Git) BaseFiles() (string, map[string]string, bool, error) {
	base, err := g.Base()
	if err != nil || base == "" {
		return "", nil, false, err
	}
	prefix := filepath.ToSlash(g.workspace()) + "/"
	list, err := g.gitBytes("", "ls-tree", "-r", "-z", "--full-tree", base, prefix)
	if err != nil {
		return "", nil, false, err
	}
	var paths, objects []string
	for _, entry := range strings.Split(string(list), "\x00") {
		meta, path, ok := strings.Cut(entry, "\t")
		fields := strings.Fields(meta)
		if !ok || len(fields) != 3 || fields[1] != "blob" {
			continue
		}
		rel := strings.TrimPrefix(path, prefix)
		if strings.HasPrefix(rel, "cache/") {
			continue
		}
		paths, objects = append(paths, rel), append(objects, fields[2])
	}
	if len(paths) == 0 {
		return base, nil, false, nil
	}
	raw, err := g.gitBytes(strings.Join(objects, "\n")+"\n", "cat-file", "--batch")
	if err != nil {
		return "", nil, false, err
	}
	files := map[string]string{}
	for i, path := range paths {
		// Each object is `<oid> blob <size>\n<content>\n`.
		header, rest, ok := bytes.Cut(raw, []byte("\n"))
		fields := strings.Fields(string(header))
		if !ok || len(fields) != 3 || fields[0] != objects[i] {
			return "", nil, false, fmt.Errorf("git cat-file: unexpected header %q", header)
		}
		var size int
		if _, err := fmt.Sscan(fields[2], &size); err != nil || size+1 > len(rest) {
			return "", nil, false, fmt.Errorf("git cat-file: bad size in %q", header)
		}
		sum := sha256.Sum256(rest[:size])
		files[path] = hex.EncodeToString(sum[:])
		raw = rest[size+1:]
	}
	return base, files, true, nil
}

// Pristine reports whether the working tree is the base itself: HEAD is base,
// and nothing is modified or untracked.
// FileAt reads a repository file as the commit ref holds it.
func (g Git) FileAt(ref, path string) ([]byte, bool, error) {
	object := ref + ":" + filepath.ToSlash(path)
	if _, err := g.git("", "cat-file", "-e", object); err != nil {
		return nil, false, nil // no such file on the commit
	}
	raw, err := g.gitBytes("", "cat-file", "blob", object)
	return raw, err == nil, err
}

func (g Git) Pristine(base string) (bool, error) {
	head, err := g.git("", "rev-parse", "HEAD")
	if err != nil || head != base {
		return false, err
	}
	status, err := g.git("", "status", "--porcelain", "--untracked-files=all")
	return status == "", err
}
