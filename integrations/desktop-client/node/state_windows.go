package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"sync"
	"unsafe"

	"golang.org/x/sys/windows"
	"tailscale.com/ipn"
)

func localAppData() (string, error) {
	return windows.KnownFolderPath(windows.FOLDERID_LocalAppData, 0)
}

// hostname is the node's neutral name: the same for this Windows user on this PC, and it names neither.
func hostname() string {
	pc, _ := os.Hostname()
	user := ""
	if u, err := windows.GetCurrentProcessToken().GetTokenUser(); err == nil {
		user = u.User.Sid.String()
	}
	sum := sha256.Sum256([]byte("wc-node\x00" + pc + "\x00" + user))
	return "wc-" + hex.EncodeToString(sum[:4])
}

// folderLock lets one wc-node use a state folder: two would be one identity on two connections.
type folderLock struct{ h windows.Handle }

func lockFolder(dir string) (*folderLock, error) {
	if os.MkdirAll(dir, 0700) != nil {
		return nil, errState
	}
	name, err := windows.UTF16PtrFromString(filepath.Join(dir, "lock"))
	if err != nil {
		return nil, errState
	}
	// Shared with nobody while open; Windows closes and deletes it when the process ends, however it ends.
	h, err := windows.CreateFile(name, windows.GENERIC_WRITE, 0, nil, windows.OPEN_ALWAYS,
		windows.FILE_ATTRIBUTE_NORMAL|windows.FILE_FLAG_DELETE_ON_CLOSE, 0)
	if errors.Is(err, windows.ERROR_SHARING_VIOLATION) {
		return nil, errRunning
	}
	if err != nil {
		return nil, errState
	}
	return &folderLock{h}, nil
}

func (l *folderLock) release() { windows.CloseHandle(l.h) }

// nodeFile holds the node's identity, localSendFile LocalSend's certificate and what waits to be sent to the ERP.
const nodeFile, localSendFile = "node.sealed", "localsend.sealed"

// sealed keeps the node's state (its private keys among it) in one file, sealed with Windows' data protection (DPAPI)
// for this Windows user. See the README for what that protects against and what not.
type sealed struct {
	path string
	mu   sync.Mutex
	m    map[ipn.StateKey][]byte
}

func openSealed(dir, name string) (*sealed, error) {
	s := &sealed{path: filepath.Join(dir, name), m: map[ipn.StateKey][]byte{}}
	raw, err := os.ReadFile(s.path)
	if errors.Is(err, fs.ErrNotExist) {
		return s, nil
	}
	if err != nil {
		return nil, errState
	}
	plain, err := dpapi(raw, false)
	if err != nil || json.Unmarshal(plain, &s.m) != nil || s.m == nil {
		return nil, errState // another user's or another PC's file, or a damaged one: never silently a new node
	}
	return s, nil
}

func (s *sealed) ReadState(id ipn.StateKey) ([]byte, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	b, ok := s.m[id]
	if !ok {
		return nil, ipn.ErrStateNotExist
	}
	return append([]byte(nil), b...), nil
}

func (s *sealed) WriteState(id ipn.StateKey, b []byte) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if b == nil { // the library's way to delete
		delete(s.m, id)
	} else {
		s.m[id] = append([]byte(nil), b...)
	}
	plain, err := json.Marshal(s.m)
	if err != nil {
		return errState
	}
	raw, err := dpapi(plain, true)
	if err != nil {
		return errState
	}
	// Written beside and then renamed over the old one: an end in the middle leaves the old state whole.
	if os.WriteFile(s.path+".new", raw, 0600) != nil || os.Rename(s.path+".new", s.path) != nil {
		return errState
	}
	return nil
}

// dpapi seals or opens b for the current Windows user, never with a window.
func dpapi(b []byte, seal bool) ([]byte, error) {
	if len(b) == 0 {
		return nil, errState
	}
	in := windows.DataBlob{Size: uint32(len(b)), Data: &b[0]}
	var out windows.DataBlob
	var err error
	if seal {
		err = windows.CryptProtectData(&in, nil, nil, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &out)
	} else {
		err = windows.CryptUnprotectData(&in, nil, nil, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &out)
	}
	if err != nil {
		return nil, err
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	return append([]byte(nil), unsafe.Slice(out.Data, out.Size)...), nil
}
