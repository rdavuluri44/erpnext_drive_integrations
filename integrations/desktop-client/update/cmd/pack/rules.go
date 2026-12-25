package main

import (
	"bytes"
	"debug/buildinfo"
	"debug/pe"
	"encoding/json"
	"errors"
	"fmt"
	"net/netip"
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
		SignInSite  string   `json:"sign_in_site"`
		Sites       []string `json:"sites"`
		ChatSite    string   `json:"chat_site"`
		CallServer  string   `json:"call_server"`
		Hosts       []string `json:"hosts"`
		UpdateURL   string   `json:"update_url"`
	}
	if json.Unmarshal(bytes.TrimPrefix(settings, []byte("\ufeff")), &c) != nil {
		return errors.New("config.json: desk, approval_url, sign_in_site, sites, chat_site, call_server or hosts is not of the right kind")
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
	// Without it the app could not say that the PC's Bluetooth is off, and nobody would notice.
	signIn, u := place(c.SignInSite)
	if signIn == "" || strings.Trim(u.Path, "/") != "" || strings.Contains(c.SignInSite, "?") {
		return errors.New("config.json: sign_in_site is not https://name")
	}
	in := func(at string) bool {
		return slices.ContainsFunc(c.Hosts, func(h string) bool {
			name, _, ok := strings.Cut(h, "=")
			return ok && strings.ToLower(name) == at
		})
	}
	if !in(desk) {
		return errors.New("config.json: the Desk's name and port are missing from hosts")
	}
	if !in(signIn) {
		return errors.New("config.json: sign_in_site's name and port are missing from hosts")
	}
	if err := checkUpdates(c.UpdateURL, c.Hosts); err != nil {
		return err
	}
	return checkCalls(c.Sites, c.ChatSite, c.CallServer)
}

// checkUpdates: the updater fetches over the ordinary network, never through the node, and a pause closes the private one.
// So updates must not lie at a name of hosts, on any port, nor at an address of a private network: a fix could not arrive.
// What a name resolves to cannot be seen here. wcu.ParseConfig has checked the rest of the address.
func checkUpdates(address string, hosts []string) error {
	u, err := url.Parse(address)
	if err != nil {
		return errors.New("config.json: update_url is not an https address")
	}
	name := strings.ToLower(strings.TrimSuffix(u.Hostname(), "."))
	if a, err := netip.ParseAddr(name); err == nil {
		if a = a.Unmap(); privateNetwork.Contains(a) || !a.IsGlobalUnicast() || a.IsPrivate() {
			return errors.New("config.json: update_url is an address of a private network; updates must be reachable without it")
		}
	}
	if slices.ContainsFunc(hosts, func(h string) bool {
		at, _, _ := strings.Cut(h, "=")
		host, _, _ := strings.Cut(at, ":")
		return name != "" && strings.ToLower(host) == name
	}) {
		return errors.New("config.json: update_url has a name of hosts; updates need a name of their own, outside the private network")
	}
	return nil
}

// privateNetwork is where the control server gives its addresses.
var privateNetwork = netip.MustParsePrefix("100.64.0.0/10")

// checkCalls: calls in Chat need both settings, and a deployment without calls has neither.
func checkCalls(sites []string, chat, server string) error {
	if chat == "" && server == "" {
		return nil
	}
	if chat == "" || server == "" {
		return errors.New("config.json: chat_site and call_server come together or not at all")
	}
	at, u := place(chat)
	if at == "" || strings.Trim(u.Path, "/") != "" || strings.Contains(chat, "?") {
		return errors.New("config.json: chat_site is not https://name")
	}
	if !slices.ContainsFunc(sites, func(s string) bool { other, _ := place(s); return other == at }) {
		return errors.New("config.json: chat_site is not one of sites")
	}
	if a, err := netip.ParseAddrPort(server); err != nil || !privateNetwork.Contains(a.Addr()) || a.Port() == 0 {
		return errors.New("config.json: call_server is not an address of the private network with its port")
	}
	return nil
}
