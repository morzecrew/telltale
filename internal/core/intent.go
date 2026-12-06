// Package core judges requirements against the log traces that scenarios
// produce, and diffs those traces against accepted baselines.
//
// It holds the domain and the use cases only. Running a scenario, decoding its
// output and reading the repository's files are ports (ports.go); adapters
// implement them. Nothing here imports an adapter or touches the host.
package core

import (
	"fmt"
	"regexp"
	"strings"
)

// Requirement is one requirement of an intent file and the trace facts that
// judge it. Reading the file is the workspace adapter's job.
type Requirement struct {
	ID     string  `json:"id"`
	Text   string  `json:"text"`
	Source string  `json:"source"`
	Cites  string  `json:"cites,omitempty"` // the decision it comes from, path#anchor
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

var checkGrammar = regexp.MustCompile(`^(\S+)\s+(?:→|->)\s+([^\s{]+)(?:\{(.*)\})?$`)

// ParseCheck reads one check, `scenario → marker{key=value, key~value}`. The
// caller sets Absent and Line: they come from where the check was written.
func ParseCheck(s string) (Check, error) {
	m := checkGrammar.FindStringSubmatch(strings.TrimSpace(s))
	if m == nil {
		return Check{}, fmt.Errorf("check %q is not `scenario → marker` or `scenario → marker{key=value}`", s)
	}
	fields, err := parseFields(m[3])
	if err != nil {
		return Check{}, fmt.Errorf("check %q: %w", s, err)
	}
	return Check{Scenario: m[1], Marker: m[2], Fields: fields}, nil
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
