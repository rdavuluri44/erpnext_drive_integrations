// Makes the folder of a stand-in app as the app's build leaves it: wc.exe with its fuses set and the fingerprint of the
// app.asar beside it. For the tests, and to measure with the real Electron. Never part of a release.
//
//	testapp --exe electron.exe|standin.exe --out DIR
//
// Written with AI assistance (Claude).
package main

import (
	"encoding/binary"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"

	"example.com/erp/wc-update/internal/pe"
)

func main() {
	exe, out := flag.String("exe", "", ""), flag.String("out", "", "")
	flag.Parse()
	if err := folder(*exe, *out); err != nil {
		fmt.Fprintln(os.Stderr, "testapp:", err)
		os.Exit(1)
	}
}

func folder(exe, out string) error {
	data, err := os.ReadFile(exe)
	if err != nil {
		return err
	}
	if err := pe.SetFuses(data); err != nil {
		return err
	}
	program, asar := filepath.Join(out, "wc.exe"), filepath.Join(out, "resources", "app.asar")
	return errors.Join(os.MkdirAll(filepath.Dir(asar), 0o700), os.WriteFile(program, data, 0o700), os.WriteFile(asar, asarOf(`{"files":{}}`), 0o600),
		pe.WriteSeal(program, asar))
}

// asarOf is an archive with this header and nothing behind it.
func asarOf(header string) []byte {
	n := uint32(len(header))
	padded := (n + 3) &^ 3
	b := binary.LittleEndian.AppendUint32(nil, 4)
	b = binary.LittleEndian.AppendUint32(b, padded+8)
	b = binary.LittleEndian.AppendUint32(b, padded+4)
	b = binary.LittleEndian.AppendUint32(b, n)
	return append(append(b, header...), make([]byte, padded-n)...)
}
