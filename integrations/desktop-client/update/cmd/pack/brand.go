package main

import (
	"bytes"
	"encoding/binary"
	"encoding/xml"
	"errors"
	"fmt"
	"image/png"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"unicode/utf16"
	"unsafe"

	"example.com/erp/wc-update/internal/pe"
	"example.com/erp/wc-update/internal/wcu"
	"golang.org/x/sys/windows"
)

// The manifest says that no administrator is needed and that the program knows Windows 11: without it Windows may
// guess that a program called "setup" needs one, or ask afterwards whether it installed correctly.
const manifest = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
<trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
<requestedExecutionLevel level="asInvoker" uiAccess="false"/></requestedPrivileges></security></trustInfo>
<compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application>
<supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/></application></compatibility>
<application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
<dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
<longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
</windowsSettings></application></assembly>`

// property writes the deployment's name and publisher and the version into a program or library, where Windows reads them
// (file properties, Task Manager, its own questions), and reads them again as Windows does.
func property(path string, c wcu.Config, version string) error {
	if err := pe.Write(path, []pe.Entry{{Kind: 16, ID: 1, Data: versionInfo(c, version)}}); err != nil {
		return err
	}
	return checkProperty(path, c, version)
}

func checkProperty(path string, c wcu.Config, version string) error {
	size, err := windows.GetFileVersionInfoSize(path, nil)
	if err != nil {
		return err
	}
	data := make([]byte, size)
	if err := windows.GetFileVersionInfo(path, 0, size, unsafe.Pointer(&data[0])); err != nil {
		return err
	}
	for name, want := range map[string]string{"CompanyName": c.Publisher, "FileDescription": c.Name, "ProductName": c.Name, "FileVersion": version} {
		var text *uint16
		var n uint32
		err := windows.VerQueryValue(unsafe.Pointer(&data[0]), `\StringFileInfo\040904b0\`+name, unsafe.Pointer(&text), &n)
		if err != nil || windows.UTF16PtrToString(text) != want {
			return fmt.Errorf("%s: Windows does not show our %s", filepath.Base(path), name)
		}
	}
	return nil
}

// brand writes the manifest, the deployment's name and version, and its icon into the updater's program file.
func brand(exe string, c wcu.Config, version, icons string) error {
	if xml.Unmarshal([]byte(manifest), new(struct{})) != nil {
		return errors.New("manifest")
	}
	list := []pe.Entry{{Kind: 24, ID: 1, Data: []byte(manifest)}, {Kind: 16, ID: 1, Data: versionInfo(c, version)}}
	if icons != "" {
		dir := binary.LittleEndian.AppendUint16([]byte{0, 0, 1, 0}, 4)
		for i, size := range []int{16, 32, 48, 192} {
			data, err := os.ReadFile(filepath.Join(icons, fmt.Sprintf("favicon-%d.png", size)))
			if err != nil {
				return err
			}
			if p, err := png.DecodeConfig(bytes.NewReader(data)); err != nil || p.Width != size || p.Height != size {
				return fmt.Errorf("favicon-%d.png is not a picture of that size", size)
			}
			dir = append(dir, byte(size), byte(size), 0, 0, 1, 0, 32, 0)
			dir = binary.LittleEndian.AppendUint32(dir, uint32(len(data)))
			dir = binary.LittleEndian.AppendUint16(dir, uint16(i+1))
			list = append(list, pe.Entry{Kind: 3, ID: uintptr(i + 1), Data: data})
		}
		list = append(list, pe.Entry{Kind: 14, ID: 1, Data: dir})
	}
	if err := pe.Write(exe, list); err != nil {
		return err
	}
	return checkProperty(exe, c, version)
}

// versionInfo is Windows' VS_VERSIONINFO: blocks of [length][value length][is text][name][value][blocks].
func versionInfo(c wcu.Config, version string) []byte {
	var n [4]uint32
	for i, part := range strings.Split(version, ".") {
		v, _ := strconv.Atoi(part)
		n[i] = uint32(v)
	}
	fixed := []byte{}
	for _, v := range []uint32{0xFEEF04BD, 0x10000, n[0]<<16 | n[1], n[2]<<16 | n[3], n[0]<<16 | n[1], n[2]<<16 | n[3], 0x3F, 0, 0x40004, 1, 0, 0, 0} {
		fixed = binary.LittleEndian.AppendUint32(fixed, v)
	}
	var texts []byte
	for _, t := range [][2]string{{"CompanyName", c.Publisher}, {"FileDescription", c.Name}, {"FileVersion", version},
		{"ProductName", c.Name}, {"ProductVersion", version}} {
		texts = append(pad(texts), block(t[0], wide(t[1]), true, nil)...)
	}
	strs := block("StringFileInfo", nil, true, block("040904b0", nil, true, texts))
	vars := block("VarFileInfo", nil, true, block("Translation", []byte{0x09, 0x04, 0xB0, 0x04}, false, nil))
	return block("VS_VERSION_INFO", fixed, false, append(pad(strs), vars...))
}

func wide(s string) (b []byte) {
	for _, u := range append(utf16.Encode([]rune(s)), 0) {
		b = binary.LittleEndian.AppendUint16(b, u)
	}
	return b
}

func pad(b []byte) []byte {
	for len(b)%4 != 0 {
		b = append(b, 0)
	}
	return b
}

func block(name string, value []byte, text bool, inside []byte) []byte {
	size, kind := len(value), uint16(0)
	if text {
		size, kind = len(value)/2, 1
	}
	b := binary.LittleEndian.AppendUint16([]byte{0, 0}, uint16(size))
	b = pad(append(binary.LittleEndian.AppendUint16(b, kind), wide(name)...))
	b = append(b, value...)
	if len(inside) > 0 {
		b = append(pad(b), inside...)
	}
	binary.LittleEndian.PutUint16(b, uint16(len(b)))
	return b
}
