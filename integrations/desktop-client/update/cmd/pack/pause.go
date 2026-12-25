package main

import (
	"bytes"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"example.com/erp/wc-update/internal/wcu"
)

// pause signs the published list again, with "paused" in it. It offers the same version and the same package as before, so
// it needs no package and does not look at the browser engine: a flaw in the engine that is out is the very reason for a
// pause. It can only pause. The way back is "sign", which does look at the engine.
func pause(f *flag.FlagSet, args []string) error {
	listFile := f.String("list", "", "the list that is published now; best our own copy")
	config := f.String("config", "", "the deployment's config.json, from its private profile")
	keyFile := f.String("key", "", "the signing key's file, or - to read it from the input")
	out := f.String("out", "", "folder for the result")
	days := f.Int("expires-days", expiresDays, "how long the list counts, 1 to 365")
	trial := f.Bool("trial", false, "pause the trial builds")
	if err := need(f, args, "list", "config", "key", "out"); err != nil {
		return err
	}
	if *days < 1 || *days > expiresDaysMax {
		return errors.New("--expires-days: 1 to 365")
	}
	settings, err := os.ReadFile(*config)
	if err != nil {
		return errors.New("the settings cannot be read")
	}
	c, err := wcu.ParseConfig(settings)
	if err != nil {
		return err
	}
	if settings, err = forChannel(settings, c, *trial); err != nil {
		return err
	}
	if c, err = wcu.ParseConfig(settings); err != nil {
		return err
	}
	data, err := os.ReadFile(*listFile)
	if err != nil {
		return errors.New("the list cannot be read")
	}
	l, err := wcu.ReadKept(data, c) // it may be past its date: that is no reason not to pause
	if err != nil {
		return fmt.Errorf("this is not a list of ours for this channel: %w", err)
	}
	private, err := readKey(*keyFile)
	if err != nil {
		return err
	}
	was := l.Issued
	now := time.Now().UTC().Truncate(time.Second)
	l.Serial, l.Issued, l.Expires, l.Paused = max(now.Unix(), l.Serial+1), now, now.AddDate(0, 0, *days), true
	list, err := wcu.SignList(l, private)
	if err != nil {
		return err
	}
	if _, err := wcu.ReadList(list, c, now); err != nil {
		return fmt.Errorf("the PCs would refuse this list (is this the key in the settings?): %w", err)
	}
	if err := os.MkdirAll(*out, 0o700); err != nil {
		return err
	}
	name := listName(*trial)
	if err := writeList(*out, name, list); err != nil {
		return err
	}
	fmt.Printf("PAUSED: version %s and older, from the list of %s; serial %d, counts until %s\n", l.Version, was.Format(time.DateOnly), l.Serial, l.Expires.Format(time.DateOnly))
	fmt.Println(pauseText(l, wcu.List{PausedBelow: l.PausedBelow}))
	fmt.Printf("check that this is the version that is out, then publish only %s. A PC that has read it stays paused, also after\n"+
		"that day; for PCs that come later, pause again before it. To end the pause: \"pack sign\" of a newer version, with\n"+
		"this list as --last\n", name)
	return nil
}

// lastList reads the list that is published now. What it says about a pause must live on in every later list, so "sign"
// does not go on without it. After a change of keys its key is named by itself, for this list only: what the PCs take is
// still decided by the settings.
func lastList(path, inOut string, first bool, key string, c wcu.Config) (wcu.List, error) {
	if key != "" {
		if first {
			return wcu.List{}, errors.New("--last-key belongs to --last, not to --first")
		}
		c.Key, c.SpareKey = key, ""
	}
	if path == "" {
		if _, err := os.Stat(inOut); err == nil {
			path = inOut
		}
	}
	switch {
	case first && path != "":
		return wcu.List{}, errors.New("--first, but there is a list already")
	case first:
		return wcu.List{}, nil
	case path == "":
		return wcu.List{}, errors.New("--last: the list that is published now is needed, so that a pause in it is not lost (--first when there is none yet)")
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return wcu.List{}, errors.New("--last: the list cannot be read")
	}
	l, err := wcu.ReadKept(data, c)
	if err == wcu.Error("list_signature") {
		return l, errors.New("--last: signed with another key. After a change of keys give --last-key with the old public key, from the settings before; do not use --first, it forgets a pause")
	}
	if err != nil {
		return l, fmt.Errorf("--last: this is not a list of ours for this channel: %w", err)
	}
	return l, nil
}

