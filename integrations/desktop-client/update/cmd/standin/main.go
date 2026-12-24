// A stand-in for the app in the end-to-end test: a wc.exe with a window and nothing in it. It writes each start (its
// folder and its words) to data\starts.txt. If "crash" stands behind the program, it ends at once instead.
// Never part of a release. Written with AI assistance (Claude).
package main

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

func main() {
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
	if program, err := os.ReadFile(self); err == nil && bytes.HasSuffix(program, []byte("crash")) {
		os.Exit(3)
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
