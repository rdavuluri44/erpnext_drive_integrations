package support

import (
	"encoding/binary"
	"errors"
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

// The window is read with PrintWindow and PW_RENDERFULLCONTENT: Windows hands over the picture its compositor keeps of
// this one window. It therefore never holds what lies on top of or under it, it works for a window Chromium draws with
// the graphics card, and it needs no administrator rights. Windows.Graphics.Capture would do the same with a yellow
// frame around the window, WinRT and Direct3D by hand (no cgo here), and pictures pushed at the screen's own rate; a few
// pictures a second do not need it.

var (
	user32, gdi32, wtsapi = windows.NewLazySystemDLL("user32.dll"), windows.NewLazySystemDLL("gdi32.dll"), windows.NewLazySystemDLL("wtsapi32.dll")

	pSetDPI       = user32.NewProc("SetThreadDpiAwarenessContext")
	pWindowPID    = user32.NewProc("GetWindowThreadProcessId")
	pAncestor     = user32.NewProc("GetAncestor")
	pVisible      = user32.NewProc("IsWindowVisible")
	pIconic       = user32.NewProc("IsIconic")
	pClientRect   = user32.NewProc("GetClientRect")
	pPrintWindow  = user32.NewProc("PrintWindow")
	pCreateDC     = gdi32.NewProc("CreateCompatibleDC")
	pDeleteDC     = gdi32.NewProc("DeleteDC")
	pCreateDIB    = gdi32.NewProc("CreateDIBSection")
	pSelectObject = gdi32.NewProc("SelectObject")
	pDeleteObject = gdi32.NewProc("DeleteObject")
	pFlush        = gdi32.NewProc("GdiFlush")
	pSessionInfo  = wtsapi.NewProc("WTSQuerySessionInformationW")
	pFreeMemory   = wtsapi.NewProc("WTSFreeMemory")
)

const (
	perMonitorV2       = ^uintptr(3) // DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, (HANDLE)-4
	gaRoot             = 2
	pwClientOnly       = 1
	pwFullContent      = 2 // PW_RENDERFULLCONTENT, Windows 8.1 and later
	wtsSessionInfoEx   = 25
	sessionUnlocked    = 1  // WTS_SESSIONSTATE_UNLOCK; 0 is locked, 0xFFFFFFFF is not known
	flagsInSessionInfo = 16 // SessionFlags in WTSINFOEXW: Level, padding, SessionId, SessionState, SessionFlags
)

type winSource struct {
	pid    uint32
	dc     uintptr
	bitmap uintptr
	old    uintptr // the bitmap the DC came with
	w, h   int
	pix    []byte // the bitmap's own memory
}

// windowSource takes hold of the app's process, so its number cannot become another program's while this one runs, and
// returns the way to open a source for its windows.
func windowSource(pid uint32) (func() (source, error), error) {
	if pid == 0 {
		return nil, errors.New("support: no app process")
	}
	if _, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid); err != nil {
		return nil, errors.New("support: the app's process cannot be opened")
	} // the handle is kept open until this program ends
	return func() (source, error) {
		runtime.LockOSThread() // the DPI setting is the thread's
		pSetDPI.Call(perMonitorV2)
		dc, _, _ := pCreateDC.Call(0)
		if dc == 0 {
			return nil, errors.New("support: no drawing context")
		}
		return &winSource{pid: pid, dc: dc}, nil
	}, nil
}

func (s *winSource) close() {
	s.drop()
	pDeleteDC.Call(s.dc)
	// The thread keeps its DPI setting, so it is not given back: Go ends a goroutine's locked thread with it.
}

func (s *winSource) drop() {
	if s.bitmap != 0 {
		s.pix = nil
		pSelectObject.Call(s.dc, s.old)
		pDeleteObject.Call(s.bitmap)
		s.bitmap, s.w, s.h = 0, 0, 0
	}
}

