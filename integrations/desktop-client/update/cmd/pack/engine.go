package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path"
	"regexp"
	"strings"

	"example.com/erp/wc-update/internal/pe"
	"example.com/erp/wc-update/internal/wcu"
)

// The browser engine of a release is never older than chromium_min in app/electron.lock.json. What counts is the version that
// stands in wc.exe itself, not what the lock file says it should be: the package may have been built long ago.

// engineVersion gives the versions of Electron and Chromium in the program. If there is more than one, the oldest counts.
func engineVersion(exe []byte) (electron, chromium string, err error) {
	oldest := func(all []string) (v string) {
		for _, each := range all {
			if v == "" || wcu.Compare(each, v) < 0 {
				v = each
			}
		}
		return v
	}
	e, c := pe.Versions(exe)
	if electron, chromium = oldest(e), oldest(c); electron == "" || chromium == "" {
		return "", "", errors.New("wc.exe does not say which Electron and Chromium it is")
	}
	return electron, chromium, nil
}

// checkEngine gives the engine as the release file names it, "45.8.2/156.0.8078.159" (Electron's version, then Chromium's),
// and refuses a release with one that is too old.
func checkEngine(exe []byte, lock string, trial bool) (string, error) {
	data, err := os.ReadFile(lock)
	if err != nil {
		return "", errors.New("--engine: app/electron.lock.json cannot be read")
	}
	var l struct {
		Min string `json:"chromium_min"`
	}
	if json.Unmarshal(data, &l) != nil || !chromiumRE.MatchString(l.Min) {
		return "", errors.New("--engine: no chromium_min in it")
	}
	electron, chromium, err := engineVersion(exe)
	if trial {
		have := electron + "/" + chromium
		if err != nil {
			have, chromium = "unknown", "unknown"
		}
		fmt.Fprintf(os.Stderr, "\n"+strings.Repeat("*", 78)+"\n"+
			"***  TRIAL BUILD, NOT A RELEASE. For our own test PCs only: give it to nobody else.\n"+
			"***  Browser engine: Chromium %s. A release needs %s or newer.\n"+strings.Repeat("*", 78)+"\n\n", chromium, l.Min)
		return have, nil
	}
	if err != nil {
		return "", err
	}
	if wcu.Compare(chromium, l.Min) < 0 {
		return "", fmt.Errorf("REFUSED: the browser engine is Chromium %s, and a release needs %s or newer (chromium_min in electron.lock.json)", chromium, l.Min)
	}
	return electron + "/" + chromium, nil
}

var (
	chromiumRE = regexp.MustCompile(`^\d{1,5}\.\d{1,5}\.\d{1,5}\.\d{1,5}$`)
	// What must not come along: Electron's own start program, which would run any folder it is given, and the app before Electron.
	leftoverRE = regexp.MustCompile(`(?i)^(electron\.exe|libcef\.dll|chrome_elf\.dll|wc\.dll|resources/(default_app\.asar|app/.*)|.*\.(pdb|map))$`)
)

// checkApp refuses an app's folder that is not whole or holds something of these.
func checkApp(files map[string]string) error {
	for _, name := range []string{"wc.exe", "resources/app.asar", "pages/start.html", "pages/logo.svg"} {
		if files[name] == "" {
			return fmt.Errorf("%s is missing", name)
		}
	}
	for name := range files {
		if leftoverRE.MatchString(name) {
			return fmt.Errorf("%s does not belong into a package", name)
		}
	}
	return nil
}

// checkProgram looks at the finished wc.exe: Electron's switches as the contract wants them, and the app.asar that it names.
func checkProgram(exe, asar string) error {
	data, err := os.ReadFile(exe)
	if err != nil {
		return err
	}
	return errors.Join(pe.CheckFuses(data), pe.CheckSeal(exe, asar))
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
