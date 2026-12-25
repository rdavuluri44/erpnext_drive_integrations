package main

import (
	"strings"
	"testing"

	"example.com/erp/wc-update/internal/wcu"
)

func TestTheLowestGoodVersionLivesOn(t *testing.T) {
	const no = "refused"
	for _, c := range []struct {
		what               string
		last               wcu.List
		version, told      string
		paused, falseAlarm bool
		want               string
	}{
		{"the first list", wcu.List{}, "1.0", "", false, false, ""},
		{"nothing was ever paused", wcu.List{Version: "1.0"}, "1.1", "", false, false, ""},
		{"the fix", wcu.List{Version: "1.0", Paused: true}, "1.1", "", false, false, "1.1"},
		{"the version after the fix", wcu.List{Version: "1.1", PausedBelow: "1.1"}, "1.2", "", false, false, "1.1"},
		{"the fix signed again", wcu.List{Version: "1.1", PausedBelow: "1.1"}, "1.1", "", false, false, "1.1"},
		{"a second pause", wcu.List{Version: "1.2", PausedBelow: "1.1", Paused: true}, "1.3", "", false, false, "1.3"},
		{"a new version that stays paused", wcu.List{Version: "1.0", Paused: true}, "1.1", "", true, false, "1.1"},
		{"which was good after all", wcu.List{Version: "1.1", PausedBelow: "1.1", Paused: true}, "1.1", "", false, true, "1.1"},
		{"a false alarm", wcu.List{Version: "1.2", PausedBelow: "1.1", Paused: true}, "1.2", "", false, true, "1.1"},
		{"the paused version signed again, without a word", wcu.List{Version: "1.0", Paused: true}, "1.0", "", false, false, no},
		{"the pause signed again", wcu.List{Version: "1.0", Paused: true}, "1.0", "", true, false, ""},
		{"an older version during a pause", wcu.List{Version: "1.1", Paused: true}, "1.0", "", false, false, no},
		{"a false alarm without a pause", wcu.List{Version: "1.0"}, "1.0", "", false, true, no},
		{"a false alarm with another version", wcu.List{Version: "1.0", Paused: true}, "1.1", "", false, true, no},
		{"a paused version", wcu.List{Version: "1.2", PausedBelow: "1.1"}, "1.0", "", false, false, no},
		{"raised by hand", wcu.List{Version: "1.2"}, "1.2", "1.1", false, false, "1.1"},
		{"lowered by hand", wcu.List{Version: "1.2", PausedBelow: "1.2"}, "1.2", "1.1", false, false, "1.1"},
		{"taken away by hand", wcu.List{Version: "1.2", PausedBelow: "1.2"}, "1.2", "none", false, false, ""},
		{"above the version itself", wcu.List{Version: "1.2"}, "1.2", "1.3", false, false, no},
		{"no version", wcu.List{Version: "1.2"}, "1.2", "all", false, false, no},
	} {
		got, err := lowestGood(c.last, c.version, c.told, c.paused, c.falseAlarm)
		if err != nil {
			got = no
		}
		if got != c.want {
			t.Errorf("%s: %q %v, not %q", c.what, got, err, c.want)
		}
		loud := strings.Contains(pauseText(wcu.List{Paused: c.paused, PausedBelow: got}, c.last), "LOWERED")
		if err == nil && loud != (c.told != "" && c.last.PausedBelow != "") {
			t.Errorf("%s: says that it is lowered: %v", c.what, loud)
		}
	}
}
