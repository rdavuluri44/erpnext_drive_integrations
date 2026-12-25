// Puts a release of the Windows client together (P198). Runs on Windows, on the operator's computer or on a build machine:
//
//	pack keygen --out DIR                 a new signing key, outside every repository; prints the public half
//	pack build  --app DIR --pages DIR --node FILE --node-tags TAGS --update FILE --config FILE --version 1.2.3 --out DIR
//	            --engine app\cef.lock.json [--logo FILE] [--icons DIR]   -> DIR\wc-1.2.3.zip
//	pack sign   --package ZIP --key FILE --out DIR --engine app\cef.lock.json [--expires-days 60]
//	            --last updates.list [--last-key OLD-PUBLIC-KEY [--last-differs]] | --first   [--paused-below 1.2.3] [--paused | --false-alarm]
//	            [--too-old-after 2027-01-31] [--serial N]   -> DIR\updates.list and DIR\setup-1.2.3.exe
//	pack pause  --list updates.list --config FILE --key FILE --out DIR [--expires-days 60]
//	                                      -> DIR\updates.list: the same version, and the program is paused
//	pack check  --setup FILE              reads a finished setup file as a PC would, and installs nothing
//
// Both refuse a browser engine older than chromium_min in cef.lock.json. "--trial" on both makes a build for our own test
// PCs instead, with any engine: its channel is "trial" and its files are wc-trial-..., setup-trial-... and updates-trial.list.
//
// Only "sign" needs the key, so a build machine never has it. Written with AI assistance (Claude).
package main

import (
	"archive/zip"
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/pem"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"

	"example.com/erp/wc-update/internal/wcu"
)

const (
	expiresDays    = 60 // how long a list counts; a list must be signed again before it runs out
	expiresDaysMax = 365
)

func main() {
	if len(os.Args) < 2 {
		fail(errors.New("keygen, build, sign or check"))
	}
	f := flag.NewFlagSet(os.Args[1], flag.ExitOnError)
	jobs := map[string]func(*flag.FlagSet, []string) error{"keygen": keygen, "build": build, "sign": sign, "pause": pause, "check": check}
	job, ok := jobs[os.Args[1]]
	if !ok {
		fail(errors.New("keygen, build, sign or check"))
	}
	if err := job(f, os.Args[2:]); err != nil {
		fail(err)
	}
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "pack:", err)
	os.Exit(1)
}

func need(f *flag.FlagSet, args []string, names ...string) error {
	f.Parse(args)
	for _, n := range names {
		if f.Lookup(n).Value.String() == "" {
			return fmt.Errorf("--%s is needed", n)
		}
	}
	return nil
}

// inRepository: a signing key never lies in a folder that Git looks at.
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

