package core

import (
	"slices"
)

// Pin is the state of the workspace a person approved: a digest for every
// file under the workspace directory. While a branch is pinned, any change to
// those files that the person did not make is tampering.
type Pin struct {
	Branch string            `json:"branch"`
	Files  map[string]string `json:"files"` // workspace-relative path → sha256
}

// Changed lists the paths whose digest differs from the pin, including files
// added or removed since, sorted.
func (p Pin) Changed(current map[string]string) []string {
	var out []string
	for path, sum := range p.Files {
		if current[path] != sum {
			out = append(out, path)
		}
	}
	for path := range current {
		if _, ok := p.Files[path]; !ok {
			out = append(out, path)
		}
	}
	slices.Sort(out)
	return out
}
