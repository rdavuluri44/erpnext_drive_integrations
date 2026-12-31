// The Windows client's installer, updater and starter, one program for four jobs (P198):
//
//	<setup file>.exe    with a package behind it: installs, updates or repairs, and starts the app; asks nothing
//	wc.exe              in the product's folder: starts the current version; "--remove" takes everything away
//	update.exe check    in a version's folder: looks for a new version and gets it ready
//	update.exe apply    in a version's folder: ends the app, switches, starts it again
//
// Written with AI assistance (Claude).
package main

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"example.com/erp/wc-update/internal/wcu"
	"golang.org/x/sys/windows"
)

// nobodyThere is handed on to the starter when the update or the setup was not started by a person: then nobody is told
// that an update did not come. It is no start argument, because an older starter would hand that one on to the app.
const nobodyThere = "WC_UPDATE_QUIET"

// wantsAnswer is set by an app that ends itself only when it has heard yes. An older app ends itself after 2 seconds.
const wantsAnswer = "WC_UPDATE_ANSWER"

func main() {
	windows.SetDefaultDllDirectories(windows.LOAD_LIBRARY_SEARCH_SYSTEM32) // never a library from the Downloads folder
	os.Exit(run(os.Args[1:]))
}

func run(args []string) int {
	self, err := os.Executable()
	if err != nil {
		return 1
	}
	file, unread := os.Open(self)
	if unread == nil {
		defer file.Close()
		if info, err := file.Stat(); err == nil {
			if p, ok := wcu.ReadPayload(file, info.Size()); ok {
				return setup(p, len(args) == 1 && args[0] == "--quiet")
			}
		}
	}
	if len(args) == 2 && args[0] == "--remove-now" {
		return removeNow(self, args[1])
	}
	if strings.EqualFold(filepath.Base(self), "update.exe") {
		return update(filepath.Dir(filepath.Dir(filepath.Dir(self))), args)
	}
	if !wcu.StarterPlace(self) { // a setup file whose end is missing has no mark: it is no starter, and it writes nothing
		if len(args) != 1 || args[0] != "--quiet" {
			text := wcu.TextDamaged
			if unread != nil {
				text = wcu.TextFailed
			}
			if wcu.LooksInstalled(self) { // the program itself, started by another Windows user or where Windows names no folder
				text = wcu.TextNotStart
			}
			wcu.ShowError(text, "")
		}
		return 1
	}
	s := &wcu.Store{Root: filepath.Dir(self), Host: wcu.Windows{}}
	if len(args) == 1 && args[0] == "--remove" {
		return remove(s, self)
	}
	quiet := os.Getenv(nobodyThere) != ""
	os.Unsetenv(nobodyThere)
	if err := s.Launch(args); err != nil {
		s.Log("start", err)
		wcu.ShowError(wcu.StartText(err), "")
		return 1
	}
	if text := wcu.KnownText(s.Left); text != "" && !quiet {
		wcu.ShowError(text, "")
	}
	return 0
}

func setup(p wcu.Payload, quiet bool) int {
	if quiet {
		os.Setenv(nobodyThere, "1")
	}
	c, l, err := p.Open()
	if err == nil && !wcu.WindowsFits() {
		err = wcu.Error("windows_too_old")
	}
	if err == nil {
		var root string
		if root, err = wcu.ProgramRoot(c.Product); err == nil {
			s := &wcu.Store{Root: root, Host: wcu.Windows{}}
			err = s.Setup(p, c, l)
			s.Log("setup "+l.Version, err)
		}
	}
	if err != nil {
		if !quiet {
			wcu.ShowError(wcu.UpdateText(err), c.Name)
		}
		return 1
	}
	return 0
}

// update answers with one line for the app: {"result":"ready","version":"1.2.3"}, {"result":"none"} or
// {"result":"failed","code":"..."}. The code is for the log, never for a screen; the app knows the cause by how this ends
// (wcu.ExitCode). "apply --quiet" is an update that the app installs by itself.
func update(root string, args []string) int {
	s := &wcu.Store{Root: root, Host: wcu.Windows{}}
	answer := map[string]string{"result": "none"}
	var yes func()
	if os.Getenv(wantsAnswer) != "" {
		os.Unsetenv(wantsAnswer) // not for the app that is started next
		yes = func() { json.NewEncoder(os.Stdout).Encode(map[string]string{"result": "yes"}) }
	}
	var err error
	quiet := false
	switch {
	case len(args) == 1 && args[0] == "check":
		var v string
		if v, err = s.Check(context.Background(), wcu.Fetcher{}, time.Now()); v != "" {
			answer = map[string]string{"result": "ready", "version": v}
		}
	case len(args) == 1 && args[0] == "apply", len(args) == 2 && args[0] == "apply" && args[1] == "--quiet":
		if quiet = len(args) == 2; quiet {
			os.Setenv(nobodyThere, "1")
		}
		err = s.Apply(10*time.Second, yes)
	default:
		return 1
	}
	if err != nil {
		answer = map[string]string{"result": "failed", "code": wcu.Code(err)}
	}
	s.Log(args[0], err)
	json.NewEncoder(os.Stdout).Encode(answer)
	if text := wcu.KnownText(s.Left); text != "" && !quiet { // the app has ended: it cannot say it any more
		wcu.ShowError(text, "")
	}
	return wcu.ExitCode(err)
}

// remove hands over to a copy in the temporary folder: a running program cannot delete itself.
func remove(s *wcu.Store, self string) int {
	b := make([]byte, 6)
	rand.Read(b)
	copyTo := filepath.Join(os.TempDir(), "wc-remove-"+hex.EncodeToString(b)+".exe")
	in, err := os.Open(self)
	if err != nil {
		return 1
	}
	defer in.Close()
	out, err := os.OpenFile(copyTo, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o700)
	if err != nil {
		s.Log("remove", wcu.Error("disk"))
		return 1
	}
	_, err = io.Copy(out, in)
	if cerr := out.Close(); err == nil {
		err = cerr
	}
	if err == nil {
		cmd := exec.Command(copyTo, "--remove-now", filepath.Base(s.Root))
		cmd.Dir = os.TempDir()
		err = cmd.Start()
	}
	if err != nil {
		os.Remove(copyTo)
		s.Log("remove", wcu.Error("start"))
		return 1
	}
	return 0
}

func removeNow(self, product string) int {
	root, err := wcu.ProgramRoot(product)
	if err != nil || !strings.HasPrefix(filepath.Base(self), "wc-remove-") {
		return 2
	}
	s := &wcu.Store{Root: root, Host: wcu.Windows{}}
	err = s.Remove()
	if err != nil {
		if _, there := os.Stat(root); there == nil {
			s.Log("remove", err)
		}
	}
	// This copy deletes itself through Windows' command line, which waits for it to end. Its name is our own, plain one.
	system, serr := windows.GetSystemDirectory()
	if serr == nil {
		name := filepath.Base(self)
		cmd := exec.Command(filepath.Join(system, "cmd.exe"))
		cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.CREATE_NO_WINDOW,
			CmdLine: `cmd.exe /d /c "for /l %i in (1,1,30) do @if exist ` + name + ` (del /f ` + name + ` 2>nul & "` + system + `\ping.exe" -n 2 127.0.0.1 >nul)"`}
		cmd.Dir = filepath.Dir(self)
		cmd.Start()
	}
	if err != nil {
		return 1
	}
	return 0
}
