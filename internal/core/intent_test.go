package core

import (
	"strings"
	"testing"
)

func TestParseIntent(t *testing.T) {
	body := "# 0001 Dry run\n\nProse is ignored.\n\n" +
		"- R-1 A dry run changes nothing.\n" +
		"  expect: dry-run → plan{dry_run=true, steps~render}\n" +
		"  absent: dry-run -> step.started\n" +
		"- R-2 A broken manifest is refused.\n" +
		"  expect: broken → scenario.exit{code=2}\n"
	reqs, err := ParseIntent(strings.NewReader(body), "0001.md")
	if err != nil {
		t.Fatal(err)
	}
	if len(reqs) != 2 || len(reqs[0].Checks) != 2 || len(reqs[1].Checks) != 1 {
		t.Fatalf("got %+v", reqs)
	}
	c := reqs[0].Checks[0]
	want := []Field{{Key: "dry_run", Value: "true"}, {Key: "steps", Contains: true, Value: "render"}}
	if c.Absent || c.Scenario != "dry-run" || c.Marker != "plan" || len(c.Fields) != 2 || c.Fields[0] != want[0] || c.Fields[1] != want[1] {
		t.Fatalf("first check %+v", c)
	}
	if got := c.String(); got != "expect: dry-run → plan{dry_run=true, steps~render}" {
		t.Fatalf("String() = %q", got)
	}
	if a := reqs[0].Checks[1]; !a.Absent || a.Marker != "step.started" || a.Line != 7 {
		t.Fatalf("absent check %+v", a)
	}
}

func TestParseIntentRefuses(t *testing.T) {
	for name, body := range map[string]string{
		"check without arrow":  "- R-1 x\n  expect: dry-run plan\n",
		"check before any req": "  expect: s → m\n",
		"field without op":     "- R-1 x\n  expect: s → m{novalue}\n",
	} {
		if _, err := ParseIntent(strings.NewReader(body), "f.md"); err == nil {
			t.Errorf("%s: parsed", name)
		}
	}
}

func TestCheckMatches(t *testing.T) {
	e := Event{Marker: "plan", Fields: map[string]string{"dry_run": "true", "steps": "a,b"}}
	cases := []struct {
		c    Check
		want bool
	}{
		{Check{Marker: "plan"}, true},
		{Check{Marker: "plan", Fields: []Field{{Key: "dry_run", Value: "true"}}}, true},
		{Check{Marker: "plan", Fields: []Field{{Key: "dry_run", Value: "false"}}}, false},
		{Check{Marker: "plan", Fields: []Field{{Key: "missing", Value: "x"}}}, false},
		{Check{Marker: "step.started"}, false},
		{Check{Marker: "plan", Fields: []Field{{Key: "steps", Contains: true, Value: "a"}}}, true},
		{Check{Marker: "plan", Fields: []Field{{Key: "steps", Contains: true, Value: "c"}}}, false},
		// Two conditions on one key must both hold.
		{Check{Marker: "plan", Fields: []Field{{Key: "steps", Contains: true, Value: "a"}, {Key: "steps", Contains: true, Value: "c"}}}, false},
	}
	for _, tc := range cases {
		if got := tc.c.Matches(e); got != tc.want {
			t.Errorf("%s: got %v want %v", tc.c, got, tc.want)
		}
	}
}
