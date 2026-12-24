package main

import (
	"bytes"
	"debug/buildinfo"
	"debug/pe"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"slices"
	"strings"
)

// checkNode refuses a wc-node.exe that was not built as the node's README says: with exactly these build tags (without
// them the network library sends its log to its makers), and as a program without a console window.
func checkNode(path, tags string) error {
	info, err := buildinfo.ReadFile(path)
	if err != nil {
		return errors.New("wc-node.exe does not say how it was built")
	}
	has := ""
	for _, s := range info.Settings {
		if s.Key == "-tags" {
			has = s.Value
		}
	}
	if want, got := tagSet(tags), tagSet(has); len(want) == 0 || !slices.Equal(want, got) {
		return fmt.Errorf("wc-node.exe has other build tags than the node's README asks for (%d, not %d)", len(got), len(want))
	}
	file, err := pe.Open(path)
	if err != nil {
		return errors.New("wc-node.exe is not a Windows program")
	}
	defer file.Close()
	if h, ok := file.OptionalHeader.(*pe.OptionalHeader64); !ok || h.Subsystem != pe.IMAGE_SUBSYSTEM_WINDOWS_GUI {
		return errors.New("wc-node.exe is a console program: a window would appear")
	}
	return nil
}

func tagSet(tags string) []string {
	set := strings.FieldsFunc(tags, func(r rune) bool { return r == ',' || r == ' ' || r == '\r' || r == '\n' })
	slices.Sort(set)
	return slices.Compact(set)
}

// place is an address's name and port; "" unless it is a plain https address.
func place(address string) (at string, u *url.URL) {
	u, err := url.Parse(address)
	if err != nil || u.Scheme != "https" || u.Hostname() == "" || u.User != nil || u.Fragment != "" {
		return "", nil
	}
	port := u.Port()
	if port == "" {
		port = "443"
	}
	return strings.ToLower(u.Hostname()) + ":" + port, u
}

// checkNetwork refuses settings with which the node could not work. The errors name the setting, never its value.
func checkNetwork(settings []byte) error {
	var c struct {
		Desk        string   `json:"desk"`
		ApprovalURL string   `json:"approval_url"`
		Hosts       []string `json:"hosts"`
	}
	if json.Unmarshal(bytes.TrimPrefix(settings, []byte("\ufeff")), &c) != nil {
		return errors.New("config.json: desk, approval_url or hosts is not of the right kind")
	}
	desk, _ := place(c.Desk)
	if desk == "" {
		return errors.New("config.json: desk is not an https address")
	}
	// The node posts to this very address, so the name alone is not enough.
	approval, u := place(c.ApprovalURL)
	if approval == "" || strings.Trim(u.Path, "/") == "" {
		return errors.New("config.json: approval_url is not a full https address, with its path")
	}
	if approval != desk {
		return errors.New("config.json: approval_url is not on the Desk's own origin")
	}
	for _, h := range c.Hosts {
		if name, _, ok := strings.Cut(h, "="); ok && strings.ToLower(name) == desk {
			return nil
		}
	}
	return errors.New("config.json: the Desk's name and port are missing from hosts")
}
