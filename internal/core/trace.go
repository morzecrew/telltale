package core

import (
	"encoding/json"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

// Record is one decoded log line, as a Decoder returns it.
type Record map[string]any

// Event is one normalized log line: the marker it names and its stable fields.
type Event struct {
	Marker string            `json:"marker"`
	Fields map[string]string `json:"fields,omitempty"`
}

func (e Event) String() string {
	if len(e.Fields) == 0 {
		return e.Marker
	}
	keys := make([]string, 0, len(e.Fields))
	for k := range e.Fields {
		keys = append(keys, k)
	}
	slices.Sort(keys)
	parts := make([]string, len(keys))
	for i, k := range keys {
		parts[i] = k + "=" + quote(e.Fields[k])
	}
	return e.Marker + " " + strings.Join(parts, " ")
}

// MarkerKeys are the record keys that name a line's marker, first match wins.
var MarkerKeys = []string{"kind", "msg", "event"}

// DefaultDropFields are keys whose values change on every run.
var DefaultDropFields = []string{"time", "at", "ts", "timestamp", "duration_ms", "operation_id", "id"}

// volatileIDs are identities minted per run: ULIDs and UUIDs.
var volatileIDs = regexp.MustCompile(`\b[0-9A-HJKMNP-TV-Z]{26}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b`)

// Ignore names what never enters a trace.
type Ignore struct {
	Fields  []string
	Markers []string
}

// Normalize turns records into events that are equal across runs: volatile
// fields dropped, the run's temporary directory written as $TMP, minted ids
// masked. A record with no marker key is not trace.
func Normalize(records []Record, tmpDir string, ignore Ignore) []Event {
	drop := map[string]bool{}
	for _, k := range append(slices.Clone(DefaultDropFields), ignore.Fields...) {
		drop[k] = true
	}
	var out []Event
	for _, rec := range records {
		marker, key := "", ""
		for _, k := range MarkerKeys {
			if s, ok := rec[k].(string); ok && s != "" {
				marker, key = s, k
				break
			}
		}
		if marker == "" || slices.Contains(ignore.Markers, marker) {
			continue
		}
		fields := map[string]string{}
		for k, v := range rec {
			if k == key || drop[k] {
				continue
			}
			s := value(v, tmpDir)
			if k == "msg" && s == marker {
				continue
			}
			fields[k] = s
		}
		out = append(out, Event{Marker: marker, Fields: fields})
	}
	return out
}

func value(v any, tmpDir string) string {
	var s string
	switch t := v.(type) {
	case string:
		s = t
	case json.Number:
		s = t.String()
	case float64:
		s = strconv.FormatFloat(t, 'f', -1, 64)
	case bool:
		s = strconv.FormatBool(t)
	case nil:
		s = "null"
	default:
		b, _ := json.Marshal(t) // map keys come out sorted
		s = string(b)
	}
	if tmpDir != "" {
		s = strings.ReplaceAll(s, tmpDir, "$TMP")
	}
	return volatileIDs.ReplaceAllString(s, "<id>")
}

// Lines renders events one per line, the form a baseline is stored in.
func Lines(events []Event) []string {
	out := make([]string, len(events))
	for i, e := range events {
		out[i] = e.String()
	}
	return out
}

func quote(v string) string {
	if v == "" || strings.ContainsAny(v, " \t\n\",={}~") {
		return strconv.Quote(v)
	}
	return v
}

// DiffLine is one line of a line diff: ' ' kept, '-' removed, '+' added.
type DiffLine struct {
	Op   string   `json:"op"`
	Line string   `json:"line"`
	Reqs []string `json:"requirements,omitempty"`
}

// Diff is a longest-common-subsequence line diff. Traces are short; the
// quadratic table is fine.
func Diff(old, cur []string) []DiffLine {
	lcs := make([][]int, len(old)+1)
	for i := range lcs {
		lcs[i] = make([]int, len(cur)+1)
	}
	for i := len(old) - 1; i >= 0; i-- {
		for j := len(cur) - 1; j >= 0; j-- {
			if old[i] == cur[j] {
				lcs[i][j] = lcs[i+1][j+1] + 1
			} else {
				lcs[i][j] = max(lcs[i+1][j], lcs[i][j+1])
			}
		}
	}
	var ops []DiffLine
	i, j := 0, 0
	for i < len(old) && j < len(cur) {
		switch {
		case old[i] == cur[j]:
			ops = append(ops, DiffLine{Op: " ", Line: old[i]})
			i, j = i+1, j+1
		case lcs[i+1][j] >= lcs[i][j+1]:
			ops = append(ops, DiffLine{Op: "-", Line: old[i]})
			i++
		default:
			ops = append(ops, DiffLine{Op: "+", Line: cur[j]})
			j++
		}
	}
	for ; i < len(old); i++ {
		ops = append(ops, DiffLine{Op: "-", Line: old[i]})
	}
	for ; j < len(cur); j++ {
		ops = append(ops, DiffLine{Op: "+", Line: cur[j]})
	}
	return ops
}