func keygen(f *flag.FlagSet, args []string) error {
	out := f.String("out", "", "folder for the key")
	if err := need(f, args, "out"); err != nil {
		return err
	}
	if inRepository(*out) {
		return errors.New("the key must not be made inside a Git checkout")
	}
	pub, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		return err
	}
	raw, err := x509.MarshalPKCS8PrivateKey(private)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(*out, 0o700); err != nil {
		return err
	}
	file, err := os.OpenFile(filepath.Join(*out, "wc-update.pem"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	err = pem.Encode(file, &pem.Block{Type: "PRIVATE KEY", Bytes: raw})
	if err := errors.Join(err, file.Close()); err != nil {
		return err
	}
	fmt.Println(`"update_key":`, `"`+base64.StdEncoding.EncodeToString(pub)+`"`)
	return nil
}

// readKey takes a file, or "-" for a password manager that writes the key to our input.
func readKey(path string) (ed25519.PrivateKey, error) {
	var data []byte
	var err error
	if path == "-" {
		data, err = io.ReadAll(io.LimitReader(os.Stdin, 1<<16))
	} else if inRepository(filepath.Dir(path)) {
		return nil, errors.New("the key lies inside a Git checkout")
	} else {
		data, err = os.ReadFile(path)
	}
	if err != nil {
		return nil, errors.New("the key cannot be read")
	}
	block, _ := pem.Decode(data)
	if block == nil {
		return nil, errors.New("no key in it")
	}
	any, err := x509.ParsePKCS8PrivateKey(block.Bytes)
	if private, ok := any.(ed25519.PrivateKey); err == nil && ok {
		return private, nil
	}
	return nil, errors.New("not an Ed25519 key")
}

var pageRE = regexp.MustCompile(`\.(html|css|js|svg)$`)

func build(f *flag.FlagSet, args []string) error {
	app := f.String("app", "", "the app's package folder (wc.exe, wc.dll, CEF's files)")
	pages := f.String("pages", "", "app/pages")
	node := f.String("node", "", "wc-node.exe")
	nodeTags := f.String("node-tags", "", "the build tags wc-node.exe must have")
	update := f.String("update", "", "update.exe")
	config := f.String("config", "", "the deployment's config.json, from its private profile")
	version := f.String("version", "", "like 1.2.3")
	out := f.String("out", "", "folder for the result")
	logo := f.String("logo", "", "the deployment's logo.svg (else the one in pages)")
	icons := f.String("icons", "", "folder with favicon-16/32/48/192.png for the programs' icon")
	engine := f.String("engine", "", "app/cef.lock.json: the lowest engine a release may have")
	trial := f.Bool("trial", false, "for our own test PCs only: any engine, a channel of its own")
	if err := need(f, args, "engine", "app", "pages", "node", "node-tags", "update", "config", "version", "out"); err != nil {
		return err
	}
	if !wcu.GoodVersion(*version) {
		return errors.New("a version like 1.2.3 is needed")
	}
	settings, err := os.ReadFile(*config)
	if err != nil {
		return errors.New("the settings cannot be read")
	}
	c, err := wcu.ParseConfig(settings)
	if err != nil {
		return err // a code, never a value
	}
	if settings, err = forChannel(settings, c, *trial); err != nil {
		return err
	}
	if c, err = wcu.ParseConfig(settings); err != nil {
		return err
	}
	if err := errors.Join(checkNetwork(settings), checkNode(*node, *nodeTags)); err != nil {
		return err
	}
	lib, err := os.Open(filepath.Join(*app, "libcef.dll"))
	if err != nil {
		return errors.New("libcef.dll is missing")
	}
	err = checkEngine(lib, *engine, *trial)
	lib.Close()
	if err != nil {
		return err
	}
	// name in the package -> file, or bytes
	files, texts := map[string]string{}, map[string][]byte{"config.json": settings}
	err = filepath.WalkDir(*app, func(path string, d fs.DirEntry, err error) error {
		if err != nil || d.IsDir() {
			return err
		}
		name, err := filepath.Rel(*app, path)
		files[filepath.ToSlash(name)] = path
		return err
	})
	if err != nil {
		return err
	}
	for _, name := range []string{"config.json", "update.exe", "wc-node.exe"} {
		if files[name] != "" {
			return fmt.Errorf("the app's folder already holds %s", name)
		}
	}
	entries, err := os.ReadDir(*pages)
	if err != nil {
		return err
	}
	for _, e := range entries {
		if !e.IsDir() && pageRE.MatchString(e.Name()) {
			files["pages/"+e.Name()] = filepath.Join(*pages, e.Name())
		}
	}
	if *logo != "" {
		files["pages/logo.svg"] = *logo
	}
	files["wc-node.exe"] = *node
	for _, name := range []string{"wc.exe", "wc.dll", "libcef.dll", "pages/start.html", "pages/logo.svg"} {
		if files[name] == "" {
			return fmt.Errorf("%s is missing", name)
		}
	}
	if err := os.MkdirAll(*out, 0o700); err != nil {
		return err
	}
	branded, err := os.MkdirTemp(*out, "branded-")
	if err != nil {
		return err
	}
	defer os.RemoveAll(branded)
	files["update.exe"] = *update
	for _, name := range []string{"update.exe", "wc.exe", "wc.dll", "wc-node.exe"} { // ours; what others made keeps their names
		data, err := os.ReadFile(files[name])
		if err != nil {
			return err
		}
		files[name] = filepath.Join(branded, name)
		if err := os.WriteFile(files[name], data, 0o700); err != nil {
			return err
		}
		if name == "update.exe" {
			err = brand(files[name], c, *version, *icons)
		} else {
			err = property(files[name], c, *version)
		}
		if err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
	}

	names := make([]string, 0, len(files)+1)
	for name := range files {
		names = append(names, name)
	}
	names = append(names, "config.json")
	sort.Strings(names)
	path := filepath.Join(*out, "wc-"+kind(*trial)+*version+".zip")
	file, err := os.Create(path)
	if err != nil {
		return err
	}
	z := zip.NewWriter(file)
	for _, name := range names { // the same input gives the same package: no dates in it
		w, err := z.CreateHeader(&zip.FileHeader{Name: name, Method: zip.Deflate})
		if err != nil {
			return err
		}
		if text, ok := texts[name]; ok {
			_, err = w.Write(text)
		} else {
			err = copyInto(w, files[name])
		}
		if err != nil {
			return err
		}
	}
	if err := errors.Join(z.Close(), file.Close()); err != nil {
		return err
	}
	p, total, err := describe(path)
	if err != nil {
		return err
	}
	fmt.Printf("%s: %d files, %.1f MB, unpacked %.1f MB\n", p.Name, len(names), float64(p.Size)/1e6, float64(total)/1e6)
	return nil
}

func copyInto(w io.Writer, path string) error {
	in, err := os.Open(path)
	if err != nil {
		return err
	}
	defer in.Close()
	_, err = io.Copy(w, in)
	return err
}

func describe(path string) (wcu.Package, uint64, error) {
	file, err := os.Open(path)
	if err != nil {
		return wcu.Package{}, 0, err
	}
	defer file.Close()
	h := sha256.New()
	size, err := io.Copy(h, file)
	if err != nil {
		return wcu.Package{}, 0, err
	}
	_, total, err := wcu.CheckZip(file, size)
	return wcu.Package{Name: filepath.Base(path), Size: size, SHA256: hex.EncodeToString(h.Sum(nil))}, total, err
}

func fromZip(path, name string) ([]byte, error) {
	z, err := zip.OpenReader(path)
	if err != nil {
		return nil, err
	}
	defer z.Close()
	file, err := z.Open(name)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	return io.ReadAll(file)
}

func sign(f *flag.FlagSet, args []string) error {
	pack := f.String("package", "", "the package made by build")
	keyFile := f.String("key", "", "the signing key's file, or - to read it from the input")
	out := f.String("out", "", "folder for the result")
	days := f.Int("expires-days", expiresDays, "how long the list counts, 1 to 365")
	tooOld := f.String("too-old-after", "", "after this day (like 2027-01-31) versions older than this one stop")
	serial := f.Int64("serial", 0, "default: the seconds of the clock, so a later list always counts more")
	engine := f.String("engine", "", "app/cef.lock.json: the lowest engine a release may have")
	trial := f.Bool("trial", false, "sign a trial build")
	paused := f.Bool("paused", false, "the program stays paused with this version too")
	lastFile := f.String("last", "", "the list that is published now, best our own copy; without it the one in --out")
	lastKey := f.String("last-key", "", "the public key that --last is signed with, when the package's settings no longer name it")
	lastDiffers := f.Bool("last-differs", false, "with --last-key: go on although --last is not the list that lies in --out")
	first := f.Bool("first", false, "there is no published list yet")
	below := f.String("paused-below", "", "versions older than this one are paused; \"none\" for no such version. Without it the last list's stays")
	falseAlarm := f.Bool("false-alarm", false, "end the pause of the version that is out: it was good after all")
	if err := need(f, args, "package", "key", "out", "engine"); err != nil {
		return err
	}
	if *days < 1 || *days > expiresDaysMax {
		return errors.New("--expires-days: 1 to 365")
	}
	if _, err := time.Parse(time.DateOnly, *tooOld); *tooOld != "" && err != nil {
		return errors.New("--too-old-after: a day like 2027-01-31")
	}
	version, ok := strings.CutPrefix(strings.TrimSuffix(filepath.Base(*pack), ".zip"), "wc-")
	version, named := strings.CutPrefix(version, kind(true))
	if !ok || !wcu.GoodVersion(version) {
		return errors.New("not a package of build")
	}
	settings, err := fromZip(*pack, "config.json")
	if err != nil {
		return err
	}
	c, err := wcu.ParseConfig(settings)
	if err != nil {
		return err
	}
	if is := c.Channel == wcu.TrialChannel; is != *trial || is != named {
		return errors.New("a trial build is signed with --trial, and only a trial build")
	}
	if err := checkNetwork(settings); err != nil {
		return err
	}
	if err := engineInZip(*pack, *engine, *trial); err != nil {
		return err
	}
	private, err := readKey(*keyFile)
	if err != nil {
		return err
	}
	p, _, err := describe(*pack)
	if err != nil {
		return err
	}
	now := time.Now().UTC().Truncate(time.Second)
	last, err := lastList(*lastFile, filepath.Join(*out, listName(*trial)), *first, *lastKey, c)
	if err != nil {
		return err
	}
	lowest, err := lowestGood(last, version, *below, *paused, *falseAlarm)
	if err != nil {
		return err
	}
	if *serial == 0 {
		*serial = max(now.Unix(), last.Serial+1)
	}
	if *serial <= last.Serial {
		return errors.New("--serial: not higher than the last list's")
	}
	l := wcu.List{V: 1, Product: c.Product, Channel: c.Channel, Serial: *serial, Version: version, Issued: now,
		Expires: now.AddDate(0, 0, *days), TooOldAfter: *tooOld, Paused: *paused, PausedBelow: lowest, Package: p}
	if *lastKey != "" {
		if err := compareLast(*lastFile, filepath.Join(*out, listName(*trial)), *lastKey, c, last, l, *lastDiffers); err != nil {
			return err
		}
	}
	list, err := wcu.SignList(l, private)
	if err != nil {
		return err
	}
	if _, err := wcu.ReadList(list, c, now); err != nil {
		return fmt.Errorf("the PCs would refuse this list (is this the key in the package's settings?): %w", err)
	}
	if err := os.MkdirAll(*out, 0o700); err != nil {
		return err
	}
	program, err := fromZip(*pack, "update.exe")
	if err != nil {
		return err
	}
	setup := filepath.Join(*out, "setup-"+kind(*trial)+version+".exe")
	file, err := os.Create(setup)
	if err != nil {
		return err
	}
	_, err = file.Write(program)
	if err == nil {
		err = copyInto(file, *pack)
	}
	if err == nil {
		_, err = file.Write(append(bytes.Clone(list), wcu.Tail(int(p.Size), len(list))...))
	}
	if err := errors.Join(err, file.Close()); err != nil {
		return err
	}
	if err := checkSetup(setup); err != nil {
		return err
	}
	// Last, and as one step: a published folder never holds a list whose package is not there yet.
	name := listName(*trial)
	if err := writeList(*out, name, list); err != nil {
		return err
	}
	fmt.Printf("version %s, serial %d, counts until %s\n", version, l.Serial, l.Expires.Format(time.DateOnly))
	if last.Version != "" {
		fmt.Printf("the list before it, as given: version %s of %s; check that this is the one that is out\n", last.Version, last.Issued.Format(time.DateOnly))
	}
	fmt.Println(pauseText(l, last))
	fmt.Printf("publish the package first, %s last, in the folder of update_url\n", name)
	return nil
}

func check(f *flag.FlagSet, args []string) error {
	setup := f.String("setup", "", "the setup file")
	if err := need(f, args, "setup"); err != nil {
		return err
	}
	if err := checkSetup(*setup); err != nil {
		return err
	}
	fmt.Println("the setup file is whole")
	return nil
}

func checkSetup(path string) error {
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return err
	}
	p, ok := wcu.ReadPayload(file, info.Size())
	if !ok {
		return errors.New("no package in the setup file")
	}
	_, _, err = p.Open()
	return err
}
