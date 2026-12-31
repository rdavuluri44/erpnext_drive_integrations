package wcu

import (
	"errors"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

const (
	runKey      = `Software\Microsoft\Windows\CurrentVersion\Run`
	approvedKey = `Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run`
	removeKey   = `Software\Microsoft\Windows\CurrentVersion\Uninstall\`
	notifyKey   = `Software\Microsoft\Windows\CurrentVersion\Notifications\Settings\`
	appIDKey    = `Software\Classes\AppUserModelId\`
)

var (
	user32             = windows.NewLazySystemDLL("user32.dll")
	ole32              = windows.NewLazySystemDLL("ole32.dll")
	allowForeground    = user32.NewProc("AllowSetForegroundWindow")
	getWindow          = user32.NewProc("GetWindow")
	coCreateInstance   = ole32.NewProc("CoCreateInstance")
	windowsVersionNeed = uint32(22631) // Windows 11, 23H2
)

// WindowsFits: Windows 11, 23H2 or newer.
func WindowsFits() bool { return windows.RtlGetVersion().BuildNumber >= windowsVersionNeed }

// ProgramRoot is the folder of a product, always the same one for this Windows user.
func ProgramRoot(product string) (string, error) {
	if !productRE.MatchString(product) || reserved(product) {
		return "", Error("config_invalid")
	}
	base, err := windows.KnownFolderPath(windows.FOLDERID_LocalAppData, 0)
	if err != nil {
		return "", Error("disk")
	}
	return filepath.Join(base, "Programs", product), nil
}

// StarterPlace: whether this file is the starter, wc.exe in the folder of a product, and not a file that a person got.
func StarterPlace(file string) bool {
	dir := filepath.Dir(file)
	root, err := ProgramRoot(filepath.Base(dir))
	if err != nil || !strings.EqualFold(filepath.Base(file), starter) {
		return false
	}
	a, err := os.Stat(root)
	if err != nil {
		return false
	}
	b, err := os.Stat(dir)
	return err == nil && os.SameFile(a, b)
}

// LooksInstalled: a wc.exe with versions beside it, wherever that is.
func LooksInstalled(file string) bool {
	info, err := os.Stat(filepath.Join(filepath.Dir(file), "versions"))
	return err == nil && info.IsDir() && strings.EqualFold(filepath.Base(file), starter)
}

// Windows is the real Host.
type Windows struct{}

func (Windows) Free(dir string) uint64 {
	name, err := windows.UTF16PtrFromString(dir)
	var free uint64
	if err != nil || windows.GetDiskFreeSpaceEx(name, &free, nil, nil) != nil {
		return math.MaxUint64 // unknown: a write that fails says so itself
	}
	return free
}

// Uptime counts on in sleep, and no change of the clock touches it.
func (Windows) Uptime() time.Duration { return windows.DurationSinceBoot() }

type process struct {
	pid  uint32
	done chan struct{}
	cmd  *exec.Cmd
}

func (Windows) Start(exe string, args ...string) (Process, error) {
	cmd := exec.Command(exe, args...)
	cmd.Dir = filepath.Dir(exe)
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	allowForeground.Call(uintptr(cmd.Process.Pid)) // the click that started us counts for the app
	p := process{uint32(cmd.Process.Pid), make(chan struct{}), cmd}
	go func() { cmd.Wait(); close(p.done) }()
	return p, nil
}

// Times of CameUp. A PC that is slow after an update gets its time; a person rarely waits for it.
const (
	windowWithin = 90 * time.Second
	windowStays  = 5 * time.Second
)

func (p process) CameUp() bool {
	end := time.After(windowWithin)
	for {
		window, box := windowsOf(p.pid)
		if window {
			break
		}
		if box { // it says itself that it could not start
			return false
		}
		select {
		case <-p.done:
			return false
		case <-end:
			return false
		case <-time.After(200 * time.Millisecond):
		}
	}
	select {
	case <-p.done: // the person may have quit at once
		return p.cmd.ProcessState.ExitCode() == 0
	case <-time.After(windowStays):
		return true
	}
}

// look is what one pass over the windows is about; the starter watches one program, from one place.
var look struct {
	pid         uint32
	window, box bool
}

var lookAt = sync.OnceValue(func() uintptr { // Windows' way back into Go is never freed, so there is one
	return syscall.NewCallback(func(h windows.HWND, _ uintptr) uintptr {
		var owner uint32
		windows.GetWindowThreadProcessId(h, &owner)
		if owner != look.pid || !windows.IsWindowVisible(h) {
			return 1
		}
		if by, _, _ := getWindow.Call(uintptr(h), 4); by != 0 { // GW_OWNER
			return 1
		}
		var name [64]uint16
		windows.GetClassName(h, &name[0], int32(len(name)))
		if windows.UTF16ToString(name[:]) == "#32770" {
			look.box = true
		} else {
			look.window = true
		}
		return 1
	})
})

// windowsOf: whether the program shows a main window, or a message box ("The program could not start" is one).
func windowsOf(pid uint32) (window, box bool) {
	look.pid, look.window, look.box = pid, false, false
	windows.EnumWindows(lookAt(), nil)
	return look.window, look.box
}

type running struct {
	pid    uint32
	path   string
	helper bool // one of the programs that the app itself starts (--type=...): it has no window and works for nobody alone
}

// isHelper reads the words a program was started with. When Windows does not give them, it counts as the app itself.
func isHelper(h windows.Handle) bool {
	buf := make([]uint64, 8200) // on an 8-byte border, and it stays where it is; a command line has at most 64 KB
	var n uint32
	if windows.NtQueryInformationProcess(h, windows.ProcessCommandLineInformation, unsafe.Pointer(&buf[0]), uint32(len(buf)*8), &n) != nil {
		return false
	}
	words, err := windows.DecomposeCommandLine((*windows.NTUnicodeString)(unsafe.Pointer(&buf[0])).String())
	if err != nil || len(words) == 0 {
		return false
	}
	for _, word := range words[1:] {
		if strings.HasPrefix(word, "--type=") {
			return true
		}
	}
	return false
}

func programsFrom(dir string) (out []running) {
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return nil
	}
	defer windows.CloseHandle(snap)
	inside := strings.ToLower(filepath.Clean(dir)) + `\`
	e := windows.ProcessEntry32{Size: uint32(unsafe.Sizeof(windows.ProcessEntry32{}))}
	for err = windows.Process32First(snap, &e); err == nil; err = windows.Process32Next(snap, &e) {
		if e.ProcessID == uint32(os.Getpid()) {
			continue
		}
		h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, e.ProcessID)
		if err != nil {
			continue // another user's, or Windows' own
		}
		buf := make([]uint16, 32768)
		n := uint32(len(buf))
		err = windows.QueryFullProcessImageName(h, 0, &buf[0], &n)
		if path := windows.UTF16ToString(buf[:n]); err == nil && strings.HasPrefix(strings.ToLower(path), inside) {
			out = append(out, running{e.ProcessID, path, isHelper(h)})
		}
		windows.CloseHandle(h)
	}
	return out
}

// Running counts the app itself. Electron's helpers are the same wc.exe: one that is left after a crash must not keep an
// update from being finished, or a new version from being watched. Stop ends them all.
func (Windows) Running(dir string) (n int) {
	for _, p := range programsFrom(dir) {
		if !p.helper && strings.EqualFold(filepath.Base(p.path), "wc.exe") {
			n++
		}
	}
	return n
}

func (Windows) Stop(dir string, grace time.Duration) bool {
	for end := time.Now().Add(grace); time.Now().Before(end); time.Sleep(100 * time.Millisecond) {
		if len(programsFrom(dir)) == 0 {
			return true
		}
	}
	for i := 0; i < 50; i++ {
		left := programsFrom(dir)
		if len(left) == 0 {
			return true
		}
		for _, p := range left {
			end(p)
		}
		time.Sleep(100 * time.Millisecond)
	}
	return false
}

// end ends one program, after looking again that this number still belongs to it.
func end(p running) {
	h, err := windows.OpenProcess(windows.PROCESS_TERMINATE|windows.PROCESS_QUERY_LIMITED_INFORMATION|windows.SYNCHRONIZE, false, p.pid)
	if err != nil {
		return
	}
	defer windows.CloseHandle(h)
	buf := make([]uint16, 32768)
	n := uint32(len(buf))
	if windows.QueryFullProcessImageName(h, 0, &buf[0], &n) == nil && strings.EqualFold(windows.UTF16ToString(buf[:n]), p.path) {
		windows.TerminateProcess(h, 1)
		windows.WaitForSingleObject(h, 5000)
	}
}

// Register makes autostart, the Start menu entry and the entry in Windows' list of installed apps. After an update
// (first = false) only the list entry follows, and the name of a Start menu entry that is still there: a person who
// switched the autostart off or deleted the entry keeps it so.
func (Windows) Register(c Config, root, version string, first bool) error {
	program := filepath.Join(root, starter)
	k, _, err := registry.CreateKey(registry.CURRENT_USER, removeKey+c.Product, registry.SET_VALUE|registry.QUERY_VALUE)
	if err != nil {
		return err
	}
	defer k.Close()
	errs := []error{}
	link, _, _ := k.GetStringValue("Shortcut")
	if first {
		menu, err := windows.KnownFolderPath(windows.FOLDERID_Programs, 0)
		if err != nil {
			return err
		}
		if next := filepath.Join(menu, c.Name+".lnk"); link != next {
			if link != "" {
				os.Remove(link)
			}
			link = next
		}
		run, _, err := registry.CreateKey(registry.CURRENT_USER, runKey, registry.SET_VALUE)
		if err != nil {
			return err
		}
		defer run.Close()
		errs = append(errs, shortcut(link, program, c.Product), k.SetStringValue("Shortcut", link),
			run.SetStringValue(c.Product, `"`+program+`" --autostart`))
	} else if next := filepath.Join(filepath.Dir(link), c.Name+".lnk"); link != "" && link != next {
		if _, err := os.Stat(link); err == nil {
			if err := shortcut(next, program, c.Product); err != nil {
				errs = append(errs, err)
			} else {
				errs = append(errs, k.SetStringValue("Shortcut", next), os.Remove(link))
			}
		}
	}
	for name, value := range map[string]string{"DisplayName": c.Name, "DisplayVersion": version, "Publisher": c.Publisher,
		"DisplayIcon": program + ",0", "InstallLocation": root, "UninstallString": `"` + program + `" --remove`,
		"QuietUninstallString": `"` + program + `" --remove`} {
		errs = append(errs, k.SetStringValue(name, value))
	}
	errs = append(errs, k.SetDWordValue("NoModify", 1), k.SetDWordValue("NoRepair", 1),
		k.SetDWordValue("EstimatedSize", kilobytes(filepath.Join(root, "versions", version))))
	return errors.Join(errs...)
}

func kilobytes(dir string) uint32 {
	var n int64
	filepath.WalkDir(dir, func(_ string, d os.DirEntry, err error) error {
		if err == nil && !d.IsDir() {
			if i, err := d.Info(); err == nil {
				n += i.Size()
			}
		}
		return nil
	})
	return uint32(n >> 10)
}

func (Windows) Unregister(c Config, last bool) error {
	if !productRE.MatchString(c.Product) {
		return Error("config_invalid")
	}
	if last {
		return noKey(registry.DeleteKey(registry.CURRENT_USER, removeKey+c.Product))
	}
	errs := []error{}
	for _, key := range []string{runKey, approvedKey} {
		k, err := registry.OpenKey(registry.CURRENT_USER, key, registry.SET_VALUE)
		if err == nil {
			errs = append(errs, noKey(k.DeleteValue(c.Product)))
			k.Close()
		}
	}
	if k, err := registry.OpenKey(registry.CURRENT_USER, removeKey+c.Product, registry.QUERY_VALUE); err == nil {
		if link, _, err := k.GetStringValue("Shortcut"); err == nil && strings.EqualFold(filepath.Ext(link), ".lnk") {
			errs = append(errs, gone(os.Remove(link)))
		}
		k.Close()
	}
	for _, key := range []string{notifyKey, appIDKey} { // Windows makes these when the app shows a notification
		errs = append(errs, noKey(registry.DeleteKey(registry.CURRENT_USER, key+c.Product)))
	}
	return errors.Join(errs...)
}

func noKey(err error) error {
	if errors.Is(err, registry.ErrNotExist) {
		return nil
	}
	return err
}

// ShowError shows one of the agreed texts in Windows' own message box.
func ShowError(text, title string) {
	t, _ := windows.UTF16PtrFromString(text)
	h, _ := windows.UTF16PtrFromString(title)
	windows.MessageBox(0, t, h, windows.MB_OK|windows.MB_ICONERROR|windows.MB_SETFOREGROUND)
}

var (
	clsidShellLink   = windows.GUID{Data1: 0x00021401, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidShellLink     = windows.GUID{Data1: 0x000214F9, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidPersistFile   = windows.GUID{Data1: 0x0000010B, Data4: [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidPropertyStore = windows.GUID{Data1: 0x886D8EEB, Data2: 0x8CF2, Data3: 0x4446, Data4: [8]byte{0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99}}
	keyAppID         = propertyKey{windows.GUID{Data1: 0x9F4C2855, Data2: 0x9F79, Data3: 0x4B39, Data4: [8]byte{0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3}}, 5}
)

type propertyKey struct {
	set windows.GUID
	id  uint32
}

type propVariant struct {
	vt   uint16
	_    [3]uint16
	text *uint16
	_    uintptr
}

// com is a COM object: its first field points to the table of its functions. Pointers handed to call stay in place and
// alive until it is done (uintptrescapes).
type com struct{ table *[24]uintptr }

//go:uintptrescapes
func (o *com) call(slot int, args ...uintptr) error {
	r, _, _ := syscall.SyscallN(o.table[slot], append([]uintptr{uintptr(unsafe.Pointer(o))}, args...)...)
	if int32(r) < 0 {
		return windows.Errno(uint32(r))
	}
	return nil
}

func (o *com) as(iid *windows.GUID) (*com, error) {
	var out *com
	err := o.call(0, uintptr(unsafe.Pointer(iid)), uintptr(unsafe.Pointer(&out)))
	return out, err
}

// shortcut writes a .lnk file that carries the app's Windows id: notifications need it, and a taskbar pin then points
// to the starter, not to one version's folder.
func shortcut(path, program, appID string) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if err := windows.CoInitializeEx(0, windows.COINIT_APARTMENTTHREADED); err != nil && err != syscall.Errno(1) {
		return err
	}
	defer windows.CoUninitialize()
	var link *com
	r, _, _ := coCreateInstance.Call(uintptr(unsafe.Pointer(&clsidShellLink)), 0, 1, uintptr(unsafe.Pointer(&iidShellLink)), uintptr(unsafe.Pointer(&link)))
	if int32(r) < 0 {
		return windows.Errno(uint32(r))
	}
	defer link.call(2)
	target, e1 := windows.UTF16PtrFromString(program)
	folder, e2 := windows.UTF16PtrFromString(filepath.Dir(program))
	file, e3 := windows.UTF16PtrFromString(path)
	id, e4 := windows.UTF16PtrFromString(appID)
	if err := errors.Join(e1, e2, e3, e4); err != nil {
		return err
	}
	if err := errors.Join(link.call(20, uintptr(unsafe.Pointer(target))), link.call(9, uintptr(unsafe.Pointer(folder)))); err != nil {
		return err
	}
	props, err := link.as(&iidPropertyStore)
	if err != nil {
		return err
	}
	defer props.call(2)
	value := propVariant{vt: 31, text: id} // VT_LPWSTR
	if err := props.call(6, uintptr(unsafe.Pointer(&keyAppID)), uintptr(unsafe.Pointer(&value))); err != nil {
		return err
	}
	if err := props.call(7); err != nil {
		return err
	}
	save, err := link.as(&iidPersistFile)
	if err != nil {
		return err
	}
	defer save.call(2)
	err = save.call(6, uintptr(unsafe.Pointer(file)), 1)
	runtime.KeepAlive(id)
	return err
}
