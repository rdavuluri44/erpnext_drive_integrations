package main

// Keys in the PC's security chip (TPM 2.0), through Windows' own key store (the Platform Crypto Provider): made in the chip,
// for this Windows user, never exportable, and used without a window or administrator rights. Windows keeps the key's
// file (sealed by the chip) in the user's profile; a cleared chip or another PC cannot open it.

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/sha256"
	"encoding/binary"
	"errors"
	"math/big"
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

// chip makes and uses signing keys (ECDSA P-256) by name. A point is the public half: 04, X, Y. The tests have one of their own.
type chip interface {
	create(name string) (point []byte, err error)
	sign(name string, point, text []byte) (signature []byte, err error) // r and s, 32 bytes each, over the text's SHA-256
	remove(name string)
}

// keyStore is one of Windows' key stores, by its provider's name. Ours is the chip's; the tests run the same calls on the
// software one too, because not every machine they run on has a chip.
type keyStore string

const securityChip keyStore = "Microsoft Platform Crypto Provider"

var (
	ncrypt             = windows.NewLazySystemDLL("ncrypt.dll")
	ncryptOpenProvider = ncrypt.NewProc("NCryptOpenStorageProvider")
	ncryptCreateKey    = ncrypt.NewProc("NCryptCreatePersistedKey")
	ncryptOpenKey      = ncrypt.NewProc("NCryptOpenKey")
	ncryptSetProperty  = ncrypt.NewProc("NCryptSetProperty")
	ncryptGetProperty  = ncrypt.NewProc("NCryptGetProperty")
	ncryptFinalizeKey  = ncrypt.NewProc("NCryptFinalizeKey")
	ncryptExportKey    = ncrypt.NewProc("NCryptExportKey")
	ncryptSignHash     = ncrypt.NewProc("NCryptSignHash")
	ncryptDeleteKey    = ncrypt.NewProc("NCryptDeleteKey")
	ncryptFreeObject   = ncrypt.NewProc("NCryptFreeObject")
	errChip            = errors.New("the security chip cannot be used")
	algorithmP256, _   = windows.UTF16PtrFromString("ECDSA_P256")
	publicBlob, _      = windows.UTF16PtrFromString("ECCPUBLICBLOB")
	exportPolicy, _    = windows.UTF16PtrFromString("Export Policy")
	keyUsage, _        = windows.UTF16PtrFromString("Key Usage")
)

// ncryptSilent: a call that would need a window fails instead.
const ncryptSilent, usageSigning, magicP256 = 0x40, 2, 0x31534345

// call runs one of the functions above; anything but 0 is a failure. What failed is of no use to the person.
// The mark below keeps what the arguments point to in its place until the call is over; without it Go may move it meanwhile.
//
//go:uintptrescapes
func call(p *windows.LazyProc, args ...uintptr) error {
	if p.Find() != nil {
		return errChip
	}
	if r, _, _ := p.Call(args...); r != 0 {
		return errChip
	}
	return nil
}

func free(h uintptr) { ncryptFreeObject.Call(h) }

func (p keyStore) open() (h uintptr, err error) {
	name, err := windows.UTF16PtrFromString(string(p))
	if err != nil {
		return 0, errChip
	}
	err = call(ncryptOpenProvider, uintptr(unsafe.Pointer(&h)), uintptr(unsafe.Pointer(name)), 0) // before h is read
	return h, err
}

func (p keyStore) openKey(name string) (h uintptr, err error) {
	provider, err := p.open()
	if err != nil {
		return 0, err
	}
	defer free(provider)
	n, err := windows.UTF16PtrFromString(name)
	if err != nil {
		return 0, errChip
	}
	err = call(ncryptOpenKey, provider, uintptr(unsafe.Pointer(&h)), uintptr(unsafe.Pointer(n)), 0, ncryptSilent) // before h is read
	return h, err
}

// pointOf is a key's public half.
func pointOf(h uintptr) ([]byte, error) {
	var b [8 + 64]byte
	var n uint32
	if err := call(ncryptExportKey, h, 0, uintptr(unsafe.Pointer(publicBlob)), 0, uintptr(unsafe.Pointer(&b[0])), uintptr(len(b)), uintptr(unsafe.Pointer(&n)), ncryptSilent); err != nil {
		return nil, err
	}
	if n != uint32(len(b)) || binary.LittleEndian.Uint32(b[:]) != magicP256 || binary.LittleEndian.Uint32(b[4:]) != 32 {
		return nil, errChip
	}
	return append([]byte{4}, b[8:]...), nil
}

func (p keyStore) create(name string) ([]byte, error) {
	provider, err := p.open()
	if err != nil {
		return nil, err
	}
	defer free(provider)
	n, err := windows.UTF16PtrFromString(name)
	if err != nil {
		return nil, errChip
	}
	var h uintptr
	if err := call(ncryptCreateKey, provider, uintptr(unsafe.Pointer(&h)), uintptr(unsafe.Pointer(algorithmP256)), uintptr(unsafe.Pointer(n)), 0, 0); err != nil {
		return nil, err
	}
	never, signing := uint32(0), uint32(usageSigning)
	err = call(ncryptSetProperty, h, uintptr(unsafe.Pointer(exportPolicy)), uintptr(unsafe.Pointer(&never)), 4, 0)
	if err == nil {
		err = call(ncryptSetProperty, h, uintptr(unsafe.Pointer(keyUsage)), uintptr(unsafe.Pointer(&signing)), 4, 0)
	}
	if err == nil {
		err = call(ncryptFinalizeKey, h, ncryptSilent)
	}
	if err != nil {
		free(h) // not made yet, so there is nothing to delete
		return nil, err
	}
	point, err := pointOf(h)
	policy, got := uint32(1), uint32(0)
	if err == nil {
		err = call(ncryptGetProperty, h, uintptr(unsafe.Pointer(exportPolicy)), uintptr(unsafe.Pointer(&policy)), 4, uintptr(unsafe.Pointer(&got)), 0)
	}
	free(h)
	if err == nil && policy == 0 {
		if _, err = p.sign(name, point, []byte("wc-renewal-test")); err == nil {
			return point, nil
		}
	}
	p.remove(name)
	return nil, errChip
}

func (p keyStore) sign(name string, point, text []byte) ([]byte, error) {
	h, err := p.openKey(name)
	if err != nil {
		return nil, err
	}
	defer free(h)
	if now, err := pointOf(h); err != nil || !bytes.Equal(now, point) {
		return nil, errChip
	}
	digest, signature, n := sha256.Sum256(text), make([]byte, 64), uint32(0)
	err = call(ncryptSignHash, h, 0, uintptr(unsafe.Pointer(&digest[0])), uintptr(len(digest)), uintptr(unsafe.Pointer(&signature[0])), uintptr(len(signature)), uintptr(unsafe.Pointer(&n)), ncryptSilent)
	runtime.KeepAlive(&digest)
	if err != nil || n != 64 || !signedByPoint(point, text, signature) {
		return nil, errChip
	}
	return signature, nil
}

func (p keyStore) remove(name string) {
	if h, err := p.openKey(name); err == nil {
		if call(ncryptDeleteKey, h, ncryptSilent) != nil { // which frees h when it works
			free(h)
		}
	}
}

func signedByPoint(point, text, signature []byte) bool {
	key, err := ecdsa.ParseUncompressedPublicKey(elliptic.P256(), point)
	digest := sha256.Sum256(text)
	return err == nil && len(signature) == 64 &&
		ecdsa.Verify(key, digest[:], new(big.Int).SetBytes(signature[:32]), new(big.Int).SetBytes(signature[32:]))
}
