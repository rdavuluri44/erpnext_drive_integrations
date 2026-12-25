// Package wcu installs, updates and removes the Windows client for one Windows user (P198). See ../../README.md.
// Written with AI assistance (Claude).
package wcu

import (
	"bytes"
	"crypto/ed25519"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// Error is a fixed code for the log and the app; it never carries an address or a path.
type Error string

func (e Error) Error() string { return string(e) }

const (
	listHead    = "wc-update-v1 " // also the first bytes that are signed, so a signature made for anything else never fits
	listMax     = 64 << 10
	packageMax  = 1 << 30
	clockLeeway = 24 * time.Hour
)

// List is the signed update list: the one version a channel offers now.
type List struct {
	V           int       `json:"v"`
	Product     string    `json:"product"`
	Channel     string    `json:"channel"`
	Serial      int64     `json:"serial"` // rises with every list; a client never takes a lower one
	Version     string    `json:"version"`
	Issued      time.Time `json:"issued"`
	Expires     time.Time `json:"expires"`
	TooOldAfter string    `json:"too_old_after,omitempty"` // a date: after it, versions older than Version stop
	Paused      bool      `json:"paused,omitempty"`        // the app shows its page "paused" instead of the Desk
	PausedBelow string    `json:"paused_below,omitempty"`  // the same for every version older than this one, the lowest good one
	Package     Package   `json:"package"`
}

type Package struct {
	Name   string `json:"name"`
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

// Config is the updater's part of config.json; the app's own settings in it are ignored here.
type Config struct {
	Product   string `json:"product"` // folder, registry entries and Windows' app id
	Name      string `json:"name"`    // shown in the Start menu and in Windows' list of installed apps
	Publisher string `json:"publisher"`
	UpdateURL string `json:"update_url"`
	Channel   string `json:"update_channel"`
	Key       string `json:"update_key"`       // base64 of the 32-byte Ed25519 public key
	SpareKey  string `json:"update_key_spare"` // optional; its private half is kept apart, for the day the first is lost
}

// TrialChannel is the channel of trial builds and of nothing else: "pack" gives it, and refuses it for a release.
const TrialChannel = "trial"

var (
	versionRE = regexp.MustCompile(`^(0|[1-9]\d{0,4})(\.(0|[1-9]\d{0,4})){1,3}$`)
	productRE = regexp.MustCompile(`^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,38}[A-Za-z0-9])$`)
	channelRE = regexp.MustCompile(`^[a-z][a-z0-9-]{0,19}$`)
	packageRE = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,80}\.zip$`)
	labelRE   = regexp.MustCompile(`^[^\x00-\x1f\\/:*?"<>|]{1,60}$`)
)

// Compare orders two versions by their numbers; 1.2 and 1.2.0 are the same.
func Compare(a, b string) int {
	x, y := strings.Split(a, "."), strings.Split(b, ".")
	for i := 0; i < len(x) || i < len(y); i++ {
		n, m := 0, 0
		if i < len(x) {
			n, _ = strconv.Atoi(x[i])
		}
		if i < len(y) {
			m, _ = strconv.Atoi(y[i])
		}
		if n != m {
			if n < m {
				return -1
			}
			return 1
		}
	}
	return 0
}

func ParseConfig(data []byte) (Config, error) {
	c := Config{Channel: "stable"}
	if json.Unmarshal(bytes.TrimPrefix(data, []byte("\ufeff")), &c) != nil { // as the app: a mark at the start does not count
		return c, Error("config_damaged")
	}
	u, err := url.Parse(c.UpdateURL)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" ||
		!productRE.MatchString(c.Product) || reserved(c.Product) || !channelRE.MatchString(c.Channel) ||
		!labelRE.MatchString(c.Name) || strings.Trim(c.Name, " .") != c.Name || !labelRE.MatchString(c.Publisher) {
		return c, Error("config_invalid")
	}
	if len(c.keys()) == 0 || (c.SpareKey != "" && len(c.keys()) != 2) {
		return c, Error("config_key")
	}
	return c, nil
}

func (c Config) keys() (out []ed25519.PublicKey) {
	for _, k := range []string{c.Key, c.SpareKey} {
		if raw, err := base64.StdEncoding.Strict().DecodeString(k); err == nil && len(raw) == ed25519.PublicKeySize {
			out = append(out, raw)
		}
	}
	return out
}

func signed(body []byte) []byte { return append([]byte(listHead), body...) }

// SignList gives the file to publish: one line with the signature, then the list. One file, so a client never sees a
// new list with an old signature.
func SignList(l List, key ed25519.PrivateKey) ([]byte, error) {
	body, err := json.MarshalIndent(l, "", "  ")
	if err != nil {
		return nil, err
	}
	sig := base64.StdEncoding.EncodeToString(ed25519.Sign(key, signed(body)))
	return append([]byte(listHead+sig+"\n"), body...), nil
}

// ReadList checks the signature first, then everything in the list that does not depend on this PC's state.
func ReadList(data []byte, c Config, now time.Time) (List, error) {
	var l List
	if len(data) > listMax {
		return l, Error("list_too_large")
	}
	line, body, found := bytes.Cut(data, []byte("\n"))
	rest, head := bytes.CutPrefix(line, []byte(listHead))
	if !found || !head {
		return l, Error("list_damaged")
	}
	sig, err := base64.StdEncoding.Strict().DecodeString(string(rest))
	if err != nil {
		return l, Error("list_damaged")
	}
	good := false
	for _, k := range c.keys() {
		good = good || ed25519.Verify(k, signed(body), sig)
	}
	if !good {
		return l, Error("list_signature")
	}
	if json.Unmarshal(body, &l) != nil || l.V != 1 {
		return l, Error("list_damaged")
	}
	sum, err := hex.DecodeString(l.Package.SHA256)
	_, date := time.Parse(time.DateOnly, l.TooOldAfter)
	switch {
	case l.Product != c.Product:
		return l, Error("list_product")
	case l.Channel != c.Channel:
		return l, Error("list_channel")
	case !versionRE.MatchString(l.Version), l.Serial <= 0, err != nil, len(sum) != 32, l.Package.SHA256 != strings.ToLower(l.Package.SHA256),
		!packageRE.MatchString(l.Package.Name), l.Package.Size <= 0, l.Package.Size > packageMax,
		l.TooOldAfter != "" && date != nil, l.PausedBelow != "" && !versionRE.MatchString(l.PausedBelow), l.Issued.IsZero(), !l.Expires.After(l.Issued):
		return l, Error("list_invalid")
	case now.After(l.Expires):
		return l, Error("list_expired")
	case now.Add(clockLeeway).Before(l.Issued):
		return l, Error("list_not_yet")
	}
	return l, nil
}

// TooOld says whether the list stops this version today (the PC's own calendar; the named day still works).
func (l List) TooOld(version string, now time.Time) bool {
	return l.TooOldAfter != "" && Compare(version, l.Version) < 0 && now.Format(time.DateOnly) > l.TooOldAfter
}

// ReadKept reads a list that is kept, not fetched: everything counts but today's date.
func ReadKept(data []byte, c Config) (List, error) {
	var l List
	_, body, _ := bytes.Cut(data, []byte("\n"))
	if json.Unmarshal(body, &l) != nil {
		return List{}, Error("list_damaged")
	}
	return ReadList(data, c, l.Issued)
}

// GoodVersion: two to four numbers with dots, like 1.2.3.
func GoodVersion(v string) bool { return versionRE.MatchString(v) }
