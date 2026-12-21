package examples

import (
	"encoding/json"
	"fmt"
	"os"
	"reflect"
	"slices"
	"testing"
)

type message = map[string]any

// checkWindows returns every mismatch so one split batch doesn't hide the rest.
func checkWindows(t *testing.T, trim func([]message, int) []message) (int, []string) {
	t.Helper()
	data, err := os.ReadFile("../pairing-cases.json")
	if err != nil {
		t.Fatal(err)
	}
	var corpus struct {
		Cases []struct {
			ID, Provider string
			Starts       []int
			Request      struct{ Messages json.RawMessage }
		}
	}
	if err := json.Unmarshal(data, &corpus); err != nil {
		t.Fatal(err)
	}

	var failures []string
	checks := 0
	for _, c := range corpus.Cases {
		if c.Provider != "openai" || c.Starts == nil {
			continue
		}
		// Decode fresh input for each call, independent of the expected messages.
		decode := func() []message {
			var messages []message
			if err := json.Unmarshal(c.Request.Messages, &messages); err != nil {
				t.Fatal(err)
			}
			return messages
		}
		messages := decode()
		for limit := 0; limit <= len(messages)+1; limit++ {
			// Starts are in ascending order: the first fit keeps the most messages.
			i := slices.IndexFunc(c.Starts, func(start int) bool { return len(messages)-start <= limit })
			if i < 0 {
				t.Fatalf("%s cap=%d: missing fixture boundary", c.ID, limit)
			}
			checks++
			input := decode()
			got, want := trim(input, limit), messages[c.Starts[i]:]
			switch {
			case !reflect.DeepEqual(input, messages):
				failures = append(failures, fmt.Sprintf("%s cap=%d: mutated input", c.ID, limit))
			case !slices.EqualFunc(got, want, func(a, b message) bool { return reflect.DeepEqual(a, b) }):
				failures = append(failures, fmt.Sprintf("%s cap=%d: want suffix starting at %d", c.ID, limit, c.Starts[i]))
			}
		}
	}
	return checks, failures
}

func TestPlainSliceSplitsBatch(t *testing.T) {
	plainSlice := func(messages []message, limit int) []message {
		return messages[max(0, len(messages)-limit):]
	}
	checks, failures := checkWindows(t, plainSlice)
	if checks != 43 {
		t.Fatalf("checked %d windows, want 43", checks)
	}
	const split = "openai-parallel-reversed cap=2: want suffix starting at 4"
	if !slices.Contains(failures, split) {
		t.Fatalf("missing %q in %v", split, failures)
	}
	t.Log(split)
}
