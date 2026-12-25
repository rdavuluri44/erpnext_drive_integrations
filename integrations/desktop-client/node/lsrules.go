package main

// LocalSend's messages, names and file types, by the thin client's rules (integrations/thinclient, tclocalsend.py):
// what one side refuses, the other refuses too. LocalSend's open protocol: https://github.com/localsend/protocol. No
// LocalSend code is copied.

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"io"
	"maps"
	"regexp"
	"slices"
	"strings"
	"unicode"
	"unicode/utf8"
)

const (
	lsPort        = 53317
	lsBase        = "/api/localsend/v2/"
	lsVersion     = "2.0"
	lsDeviceModel = "Windows client"
	lsFilesMax    = 100
	lsBodyMax     = 256 << 10 // a protocol message
)

// The settings, at the thin client's defaults, in one place. Not yet settings of an administrator: the node is given
// none (CONTRACT.md, section 1). Only our own devices are taken (the thin client's peers "organization", and
// narrower: approved Windows clients and thin clients only), so there is no setting for that here.
var lsDefaults = lsSettings{Receive: true, Send: true, MaxMB: 10, Types: []string{"documents", "images"}}

type lsSettings struct {
	Receive, Send bool
	MaxMB         int // the largest file, and all files of one transfer together, either way
	Types         []string
}

func (s lsSettings) maxBytes() int64 { return int64(s.MaxMB) << 20 }

// lsTypes: a file's kind is decided by its name's extension; the type the sender gives must be empty,
// application/octet-stream, or one of the kind's (an entry ending in / or . is a prefix). No SVG: it can carry scripts.
var lsTypes = map[string]struct{ exts, mimes []string }{
	"documents": {strings.Fields("pdf txt csv rtf md doc docx odt xls xlsx ods ppt pptx odp"),
		strings.Fields("application/pdf text/plain text/csv text/markdown application/rtf text/rtf application/msword " +
			"application/vnd.openxmlformats-officedocument. application/vnd.ms-excel application/vnd.ms-powerpoint " +
			"application/vnd.oasis.opendocument.text application/vnd.oasis.opendocument.spreadsheet " +
			"application/vnd.oasis.opendocument.presentation")},
	"images": {strings.Fields("jpg jpeg png gif webp heic heif bmp tif tiff"),
		strings.Fields("image/jpeg image/png image/gif image/webp image/heic image/heif image/bmp image/tiff")},
	"audio":    {strings.Fields("mp3 m4a aac wav ogg opus flac"), []string{"audio/"}},
	"video":    {strings.Fields("mp4 m4v mov webm mkv 3gp"), []string{"video/"}},
	"archives": {strings.Fields("zip 7z tar gz"), strings.Fields("application/zip application/x-7z-compressed application/x-tar application/gzip")},
}

