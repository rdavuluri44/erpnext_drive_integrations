package wcu

import (
	"encoding/json"
	"os"
	"testing"
	"time"
)

// The example files for every reader of the list (CONTRACT.md, section 11).
func TestTheExamplesOfTheList(t *testing.T) {
	data, err := os.ReadFile("testdata/list-v2.json")
	if err != nil {
		t.Fatal(err)
	}
	var all struct {
		Cases []struct {
			Name, Want, Product, Channel string
			Now                          time.Time
			File                         []byte
			ZeroBytes                    int    `json:"zero_bytes"`
			LastSerial                   int64  `json:"last_serial"`
			Known                        Phones `json:"known_phones"`
			After                        string `json:"phones_after"`
		}
	}
	if err := json.Unmarshal(data, &all); err != nil {
		t.Fatal(err)
	}
	seen := map[string]bool{}
	for _, c := range all.Cases {
		file := c.File
		if c.ZeroBytes > 0 {
			file = make([]byte, c.ZeroBytes)
		}
		l, phones, err := ReadList(file, Config{Product: c.Product, Channel: c.Channel, Phones: c.Known}, c.Known, c.Now)
		if err == nil && l.Serial < c.LastSerial {
			err = Error("list_serial") // as Store.note does
		}
		code(t, c.Name, err, c.Want)
		if phones.Sum() != c.After {
			t.Errorf("%s: another list of phones is kept", c.Name)
		}
		seen[c.Want] = true
	}
	for _, want := range []string{"ok", "list_too_large", "list_damaged", "list_product", "list_channel", "list_invalid", "list_expired",
		"list_not_yet", "list_serial", "approval_unknown", "approval_other", "approval_damaged", "approval_clock", "chain_broken"} {
		if !seen[want] {
			t.Errorf("no example for %s", want)
		}
	}
}

func TestTheThinClientsNameIsTaken(t *testing.T) {
	for product, want := range map[string]string{"thinclient": "config_invalid", "ThinClient": "config_invalid", "thinclient2": "ok"} {
		data, _ := json.Marshal(map[string]any{"product": product, "name": "x", "publisher": "x", "update_url": "https://updates.example.com/updates.list",
			"trusted_phones": TrustedPhones(product, "stable", 1, NewPhone())})
		code(t, product, second(ParseConfig(data)), want)
	}
}
