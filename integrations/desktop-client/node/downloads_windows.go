package main

import (
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"unicode"
	"unicode/utf16"
)

// mark is what Windows and Office read as "from another computer" (the Mark of the Web, zone 3, internet): SmartScreen
// asks before a program from it runs, Office opens it in Protected View.
const mark = "[ZoneTransfer]\r\nZoneId=3\r\n"

var reserved = regexp.MustCompile(`(?i)^(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(COM|LPT)[0-9\x{b9}\x{b2}\x{b3}])[ ]*(\.|$)`)

// downloadName makes a name Windows takes as one plain file: none of < > : " | ? * / \ (a colon would name a hidden
// stream), no invisible or direction-changing characters (they can make "exe.pdf" out of another ending), no dot or
// space at the end, no device name (CON, COM1), at most 180 characters with its ending kept.
func downloadName(name string) string {
	name = strings.Map(func(r rune) rune {
		switch {
		case strings.ContainsRune(`<>:"|?*/\`, r):
			return '_'
		case unicode.IsControl(r), unicode.Is(unicode.Cf, r), r == unicode.ReplacementChar:
			return -1
		}
		return r
	}, safeFileName(name))
	name = strings.TrimRight(strings.TrimSpace(name), ". ")
	ext := filepath.Ext(name)
	if len(ext) > 20 {
		ext = ""
	}
	stem := []rune(strings.TrimSuffix(name, ext))
	for len(utf16.Encode(stem))+len(ext) > 180 {
		stem = stem[:len(stem)-1]
	}
	name = strings.TrimLeft(string(stem), " ") + ext
	if name == "" {
		return "file"
	}
	if reserved.MatchString(name) {
		name = "_" + name
	}
	return name
}

// saveDownload writes a received file to dir under a name no file there has (name, name (1), name (2) ...), with
// Windows' mark. It never overwrites, never opens the file, and leaves nothing behind when it fails: a folder that
// cannot hold the mark (a FAT disk) counts as a failure. It gives the name used.
func saveDownload(dir, name string, data []byte) (string, error) {
	name = downloadName(name)
	ext := filepath.Ext(name)
	stem := strings.TrimSuffix(name, ext)
	for i := 0; i < 1000; i++ {
		as := name
		if i > 0 {
			as = fmt.Sprintf("%s (%d)%s", stem, i, ext)
		}
		path := filepath.Join(dir, as)
		f, err := os.OpenFile(path, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if errors.Is(err, fs.ErrExist) {
			continue
		}
		if err != nil {
			return "", err
		}
		err = os.WriteFile(path+":Zone.Identifier", []byte(mark), 0600) // the mark first, so the file is never without it
		if err == nil {
			_, err = f.Write(data)
		}
		if e := f.Close(); err == nil {
			err = e
		}
		if err != nil {
			os.Remove(path)
			return "", err
		}
		return as, nil
	}
	return "", fs.ErrExist
}