// ours: a top-level window of the app's process that is on the screen.
func (s *winSource) ours(hwnd uintptr) bool {
	var pid uint32
	pWindowPID.Call(hwnd, uintptr(unsafe.Pointer(&pid)))
	if pid != s.pid {
		return false
	}
	root, _, _ := pAncestor.Call(hwnd, gaRoot)
	visible, _, _ := pVisible.Call(hwnd)
	iconic, _, _ := pIconic.Call(hwnd)
	return root == hwnd && visible != 0 && iconic == 0
}

func (s *winSource) grab(hwnd uintptr) (frame, bool) {
	if !s.ours(hwnd) || locked() {
		s.drop() // no old picture is kept either
		return frame{}, false
	}
	var r struct{ left, top, right, bottom int32 }
	if ok, _, _ := pClientRect.Call(hwnd, uintptr(unsafe.Pointer(&r))); ok == 0 || r.right <= 0 || r.bottom <= 0 {
		return frame{}, false
	}
	w, h := min(int(r.right), maxSide), min(int(r.bottom), maxSide)
	if (w != s.w || h != s.h) && !s.resize(w, h) {
		return frame{}, false
	}
	clear(s.pix)
	ok, _, _ := pPrintWindow.Call(hwnd, s.dc, pwClientOnly|pwFullContent)
	pFlush.Call()
	// Asked again after the picture was taken: the window's number may have gone to another window meanwhile.
	if ok == 0 || !s.ours(hwnd) {
		return frame{}, false
	}
	return frame{w: w, h: h, pix: s.pix}, true
}

// windowSize is the size grab would give now: a cover is made for one size of the window. 0, 0 when it cannot be told.
func windowSize(hwnd uintptr) (int, int) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	old, _, _ := pSetDPI.Call(perMonitorV2)
	defer pSetDPI.Call(old)
	var r struct{ left, top, right, bottom int32 }
	if ok, _, _ := pClientRect.Call(hwnd, uintptr(unsafe.Pointer(&r))); ok == 0 || r.right <= 0 || r.bottom <= 0 {
		return 0, 0
	}
	return min(int(r.right), maxSide), min(int(r.bottom), maxSide)
}

func (s *winSource) resize(w, h int) bool {
	s.drop()
	info := struct { // BITMAPINFOHEADER
		size                   uint32
		width, height          int32
		planes, bits           uint16
		compression, imageSize uint32
		xpm, ypm               int32
		used, important        uint32
	}{size: 40, width: int32(w), height: -int32(h), planes: 1, bits: 32} // a negative height: rows from the top
	var bits unsafe.Pointer
	b, _, _ := pCreateDIB.Call(s.dc, uintptr(unsafe.Pointer(&info)), 0, uintptr(unsafe.Pointer(&bits)), 0, 0)
	if b == 0 || bits == nil {
		return false
	}
	s.old, _, _ = pSelectObject.Call(s.dc, b)
	s.bitmap, s.w, s.h, s.pix = b, w, h, unsafe.Slice((*byte)(bits), w*h*4)
	return true
}

var currentSessionID = ^uintptr(0) // WTS_CURRENT_SESSION; the tests ask for one that is not there

// locked: nobody can press End now on a locked PC, so nothing is shown there (PrintWindow itself would go on). Changed
// only by the tests, which also run on a locked PC. Without a clear answer from Windows the PC counts as locked.
var locked = func() bool {
	var buf unsafe.Pointer
	var n uint32
	ok, _, _ := pSessionInfo.Call(0, currentSessionID, wtsSessionInfoEx, uintptr(unsafe.Pointer(&buf)), uintptr(unsafe.Pointer(&n)))
	if ok == 0 || buf == nil {
		return true
	}
	defer pFreeMemory.Call(uintptr(buf))
	return !unlockedIn(unsafe.Slice((*byte)(buf), n))
}

// unlockedIn reads Windows' answer about this session.
func unlockedIn(info []byte) bool {
	return len(info) >= flagsInSessionInfo+4 && binary.LittleEndian.Uint32(info[flagsInSessionInfo:]) == sessionUnlocked
}
