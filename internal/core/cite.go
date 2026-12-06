package core

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"path"
	"regexp"
	"strings"
	"unicode"
)

// A requirement cites the decision it comes from, `path#anchor`: a file in
// the repository, relative to its root, and optionally one section of it.
// telltale owns no design-document format, so an anchor resolves in the two
// shapes decisions are commonly written in: a Markdown heading, by the slug
// a forge links it with, and a YAML entry, by its `id`. Without an anchor the
// citation is the whole file.

// Citation is a requirement's cited section as the report shows it.
type Citation struct {
	Requirement string `json:"requirement"`
	Cites       string `json:"cites"`
	// Grade is the grade the cited section gives its decision, LOCKED,
	// ASSUMED or OPEN, written `grade: X`; empty when it gives none.
	Grade string `json:"grade,omitempty"`
	// Stale says why the citation no longer backs an approved requirement:
	// the section changed since the approval, or it cannot be found.
	Stale string `json:"stale,omitempty"`

	digest string // the section's SectionDigest now, empty when it cannot be found
}

const (
	StaleChanged  = "changed since approved"
	staleNotFound = "not found: "
)

// SplitCite splits a citation into its file and its anchor.
func SplitCite(cite string) (file, anchor string) {
	file, anchor, _ = strings.Cut(cite, "#")
	return file, anchor
}

// Section returns the part of a file's content an anchor names, or all of it
// when the anchor is empty.
func Section(file string, content []byte, anchor string) ([]byte, error) {
	if anchor == "" {
		return content, nil
	}
	lines := strings.Split(string(content), "\n")
	var from, to int
	switch strings.ToLower(path.Ext(file)) {
	case ".md", ".markdown":
		from, to = markdownSection(lines, anchor)
	case ".yaml", ".yml":
		from, to = yamlEntry(lines, anchor)
	default:
		return nil, fmt.Errorf("%s: an anchor names a Markdown heading or a YAML entry's id; cite the whole file", file)
	}
	if from < 0 {
		return nil, fmt.Errorf("%s has no #%s", file, anchor)
	}
	return []byte(strings.Join(lines[from:to], "\n")), nil
}

var (
	atxHeading = regexp.MustCompile(`^ {0,3}(#{1,6})[ \t]+(.*?)[ \t#]*$`)
	fence      = regexp.MustCompile("^ {0,3}(```|~~~)")
)

// markdownSection finds the heading whose slug is anchor and returns the
// lines from it to the next heading of the same or a higher level.
func markdownSection(lines []string, anchor string) (int, int) {
	seen := map[string]int{}
	from, level := -1, 0
	inFence := false
	for i, line := range lines {
		if fence.MatchString(line) {
			inFence = !inFence
			continue
		}
		m := atxHeading.FindStringSubmatch(line)
		if inFence || m == nil {
			continue
		}
		if from >= 0 {
			if len(m[1]) <= level {
				return from, i
			}
			continue
		}
		slug := Slug(m[2])
		if n := seen[slug]; n > 0 {
			seen[slug] = n + 1
			slug = fmt.Sprintf("%s-%d", slug, n)
		} else {
			seen[slug] = 1
		}
		if slug == anchor {
			from, level = i, len(m[1])
		}
	}
	return from, len(lines)
}

// Slug is a heading's anchor as forges link it: lower case, punctuation
// dropped, each space a hyphen.
func Slug(heading string) string {
	var b strings.Builder
	for _, r := range strings.ToLower(heading) {
		switch {
		case r == ' ':
			b.WriteRune('-')
		case r == '-' || r == '_' || unicode.IsLetter(r) || unicode.IsNumber(r):
			b.WriteRune(r)
		}
	}
	return b.String()
}

// yamlEntry finds the entry whose `id` is anchor and returns its lines: the
// list item `- id: anchor` with everything indented under it, or, for a
// mapping that is not a list item, the id line and its deeper siblings after it.
func yamlEntry(lines []string, anchor string) (int, int) {
	id := regexp.MustCompile(`^(\s*)(-\s+)?id:\s*["']?` + regexp.QuoteMeta(anchor) + `["']?\s*(#.*)?$`)
	for i, line := range lines {
		m := id.FindStringSubmatch(line)
		if m == nil {
			continue
		}
		indent := len(m[1])
		within := func(n int) bool { return n > indent } // under a list item
		if m[2] == "" {
			within = func(n int) bool { return n >= indent } // beside the id key
		}
		end := i + 1
		for ; end < len(lines); end++ {
			text := strings.TrimRight(lines[end], " \t\r")
			if text == "" {
				continue
			}
			if !within(len(text) - len(strings.TrimLeft(text, " \t"))) {
				break
			}
		}
		for end > i+1 && strings.TrimSpace(lines[end-1]) == "" {
			end--
		}
		return i, end
	}
	return -1, 0
}

