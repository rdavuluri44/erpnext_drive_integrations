package main

import (
	"debug/buildinfo"
	"debug/pe"
	"os"
	"os/exec"
	"path/filepath"
	"testing"

	"example.com/erp/wc-update/internal/wcu"
)

func TestOurNamesInAProgram(t *testing.T) {
	path := filepath.Join(t.TempDir(), "x.exe")
	if out, err := exec.Command("go", "build", "-ldflags", "-s -w", "-o", path, "../update").CombinedOutput(); err != nil {
		t.Fatalf("%v %s", err, out)
	}
	c := wcu.Config{Name: "ERP Desktop", Publisher: "Example Publisher Ltd."}
	if checkProperty(path, c, "1.2.3") == nil {
		t.Error("names in a program that has none")
	}
	if err := property(path, c, "1.2.3"); err != nil {
		t.Fatal(err)
	}
	c.Name = "Another name"
	if checkProperty(path, c, "1.2.3") == nil {
		t.Error("another name is taken for ours")
	}
	if err := property(path, c, "1.2.3"); err != nil { // written again over the first
		t.Fatal(err)
	}
	if f, err := pe.Open(path); err != nil {
		t.Error("the program's form:", err)
	} else {
		f.Close()
	}
	if info, err := buildinfo.ReadFile(path); err != nil || len(info.Deps) == 0 {
		t.Error("nobody can read any more what is in it:", err)
	}
	text := filepath.Join(t.TempDir(), "x.txt")
	os.WriteFile(text, []byte("no program"), 0o600)
	if property(text, c, "1.2.3") == nil {
		t.Error("a text file is taken")
	}
}
