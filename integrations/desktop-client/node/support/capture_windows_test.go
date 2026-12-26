package support

import (
	"context"
	"encoding/binary"
	"maps"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"runtime"
	"slices"
	"strings"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"tailscale.com/client/tailscale/apitype"
)

// The test windows lie far off the screen, never take the focus and have no taskbar button: nobody sees them.
const offScreen = -30000

// onGitHubOnly: no test opens a window on somebody's own computer, not even one nobody sees.
func onGitHubOnly(t *testing.T) {
	if os.Getenv("GITHUB_ACTIONS") != "true" {
		t.Skip("windows are opened on GitHub's runner only")
	}
}

var (
	kernel32  = windows.NewLazySystemDLL("kernel32.dll")
	tModule   = kernel32.NewProc("GetModuleHandleW")
	tRegister = user32.NewProc("RegisterClassExW")
	tCreate   = user32.NewProc("CreateWindowExW")
	tDefProc  = user32.NewProc("DefWindowProcW")
	tGetMsg   = user32.NewProc("GetMessageW")
	tDispatch = user32.NewProc("DispatchMessageW")
	tPost     = user32.NewProc("PostMessageW")
	tPostQuit = user32.NewProc("PostQuitMessage")
	tShow     = user32.NewProc("ShowWindow")
	tSetPos   = user32.NewProc("SetWindowPos")
	tText     = user32.NewProc("GetWindowTextW")
	tFront    = user32.NewProc("GetForegroundWindow")
	tBrush    = gdi32.NewProc("CreateSolidBrush")
)

const (
	wsPopup, wsChild, wsVisible                 = 0x80000000, 0x40000000, 0x10000000
	exTopmost, exToolWindow, exNoActivate       = 0x8, 0x80, 0x08000000
	wmClose, wmDestroy                          = 0x10, 0x2
	swHide, swShowNoActivate, swShowMinNoActive = 0, 4, 7
)

type wndClass struct {
	size, style                        uint32
	proc                               uintptr
	clsExtra, wndExtra                 int32
	instance, icon, cursor, background uintptr
	menu, name                         *uint16
	small                              uintptr
}

var testProc = windows.NewCallback(func(hwnd, msg, wp, lp uintptr) uintptr {
	if msg == wmDestroy {
		tPostQuit.Call(0)
		return 0
	}
	r, _, _ := tDefProc.Call(hwnd, msg, wp, lp)
	return r
})

// newWindow makes a window of one colour (0xRRGGBB), with a child of another colour in its left upper quarter.
func newWindow(t *testing.T, name string, x, y, w, h int, color, inner uint32) (hwnd, child uintptr) {
	t.Helper()
	made := make(chan [2]uintptr)
	ended := make(chan struct{})
	go func() {
		defer close(ended)
		runtime.LockOSThread()
		pSetDPI.Call(perMonitorV2)
		instance, _, _ := tModule.Call(0)
		class := func(n string, c uint32) *uint16 {
			brush, _, _ := tBrush.Call(uintptr(c>>16&255 | c&0xFF00 | c&255<<16))
			p, _ := windows.UTF16PtrFromString(n)
			k := wndClass{proc: testProc, instance: instance, background: brush, name: p}
			k.size = uint32(unsafe.Sizeof(k))
			tRegister.Call(uintptr(unsafe.Pointer(&k)))
			return p
		}
		n, m := class(name, color), class(name+"-in", inner)
		a, _, _ := tCreate.Call(exToolWindow|exNoActivate|exTopmost, uintptr(unsafe.Pointer(n)), uintptr(unsafe.Pointer(n)),
			wsPopup, uintptr(x), uintptr(y), uintptr(w), uintptr(h), 0, 0, instance, 0)
		b, _, _ := tCreate.Call(0, uintptr(unsafe.Pointer(m)), 0, wsChild|wsVisible, 0, 0, uintptr(w/2), uintptr(h/2), a, 0, instance, 0)
		tShow.Call(a, swShowNoActivate)
		made <- [2]uintptr{a, b}
		var msg [64]byte
		for {
			if r, _, _ := tGetMsg.Call(uintptr(unsafe.Pointer(&msg)), 0, 0, 0); int32(r) <= 0 {
				return
			}
			tDispatch.Call(uintptr(unsafe.Pointer(&msg)))
		}
	}()
	two := <-made
	if two[0] == 0 {
		t.Fatal("no test window")
	}
	t.Cleanup(func() { tPost.Call(two[0], wmClose, 0, 0); <-ended })
	painted(t, two[0], w, h, color)
	return two[0], two[1]
}

