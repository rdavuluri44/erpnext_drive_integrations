package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/url"
	"os"
	"path"
	"regexp"
	"strings"

	"example.com/erp/wc-update/internal/wcu"
)

// The browser engine of a release is never older than chromium_min in app/cef.lock.json. What counts is the version that
// stands in libcef.dll itself, not what the lock file says it should be: the package may have been built long ago.

var chromiumRE = regexp.MustCompile(`^\d{1,5}\.\d{1,5}\.\d{1,5}\.\d{1,5}$`)

// engineVersion reads "chromium-156.0.8078.159" out of the library's version information, where it stands as UTF-16. If
// there is more than one, the oldest counts.
func engineVersion(r io.Reader) (string, error) {
	const keep = 128 // longer than the text, which may lie across two pieces
	mark := []byte("c\x00h\x00r\x00o\x00m\x00i\x00u\x00m\x00-\x00")
	oldest := ""
	piece, have := make([]byte, 1<<20), 0
	for {
		n, err := io.ReadFull(r, piece[have:])
		have += n
		end := err == io.EOF || err == io.ErrUnexpectedEOF
		if err != nil && !end {
			return "", err
		}
		for at := 0; ; {
			i := bytes.Index(piece[at:have], mark)
			if i < 0 || (!end && at+i > have-keep) { // the last part comes again with the next piece
				break
			}
			at += i + len(mark)
			var text []byte
			for j := at; j+1 < have && len(text) < 40 && piece[j+1] == 0 && strings.IndexByte("0123456789.", piece[j]) >= 0; j += 2 {
				text = append(text, piece[j])
			}
			if v := string(text); chromiumRE.MatchString(v) && (oldest == "" || wcu.Compare(v, oldest) < 0) {
				oldest = v
			}
		}
		if end {
			break
		}
		copy(piece, piece[have-keep:have])
		have = keep
	}
	if oldest == "" {
		return "", errors.New("libcef.dll does not say which Chromium it is")
	}
	return oldest, nil
}

// checkEngine gives the engine's version, and refuses a release with one that is too old.
func checkEngine(lib io.Reader, lock string, trial bool) (string, error) {
	data, err := os.ReadFile(lock)
	if err != nil {
		return "", errors.New("--engine: app/cef.lock.json cannot be read")
	}
	var l struct {
		Min string `json:"chromium_min"`
	}
	if json.Unmarshal(data, &l) != nil || !chromiumRE.MatchString(l.Min) {
		return "", errors.New("--engine: no chromium_min in it")
	}
	have, err := engineVersion(lib)
	if trial {
		if err != nil {
			have = "unknown"
		}
		fmt.Fprintf(os.Stderr, "\n"+strings.Repeat("*", 78)+"\n"+
			"***  TRIAL BUILD, NOT A RELEASE. For our own test PCs only: give it to nobody else.\n"+
			"***  Browser engine: Chromium %s. A release needs %s or newer.\n"+strings.Repeat("*", 78)+"\n\n", have, l.Min)
		return have, nil
	}
	if err != nil {
		return "", err
	}
	if wcu.Compare(have, l.Min) < 0 {
		return "", fmt.Errorf("REFUSED: the browser engine is Chromium %s, and a release needs %s or newer (chromium_min in cef.lock.json)", have, l.Min)
	}
	return have, nil
}

func kind(trial bool) string {
	if trial {
		return "trial-"
	}
	return ""
}

func listName(trial bool) string {
	if trial {
		return "updates-trial.list"
	}
	return "updates.list"
}

// forChannel keeps a release out of the trial channel, and gives a trial build that channel and a list of its own beside
// the release's, so neither can be published over the other. Its phones are its own too: a trial is approved with a
// throw-away key, which must never count for a release.
func forChannel(settings []byte, c wcu.Config, trial bool, phones string) ([]byte, error) {
	if !trial {
		if phones != "" {
			return nil, errors.New("--trial-phones belongs to --trial")
		}
		if strings.HasPrefix(c.Channel, wcu.TrialChannel) {
			return nil, errors.New(`config.json: the channel "trial" belongs to trial builds (--trial)`)
		}
		return settings, nil
	}
	own, err := os.ReadFile(phones)
	if err != nil || !json.Valid(own) {
		return nil, errors.New("--trial-phones: the phones that approve trial builds are needed (testphone new)")
	}
	all := map[string]json.RawMessage{}
	if err := json.Unmarshal(bytes.TrimPrefix(settings, []byte("\ufeff")), &all); err != nil {
		return nil, wcu.Error("config_damaged")
	}
	for name := range all { // the PC reads names without looking at capitals: no second one may stay
		if strings.EqualFold(name, "update_channel") || strings.EqualFold(name, "update_url") || strings.EqualFold(name, "trusted_phones") {
			delete(all, name)
		}
	}
	u, err := url.Parse(c.UpdateURL)
	if err != nil {
		return nil, wcu.Error("config_invalid")
	}
	u.Path, u.RawPath = path.Join(path.Dir("/"+strings.TrimPrefix(u.Path, "/")), listName(true)), ""
	all["update_channel"], _ = json.Marshal(wcu.TrialChannel)
	all["update_url"], _ = json.Marshal(u.String())
	all["trusted_phones"] = own
	return json.MarshalIndent(all, "", "  ")
}
