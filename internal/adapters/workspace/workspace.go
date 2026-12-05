// Package workspace reads and writes the files telltale keeps in a
// repository, under .telltale/:
//
//	intent/*.md        requirements and their checks, one file per change
//	scenarios/*.sh     commands that drive behaviour and print its log
//	traces/*.trace     accepted baselines, one per scenario
//	ignore             `marker NAME` and `field KEY` lines left out of traces
package workspace

import (
	"bufio"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"

	"github.com/morzecrew/telltale/internal/core"
)

// Dir is the workspace directory, relative to the repository root.
const Dir = ".telltale"

// Cache is the directory inside the workspace for run records: never read as
// workspace content, never pinned.
const Cache = "cache"

// FS implements core.Workspace on the repository's files.
type FS struct {
	Root string
}

func (w FS) path(parts ...string) string {
	return filepath.Join(append([]string{w.Root, Dir}, parts...)...)
}

func (w FS) Requirements() ([]core.Requirement, error) {
	files, err := filepath.Glob(w.path("intent", "*.md"))
	if err != nil {
		return nil, err
	}
	var all []core.Requirement
	for _, f := range files {
		reqs, err := parseFile(f, w.rel(f))
		if err != nil {
			return nil, err
		}
		all = append(all, reqs...)
	}
	return all, nil
}

func parseFile(path, source string) ([]core.Requirement, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	return core.ParseIntent(f, source)
}

func (w FS) Scenarios() ([]core.Scenario, error) {
	files, err := filepath.Glob(w.path("scenarios", "*.sh"))
	if err != nil {
		return nil, err
	}
	out := make([]core.Scenario, len(files))
	for i, f := range files {
		out[i] = core.Scenario{Name: strings.TrimSuffix(filepath.Base(f), ".sh"), Path: f}
	}
	return out, nil
}

func (w FS) Ignore() (core.Ignore, error) {
	var ig core.Ignore
	f, err := os.Open(w.path("ignore"))
	if errors.Is(err, os.ErrNotExist) {
		return ig, nil
	}
	if err != nil {
		return ig, err
	}
	defer f.Close()
	scanner := bufio.NewScanner(f)
	for n := 1; scanner.Scan(); n++ {
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		kind, name, _ := strings.Cut(line, " ")
		name = strings.TrimSpace(name)
		switch {
		case name == "":
			return ig, fmt.Errorf("%s/ignore:%d: %q names nothing", Dir, n, line)
		case kind == "marker":
			ig.Markers = append(ig.Markers, name)
		case kind == "field":
			ig.Fields = append(ig.Fields, name)
		default:
			return ig, fmt.Errorf("%s/ignore:%d: %q is neither `marker NAME` nor `field KEY`", Dir, n, line)
		}
	}
	return ig, scanner.Err()
}

func (w FS) Baseline(scenario string) ([]string, bool, error) {
	raw, err := os.ReadFile(w.path("traces", scenario+".trace"))
	if errors.Is(err, os.ErrNotExist) {
		return nil, false, nil
	}
	if err != nil {
		return nil, false, err
	}
	text := strings.TrimRight(string(raw), "\n")
	if text == "" {
		return []string{}, true, nil
	}
	return strings.Split(text, "\n"), true, nil
}

func (w FS) WriteBaseline(scenario string, lines []string) error {
	path := w.path("traces", scenario+".trace")
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	return os.WriteFile(path, []byte(strings.Join(lines, "\n")+"\n"), 0o644)
}

func (w FS) rel(path string) string {
	if r, err := filepath.Rel(w.Root, path); err == nil {
		return r
	}
	return path
}

// Digests hashes every file under the workspace directory but the cache,
// keyed by its path relative to that directory, with forward slashes.
func (w FS) Digests() (map[string]string, error) {
	out := map[string]string{}
	base := w.path()
	cache := w.path(Cache)
	err := filepath.WalkDir(base, func(path string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.IsDir() {
			if path == cache {
				return filepath.SkipDir
			}
			return nil
		}
		raw, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		rel, err := filepath.Rel(base, path)
		if err != nil {
			return err
		}
		sum := sha256.Sum256(raw)
		out[filepath.ToSlash(rel)] = hex.EncodeToString(sum[:])
		return nil
	})
	if errors.Is(err, os.ErrNotExist) {
		return out, nil
	}
	return out, err
}
