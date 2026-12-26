// Package pe reads and writes what the client's build needs in a Windows program file: its resources, and what Electron keeps
// in it (its versions, its fuses, and the fingerprint of app.asar). Used when a release is put together, never on a PC.
// Written with AI assistance (Claude).
package pe

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"regexp"
	"strings"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	kernel32       = windows.NewLazySystemDLL("kernel32.dll")
	beginUpdate    = kernel32.NewProc("BeginUpdateResourceW")
	updateResource = kernel32.NewProc("UpdateResourceW")
	endUpdate      = kernel32.NewProc("EndUpdateResourceW")
	findResource   = kernel32.NewProc("FindResourceExW")
)

// Entry is one resource: numbers, or names where they are given.
type Entry struct {
	Kind, ID         uintptr
	KindName, IDName string
	Data             []byte
}

func name(number uintptr, text string) (uintptr, *uint16, error) {
	if text == "" {
		return number, nil, nil
	}
	p, err := windows.UTF16PtrFromString(strings.ToUpper(text)) // as Windows looks them up
	return uintptr(unsafe.Pointer(p)), p, err
}

// Write puts resources into a program or library; the others in it stay.
func Write(exe string, list []Entry) error {
	path, err := windows.UTF16PtrFromString(exe)
	if err != nil {
		return err
	}
	h, _, err := beginUpdate.Call(uintptr(unsafe.Pointer(path)), 0)
	if h == 0 {
		return err
	}
	for _, e := range list {
		kind, keep1, err1 := name(e.Kind, e.KindName)
		id, keep2, err2 := name(e.ID, e.IDName)
		if err := errors.Join(err1, err2); err != nil || len(e.Data) == 0 {
			endUpdate.Call(h, 1)
			return errors.Join(err, errors.New("no such resource"))
		}
		ok, _, err := updateResource.Call(h, kind, id, 1033, uintptr(unsafe.Pointer(&e.Data[0])), uintptr(len(e.Data)))
		_, _ = keep1, keep2
		if ok == 0 {
			endUpdate.Call(h, 1)
			return err
		}
	}
	if ok, _, err := endUpdate.Call(h, 0); ok == 0 {
		return err
	}
	return noSymbols(exe)
}

// noSymbols: Windows drops Go's empty symbol table when it writes the resources, but leaves its place in the header. The
// program runs, but the tools that read which modules and which flaws are in it (go version, govulncheck) then fail.
func noSymbols(path string) error {
	f, err := os.OpenFile(path, os.O_RDWR, 0)
	if err != nil {
		return err
	}
	defer f.Close()
	at := make([]byte, 4)
	if _, err := f.ReadAt(at, 0x3C); err != nil {
		return err
	}
	header := int64(binary.LittleEndian.Uint32(at))
	if _, err := f.ReadAt(at, header); err != nil || string(at) != "PE\x00\x00" {
		return errors.New("not a Windows program")
	}
	_, err = f.WriteAt(make([]byte, 8), header+12) // where the table is, and how long
	return err
}

// Read gives a resource with a name, out of the file and without running anything of it.
func Read(exe, kind, id string) ([]byte, error) {
	h, err := windows.LoadLibraryEx(exe, 0, windows.LOAD_LIBRARY_AS_DATAFILE|windows.LOAD_LIBRARY_AS_IMAGE_RESOURCE)
	if err != nil {
		return nil, err
	}
	defer windows.FreeLibrary(h)
	k, keep1, err1 := name(0, kind)
	i, keep2, err2 := name(0, id)
	if err := errors.Join(err1, err2); err != nil {
		return nil, err
	}
	found, _, err := findResource.Call(uintptr(h), k, i, 1033)
	_, _ = keep1, keep2
	if found == 0 {
		return nil, err
	}
	data, err := windows.LoadResourceData(h, windows.Handle(found))
	return bytes.Clone(data), err
}

// Electron's own words in its program file.
const (
	sentinel = "dL7pKGdnNz796PbbjQWNKmHXBZaB9tsX" // stands before the fuses (@electron/fuses)
	kindName = "Integrity"
	idName   = "ElectronAsar"
)

