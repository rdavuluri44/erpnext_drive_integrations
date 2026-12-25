package main

import (
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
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
	fmt.Printf("check that this is the version that is out, then publish only %s. A PC that has read it stays paused, also after\n"+
		"that day; for PCs that come later, pause again before it. To end the pause: \"pack sign\" of a release\n", name)
	return nil
}

// writeList replaces a list as one step.
func writeList(dir, name string, list []byte) error {
	tmp := filepath.Join(dir, name+".new")
	if err := os.WriteFile(tmp, list, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, filepath.Join(dir, name))
}