var gradeLabel = regexp.MustCompile(`(?im)^[\s>*_|-]*grade[\s*_|]*:[\s*_|]*(locked|assumed|open)\b`)

// Grade returns the grade a section gives its decision, from a `grade:`
// label, or empty when it has none.
func Grade(section []byte) string {
	if m := gradeLabel.FindSubmatch(section); m != nil {
		return strings.ToUpper(string(m[1]))
	}
	return ""
}

// SectionDigest is a section's sha256, blind to trailing whitespace and to
// blank lines around it, so re-wrapping a file's edges stales nothing.
func SectionDigest(section []byte) string {
	lines := strings.Split(string(section), "\n")
	for i := range lines {
		lines[i] = strings.TrimRight(lines[i], " \t\r")
	}
	text := strings.Trim(strings.Join(lines, "\n"), "\n")
	sum := sha256.Sum256([]byte(text))
	return hex.EncodeToString(sum[:])
}

// citations resolves each requirement's citation in the working tree and,
// for an approved requirement, as approved. It returns what the report
// shows, and the approved sections' digests, which an accept carries into
// the pin it writes.
func citations(d Deps, reqs []Requirement, a Approval, draft map[string]bool) ([]Citation, map[string]string, error) {
	files := map[string]fileRead{}
	read := func(key string, get func() ([]byte, bool, error)) (fileRead, error) {
		if f, ok := files[key]; ok {
			return f, nil
		}
		content, ok, err := get()
		f := fileRead{content, ok}
		files[key] = f
		return f, err
	}
	var out []Citation
	approved := map[string]string{}
	for _, r := range reqs {
		if r.Cites == "" {
			continue
		}
		c := Citation{Requirement: r.ID, Cites: r.Cites}
		name, anchor := SplitCite(r.Cites)
		now, err := read("now:"+name, func() ([]byte, bool, error) { return d.Workspace.RepoFile(name) })
		if err != nil {
			return nil, nil, err
		}
		section, digest, err := resolve(name, now, anchor)
		if err != nil {
			c.Stale = staleNotFound + err.Error()
		} else {
			c.Grade, c.digest = Grade(section), digest
		}
		if a.By != "" && !draft[r.ID] {
			was := a.Cites[r.Cites]
			if a.By == ApprovedByBase && d.State != nil {
				then, err := read(a.Ref+":"+name, func() ([]byte, bool, error) { return d.State.FileAt(a.Ref, name) })
				if err != nil {
					return nil, nil, err
				}
				_, was, _ = resolve(name, then, anchor)
			}
			if was != "" {
				approved[r.Cites] = was
				if c.Stale == "" && was != digest {
					c.Stale = StaleChanged
				}
			}
		}
		out = append(out, c)
	}
	return out, approved, nil
}

type fileRead struct {
	content []byte
	ok      bool
}

func resolve(name string, f fileRead, anchor string) ([]byte, string, error) {
	if !f.ok {
		return nil, "", fmt.Errorf("%s does not exist", name)
	}
	section, err := Section(name, f.content, anchor)
	if err != nil {
		return nil, "", err
	}
	return section, SectionDigest(section), nil
}

// CiteDigests is what `telltale lock` records for every citation: the
// digest of the section it names now. A citation that names nothing is an
// error, since a lock would approve a requirement backed by nothing.
func CiteDigests(ws Workspace, reqs []Requirement) (map[string]string, error) {
	cites, _, err := citations(Deps{Workspace: ws}, reqs, Approval{}, nil)
	if err != nil {
		return nil, err
	}
	out := map[string]string{}
	for _, c := range cites {
		if c.digest == "" {
			return nil, fmt.Errorf("%s cites %s, %s", c.Requirement, c.Cites, c.Stale)
		}
		out[c.Cites] = c.digest
	}
	return out, nil
}
