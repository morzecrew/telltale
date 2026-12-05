// Package core judges requirements against the log traces that scenarios
// produce, and diffs those traces against accepted baselines.
//
// It holds the domain and the use cases only. Running a scenario, decoding its
// output and reading the repository's files are ports (ports.go); adapters
// implement them. Nothing here imports an adapter or touches the host.
package core

import (
	"bufio"
	"fmt"
	"io"
	"regexp"
	"strings"
)

// Requirement is one line of an intent file and the trace facts that judge it.
type Requirement struct {
	ID     string  `json:"id"`
	Text   string  `json:"text"`
	Source string  `json:"source"`
	Checks []Check `json:"checks"`
}

// Check is one expectation: a marker that must (or must not) appear in a
// scenario's trace, carrying the fields it names.
type Check struct {
	Absent   bool    `json:"absent,omitempty"`
	Scenario string  `json:"scenario"`
	Marker   string  `json:"marker"`
	Fields   []Field `json:"fields,omitempty"`
	Line     int     `json:"line"`
}

// Field is one condition on an event field: equal to Value, or containing it.
type Field struct {
	Key      string `json:"key"`
	Contains bool   `json:"contains,omitempty"`
	Value    string `json:"value"`
}

func (f Field) String() string {
	op := "="
	if f.Contains {
		op = "~"
	}
	return f.Key + op + quote(f.Value)
}

func (c Check) String() string {
	verb := "expect"
	if c.Absent {
		verb = "absent"
	}
	s := fmt.Sprintf("%s: %s → %s", verb, c.Scenario, c.Marker)
	if len(c.Fields) > 0 {
		parts := make([]string, len(c.Fields))
		for i, f := range c.Fields {
			parts[i] = f.String()
		}
		s += "{" + strings.Join(parts, ", ") + "}"
	}
	return s
}

// Matches reports whether an event carries the check's marker and every field
// condition. Two conditions on one key must both hold.
func (c Check) Matches(e Event) bool {
	if e.Marker != c.Marker {
		return false
	}
	for _, f := range c.Fields {
		got, ok := e.Fields[f.Key]
		if !ok || (f.Contains && !strings.Contains(got, f.Value)) || (!f.Contains && got != f.Value) {
			return false
		}
	}
	return true
}

var (
	reqLine   = regexp.MustCompile(`^- (R-\d+)\s+(.*)$`)
	checkLine = regexp.MustCompile(`^\s+(expect|absent):\s+(\S+)\s+(?:→|->)\s+([^\s{]+)(?:\{(.*)\})?\s*$`)
)

// ParseIntent reads the requirements of one intent file. A line that is
// neither a requirement nor a check under one is prose, and ignored; a line
// that starts like a check and does not parse is an error, never prose.
func ParseIntent(r io.Reader, source string) ([]Requirement, error) {
	var reqs []Requirement
	scanner := bufio.NewScanner(r)
	for n := 1; scanner.Scan(); n++ {
		line := scanner.Text()
		if m := reqLine.FindStringSubmatch(line); m != nil {
			reqs = append(reqs, Requirement{ID: m[1], Text: m[2], Source: source})
			continue
		}
		m := checkLine.FindStringSubmatch(line)
		if m == nil {
			trimmed := strings.TrimSpace(line)
			if strings.HasPrefix(trimmed, "expect:") || strings.HasPrefix(trimmed, "absent:") {
				return nil, fmt.Errorf("%s:%d: malformed check %q", source, n, trimmed)
			}
			continue
		}
		if len(reqs) == 0 {
			return nil, fmt.Errorf("%s:%d: check before any requirement", source, n)
		}
		fields, err := parseFields(m[4])
		if err != nil {
			return nil, fmt.Errorf("%s:%d: %w", source, n, err)
		}
		last := &reqs[len(reqs)-1]
		last.Checks = append(last.Checks, Check{
			Absent: m[1] == "absent", Scenario: m[2], Marker: m[3], Fields: fields, Line: n,
		})
	}
	return reqs, scanner.Err()
}

func parseFields(s string) ([]Field, error) {
	if strings.TrimSpace(s) == "" {
		return nil, nil
	}
	var fields []Field
	for _, pair := range strings.Split(s, ",") {
		// k=v: the field equals v. k~v: the field contains v.
		pair = strings.TrimSpace(pair)
		at := strings.IndexAny(pair, "=~")
		if at <= 0 {
			return nil, fmt.Errorf("field %q is not key=value or key~value", pair)
		}
		fields = append(fields, Field{
			Key:      strings.TrimSpace(pair[:at]),
			Contains: pair[at] == '~',
			Value:    strings.TrimSpace(pair[at+1:]),
		})
	}
	return fields, nil
}