// unlocked lets a test run on a locked PC too.
func unlocked(t *testing.T, is bool) {
	real := locked
	t.Cleanup(func() { locked = real })
	locked = func() bool { return !is }
}

func TestLockedUnlessWindowsSaysOtherwise(t *testing.T) {
	answer := func(flags uint32, n int) []byte {
		b := make([]byte, 64)
		binary.LittleEndian.PutUint32(b[flagsInSessionInfo:], flags)
		return b[:n]
	}
	for name, c := range map[string]struct {
		info []byte
		want bool
	}{
		"unlocked": {answer(1, 64), true}, "locked": {answer(0, 64), false}, "not known": {answer(0xFFFFFFFF, 64), false},
		"another value": {answer(2, 64), false}, "too short": {answer(1, 19), false}, "just long enough": {answer(1, 20), true}, "nothing": {nil, false},
	} {
		if got := unlockedIn(c.info); got != c.want {
			t.Errorf("%s: %v", name, got)
		}
	}
	real := currentSessionID
	defer func() { currentSessionID = real }()
	currentSessionID = 0x7FFFFFF0 // no such session: Windows gives no answer
	if !locked() {
		t.Error("no answer from Windows counted as unlocked")
	}
}

// painted waits until Windows has the window's picture; before that it is black.
func painted(t *testing.T, hwnd uintptr, w, h int, color uint32) {
	t.Helper()
	open, err := windowSource(uint32(os.Getpid()))
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan bool)
	go func() {
		src, err := open()
		if err != nil {
			done <- false
			return
		}
		defer src.close()
		s := src.(*winSource)
		for range 100 {
			if s.resize(w, h) {
				pPrintWindow.Call(hwnd, s.dc, pwClientOnly|pwFullContent)
				pFlush.Call()
				if at(frame{w: w, h: h, pix: s.pix}, w-1, h-1) == color {
					done <- true
					return
				}
			}
			time.Sleep(50 * time.Millisecond)
		}
		done <- false
	}()
	if !<-done {
		t.Fatal("the test window was not painted")
	}
}

func openSource(t *testing.T, pid uint32) source {
	t.Helper()
	open, err := windowSource(pid)
	if err != nil {
		t.Fatal(err)
	}
	s, err := open()
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(s.close)
	return s
}

func at(f frame, x, y int) uint32 {
	b := f.row(x, y, 1)
	return uint32(b[2])<<16 | uint32(b[1])<<8 | uint32(b[0])
}

func TestCaptureShowsOnlyTheWindow(t *testing.T) {
	onGitHubOnly(t)
	unlocked(t, true)
	hwnd, child := newWindow(t, "wc-test-own", offScreen, offScreen, 600, 400, 0x1144AA, 0x22CC44)
	cover, _ := newWindow(t, "wc-test-cover", offScreen, offScreen, 600, 400, 0xFF0000, 0xFF0000) // on top of it, all of it
	s := openSource(t, uint32(os.Getpid()))

	f, ok := s.grab(hwnd)
	if !ok || f.w != 600 || f.h != 400 {
		t.Fatal(ok, f.w, f.h)
	}
	for y := range f.h {
		for x := range f.w {
			want := uint32(0x1144AA)
			if x < 300 && y < 200 {
				want = 0x22CC44
			}
			if got := at(f, x, y); got != want {
				t.Fatalf("%d,%d is %06x, want %06x", x, y, got, want)
			}
		}
	}
	if _, ok := s.grab(child); ok {
		t.Error("a window inside another was shown")
	}
	if _, ok := s.grab(0); ok {
		t.Error("no window was shown")
	}
	tSetPos.Call(hwnd, 0, 0, 0, 333, 222, 0x0002|0x0004|0x0010) // another size; not moved, not raised, not activated
	painted(t, hwnd, 333, 222, 0x1144AA)
	if f, ok := s.grab(hwnd); !ok || f.w != 333 || f.h != 222 || at(f, 332, 221) != 0x1144AA {
		t.Error("the new size", ok, f.w, f.h)
	}
	if now, _, _ := tFront.Call(); now == hwnd || now == cover {
		t.Error("a test window took the focus")
	}
	unlocked(t, false)
	if _, ok := s.grab(hwnd); ok {
		t.Error("shown on a locked PC")
	}
	unlocked(t, true)
	tShow.Call(hwnd, swHide)
	if _, ok := s.grab(hwnd); ok {
		t.Error("a hidden window was shown")
	}
	tShow.Call(hwnd, swShowMinNoActive)
	if _, ok := s.grab(hwnd); ok {
		t.Error("a minimised window was shown")
	}
}