var (
	chromiumRE = regexp.MustCompile(`^\d{1,5}(\.\d{1,5}){3}$`)
	electronRE = regexp.MustCompile(`^\d{1,5}(\.\d{1,5}){2}$`)
	// Section 21 of the contract. Their places are Electron's (fuse wire version 1).
	fuses = []struct {
		at   int
		on   byte
		name string
	}{{0, '0', "run-as-node"}, {1, '1', "cookie encryption"}, {2, '0', "NODE_OPTIONS"}, {3, '0', "the inspect arguments"},
		{4, '1', "asar integrity"}, {5, '1', "only-load-from-asar"}}
)

// Versions gives every version of Electron and of Chromium that an Electron program says it is ("Chrome/156.0.8078.159
// Electron/45.8.2").
func Versions(exe []byte) (electron, chromium []string) {
	return after(exe, "Electron/", electronRE), after(exe, "Chrome/", chromiumRE)
}

func after(data []byte, mark string, form *regexp.Regexp) (out []string) {
	for {
		i := bytes.Index(data, []byte(mark))
		if i < 0 {
			return out
		}
		data = data[i+len(mark):]
		n := 0
		for n < len(data) && n < 40 && strings.IndexByte("0123456789.", data[n]) >= 0 {
			n++
		}
		if v := string(data[:n]); form.MatchString(v) {
			out = append(out, v)
		}
	}
}

// CheckFuses refuses a program in which a switch that must be off or on is not.
func CheckFuses(exe []byte) error {
	at := bytes.Index(exe, []byte(sentinel))
	if at < 0 || bytes.Count(exe, []byte(sentinel)) != 1 {
		return errors.New("wc.exe: Electron's fuses are not found")
	}
	wire := exe[at+len(sentinel):]
	if len(wire) < 2 || wire[0] != 1 || int(wire[1]) < len(fuses) || len(wire) < 2+int(wire[1]) {
		return errors.New("wc.exe: Electron's fuses have another form")
	}
	for _, f := range fuses {
		if wire[2+f.at] != f.on {
			return errors.New("wc.exe: Electron's fuse for " + f.name + " is not set as it must be")
		}
	}
	return nil
}

// SetFuses sets them; for the tests' stand-in only, the app's build does its own.
func SetFuses(exe []byte) error {
	at := bytes.Index(exe, []byte(sentinel))
	if at < 0 || len(exe) < at+len(sentinel)+2+len(fuses) {
		return errors.New("no fuses")
	}
	for _, f := range fuses {
		exe[at+len(sentinel)+2+f.at] = f.on
	}
	return nil
}

type seal struct {
	File  string `json:"file"`
	Alg   string `json:"alg"`
	Value string `json:"value"`
}

// AsarSum is the SHA-256 of an asar's header, which holds the SHA-256 of every file in it.
func AsarSum(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	head := make([]byte, 16)
	if _, err := io.ReadFull(f, head); err != nil {
		return "", errors.New("app.asar is no asar")
	}
	size := binary.LittleEndian.Uint32(head[12:])
	if binary.LittleEndian.Uint32(head) != 4 || size == 0 || size > 64<<20 {
		return "", errors.New("app.asar is no asar")
	}
	text := make([]byte, size)
	if _, err := io.ReadFull(f, text); err != nil || !json.Valid(text) {
		return "", errors.New("app.asar is no asar")
	}
	sum := sha256.Sum256(text)
	return hex.EncodeToString(sum[:]), nil
}

// CheckSeal: the program names the app.asar beside it. With another one Electron ends at its start.
func CheckSeal(exe, asar string) error {
	want, err := AsarSum(asar)
	if err != nil {
		return err
	}
	data, err := Read(exe, kindName, idName)
	var list []seal
	if err != nil || json.Unmarshal(data, &list) != nil {
		return errors.New("wc.exe does not name the fingerprint of app.asar")
	}
	for _, s := range list {
		if strings.EqualFold(strings.ReplaceAll(s.File, "/", `\`), `resources\app.asar`) && s.Alg == "SHA256" && strings.EqualFold(s.Value, want) {
			return nil
		}
	}
	return errors.New("wc.exe names another app.asar than the one in the package")
}

// WriteSeal is for the tests' stand-in only.
func WriteSeal(exe, asar string) error {
	sum, err := AsarSum(asar)
	if err != nil {
		return err
	}
	data, _ := json.Marshal([]seal{{`resources\app.asar`, "SHA256", sum}})
	return Write(exe, []Entry{{KindName: kindName, IDName: idName, Data: data}})
}
