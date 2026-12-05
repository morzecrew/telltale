package core

import "testing"

func TestParseCheck(t *testing.T) {
	c, err := ParseCheck("dry-run → plan{dry_run=true, steps~render}")
	if err != nil {
		t.Fatal(err)
	}
	want := []Field{{Key: "dry_run", Value: "true"}, {Key: "steps", Contains: true, Value: "render"}}
	if c.Scenario != "dry-run" || c.Marker != "plan" || len(c.Fields) != 2 || c.Fields[0] != want[0] || c.Fields[1] != want[1] {
		t.Fatalf("check %+v", c)
	}
	if got := c.String(); got != "expect: dry-run → plan{dry_run=true, steps~render}" {
		t.Fatalf("String() = %q", got)
	}
	if c, err := ParseCheck("  dry-run -> step.started "); err != nil || c.Marker != "step.started" || c.Fields != nil {
		t.Fatalf("ascii arrow: %+v %v", c, err)
	}
}

func TestParseCheckRefuses(t *testing.T) {
	for name, s := range map[string]string{
		"no arrow":         "dry-run plan",
		"no marker":        "dry-run →",
		"field without op": "s → m{novalue}",
		"text after brace": "s → m{k=v} extra",
	} {
		if _, err := ParseCheck(s); err == nil {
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
