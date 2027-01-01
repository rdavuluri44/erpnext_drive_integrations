package nearby

import (
	"bytes"
	"context"
	"runtime"
	"testing"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Windows' own objects, filled as a phone's advertisement would be: what the event gives us, without a radio.
func TestReadsAnAdvertisementOfWindows(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if r, _, _ := pRoInitialize.Call(multithreaded); int32(r) < 0 {
		t.Fatal(result(r))
	}
	defer pRoUninit.Call()
	iAd, iSection := guid("{066fb2b7-33d1-4e7d-8367-cf81d0f79653}"), guid("{d7213314-3a43-40f9-b6f0-92bfefc34ae3}")
	iWriter := guid("{64b89265-d341-4922-b38a-dd4af8808c4e}")
	must := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	ad, err := activate(advertisements+"BluetoothLEAdvertisement", &iAd)
	must(err)
	defer ad.free()
	all, err := ad.get(12) // DataSections
	must(err)
	defer all.free()
	add := func(kind uintptr, b []byte) {
		t.Helper()
		writer, err := activate("Windows.Storage.Streams.DataWriter", &iWriter)
		must(err)
		defer writer.free()
		for _, one := range b {
			must(writer.call(11, uintptr(one))) // WriteByte
		}
		buffer, err := writer.get(31) // DetachBuffer
		must(err)
		defer buffer.free()
		section, err := activate(advertisements+"BluetoothLEAdvertisementDataSection", &iSection)
		must(err)
		defer section.free()
		must(section.call(7, kind))                            // put_DataType
		must(section.call(9, uintptr(unsafe.Pointer(buffer)))) // put_Data
		must(all.call(13, uintptr(unsafe.Pointer(section))))   // Append
	}
	number := []byte{9, 8, 7, 6, 5, 4, 3, 2}
	add(0x01, []byte{6})
	add(0x16, ours(number...)) // the right bytes in another kind of section
	add(serviceData, append(bytes.Repeat([]byte{1}, 16), number...))
	add(serviceData, ours(number...))
	sections := 0
	var found []Number
	must(sectionsOf(ad, func(b []byte) {
		sections++
		if n, ok := numberIn(b); ok {
			found = append(found, n)
		}
	}))
	if sections != 2 || len(found) != 1 || !bytes.Equal(found[0][:], number) {
		t.Fatalf("%d sections, %d numbers", sections, len(found))
	}
}

// What this computer's Windows says to the listener. Without a radio it ends at once and says why; with one it listens
// until we end it. Twice, for the handlers are used again.
func TestListens(t *testing.T) {
	t.Logf("administrator rights: %v", windows.GetCurrentProcessToken().IsElevated())
	for range 2 {
		ctx, end := context.WithTimeout(context.Background(), 3*time.Second)
		began := time.Now()
		why, err := Listen(ctx, func(Number, int) {})
		end()
		t.Logf("Windows: %q after %s, %v", why, time.Since(began).Round(time.Millisecond), err)
		if err != nil || why == "other" {
			t.Error("the listener did not start, or ended for no reason that we know")
		}
	}
}
