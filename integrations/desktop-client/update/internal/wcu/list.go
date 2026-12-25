// Package wcu installs, updates and removes the Windows client for one Windows user (P198). See ../../README.md.
// Written with AI assistance (Claude).
package wcu

import (
	"bytes"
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
	listHead    = "wc-update-v2"
	listMax     = 2 << 20 // the chain of phones grows with every change of them, about 2 KB each
	packageMax  = 1 << 30
	clockLeeway = 24 * time.Hour
)

// List is the update list: the one version a channel offers now. It counts only with a phone's approval (approval.go).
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
	Phones    Phones `json:"trusted_phones"` // the phones whose approval counts, when this package was made
}

// ThinClient is the product of the thin client's lists, which have the same form; no Windows client may be called so.
const ThinClient = "thinclient"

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
		!productRE.MatchString(c.Product) || reserved(c.Product) || strings.EqualFold(c.Product, ThinClient) || !channelRE.MatchString(c.Channel) ||
		!labelRE.MatchString(c.Name) || strings.Trim(c.Name, " .") != c.Name || !labelRE.MatchString(c.Publisher) {
		return c, Error("config_invalid")
	}
	if !c.Phones.valid(c) {
		return c, Error("config_phones")
	}
	return c, nil
}

// PlainList reads a list without an approval: the one inside a setup file, which a person starts by hand.
func PlainList(body []byte, c Config) (List, error) {
	var l List
	if !readExact(body, &l) || l.V != 2 {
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
		l.TooOldAfter != "" && date != nil, l.PausedBelow != "" && !versionRE.MatchString(l.PausedBelow), !plainTime(l.Issued), !plainTime(l.Expires), !l.Expires.After(l.Issued):
		return l, Error("list_invalid")
	}
	return l, nil
}

// plainTime: UTC and whole seconds, 2027-01-10T12:00:00Z.
func plainTime(t time.Time) bool {
	text, _ := t.MarshalText()
	return string(text) == t.UTC().Format("2006-01-02T15:04:05Z") && t.Unix() > 0
}

// Written is the list as it is approved and published.
func (l List) Written() []byte { return written(l) }

// ReadList reads the published file. known: the phones whose approval counts on this PC now. The answer's phones are the
// ones after the file's chain; they count also when the list itself does not, so that a removal arrives even then.
func ReadList(data []byte, c Config, known Phones, now time.Time) (List, Phones, error) {
	return readList(data, c, known, now, true)
}

// ReadKept reads a list that is kept, not fetched: everything counts but today's date.
func ReadKept(data []byte, c Config, known Phones) (List, error) {
	l, _, err := readList(data, c, known, time.Unix(1<<40, 0), false)
	return l, err
}

func readList(data []byte, c Config, known Phones, now time.Time, dated bool) (List, Phones, error) {
	var l List
	if len(data) > listMax {
		return l, known, Error("list_too_large")
	}
	head, rest, _ := bytes.Cut(data, []byte("\n"))
	line, body, found := bytes.Cut(rest, []byte("\n"))
	var e envelope
	if string(head) != listHead || !found || !readExact(line, &e) || e.Chain == nil {
		return l, known, Error("list_damaged")
	}
	phones, err := follow(known, e.Chain, c, now)
	if err != nil {
		return l, phones, err
	}
	if l, err = PlainList(body, c); err != nil {
		return List{}, phones, err
	}
	at, err := e.Approval.check(phones, keyRelease, l.Shown())
	if err == nil {
		err = inTime(at, l.Serial, now)
	}
	switch {
	case err != nil:
	case !dated:
	case now.After(l.Expires) || now.After(at.AddDate(0, 0, approvalDays)):
		err = Error("list_expired")
	case now.Add(clockLeeway).Before(l.Issued):
		err = Error("list_not_yet")
	}
	if err != nil {
		return List{}, phones, err
	}
	return l, phones, nil
}

// TooOld says whether the list stops this version today (the PC's own calendar; the named day still works).
func (l List) TooOld(version string, now time.Time) bool {
	return l.TooOldAfter != "" && Compare(version, l.Version) < 0 && now.Format(time.DateOnly) > l.TooOldAfter
}

// GoodVersion: two to four numbers with dots, like 1.2.3.
func GoodVersion(v string) bool { return versionRE.MatchString(v) }
