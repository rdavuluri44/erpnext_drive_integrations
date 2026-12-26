// Puts a release of the Windows client together (P198). Runs on Windows, best on GitHub's build machine:
//
//	pack build  --app DIR --pages DIR --node FILE --node-tags TAGS --update FILE --config FILE --version 1.2.3 --out DIR
//	            --engine app\electron.lock.json [--logo FILE] [--icons DIR]
//	            -> DIR\wc-1.2.3.zip, DIR\setup-1.2.3.exe and DIR\release-1.2.3.json
//	pack check  --setup FILE              reads a finished setup file as a PC would, and installs nothing
//
// It has no key and signs nothing: the release file goes to the ERP, and an administrator approves the update there on the
// phone. "build" prints the code that the phone shows too. A browser engine older than chromium_min in electron.lock.json
// is refused. "--trial --trial-phones FILE" makes a build for our own test PCs instead, with any engine and phones of its own:
// its channel is "trial" and its files are wc-trial-..., setup-trial-..., release-trial-... and updates-trial.list.
//
// Written with AI assistance (Claude).
package main

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"time"

	"example.com/erp/wc-update/internal/wcu"
)

func main() {
	if len(os.Args) < 2 {
		fail(errors.New("build or check"))
	}
	f := flag.NewFlagSet(os.Args[1], flag.ExitOnError)
	jobs := map[string]func(*flag.FlagSet, []string) error{"build": build, "check": check}
	job, ok := jobs[os.Args[1]]
	if !ok {
		fail(errors.New("build or check"))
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

var pageRE = regexp.MustCompile(`\.(html|css|js|svg)$`)

func build(f *flag.FlagSet, args []string) error {
	app := f.String("app", "", "the app's package folder (wc.exe, which is Electron, resources\\app.asar, Electron's files)")
	pages := f.String("pages", "", "app/pages")
	node := f.String("node", "", "wc-node.exe")
	nodeTags := f.String("node-tags", "", "the build tags wc-node.exe must have")
	update := f.String("update", "", "update.exe")
	config := f.String("config", "", "the deployment's config.json, from its private profile")
	version := f.String("version", "", "like 1.2.3")
	out := f.String("out", "", "folder for the result")
	logo := f.String("logo", "", "the deployment's logo.svg (else the one in pages)")
	icons := f.String("icons", "", "folder with favicon-16/32/48/192.png for the programs' icon")
	engine := f.String("engine", "", "app/electron.lock.json: the lowest engine a release may have")
	trial := f.Bool("trial", false, "for our own test PCs only: any engine, a channel of its own")
	trialPhones := f.String("trial-phones", "", "with --trial: the phones that approve trial builds")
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
	if settings, err = forChannel(settings, c, *trial, *trialPhones); err != nil {
		return err
	}
	if c, err = wcu.ParseConfig(settings); err != nil {
		return err
	}
	if err := errors.Join(checkNetwork(settings), checkNode(*node, *nodeTags)); err != nil {
		return err
	}
	program, err := os.ReadFile(filepath.Join(*app, "wc.exe"))
	if err != nil {
		return errors.New("wc.exe is missing")
	}
	runs, err := checkEngine(program, *engine, *trial)
	program = nil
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
	if err := checkApp(files); err != nil {
		return err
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
	for _, name := range []string{"update.exe", "wc.exe", "wc-node.exe"} { // ours; what others made keeps their names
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
	if err := checkProgram(files["wc.exe"], files["resources/app.asar"]); err != nil {
		return err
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
	if err := makeSetup(filepath.Join(*out, "setup-"+kind(*trial)+*version+".exe"), files["update.exe"], path, c, *version, p); err != nil {
		return err
	}
	r := wcu.Release{V: 1, Product: c.Product, Channel: c.Channel, Version: *version, Engine: runs, Phones: c.Phones.Sum(), Package: p}
	data, _ := json.MarshalIndent(r, "", "  ")
	if err := os.WriteFile(filepath.Join(*out, "release-"+kind(*trial)+*version+".json"), data, 0o600); err != nil {
		return err
	}
	fmt.Printf("%s: %d files, %.1f MB, unpacked %.1f MB\n", p.Name, len(names), float64(p.Size)/1e6, float64(total)/1e6)
	for _, code := range c.Phones.Codes() {
		fmt.Println("a phone that counts at first:", code)
	}
	fmt.Println("Code", wcu.ShortCode(p.SHA256))
	return nil
}

// makeSetup writes the one setup file: the program, the package and a list that nobody approved. Whoever starts the file
// decides for that PC; every later update needs the phone.
func makeSetup(path, program, pack string, c wcu.Config, version string, p wcu.Package) error {
	now := time.Now().UTC().Truncate(time.Second)
	list := wcu.List{V: 2, Product: c.Product, Channel: c.Channel, Serial: now.Unix(), Version: version, Issued: now,
		Expires: now.AddDate(0, 0, 60), Package: p}.Written()
	file, err := os.Create(path)
	if err != nil {
		return err
	}
	err = copyInto(file, program)
	if err == nil {
		err = copyInto(file, pack)
	}
	if err == nil {
		_, err = file.Write(append(list, wcu.Tail(int(p.Size), len(list))...))
	}
	if err := errors.Join(err, file.Close()); err != nil {
		return err
	}
	return checkSetup(path)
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
