package nearby

import (
	"context"
	"errors"
	"fmt"
	"runtime"
	"sync"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Windows has this listener only as a WinRT class, so it is called by hand: an object is a pointer to a table of
// functions, and the numbers below are the places in that table, as in Windows' own description of the class. That is
// less than a component of somebody else's with all of WinRT in it.

var (
	combase        = windows.NewLazySystemDLL("combase.dll")
	pRoInitialize  = combase.NewProc("RoInitialize")
	pRoUninit      = combase.NewProc("RoUninitialize")
	pRoActivate    = combase.NewProc("RoActivateInstance")
	pCreateString  = combase.NewProc("WindowsCreateString")
	pDeleteString  = combase.NewProc("WindowsDeleteString")
	iUnknown       = guid("{00000000-0000-0000-c000-000000000046}")
	iAgile         = guid("{94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90}") // may be called from any thread
	iWatcher       = guid("{a6ac336f-f3d3-4297-8d6c-c81ea6623f40}")
	iOnReceived    = guid("{90eb4eca-d465-5ea0-a61c-033c8c5ecef2}") // TypedEventHandler<watcher, received>
	iOnStopped     = guid("{9936a4db-dc99-55c3-9e9b-bf4854bd9eab}") // TypedEventHandler<watcher, stopped>
	iBufferBytes   = guid("{905a0fef-bc53-11df-8c49-001e4fc686da}")
	errUnavailable = errors.New("nearby: Windows has no listener")
)

const (
	advertisements = "Windows.Devices.Bluetooth.Advertisement."
	multithreaded  = 1
	noInterface    = 0x80004002
	badPointer     = 0x80004003

	queryInterface        = 0
	release               = 2
	watcherStart          = 17
	watcherStop           = 18
	addReceived           = 19 // remove stands right after add
	addStopped            = 21
	receivedSignal        = 6
	receivedAdvertisement = 10
	stoppedError          = 6
	sectionsByType        = 14
	viewGetAt             = 6
	viewSize              = 7
	sectionData           = 8
	bufferLength          = 7
	bytesOfBuffer         = 3
)

func guid(s string) windows.GUID {
	g, err := windows.GUIDFromString(s)
	if err != nil {
		panic(err)
	}
	return g
}

type object struct{ table *[40]uintptr }

// call calls one function of an object. What its arguments point to stays where it is until it returns.
//
//go:uintptrescapes
func (o *object) call(place int, args ...uintptr) error {
	r, _, _ := syscall.SyscallN(o.table[place], append([]uintptr{uintptr(unsafe.Pointer(o))}, args...)...)
	return result(r)
}

func result(r uintptr) error {
	if int32(r) < 0 {
		return fmt.Errorf("nearby: Windows says %#x", uint32(r))
	}
	return nil
}

func (o *object) free() { _ = o.call(release) }

// get asks an object for another one.
//
//go:uintptrescapes
func (o *object) get(place int, args ...uintptr) (*object, error) {
	out := new(*object)
	// Inside append the line above the function does nothing for out: without the pin it could lie on the stack, which Go moves.
	var pin runtime.Pinner
	pin.Pin(out)
	defer pin.Unpin()
	if err := o.call(place, append(args, uintptr(unsafe.Pointer(out)))...); err != nil {
		return nil, err
	}
	if *out == nil {
		return nil, errUnavailable
	}
	return *out, nil
}

func (o *object) as(id *windows.GUID) (*object, error) {
	return o.get(queryInterface, uintptr(unsafe.Pointer(id)))
}

// activate makes an object of a class of Windows, seen by one of its interfaces.
func activate(class string, id *windows.GUID) (*object, error) {
	if err := pRoActivate.Find(); err != nil {
		return nil, errUnavailable
	}
	text, err := windows.UTF16FromString(class)
	if err != nil {
		return nil, err
	}
	name := new(uintptr)
	if r, _, _ := pCreateString.Call(uintptr(unsafe.Pointer(&text[0])), uintptr(len(text)-1), uintptr(unsafe.Pointer(name))); int32(r) < 0 {
		return nil, result(r)
	}
	defer pDeleteString.Call(*name)
	out := new(*object)
	if r, _, _ := pRoActivate.Call(*name, uintptr(unsafe.Pointer(out))); int32(r) < 0 {
		return nil, result(r)
	}
	if *out == nil {
		return nil, errUnavailable
	}
	defer (*out).free()
	return (*out).as(id)
}

// A handler is an object of ours that Windows calls, on threads of its own. It is never given back: `handlers` keeps
// each one, for Windows may still be inside one after it was taken off. There are two, for the whole life of the program.
type handler struct {
	table *[4]uintptr
	id    windows.GUID
	mu    sync.Mutex
	on    func(args *object)
}

func (h *handler) set(on func(*object)) {
	h.mu.Lock()
	h.on = on
	h.mu.Unlock()
}

var handlers = sync.OnceValue(func() [2]*handler {
	table := &[4]uintptr{
		syscall.NewCallback(func(h *handler, id *windows.GUID, out **handler) uintptr {
			if out == nil || id == nil {
				return badPointer
			}
			if *id != iUnknown && *id != iAgile && *id != h.id {
				*out = nil
				return noInterface
			}
			*out = h
			return 0
		}),
		syscall.NewCallback(func(*handler) uintptr { return 2 }),
		syscall.NewCallback(func(*handler) uintptr { return 1 }),
		syscall.NewCallback(func(h *handler, _, args *object) uintptr {
			h.mu.Lock()
			defer h.mu.Unlock()
			if h.on != nil && args != nil {
				h.on(args)
			}
			return 0
		}),
	}
	return [2]*handler{{table: table, id: iOnReceived}, {table: table, id: iOnStopped}}
})

// sectionsOf gives every service data section of an advertisement.
func sectionsOf(ad *object, each func([]byte)) error {
	view, err := ad.get(sectionsByType, serviceData)
	if err != nil {
		return err
	}
	defer view.free()
	size := new(uint32)
	if err := view.call(viewSize, uintptr(unsafe.Pointer(size))); err != nil {
		return err
	}
	for i := uint32(0); i < *size && i < 8; i++ {
		if b, err := sectionBytes(view, i); err == nil {
			each(b)
		}
	}
	return nil
}

func sectionBytes(view *object, i uint32) ([]byte, error) {
	section, err := view.get(viewGetAt, uintptr(i))
	if err != nil {
		return nil, err
	}
	defer section.free()
	buffer, err := section.get(sectionData)
	if err != nil {
		return nil, err
	}
	defer buffer.free()
	length := new(uint32)
	if err := buffer.call(bufferLength, uintptr(unsafe.Pointer(length))); err != nil {
		return nil, err
	}
	if *length == 0 || *length > 255 {
		return nil, errors.New("nearby: no section")
	}
	access, err := buffer.as(&iBufferBytes)
	if err != nil {
		return nil, err
	}
	defer access.free()
	at := new(*byte)
	if err := access.call(bytesOfBuffer, uintptr(unsafe.Pointer(at))); err != nil {
		return nil, err
	}
	if *at == nil {
		return nil, errUnavailable
	}
	return append([]byte(nil), unsafe.Slice(*at, *length)...), nil // the memory goes with the buffer
}

var one sync.Mutex // the two handlers serve one listener at a time

// Listen hears phones until ctx ends, or until Windows ends the listening: then it says why in one word of ours.
// heard is called on a thread of Windows' and must return at once.
func Listen(ctx context.Context, heard func(n Number, dBm int)) (why string, err error) {
	one.Lock()
	defer one.Unlock()
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if err := pRoInitialize.Find(); err != nil {
		return "not_supported", errUnavailable
	}
	if r, _, _ := pRoInitialize.Call(multithreaded); int32(r) < 0 {
		return "other", result(r)
	}
	defer pRoUninit.Call()
	w, err := activate(advertisements+"BluetoothLEAdvertisementWatcher", &iWatcher)
	if err != nil {
		return "not_supported", err
	}
	defer w.free()
	stopped := make(chan int32, 1)
	hs := handlers()
	hs[0].set(func(args *object) {
		signal := new(int16)
		if args.call(receivedSignal, uintptr(unsafe.Pointer(signal))) != nil {
			return
		}
		ad, err := args.get(receivedAdvertisement)
		if err != nil {
			return
		}
		defer ad.free()
		_ = sectionsOf(ad, func(b []byte) {
			if n, ok := numberIn(b); ok {
				heard(n, int(*signal))
			}
		})
	})
	hs[1].set(func(args *object) {
		code := new(int32)
		if args.call(stoppedError, uintptr(unsafe.Pointer(code))) != nil {
			*code = -1
		}
		select {
		case stopped <- *code:
		default:
		}
	})
	defer hs[0].set(nil)
	defer hs[1].set(nil)
	for i, place := range []int{addReceived, addStopped} {
		token := new(int64)
		if err := w.call(place, uintptr(unsafe.Pointer(hs[i])), uintptr(unsafe.Pointer(token))); err != nil {
			return "other", err
		}
		defer func() { _ = w.call(place+1, uintptr(*token)) }()
	}
	// As Windows makes it, this listener is silent: it sends nothing, not even the question for more of an active one.
	if err := w.call(watcherStart); err != nil {
		return "other", err
	}
	select {
	case code := <-stopped:
		return whyStopped(code), nil
	case <-ctx.Done():
		_ = w.call(watcherStop)
		return "ended", nil
	}
}