var lsMimeByExt = map[string]string{"pdf": "application/pdf", "txt": "text/plain", "csv": "text/csv", "jpg": "image/jpeg",
	"jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}

// refusal: the HTTP status, a code for the Desk, and a plain message (the thin client's words).
type refusal struct {
	status        int
	code, message string
}

func (r *refusal) Error() string { return r.code }

func refuse(status int, code, message string) *refusal { return &refusal{status, code, message} }

var notAliasChar = regexp.MustCompile(`[^A-Za-z0-9_.-]`)

// aliasFor: LS_ and the sign-in name up to "@" (never the whole mail address); "" for nobody.
func aliasFor(user string) string {
	local, _, _ := strings.Cut(user, "@")
	local = notAliasChar.ReplaceAllString(local, "")
	if local == "" {
		return ""
	}
	return "LS_" + local[:min(len(local), 40)]
}

// peerAlias: the name a device gives itself, which never brings a tick of its own: symbols and invisible characters go, by
// the same rule as the Desk's and the ERP's (thinclient_sessions/localsend.py, alias_shown). "LS_?" when nothing is left.
func peerAlias(alias string) string {
	if cleanText(alias, 64) == "" {
		return ""
	}
	alias = cleanText(strings.Map(func(r rune) rune {
		if unicode.In(r, unicode.So, unicode.Cf) || r == '\u221a' || r == '\ufe0f' {
			return -1
		}
		return r
	}, alias), 64)
	if alias == "" {
		return "LS_?"
	}
	return alias
}

func noControl(s string) string {
	return strings.Map(func(r rune) rune {
		if r < 0x20 || r == 0x7f {
			return -1
		}
		return r
	}, strings.ToValidUTF8(s, ""))
}

// cleanText: no control characters, at most limit characters.
func cleanText(s string, limit int) string {
	s = strings.TrimSpace(noControl(s))
	if utf8.RuneCountInString(s) > limit {
		s = string([]rune(s)[:limit])
	}
	return s
}

// safeFileName: a sender's file name, never a path: its last part after / or \, no control characters, no leading dots
// or spaces, at most 255 bytes; "file" when nothing is left. Windows' own rules come on top (downloadName).
func safeFileName(name string) string {
	name = name[strings.LastIndexAny(name, `/\`)+1:]
	name = strings.TrimSpace(strings.TrimLeft(strings.TrimSpace(noControl(name)), "."))
	if len(name) > 255 {
		name = strings.TrimSpace(strings.ToValidUTF8(name[:255], ""))
	}
	if name == "" {
		return "file"
	}
	return name
}

func extension(name string) string {
	if i := strings.LastIndexByte(name, '.'); i >= 0 && strings.Contains(strings.Trim(name, "."), ".") {
		return strings.ToLower(name[i+1:])
	}
	return ""
}

func typeAllowed(name, mime string, allowed []string) bool {
	if slices.Contains(allowed, "any") {
		return true
	}
	ext := extension(name)
	mime, _, _ = strings.Cut(mime, ";")
	mime = strings.ToLower(strings.TrimSpace(mime))
	for _, kind := range allowed {
		t := lsTypes[kind]
		if ext == "" || !slices.Contains(t.exts, ext) {
			continue
		}
		if mime == "" || mime == "application/octet-stream" || slices.ContainsFunc(t.mimes, func(m string) bool {
			return mime == m || (strings.HasSuffix(m, "/") || strings.HasSuffix(m, ".")) && strings.HasPrefix(mime, m)
		}) {
			return true
		}
	}
	return false
}

func mimeFor(name string) string {
	if m := lsMimeByExt[extension(name)]; m != "" {
		return m
	}
	return "application/octet-stream"
}

func sha256Hex(b []byte) string { sum := sha256.Sum256(b); return hex.EncodeToString(sum[:]) }

// fingerprintMatches: the certificate a device showed has the fingerprint it announced: the hash of its DER, or of its
// PEM text; both are of this very certificate.
func fingerprintMatches(der []byte, want string) bool {
	want = strings.ToLower(strings.TrimSpace(want))
	return len(der) > 0 && want != "" &&
		(want == sha256Hex(der) || want == sha256Hex(pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})))
}

// peerInfo is another device's description of itself, checked and cut to size.
type peerInfo struct {
	alias, fingerprint, deviceType, deviceModel, fullName string
	statement                                             string // made by the ERP and only handed on; it proves nothing by itself (section 2)
	port                                                  int
}

// cleanInfo reads a device's info; false when it is not the protocol's. Fields of a wrong type count as absent, as on
// the thin client.
func cleanInfo(raw json.RawMessage) (peerInfo, bool) {
	var m map[string]any
	if json.Unmarshal(raw, &m) != nil {
		return peerInfo{}, false
	}
	text := func(key string, limit int) string { s, _ := m[key].(string); return cleanText(s, limit) }
	alias, _ := m["alias"].(string)
	p := peerInfo{alias: peerAlias(alias), fingerprint: text("fingerprint", 128), deviceType: text("deviceType", 16),
		deviceModel: text("deviceModel", 64), fullName: cleanFullName(text("fullName", 80)), port: lsPort}
	if s, _ := m["statement"].(string); statementForm.MatchString(s) {
		p.statement = s
	}
	if p.alias == "" || p.fingerprint == "" {
		return peerInfo{}, false
	}
	if n, ok := m["port"].(float64); ok && n == float64(int(n)) && n >= 1 && n <= 65535 {
		p.port = int(n)
	}
	if !slices.Contains([]string{"mobile", "desktop", "web", "headless", "server"}, p.deviceType) {
		p.deviceType = "desktop"
	}
	return p, true
}

// statementForm: how the ERP's statements look. Anything else is no statement.
var statementForm = regexp.MustCompile(`^[A-Za-z0-9_-]{16,128}$`)

// cleanFullName: a person's full name, never a mail address.
func cleanFullName(s string) string {
	if s = cleanText(s, 80); strings.Contains(s, "@") {
		return ""
	}
	return s
}

type lsFile struct {
	id, name, mime, sha256 string
	size                   int64
}

var hex64 = regexp.MustCompile(`^[0-9a-fA-F]{64}$`)

// parsePrepare reads prepare-upload's body. Refused: 400 not the protocol's; 403 too large or a type not allowed (any
// one file refuses the whole transfer, before the person is asked).
func parsePrepare(raw []byte, s lsSettings) (peerInfo, []lsFile, error) {
	var body struct {
		Info  json.RawMessage            `json:"info"`
		Files map[string]json.RawMessage `json:"files"`
	}
	bad := refuse(400, "bad-request", "not a prepare-upload body")
	if json.Unmarshal(raw, &body) != nil || body.Files == nil {
		return peerInfo{}, nil, bad
	}
	info, ok := cleanInfo(body.Info)
	if !ok || len(body.Files) < 1 || len(body.Files) > lsFilesMax {
		return peerInfo{}, nil, bad
	}
	var files []lsFile
	var total int64
	for _, key := range slices.Sorted(maps.Keys(body.Files)) { // in one order, so the person sees the same list each time
		var f struct {
			ID       *string `json:"id"`
			FileName any     `json:"fileName"`
			Size     *int64  `json:"size"`
			FileType any     `json:"fileType"`
			SHA256   any     `json:"sha256"`
		}
		if json.Unmarshal(body.Files[key], &f) != nil || key == "" || len(key) > 128 || (f.ID != nil && *f.ID != key) || f.Size == nil || *f.Size < 0 {
			return info, nil, bad
		}
		name, _ := f.FileName.(string)
		mime, _ := f.FileType.(string)
		sum, _ := f.SHA256.(string)
		if !hex64.MatchString(sum) {
			sum = ""
		}
		one := lsFile{id: key, name: safeFileName(name), size: *f.Size, sha256: strings.ToLower(sum), mime: cleanText(mime, 100)}
		if one.size > s.maxBytes() {
			return info, nil, refuse(403, "too-large", "a file is over the size limit")
		}
		if !typeAllowed(one.name, mime, s.Types) {
			return info, nil, refuse(403, "type-not-allowed", "a file type is not allowed")
		}
		if one.mime == "" {
			one.mime = mimeFor(one.name)
		}
		total += one.size
		files = append(files, one)
	}
	if total > s.maxBytes() {
		return info, nil, refuse(403, "too-large", "the files together are over the size limit")
	}
	return info, files, nil
}

// readBody reads at most limit bytes of a request's body.
func readBody(r io.Reader, limit int64) ([]byte, error) {
	b, err := io.ReadAll(io.LimitReader(r, limit+1))
	if err != nil || int64(len(b)) > limit {
		return nil, refuse(400, "bad-request", "the request is too large")
	}
	return b, nil
}
