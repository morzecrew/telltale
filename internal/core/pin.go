package core

import (
	"slices"
	"strings"
)

// Pin is the state of the workspace a person approved with `telltale lock`:
// a digest for every file under the workspace directory, for one branch.
type Pin struct {
	Branch string            `json:"branch"`
	Files  map[string]string `json:"files"`           // workspace-relative path → sha256
	Cites  map[string]string `json:"cites,omitempty"` // citation → SectionDigest of what it cited
}

// Approval is what a person approved, and how: a pin they locked on this
// branch, or the workspace files on the base the branch was cut from, which
// they approved when they merged them.
type Approval struct {
	By    string            // ApprovedByPin or ApprovedByBase
	Ref   string            // the pinned branch, or the base commit
	Files map[string]string // workspace-relative path → sha256
	// Cites holds, for a pin, what each citation's section read when it was
	// locked; for the base, the base itself holds the sections.
	Cites map[string]string
}

const (
	ApprovedByPin  = "pin"
	ApprovedByBase = "base"
)

// A new file under these directories is a draft: a requirement nobody has
// approved yet, or a scenario for one. It changes nothing approved. A new
// file anywhere else, an ignore file or a baseline, changes how approved
// checks are judged, so it is a change like any other.
var draftable = []string{"intent/", "scenarios/"}

func isDraftable(path string) bool {
	return slices.ContainsFunc(draftable, func(dir string) bool { return strings.HasPrefix(path, dir) })
}

// Approved is what is approved on this branch: its pin when a person locked
// one, which covers the whole workspace, else the workspace files on the
// base. False when neither exists.
func Approved(st State) (Approval, bool, error) {
	pin, pinned, err := st.Pin()
	if err != nil {
		return Approval{}, false, err
	}
	if pinned {
		return Approval{By: ApprovedByPin, Ref: pin.Branch, Files: pin.Files, Cites: pin.Cites}, true, nil
	}
	ref, files, ok, err := st.BaseFiles()
	if err != nil || !ok {
		return Approval{}, false, err
	}
	return Approval{By: ApprovedByBase, Ref: ref, Files: files}, true, nil
}

// Changed lists, sorted, the approved files that differ now or are gone, and
// the new files that are not drafts.
func (a Approval) Changed(current map[string]string) []string {
	var out []string
	for path, sum := range a.Files {
		if current[path] != sum {
			out = append(out, path)
		}
	}
	for path := range current {
		if _, ok := a.Files[path]; !ok && !isDraftable(path) {
			out = append(out, path)
		}
	}
	slices.Sort(out)
	return out
}

// Drafts lists, sorted, the new files under intent/ and scenarios/.
func (a Approval) Drafts(current map[string]string) []string {
	var out []string
	for path := range current {
		if _, ok := a.Files[path]; !ok && isDraftable(path) {
			out = append(out, path)
		}
	}
	slices.Sort(out)
	return out
}

// Protects reports whether a session may not write path, relative to the
// workspace: an approved file, or a new one outside intent/ and scenarios/.
func (a Approval) Protects(path string) bool {
	_, ok := a.Files[path]
	return ok || !isDraftable(path)
}