func TestCaptureRefusesAnotherProcess(t *testing.T) {
	onGitHubOnly(t)
	hwnd, _ := newWindow(t, "wc-test-other", offScreen, offScreen, 200, 100, 0x1144AA, 0x22CC44)
	other := exec.Command(os.Args[0], "-test.run=^TestWaitForStdin$")
	other.Env = append(other.Environ(), "WC_SUPPORT_CHILD=1")
	in, err := other.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err := other.Start(); err != nil {
		t.Fatal(err)
	}
	defer other.Wait()
	defer in.Close()
	unlocked(t, true)
	s := openSource(t, uint32(other.Process.Pid)) // the app is that process; the window is ours
	if _, ok := s.grab(hwnd); ok {
		t.Fatal("another process's window was shown")
	}
	if _, err := windowSource(0); err == nil {
		t.Fatal("no process was accepted")
	}
}

func TestWaitForStdin(t *testing.T) {
	if os.Getenv("WC_SUPPORT_CHILD") == "" {
		t.Skip("the child process of another test")
	}
	os.Stdin.Read(make([]byte, 1))
}

// The whole way: a real window, New, and our own viewer.
func TestSessionWithARealWindow(t *testing.T) {
	onGitHubOnly(t)
	unlocked(t, true)
	hwnd, _ := newWindow(t, "wc-test-session", offScreen, offScreen, 600, 400, 0x1144AA, 0x22CC44)
	msgs := make(chan Message, 10)
	s, err := New(Options{AppPID: uint32(os.Getpid()), Send: func(m Message) { msgs <- m },
		WhoIs: func(context.Context, string) (*apitype.WhoIsResponse, error) { return relay(RelayTag), nil },
		ERP:   &fakeERP{s: State{Allowed: true, State: "taken", Helper: "Priya", SecretSHA256: hashOf(secret)}}})
	if err != nil {
		t.Fatal(err)
	}
	defer s.Close()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	go s.Serve(ln)
	s.Window(hwnd, true)
	s.Open(viewID)
	id := (<-msgs).ID
	s.Answer(id, true)
	<-msgs // support_started
	s.Bar(id, true)
	c, err := net.Dial("tcp", ln.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer c.Close()
	c.Write([]byte("support-v1 " + viewID + " " + secret + "\n"))
	v := &viewer{c: c}
	if err := v.handshake(); err != nil {
		t.Fatal(err)
	}
	s.Cover(1, false, [][4]int{{0, 0, 10, 10}})
	if m := <-msgs; m.T != "support_cover_ok" {
		t.Fatal(m)
	}
	v.encodings(16, -223)
	v.request(false)
	if err := v.settle(); err != nil {
		t.Fatal(err)
	}
	if v.w != 600 || v.h != 400 || v.pix[0] != greyPixel || v.pix[600*10+10] != 0x22CC44 || v.pix[600*400-1] != 0x1144AA {
		t.Fatalf("%dx%d %06x %06x", v.w, v.h, v.pix[0], v.pix[600*400-1])
	}
	tShow.Call(hwnd, swHide) // the app has not said so: Windows' own answer is enough
	v.request(true)
	if err := v.update(5 * time.Second); err != nil || !v.blank() {
		t.Fatal("not blank", err)
	}
}

const chromiumPage = `<title>wc-chromium-test</title><body style="margin:0;background:#1144aa">
<canvas id=c width=300 height=300 style="position:fixed;left:50%;top:50%;will-change:transform"></canvas>
<script>const g=document.getElementById('c').getContext('2d');let n=0;
(function f(){g.fillStyle=n++%2?'#00ff00':'#ffff00';g.fillRect(0,0,300,300);requestAnimationFrame(f)})()</script>`

// A window Chromium draws with its compositor, covered by another one. It opens a visible browser window, so it runs
// only where it is asked for (GitHub's Windows runner): WC_SUPPORT_CHROMIUM is the browser's path.
func TestCaptureChromium(t *testing.T) {
	browser := os.Getenv("WC_SUPPORT_CHROMIUM")
	if browser == "" {
		t.Skip("WC_SUPPORT_CHROMIUM is not given")
	}
	page := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/html")
		w.Write([]byte(chromiumPage))
	}))
	defer page.Close()
	dir, err := os.MkdirTemp("", "wc-chromium")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(dir)
	cmd := exec.Command(browser, "--app="+page.URL, "--user-data-dir="+dir, "--no-first-run", "--no-default-browser-check",
		"--disable-features=msEdgeSidebarV2", "--force-device-scale-factor=1.5", "--window-position=0,0", "--window-size=900,700")
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer cmd.Wait()
	defer cmd.Process.Kill()

	var hwnd uintptr
	var pid uint32
	find := windows.NewCallback(func(h, _ uintptr) uintptr {
		var b [256]uint16
		tText.Call(h, uintptr(unsafe.Pointer(&b[0])), 256)
		if v, _, _ := pVisible.Call(h); v != 0 && strings.Contains(windows.UTF16ToString(b[:]), "wc-chromium-test") {
			hwnd = h
			pWindowPID.Call(h, uintptr(unsafe.Pointer(&pid)))
			return 0
		}
		return 1
	})
	for range 60 {
		windows.EnumWindows(find, nil)
		if hwnd != 0 {
			break
		}
		time.Sleep(500 * time.Millisecond)
	}
	if hwnd == 0 {
		t.Fatal("the browser showed no window")
	}
	time.Sleep(3 * time.Second)
	s := openSource(t, pid)
	look := func(name string) int {
		colours := map[uint32]bool{}
		var spent time.Duration
		const rounds = 40
		for range rounds {
			start := time.Now()
			f, ok := s.grab(hwnd)
			spent += time.Since(start)
			if !ok {
				t.Fatal(name, "not shown")
			}
			if got := at(f, f.w/4, f.h*3/4); got != 0x1144AA {
				t.Fatalf("%s: the page is %06x in a %dx%d picture", name, got, f.w, f.h)
			}
			for y := 0; y < f.h; y += 7 {
				for x := 0; x < f.w; x += 7 {
					if at(f, x, y) == 0xFF0000 {
						t.Fatalf("%s: the window on top is in the picture at %d,%d", name, x, y)
					}
				}
			}
			colours[at(f, f.w/2+150, f.h/2+150)] = true // well inside the square, whatever the title bar takes
			time.Sleep(30 * time.Millisecond)
		}
		t.Logf("%s: moving part %x, %v a picture", name, slices.Collect(maps.Keys(colours)), spent/rounds)
		if colours[0x1144AA] {
			t.Error(name, "the moving part is missing")
		}
		return len(colours)
	}
	if look("alone") < 2 {
		t.Error("the moving part of the page stands still")
	}
	newWindow(t, "wc-test-part", 0, 0, 500, 2000, 0xFF0000, 0xFF0000)
	if look("half covered") < 2 {
		t.Error("the moving part of the page stands still")
	}
	// Under a window that covers all of it Chromium itself may stop painting; the last picture then stays.
	newWindow(t, "wc-test-all", 0, 0, 3000, 3000, 0xFF0000, 0xFF0000)
	time.Sleep(2 * time.Second)
	t.Log("colours of the moving part when covered:", look("covered"))
}

func BenchmarkPictureFullHD(b *testing.B) { benchmarkPicture(b, 1920, 1080) }
func BenchmarkPicture4K(b *testing.B)     { benchmarkPicture(b, 3840, 2160) }

func benchmarkPicture(b *testing.B, w, h int) {
	win := &fakeWindow{ok: true}
	win.size(w, h)
	f, _ := win.grab(0)
	shown := make([]byte, w*h*4)
	all := rect{0, 0, w, h}
	copyRect(shown, w, f, all)
	var e encoder
	b.Run("compare", func(b *testing.B) {
		for b.Loop() {
			changedRects(f, shown, w, h, all, rect{})
		}
	})
	b.Run("zrle", func(b *testing.B) {
		for b.Loop() {
			n := 0
			for _, a := range changedRects(f, shown, w, h, all, all) {
				n += len(e.rect(shown, w, a, ownFormat, true))
			}
			b.ReportMetric(float64(n), "bytes")
		}
	})
}
