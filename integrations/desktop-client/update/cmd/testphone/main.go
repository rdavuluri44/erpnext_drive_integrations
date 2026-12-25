// A stand-in for an administrator's phone, for the tests and the trial channel (P198). A release is never approved with it:
// its key counts only where a build was told to trust it, and the ERP refuses a release that trusts phones it does not know.
//
//	testphone new     --out DIR --product NAME [--channel trial]   -> DIR\phone.pem (made once) and DIR\phones-<channel>.json
//	testphone approve --key FILE --release release-1.2.3.json --out LIST [--paused] [--paused-below 1.2.3] [--too-old-after 2027-01-31]
//	                  -> the published list; a list that is there already gives the next serial
//
// Written with AI assistance (Claude).
package main

import (
	"crypto/ecdsa"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"example.com/erp/wc-update/internal/wcu"
)

func main() {
	jobs := map[string]func(*flag.FlagSet, []string) error{"new": create, "approve": approve}
	if len(os.Args) < 2 || jobs[os.Args[1]] == nil {
		fmt.Fprintln(os.Stderr, "testphone: new or approve")
		os.Exit(1)
	}
	if err := jobs[os.Args[1]](flag.NewFlagSet(os.Args[1], flag.ExitOnError), os.Args[2:]); err != nil {
		fmt.Fprintln(os.Stderr, "testphone:", err)
		os.Exit(1)
	}
}

// inRepository: a key never lies in a folder that Git looks at, not even a throw-away one.
func inRepository(path string) bool {
	path, err := filepath.Abs(path)
	if err != nil {
		return true
	}
	for {
		if _, err := os.Stat(filepath.Join(path, ".git")); err == nil {
			return true
		}
		up := filepath.Dir(path)
		if up == path {
			return false
		}
		path = up
	}
}

func readPhone(path string) (*wcu.Phone, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	block, _ := pem.Decode(data)
	if block == nil {
		return nil, errors.New("no key in it")
	}
	any, err := x509.ParsePKCS8PrivateKey(block.Bytes)
	key, ok := any.(*ecdsa.PrivateKey)
	if err != nil || !ok {
		return nil, errors.New("not a test phone's key")
	}
	return &wcu.Phone{Key: key, User: "test@example.com"}, nil
}

func create(f *flag.FlagSet, args []string) error {
	out := f.String("out", "", "folder for the key and the list of phones")
	product := f.String("product", "", "the product of config.json")
	channel := f.String("channel", wcu.TrialChannel, "the channel the phone counts for")
	f.Parse(args)
	if *out == "" || *product == "" {
		return errors.New("--out and --product are needed")
	}
	if inRepository(*out) {
		return errors.New("the key must not be made inside a Git checkout")
	}
	if err := os.MkdirAll(*out, 0o700); err != nil {
		return err
	}
	file := filepath.Join(*out, "phone.pem")
	phone, err := readPhone(file)
	if errors.Is(err, os.ErrNotExist) {
		phone = wcu.NewPhone()
		der, _ := x509.MarshalPKCS8PrivateKey(phone.Key)
		err = os.WriteFile(file, pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: der}), 0o600)
	}
	if err != nil {
		return err
	}
	data, _ := json.Marshal(wcu.TrustedPhones(*product, *channel, 1, phone))
	return os.WriteFile(filepath.Join(*out, "phones-"+*channel+".json"), data, 0o600)
}

func approve(f *flag.FlagSet, args []string) error {
	key := f.String("key", "", "phone.pem of \"new\"")
	release := f.String("release", "", "the release file of \"pack build\"")
	out := f.String("out", "", "the list to write")
	paused := f.Bool("paused", false, "every version is paused")
	below := f.String("paused-below", "", "versions older than this one are paused")
	tooOld := f.String("too-old-after", "", "after this day older versions stop")
	f.Parse(args)
	phone, err := readPhone(*key)
	if err != nil {
		return err
	}
	data, err := os.ReadFile(*release)
	if err != nil {
		return err
	}
	var r wcu.Release
	if err := json.Unmarshal(data, &r); err != nil {
		return err
	}
	now := time.Now().UTC().Truncate(time.Second)
	serial := now.Unix()
	if old, err := os.ReadFile(*out); err == nil {
		serial = max(serial, wcu.SerialOf(old)+1)
	}
	l := wcu.List{V: 2, Product: r.Product, Channel: r.Channel, Serial: serial, Version: r.Version, Issued: now,
		Expires: now.AddDate(0, 0, 60), TooOldAfter: *tooOld, Paused: *paused, PausedBelow: *below, Package: r.Package}
	if err := os.WriteFile(*out+".new", wcu.Publish(l, phone.Approve(l, now), nil), 0o600); err != nil {
		return err
	}
	fmt.Println(l.Shown())
	return os.Rename(*out+".new", *out)
}
