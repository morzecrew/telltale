package core

import (
	"encoding/json"
	"slices"
	"strings"
	"testing"
)

func records(t *testing.T, lines ...string) []Record {
	t.Helper()
	var out []Record
	for _, l := range lines {
		dec := json.NewDecoder(strings.NewReader(l))
		dec.UseNumber()
		var r Record
		if err := dec.Decode(&r); err != nil {
			t.Fatal(err)
		}
		out = append(out, r)
	}
	return out
}

func TestNormalizeStableAcrossRuns(t *testing.T) {
	run := func(tmp, op string) []string {
		return Lines(Normalize(records(t,
			`{"time":"2026-12-06T01:02:03Z","level":"INFO","msg":"render","kind":"step.started","operation_id":"`+op+`","step_id":"render","path":"`+tmp+`/etc/a.yaml","duration_ms":7}`,
			`{"level":"INFO","msg":"probe.fs","changed":0,"ok":true}`,
			`{"level":"INFO","note":"no marker key"}`,
		), tmp, Ignore{}))
	}
	a := run("/tmp/telltale-1", "op_01M94737AEXRVP4FN6ZZRNV3X1")
	b := run("/tmp/telltale-2", "op_01M9473D43QCYJN15BSXJSQNKA")
	if !slices.Equal(a, b) {
		t.Fatalf("runs differ:\n%q\n%q", a, b)
	}
	want := []string{
		"step.started level=INFO msg=render path=$TMP/etc/a.yaml step_id=render",
		"probe.fs changed=0 level=INFO ok=true",
	}
	if !slices.Equal(a, want) {
		t.Fatalf("got  %q\nwant %q", a, want)
	}
}

func TestNormalizeMasksIDsInsideValues(t *testing.T) {
	got := Lines(Normalize(records(t, `{"msg":"x","ref":"run 01M94737AEXRVP4FN6ZZRNV3X1 of 3f2504e0-4f89-11d3-9a0c-0305e82c3301"}`), "", Ignore{}))
	if want := []string{`x ref="run <id> of <id>"`}; !slices.Equal(got, want) {
		t.Fatalf("got %q", got)
	}
}

func TestNormalizeIgnore(t *testing.T) {
	got := Lines(Normalize(records(t,
		`{"kind":"step.progress","step_id":"x"}`,
		`{"kind":"step.finished","step_id":"x","host":"a"}`,
	), "", Ignore{Markers: []string{"step.progress"}, Fields: []string{"host"}}))
	if !slices.Equal(got, []string{"step.finished step_id=x"}) {
		t.Fatalf("got %q", got)
	}
}

func TestDiff(t *testing.T) {
	var b strings.Builder
	for _, o := range Diff([]string{"a", "b", "c"}, []string{"a", "c", "d"}) {
		b.WriteString(o.Op + o.Line + "|")
	}
	if got := b.String(); got != " a|-b| c|+d|" {
		t.Fatalf("got %q", got)
	}
	if ops := Diff(nil, []string{"a"}); len(ops) != 1 || ops[0].Op != "+" {
		t.Fatalf("from empty: %+v", ops)
	}
}