// compareLast shows what a list signed with the old key brings along. That key may be in other hands, and then its
// signature proves nothing: a list that is not our own copy, when that lies in --out, is taken only when told.
func compareLast(path, own, key string, c wcu.Config, last, next wcu.List, told bool) error {
	row := func(name string, l wcu.List) {
		below := l.PausedBelow
		if below == "" {
			below = "none"
		}
		fmt.Printf("%-16s version %s, %s, serial %d, paused %v, paused_below %s\n", name, l.Version, l.Issued.Format(time.DateTime), l.Serial, l.Paused, below)
	}
	row("the last list:", last)
	row("the new list:", next)
	ours, err := os.ReadFile(own)
	if os.IsNotExist(err) {
		fmt.Println("no copy of ours in --out to compare with. If the old key may be stolen, --last must be our own copy, never one from the server")
		return nil
	}
	if err != nil {
		return errors.New("our own copy in --out cannot be read")
	}
	if path == "" {
		return nil // the last list is that copy
	}
	given, err := os.ReadFile(path)
	if err != nil {
		return errors.New("--last: the list cannot be read")
	}
	if bytes.Equal(ours, given) {
		return nil
	}
	mine, err := wcu.ReadKept(ours, c)
	if err != nil {
		c.Key, c.SpareKey = key, ""
		mine, err = wcu.ReadKept(ours, c)
	}
	why := "--last is not the same as our own copy in --out"
	if err != nil {
		why += ", which is not a good list"
	} else {
		row("our own copy:", mine)
		if last.Serial < mine.Serial {
			why += ", and older"
		}
	}
	if told {
		fmt.Println("*** " + why + ": taken, as told ***")
		return nil
	}
	return errors.New(why + ": it may drop a pause, and a stolen key can sign such a list. Find out why; --last-differs goes on with it")
}

// lowestGood is the paused_below of a new list: the last one's, raised by a fix, and lowered only when told.
func lowestGood(last wcu.List, version, told string, paused, falseAlarm bool) (string, error) {
	lowest := last.PausedBelow
	if falseAlarm && (!last.Paused || paused || wcu.Compare(version, last.Version) != 0) {
		return "", errors.New("--false-alarm is for signing the paused version again")
	}
	if last.Paused {
		switch newer := wcu.Compare(version, last.Version); {
		case newer < 0:
			return "", fmt.Errorf("version %s is paused: an older one cannot end that", last.Version)
		case newer == 0 && !paused && !falseAlarm:
			return "", fmt.Errorf("version %s is paused: --paused keeps it so, --false-alarm ends it, or make a newer version", version)
		case newer > 0 && (lowest == "" || wcu.Compare(version, lowest) > 0): // whatever this one is, those before it are not good
			lowest = version
		}
	}
	switch {
	case told == "none":
		lowest = ""
	case told != "" && !wcu.GoodVersion(told):
		return "", errors.New("--paused-below: a version like 1.2.3, or none")
	case told != "":
		lowest = told
	}
	if lowest != "" && wcu.Compare(version, lowest) < 0 {
		return "", fmt.Errorf("versions older than %s are paused, and this is %s: nobody could use it", lowest, version)
	}
	return lowest, nil
}

// pauseText says what a new list does, loudly when it frees versions that were paused.
func pauseText(l, last wcu.List) string {
	var say []string
	if l.Paused {
		say = append(say, "PAUSED: every version")
	}
	if l.PausedBelow != "" {
		say = append(say, "PAUSED: every version older than "+l.PausedBelow)
	}
	if len(say) == 0 {
		say = append(say, "paused: none")
	}
	if last.PausedBelow != "" && (l.PausedBelow == "" || wcu.Compare(l.PausedBelow, last.PausedBelow) < 0) {
		say = append(say, "*** LOWERED: until now every version older than "+last.PausedBelow+" was paused ***")
	}
	return strings.Join(say, "\n")
}

// writeList replaces a list as one step.
func writeList(dir, name string, list []byte) error {
	tmp := filepath.Join(dir, name+".new")
	if err := os.WriteFile(tmp, list, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, filepath.Join(dir, name))
}
