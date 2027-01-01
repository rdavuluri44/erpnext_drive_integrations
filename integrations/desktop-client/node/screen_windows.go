package main

import (
	"sync"
	"sync/atomic"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

// screenLit says whether this person's screen is on, as Windows tells every program that asks (no window, no rights).
// A Windows that does not say counts as on: a field on a dark screen harms nobody.
var screenLit = sync.OnceValue(func() func() bool {
	lit := new(atomic.Bool)
	lit.Store(true)
	register := windows.NewLazySystemDLL("powrprof.dll").NewProc("PowerSettingRegisterNotification")
	about, err := windows.GUIDFromString("{2b84c20e-ad23-4ddf-93db-05ffbd7efca5}") // GUID_SESSION_DISPLAY_STATUS
	if err != nil || register.Find() != nil {
		return lit.Load
	}
	const change, callback = 0x8013, 2 // PBT_POWERSETTINGCHANGE, DEVICE_NOTIFY_CALLBACK
	type setting struct {
		about windows.GUID
		size  uint32
		state uint32 // 0 off, 1 on, 2 dimmed
	}
	screenTells = &screenTold{fn: syscall.NewCallback(func(_, kind uintptr, s *setting) uintptr {
		if uint32(kind) == change && s != nil && s.about == about && s.size == 4 {
			lit.Store(s.state != 0)
		}
		return 0
	})}
	handle := new(uintptr)
	register.Call(uintptr(unsafe.Pointer(&about)), callback, uintptr(unsafe.Pointer(screenTells)), uintptr(unsafe.Pointer(handle)))
	return lit.Load
})

type screenTold struct{ fn, context uintptr }

var screenTells *screenTold // Windows keeps its address for the life of the program
