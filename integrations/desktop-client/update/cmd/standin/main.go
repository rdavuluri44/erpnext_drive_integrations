// A stand-in for the app in the end-to-end test: a wc.exe with a window and nothing in it. It writes each start (its
// folder and its words) to data\starts.txt. Built with -X main.crash=yes it ends at once instead.
// Like Electron it carries its versions (-X "main.engine=Chrome/... Electron/... ") and fuses, and starts itself again as
// helpers (--type=...), which show nothing and here never end by themselves: what is left after a crash.
// Never part of a release. Written with AI assistance (Claude).
package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	crash  string
	engine string // ends with a space: the next text in the file may begin with a number
)

const fuses = "dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX\x01\x09101100011" // as Electron is delivered; testapp sets them

func main() {
	for _, word := range os.Args[1:] {
		if strings.HasPrefix(word, "--type=") {
			time.Sleep(time.Hour)
			return
		}
	}
	if len(os.Args) > 999 { // never: so that the two texts stay in the program
		os.Stdout.WriteString(fuses + engine)
	}
	runtime.LockOSThread()
	self, _ := os.Executable()
	version := filepath.Base(filepath.Dir(self))
	data := filepath.Join(filepath.Dir(self), "..", "..", "data")
	os.MkdirAll(data, 0o700)
	if f, err := os.OpenFile(filepath.Join(data, "starts.txt"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600); err == nil {
		rights := "[a user]"
		if admins, err := windows.CreateWellKnownSid(windows.WinBuiltinAdministratorsSid); err != nil {
			rights = "[unknown]"
		} else if member, err := windows.Token(0).IsMember(admins); err != nil || member {
			rights = "[an administrator]"
		}
		fmt.Fprintln(f, strings.TrimSpace(version+" "+rights+" "+strings.Join(os.Args[1:], " ")))
		f.Close()
	}
	if crash != "" {
		os.Exit(3)
	}
	for _, kind := range []string{"crashpad-handler", "gpu-process", "utility", "renderer"} {
		exec.Command(self, "--type="+kind).Start()
	}
	user := windows.NewLazySystemDLL("user32.dll")
	class, _ := windows.UTF16PtrFromString("Static")
	title, _ := windows.UTF16PtrFromString("Stand-in " + version)
	h, _, err := user.NewProc("CreateWindowExW").Call(0, uintptr(unsafe.Pointer(class)), uintptr(unsafe.Pointer(title)),
		0x10CF0000, 100, 100, 300, 200, 0, 0, 0, 0) // WS_VISIBLE | WS_OVERLAPPEDWINDOW
	if h == 0 {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(4)
	}
	var msg [64]byte
	for {
		if r, _, _ := syscall.SyscallN(user.NewProc("GetMessageW").Addr(), uintptr(unsafe.Pointer(&msg[0])), 0, 0, 0); int32(r) <= 0 {
			return
		}
		user.NewProc("DispatchMessageW").Call(uintptr(unsafe.Pointer(&msg[0])))
	}
}
