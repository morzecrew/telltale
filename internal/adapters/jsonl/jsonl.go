// Package jsonl decodes JSON-lines logs (slog, structlog, pino, zap) into
// records. Every line that is not one JSON object is skipped: a presenter's
// text and a shell's noise are not trace.
package jsonl

import (
	"bufio"
	"bytes"
	"encoding/json"

	"github.com/morzecrew/telltale/internal/core"
)

// Decoder implements core.Decoder.
type Decoder struct{}

func (Decoder) Decode(output []byte) []core.Record {
	var out []core.Record
	scanner := bufio.NewScanner(bytes.NewReader(output))
	scanner.Buffer(make([]byte, 0, 64*1024), 4*1024*1024)
	for scanner.Scan() {
		line := bytes.TrimSpace(scanner.Bytes())
		if len(line) == 0 || line[0] != '{' {
			continue
		}
		dec := json.NewDecoder(bytes.NewReader(line))
		dec.UseNumber() // 1 stays 1, not 1e+00
		var rec core.Record
		if dec.Decode(&rec) == nil {
			out = append(out, rec)
		}
	}
	return out
}
