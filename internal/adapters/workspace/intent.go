package workspace

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/morzecrew/telltale/internal/core"
	"go.yaml.in/yaml/v3"
)

// An intent file, `.telltale/intent/NNNN-slug.yaml`, one per change:
//
//	title: Refuse reservations over stock
//	context: |
//	  Prose for people; nothing reads it.
//	cites: docs/design/orders.md#stock-limits
//	requirements:
//	  - id: R-1
//	    text: Over-stock reservation is refused.
//	    cites: .torve/specs/S-0003/decisions.yaml#D-1
//	    expect:
//	      - reserve-over → order.reserve.refused{reason=stock}
//	    absent:
//	      - reserve-over → order.reserved
//
// A requirement's id is written local, `R-1`, and read qualified by the
// file's number, `0012/R-1`: two changes each have an R-1, and a report or a
// drift line must say which.
//
// `cites` names the decision a requirement comes from: a path from the
// repository root and an optional anchor, a Markdown heading's slug or a YAML
// entry's id. Written beside the title, it is every requirement's default.
//
// Decoding is strict, because a requirement that drops without an error is
// a check that never runs: an unknown key, a malformed check, a duplicate id,
// a requirement with no checks and a trailing comment are all errors.
type intentDoc struct {
	Title        string           `yaml:"title"`
	Context      string           `yaml:"context"`
	Cites        string           `yaml:"cites"`
	Requirements []requirementDoc `yaml:"requirements"`
}

type requirementDoc struct {
	ID     string `yaml:"id"`
	Text   string `yaml:"text"`
	Cites  string `yaml:"cites"`
	Expect checks `yaml:"expect"`
	Absent checks `yaml:"absent"`
}

// checks is a list of check strings, or one check written as a plain string.
type checks []*yaml.Node

func (c *checks) UnmarshalYAML(n *yaml.Node) error {
	switch n.Kind {
	case yaml.ScalarNode:
		*c = checks{n}
	case yaml.SequenceNode:
		for _, item := range n.Content {
			if item.Kind != yaml.ScalarNode {
				return fmt.Errorf("line %d: a check is one string, `scenario → marker{key=value}`", item.Line)
			}
		}
		*c = n.Content
	default:
		return fmt.Errorf("line %d: checks are a list of strings", n.Line)
	}
	return nil
}

var (
	requirementID = regexp.MustCompile(`^R-\d+$`)
	intentName    = regexp.MustCompile(`^(\d{4})-[a-z0-9][a-z0-9-]*\.yaml$`)
)

// unknownField rewrites the decoder's wording, which names Go types.
var unknownField = regexp.MustCompile(`field (\S+) not found in type \S+`)

func (w FS) Requirements() ([]core.Requirement, error) {
	entries, err := os.ReadDir(w.path("intent"))
	if errors.Is(err, os.ErrNotExist) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var all []core.Requirement
	numbers := map[string]string{}
	for _, e := range entries {
		path := w.path("intent", e.Name())
		if strings.HasPrefix(e.Name(), ".") {
			continue
		}
		m := intentName.FindStringSubmatch(e.Name())
		if e.IsDir() || m == nil {
			return nil, fmt.Errorf("%s: an intent file is named NNNN-slug.yaml, like 0012-refuse-overstock.yaml", w.rel(path))
		}
		if other, ok := numbers[m[1]]; ok {
			return nil, fmt.Errorf("%s: number %s is taken by %s", w.rel(path), m[1], other)
		}
		numbers[m[1]] = e.Name()
		raw, err := os.ReadFile(path)
		if err != nil {
			return nil, err
		}
		reqs, err := decodeIntent(raw, w.rel(path), m[1])
		if err != nil {
			return nil, err
		}
		all = append(all, reqs...)
	}
	return all, nil
}

func decodeIntent(raw []byte, source, number string) ([]core.Requirement, error) {
	fail := func(format string, args ...any) ([]core.Requirement, error) {
		return nil, fmt.Errorf("%s: %s", source, fmt.Sprintf(format, args...))
	}

	var tree yaml.Node
	if err := yaml.Unmarshal(raw, &tree); err != nil {
		msg := strings.TrimPrefix(err.Error(), "yaml: ")
		switch {
		case strings.Contains(msg, "mapping values are not allowed"):
			msg += "; quote a value that holds `: `"
		case strings.Contains(msg, "cannot start any token"):
			msg += "; quote a value that starts with a backtick or @"
		}
		return fail("%s", msg)
	}
	if line := trailingComment(&tree); line > 0 {
		return fail("line %d: a trailing comment; ` #` starts a YAML comment, so quote the value if # belongs to it", line)
	}

	var doc intentDoc
	dec := yaml.NewDecoder(bytes.NewReader(raw))
	dec.KnownFields(true)
	switch err := dec.Decode(&doc); {
	case errors.Is(err, io.EOF):
		return fail("empty")
	case err != nil:
		msg := strings.TrimPrefix(err.Error(), "yaml: unmarshal errors:\n  ")
		return fail("%s", unknownField.ReplaceAllString(msg, "key $1 is not a known key"))
	}
	if err := dec.Decode(new(yaml.Node)); !errors.Is(err, io.EOF) {
		return fail("one document per file")
	}

	if strings.TrimSpace(doc.Title) == "" {
		return fail("no title")
	}
	if len(doc.Requirements) == 0 {
		return fail("no requirements")
	}
	if err := checkCite(doc.Cites); err != nil {
		return fail("%v", err)
	}
	seen := map[string]bool{}
	var reqs []core.Requirement
	for i, r := range doc.Requirements {
		switch {
		case !requirementID.MatchString(r.ID):
			return fail("requirement %d: id %q is not R-n", i+1, r.ID)
		case seen[r.ID]:
			return fail("%s: the id is used twice", r.ID)
		case strings.TrimSpace(r.Text) == "":
			return fail("%s: no text", r.ID)
		case len(r.Expect)+len(r.Absent) == 0:
			return fail("%s: no checks; add expect or absent", r.ID)
		}
		if err := checkCite(r.Cites); err != nil {
			return fail("%s: %v", r.ID, err)
		}
		seen[r.ID] = true
		req := core.Requirement{ID: number + "/" + r.ID, Text: strings.TrimSpace(r.Text), Source: source, Cites: r.Cites}
		if req.Cites == "" {
			req.Cites = doc.Cites
		}
		for _, group := range []struct {
			absent bool
			nodes  checks
		}{{false, r.Expect}, {true, r.Absent}} {
			for _, n := range group.nodes {
				c, err := core.ParseCheck(n.Value)
				if err != nil {
					return fail("line %d: %v", n.Line, err)
				}
				c.Absent, c.Line = group.absent, n.Line
				req.Checks = append(req.Checks, c)
			}
		}
		reqs = append(reqs, req)
	}
	return reqs, nil
}

// checkCite refuses a citation that is not a path inside the repository.
func checkCite(cite string) error {
	file, _ := core.SplitCite(cite)
	if cite != "" && (strings.ContainsAny(cite, " \t") || !filepath.IsLocal(filepath.FromSlash(file))) {
		return fmt.Errorf("cites %q: write a path from the repository root, then #anchor if it names one section", cite)
	}
	return nil
}

// trailingComment returns the line of the first comment written after a
// value on its line, or 0. Whole-line comments are allowed.
func trailingComment(n *yaml.Node) int {
	if n.LineComment != "" {
		return n.Line
	}
	for _, c := range n.Content {
		if line := trailingComment(c); line > 0 {
			return line
		}
	}
	return 0
}
