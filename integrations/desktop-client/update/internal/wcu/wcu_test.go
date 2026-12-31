package wcu

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/tls"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"io/fs"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func code(t *testing.T, what string, err error, want string) {
	t.Helper()
	if Code(err) != want {
		t.Errorf("%s: %v, not %s", what, Code(err), want)
	}
}

func second[A any](_ A, err error) error        { return err }
func third[A, B any](_ A, _ B, err error) error { return err }

func TestVersionsByNumber(t *testing.T) {
	for _, v := range []struct {
		a, b string
		want int
	}{{"1.2", "1.10", -1}, {"1.2", "1.2.0", 0}, {"2.0", "1.9.9", 1}, {"1.2.3.4", "1.2.3", 1}} {
		if Compare(v.a, v.b) != v.want {
			t.Errorf("%s %s", v.a, v.b)
		}
	}
	for _, v := range []string{"", "1", "1.02", "v1.2", "1.2.3.4.5", "1.2/..", "1.2 ", "1.123456"} {
		if versionRE.MatchString(v) {
			t.Errorf("%q taken as a version", v)
		}
	}
}

func (w *world) config(t *testing.T, more ...string) (Config, error) {
	m := map[string]any{}
	for k, v := range w.conf {
		m[k] = v
	}
	for i := 0; i < len(more); i += 2 {
		m[more[i]] = more[i+1]
	}
	data, _ := json.Marshal(m)
	return ParseConfig(data)
}

func TestOnlyAGoodListIsRead(t *testing.T) {
	w := newWorld(t)
	conf, err := w.config(t)
	if err != nil {
		t.Fatal(err)
	}
	good := w.list("1.2.0", []byte("x"))
	sign := func(change func(*List)) []byte {
		l := good
		change(&l)
		return w.approved(l)
	}
	read := func(data []byte) error { return third(ReadList(data, conf, Trust{Phones: conf.Phones}, day)) }
	plain := sign(func(*List) {})
	code(t, "a good list", read(plain), "ok")
	code(t, "another phone", read(Publish(good, NewPhone().Approve(good, good.Issued), nil)), "approval_unknown")
	code(t, "one changed byte", read(bytes.Replace(plain, []byte("1.2.0"), []byte("1.3.0"), 1)), "approval_other")
	code(t, "no approval", read(good.Written()), "list_damaged")
	code(t, "cut off", read(plain[:len(plain)-4]), "list_damaged")
	code(t, "bytes behind the end", read(append(bytes.Clone(plain), '\n')), "list_damaged")
	code(t, "the old form", read(append([]byte("wc-update-v1 AAAA\n"), good.Written()...)), "list_damaged")
	code(t, "empty", read(nil), "list_damaged")
	code(t, "too large", read(make([]byte, listMax+1)), "list_too_large")
	for what, c := range map[string]struct {
		change func(*List)
		want   string
	}{
		"another product": {func(l *List) { l.Product = "other" }, "list_product"},
		"another channel": {func(l *List) { l.Channel = "test" }, "list_channel"},
		"past its date":   {func(l *List) { l.Expires = day.Add(-time.Second) }, "list_expired"},
		"from the future": {func(l *List) { l.Issued = day.AddDate(0, 0, 2) }, "list_not_yet"},
		"a longer time than an approval counts": {func(l *List) {
			l.Issued, l.Expires = day.AddDate(0, 0, -61), day.AddDate(1, 0, 0)
		}, "list_expired"},
		"another form":         {func(l *List) { l.V = 1 }, "list_damaged"},
		"a serial from far":    {func(l *List) { l.Serial = day.AddDate(0, 0, 3).Unix() }, "list_invalid"},
		"no serial":            {func(l *List) { l.Serial = 0 }, "list_invalid"},
		"no version":           {func(l *List) { l.Version = "../1.2" }, "list_invalid"},
		"no checksum":          {func(l *List) { l.Package.SHA256 = "" }, "list_invalid"},
		"no size":              {func(l *List) { l.Package.Size = 0 }, "list_invalid"},
		"a huge size":          {func(l *List) { l.Package.Size = packageMax + 1 }, "list_invalid"},
		"a path as a name":     {func(l *List) { l.Package.Name = "../x.zip" }, "list_invalid"},
		"an address as a name": {func(l *List) { l.Package.Name = "https://x/y.zip" }, "list_invalid"},
		"no real date":         {func(l *List) { l.TooOldAfter = "soon" }, "list_invalid"},
	} {
		code(t, what, read(sign(c.change)), c.want)
	}
}

func TestSettingsAreChecked(t *testing.T) {
	w := newWorld(t)
	for what, c := range map[string][3]string{
		"http":             {"update_url", "http://updates.example.com/a", "config_invalid"},
		"no address":       {"update_url", "", "config_invalid"},
		"a person in it":   {"update_url", "https://someone@example.com/a", "config_invalid"},
		"a path":           {"product", `..\x`, "config_invalid"},
		"a device name":    {"product", "con", "config_invalid"},
		"a path as a name": {"name", `a\b`, "config_invalid"},
		"no name":          {"name", "", "config_invalid"},
		"no phones":        {"trusted_phones", "", "config_damaged"},
	} {
		code(t, what, second(w.config(t, c[0], c[1])), c[2])
	}
	code(t, "no JSON", second(ParseConfig([]byte("{"))), "config_damaged")
}

func TestUnsafeArchivesAreRefused(t *testing.T) {
	w := newWorld(t)
	check := func(data []byte) error { return third(CheckZip(bytes.NewReader(data), int64(len(data)))) }
	for _, name := range []string{"../a", "/a", `a\b`, "C:a", "a:b", "a/../b", "a//b", "./a", "a.", "a ", "a /b", "con", "x/NUL.txt",
		"com1", "a\x00b", "a\nb", "a?", "é.txt", "WC.EXE", "files.json", "wc.exe/a", "dir/", " a", strings.Repeat("a", 201)} {
		files := w.contentsOf("1.0", "good")
		files[name] = "x"
		code(t, fmt.Sprintf("%q", name), check(zipOf(t, files)), "package_unsafe")
	}
	var b bytes.Buffer // a link that points outside
	z := zip.NewWriter(&b)
	h := &zip.FileHeader{Name: "link"}
	h.SetMode(fs.ModeSymlink | 0o777)
	f, _ := z.CreateHeader(h)
	f.Write([]byte(`..\..`))
	z.Close()
	code(t, "a link", check(b.Bytes()), "package_unsafe")
	files := w.contentsOf("1.0", "good")
	delete(files, "config.json")
	data := zipOf(t, files)
	code(t, "a file missing", check(data), "package_incomplete")
	code(t, "no archive", check(data[:20]), "package_damaged")
}

func TestDownloads(t *testing.T) {
	data := bytes.Repeat([]byte("0123456789abcdef"), 40000)
	w := newWorld(t)
	p := w.list("1.0", data).Package
	var mode string
	var ranges []string
	server := httptest.NewUnstartedServer(http.HandlerFunc(func(r http.ResponseWriter, q *http.Request) {
		ranges = append(ranges, q.Header.Get("Range"))
		switch mode {
		case "elsewhere":
			http.Redirect(r, q, "https://updates.example.com/x", http.StatusFound)
		case "plain":
			http.Redirect(r, q, "http://"+q.Host+"/x", http.StatusFound)
		case "same":
			if !strings.HasPrefix(q.URL.Path, "/moved") {
				http.Redirect(r, q, "/moved", http.StatusFound)
				return
			}
			r.Write(data)
		case "cut":
			r.Header().Set("Content-Length", fmt.Sprint(len(data)))
			r.Write(data[:len(data)/2])
		case "stall":
			r.Write(data[:1000])
			r.(http.Flusher).Flush()
			<-q.Context().Done()
		case "wrong":
			r.Write(bytes.ToUpper(data))
		case "endless":
			for {
				if _, err := r.Write(data); err != nil {
					return
				}
			}
		case "gone":
			http.NotFound(r, q)
		default:
			http.ServeContent(r, q, "", time.Time{}, bytes.NewReader(data))
		}
	}))
	server.Config.ErrorLog = log.New(io.Discard, "", 0)
	server.StartTLS()
	defer server.Close()
	fetch := Fetcher{TLS: server.Client().Transport.(*http.Transport).TLSClientConfig, Stall: 500 * time.Millisecond}
	try := func(as, dir string) error {
		mode = as
		file, err := fetch.Package(context.Background(), server.URL+"/wc/updates.list", p, dir)
		if err == nil {
			if os.WriteFile(file.Name(), nil, 0o600) == nil {
				t.Error("the checked file can be written to")
			}
			file.Close()
		}
		return err
	}
	for as, want := range map[string]string{"": "ok", "same": "ok", "elsewhere": "redirect", "plain": "redirect", "cut": "network",
		"stall": "network", "wrong": "package_checksum", "endless": "package_size", "gone": "package_missing"} {
		code(t, "download "+as, try(as, t.TempDir()), want)
	}
	dir := t.TempDir()
	code(t, "cut off", try("cut", dir), "network")
	ranges = nil
	code(t, "goes on", try("", dir), "ok")
	if len(ranges) != 1 || !strings.HasPrefix(ranges[0], "bytes=") || ranges[0] == "bytes=0-" {
		t.Errorf("did not go on where it stopped: %q", ranges)
	}
	ranges = nil
	code(t, "already there", try("gone", dir), "ok")
	if len(ranges) != 0 {
		t.Error("downloaded again")
	}
	dir = t.TempDir() // half a file with other contents: refused once, then from the start
	os.WriteFile(filepath.Join(dir, p.SHA256+".part"), []byte("something else"), 0o600)
	code(t, "wrong beginning", try("", dir), "package_checksum")
	code(t, "and again", try("", dir), "ok")
	ctx := context.Background()
	code(t, "http", second(fetch.List(ctx, strings.Replace(server.URL, "https", "http", 1))), "not_https")
	code(t, "a certificate nobody knows", second(Fetcher{}.List(ctx, server.URL)), "server_wrong")
	code(t, "another server's certificate", second(Fetcher{TLS: &tls.Config{RootCAs: fetch.TLS.RootCAs, ServerName: "other.invalid"}}.List(ctx, server.URL)), "server_wrong")
	mode = "elsewhere"
	code(t, "the list from elsewhere", second(fetch.List(ctx, server.URL)), "redirect")
}

func installed(t *testing.T) *world {
	w := newWorld(t)
	w.must("setup " + w.setupFile("1.0.0", "good"))
	if w.starts() != "starter" || !w.registered("1.0.0") {
		t.Fatal("not started or not registered")
	}
	w.must("launch")
	if p := w.current(); p != (pointer{Current: "1.0.0"}) || w.starts() != "1.0.0" {
		t.Fatalf("%+v", p)
	}
	return w
}

func TestAnUpdate(t *testing.T) {
	w := installed(t)
	code(t, "no list there", do(w.store, w.fetch, "check"), "list_missing")
	w.appRuns()
	w.publish("1.1.0", "good")
	w.must("check")
	if w.text(readyIn) != `{"version":"1.1.0"}` || w.current().Current != "1.0.0" || w.starts() != "" {
		t.Fatal("a check does more or less than getting the version ready")
	}
	w.must("check", "apply", "launch")
	if p := w.current(); p != (pointer{Current: "1.1.0", Previous: "1.0.0"}) || w.starts() != "starter,1.1.0" || w.has(readyIn) || !w.registered("1.1.0") {
		t.Fatalf("%+v", p)
	}
	w.publish("1.2.0", "good")
	w.must("check", "launch") // a restart of the PC finishes it too
	if p := w.current(); p != (pointer{Current: "1.2.0", Previous: "1.1.0"}) || !w.registered("1.2.0") {
		t.Fatalf("%+v", p)
	}
	w.must("check")
	if got := w.store.versions(); len(got) != 2 {
		t.Errorf("not one previous version kept: %v", got)
	}
	if left, _ := os.ReadDir(w.store.path(downloadIn)); len(left) != 0 {
		t.Error("the package was kept")
	}
	code(t, "nothing waits", do(w.store, w.fetch, "apply"), "nothing_ready")
}

func TestNeverAnOlderVersion(t *testing.T) {
	w := installed(t)
	w.publish("0.9.0", "good")
	w.must("check")
	if w.has(readyIn) {
		t.Error("an older version got ready")
	}
	pack := zipOf(t, w.contentsOf("1.1.0", "good"))
	earlier := w.list("1.1.0", pack)
	w.publish("1.2.0", "good")
	w.must("check")
	w.offer(earlier, pack)
	code(t, "an earlier list", do(w.store, w.fetch, "check"), "list_serial")
	w.must("apply", "launch")
	w.starts()
	w.must("setup " + w.setupFile("1.1.0", "good")) // an old setup file only starts what is there
	if w.current().Current != "1.2.0" || w.starts() != "starter" {
		t.Error("a setup file went back")
	}
	os.WriteFile(w.store.path(readyIn), []byte(`{"version":"1.0.0"}`), 0o600)
	code(t, "back by the ready file", do(w.store, w.fetch, "apply"), "older")
}

func TestTheOldOneComesBack(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "bad")
	w.must("check", "launch")
	if p := w.current(); p != (pointer{Current: "1.0.0"}) || w.starts() != "1.1.0,1.1.0,1.0.0" || !w.registered("1.0.0") {
		t.Fatalf("%+v", p)
	}
	w.must("check")
	if w.has(readyIn) || len(w.store.versions()) != 1 {
		t.Error("the version that did not come up is offered again")
	}
	w.publish("1.1.1", "good")
	w.must("check", "launch")
	if w.current().Current != "1.1.1" {
		t.Error("the repaired version was not taken")
	}
	// A PC that stops during the first start, twice: that counts as well.
	w.publish("1.2.0", "good")
	w.must("check", "apply")
	for starts := 1; starts <= 2; starts++ {
		for step := 1; w.current().Starts < starts; step++ {
			if w.cut("launch", step) {
				t.Fatal("came to its end")
			}
		}
	}
	w.starts()
	w.must("launch")
	if p := w.current(); p.Current != "1.1.1" || w.starts() != "1.1.1" {
		t.Errorf("%+v after two starts that were cut off", p)
	}
}

func TestTooOld(t *testing.T) {
	w := installed(t)
	pack := zipOf(t, w.contentsOf("1.1.0", "bad"))
	l := w.list("1.1.0", pack)
	l.TooOldAfter = day.Format(time.DateOnly)
	w.offer(l, pack)
	w.must("check")
	if w.text(tooOldIn) != fmt.Sprintf(`{"version":"1.1.0","after":%q}`, l.TooOldAfter) {
		t.Fatal(w.text(tooOldIn))
	}
	if l.TooOld("1.0.0", day) || !l.TooOld("1.0.0", day.AddDate(0, 0, 1)) || l.TooOld("1.1.0", day.AddDate(0, 0, 9)) {
		t.Error("the wrong day or version")
	}
	w.must("launch") // it does not come up: back to the old one
	if v, err := w.store.Check(context.Background(), w.fetch, day); v != "" || err != nil {
		t.Error("offered again while the old one may go on", v, err)
	}
	if v, err := w.store.Check(context.Background(), w.fetch, day.AddDate(0, 0, 1)); v != "1.1.0" || err != nil {
		t.Error("not offered again when the old one is stopped", v, err)
	}
	w.publish("1.1.2", "good")
	w.must("check", "launch")
	if w.has(tooOldIn) || w.has(readyIn) || w.current().Current != "1.1.2" {
		t.Error("still too old after the update")
	}
}

func TestDamageIsFound(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	os.WriteFile(filepath.Join(w.store.version("1.1.0"), "pages", "start.html"), []byte("other"), 0o600)
	code(t, "a changed file", do(w.store, w.fetch, "apply"), "version_damaged")
	if w.current().Current != "1.0.0" || w.has(readyIn) {
		t.Error("switched to a damaged version")
	}
	w.must("check", "apply", "launch")
	if w.current().Current != "1.1.0" {
		t.Error("the damaged version was not fetched again")
	}
	os.WriteFile(w.store.program("1.1.0"), []byte("half"), 0o600)
	w.must("setup " + w.setupFile("1.1.0", "good"))
	if !w.whole("1.1.0") {
		t.Error("the setup file did not repair it")
	}
	os.WriteFile(w.store.path(pointerIn), []byte("{"), 0o600)
	w.must("launch")
	if w.current().Current != "1.1.0" {
		t.Error("a damaged pointer cost the installation")
	}
	setup := w.setupFile("1.3.0", "good")
	data, _ := os.ReadFile(setup)
	data[len("the program")+60] ^= 1
	os.WriteFile(setup, data, 0o600)
	if do(w.store, w.fetch, "setup "+setup) == nil || w.current().Current != "1.1.0" {
		t.Error("a damaged setup file installed something")
	}
	w.conf["product"], w.conf["trusted_phones"] = "another", TrustedPhones("another", "stable", 1, w.phone, NewPhone())
	w.publish("1.4.0", "good")
	code(t, "another product inside", do(w.store, w.fetch, "check"), "package_product")
}

// A folder that agrees with its own file list is still not trusted: the signed list names the package it must come from.
func TestAFolderIsNotTrustedByItsOwnList(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	dir := w.store.version("1.1.0")
	planted := func(sum string) { // whole in itself, but not what was signed
		c, _ := w.store.contents("1.1.0")
		text := []byte("bad planted")
		hash := sha256.Sum256(text)
		os.WriteFile(filepath.Join(dir, "wc.exe"), text, 0o600)
		c.Files["wc.exe"], c.Package = fileInfo{int64(len(text)), hex.EncodeToString(hash[:])}, sum
		data, _ := json.Marshal(c)
		os.WriteFile(filepath.Join(dir, manifest), data, 0o600)
	}
	for _, sum := range []string{"", strings.Repeat("0", 64)} {
		planted(sum)
		code(t, "a planted version", do(w.store, w.fetch, "apply"), "version_unsigned")
		planted(sum)
		w.store.writeJSON(readyIn, ready{Version: "1.1.0"})
		w.must("launch")
		if w.current().Current != "1.0.0" || w.has(readyIn) {
			t.Fatal("switched to a planted version")
		}
		planted(sum)
		w.must("check") // fetched again instead of taken as it is
		if data, _ := os.ReadFile(filepath.Join(dir, "wc.exe")); string(data) != "good 1.1.0" || !w.has(readyIn) {
			t.Fatalf("the check took the planted version: %s", data)
		}
	}
	for what, change := range map[string]func(){
		"no list":        func() { os.Remove(w.store.path(offerIn)) },
		"a changed list": func() { os.WriteFile(w.store.path(offerIn), []byte(w.text(offerIn)+" "), 0o600) },
		"another version's list": func() {
			os.WriteFile(w.store.path(offerIn), w.approved(w.list("1.0.9", []byte("x"))), 0o600)
		},
	} {
		w.must("check")
		change()
		if err := do(w.store, w.fetch, "apply"); err == nil || w.current().Current != "1.0.0" || w.has(readyIn) {
			t.Errorf("%s: %v", what, err)
		}
	}
	w.must("check")
	w.publish("1.1.0", "good again") // the same version, made and signed again while the first one waits
	w.must("check", "apply", "launch")
	if data, _ := os.ReadFile(w.store.program("1.1.0")); string(data) != "good again 1.1.0" || w.current().Current != "1.1.0" {
		t.Errorf("not the package of the newest list: %s", data)
	}
	w.must("check")
	if w.has(offerIn) {
		t.Error("the list of a finished update is left")
	}
}

func TestATrialNeverMeetsARelease(t *testing.T) {
	trial := func(w *world) {
		w.conf["update_channel"], w.conf["trusted_phones"] = TrialChannel, TrustedPhones("stand-in", TrialChannel, 1, w.phone)
	}
	w := installed(t)
	pack := func() []byte { return zipOf(t, w.contentsOf("1.1.0", "good")) }
	trial(w)
	l := w.list("1.1.0", pack())
	l.Channel = TrialChannel
	w.offer(l, pack())
	code(t, "a trial's list", do(w.store, w.fetch, "check"), "list_channel")
	w.publish("1.1.0", "good") // signed for the release's channel, with a trial inside
	code(t, "a trial in a release's list", do(w.store, w.fetch, "check"), "package_channel")
	setup := func(w *world, version string) string {
		pack := zipOf(t, w.contentsOf(version, "good"))
		l := w.list(version, pack)
		if c, ok := w.conf["update_channel"].(string); ok {
			l.Channel = c
		}
		list := l.Written()
		path := filepath.Join(w.dir, "setup-"+version)
		os.WriteFile(path, bytes.Join([][]byte{[]byte("the program"), pack, list, Tail(len(pack), len(list))}, nil), 0o600)
		return "setup " + path
	}
	job := setup(w, "1.2.0")
	code(t, "a trial's setup file", do(w.store, w.fetch, job), "other_channel")
	os.WriteFile(filepath.Join(w.store.version("1.0.0"), "config.json"), []byte("{"), 0o600)
	code(t, "the same on a damaged release", do(w.store, w.fetch, job), "other_channel")
	if w.current() != (pointer{Current: "1.0.0"}) || len(w.store.versions()) != 1 {
		t.Error("something of the trial was installed")
	}
	w = newWorld(t)
	trial(w)
	w.must(setup(w, "1.0.0"), "launch")
	delete(w.conf, "update_channel")
	w.conf["trusted_phones"] = TrustedPhones("stand-in", "stable", 1, w.phone, NewPhone())
	code(t, "a release's setup file over a trial", do(w.store, w.fetch, setup(w, "1.2.0")), "other_channel")
	w.must("remove", setup(w, "1.2.0"), "launch")
	if st := w.status(); st.Version != "1.2.0" || st.Channel != "stable" {
		t.Errorf("%+v", st)
	}
}

func TestAPause(t *testing.T) {
	w := installed(t)
	is := func(what string, on bool) {
		t.Helper()
		if w.has(pausedIn) != on || w.store.state().pausedFor(w.current().Current) != on || (on && !strings.HasPrefix(w.text(pausedIn), `{"paused":true,`)) {
			t.Errorf("%s: paused.json %v, state %v", what, w.has(pausedIn), w.store.state().Paused)
		}
	}
	w.say("1.0.0", false)
	free := w.files["updates.list"]
	w.must("check")
	is("a list without it", false)

	old := w.say("1.0.0", true) // the version that is out: nothing new to install
	old.Serial, old.Expires = 100, day.Add(-time.Second)
	late := w.approved(old)
	strange := func(l List) []byte { return Publish(l, NewPhone().Approve(l, l.Issued), nil) }
	foreign := strange(w.say("1.0.0", true))
	paused := w.files["updates.list"]
	refused := func(on bool, lists map[string][]byte) { // none of these changes anything, in neither direction
		t.Helper()
		for want, list := range lists {
			w.files["updates.list"] = list
			code(t, "refused", do(w.store, w.fetch, "check"), want)
			is(want, on)
		}
		delete(w.files, "updates.list")
		code(t, "blocked", do(w.store, w.fetch, "check"), "list_missing")
		is("a blocked list", on)
	}
	refused(false, map[string][]byte{"list_expired": late, "approval_unknown": foreign, "list_damaged": []byte("{}")})

	w.files["updates.list"] = paused
	w.must("check")
	is("a paused list", true)
	if st := w.status(); !st.Paused || st.Reason != "ok" || w.has(readyIn) {
		t.Errorf("%+v", st)
	}
	w.must("launch")
	is("the next start", true)
	os.Remove(w.store.path(pausedIn))
	w.must("launch")
	is("a deleted file", true)
	os.WriteFile(w.store.path(stateIn), []byte("{"), 0o600)
	w.must("launch")
	is("a damaged state, on its own,", true)
	w.files["updates.list"] = free
	code(t, "an old list after the state was lost", do(w.store, w.fetch, "check"), "list_serial")
	is("an old list after the state was lost", true)
	w.files["updates.list"] = paused
	w.must("check")
	end := w.list("1.0.0", []byte("x"))
	end.Expires = day.Add(-time.Second)
	late = w.approved(end)
	foreign = strange(w.list("1.0.0", []byte("x")))
	same := end
	same.Serial, same.Expires = w.store.state().Serial, day.AddDate(0, 0, 60)
	twice := w.approved(same)
	refused(true, map[string][]byte{"list_serial": free, "list_expired": late, "approval_unknown": foreign})
	refused(true, map[string][]byte{"list_serial": twice}) // the same serial cannot say both

	// Past the 60 days the pause stands.
	w.files["updates.list"] = paused
	_, err := w.store.Check(context.Background(), w.fetch, day.AddDate(0, 0, 90))
	code(t, "after 90 days", err, "list_expired")
	is("after 90 days", true)

	// An update installs during a pause; so does a setup file, whose list may be old and decides nothing.
	w.say("1.1.0", true)
	w.must("check", "apply", "launch")
	is("an update that keeps the pause", true)
	w.must("setup "+w.setupFile("1.2.0", "good"), "launch")
	is("a setup file", true)
	if p := w.current(); p.Current != "1.2.0" || p.Trial {
		t.Fatalf("%+v", p)
	}
	w.say("1.2.0", false)
	w.must("check")
	is("a newer list without it", false)
	if w.status().Paused {
		t.Error("the status still says paused")
	}
	w.files["updates.list"] = paused
	code(t, "the pause played again", do(w.store, w.fetch, "check"), "list_serial")
	is("the pause played again", false)

}

// A list that brings the fix does not end the pause: the version with the fix does, once it runs.
func TestAPauseLastsUntilTheFixRuns(t *testing.T) {
	pausedPC := func() *world {
		w := installed(t)
		w.say("1.0.0", true)
		w.must("check")
		w.starts()
		return w
	}
	is := func(w *world, what string, on bool) {
		t.Helper()
		if w.has(pausedIn) != on || w.store.state().pausedFor(w.current().Current) != on {
			t.Errorf("%s: paused.json %v, state %+v", what, w.has(pausedIn), w.store.state())
		}
	}
	// guard: whatever starts on this PC, the version without the fix never starts without the pause, nor the fix with it.
	guard := func(w *world, fix string) {
		w.store.Step = func(what string) {
			if what == "start the app" {
				if v := w.current().Current; w.has(pausedIn) != (Compare(v, fix) < 0) {
					t.Errorf("%s starts, and paused.json is there: %v", v, w.has(pausedIn))
				}
			}
		}
	}

	w := pausedPC()
	guard(w, "1.1.0")
	w.say("1.1.0", false, "1.1.0")
	w.must("check")
	is(w, "the fix is offered", true)
	if st := w.status(); !st.Paused || !w.has(readyIn) || st.Reason != "ok" {
		t.Errorf("%+v", st)
	}
	w.must("check") // the same list again
	is(w, "the same list again", true)
	w.appRuns()
	os.Remove(w.store.path(pausedIn))
	w.must("check")
	is(w, "deleted by hand, then a check", true)
	os.Remove(w.store.path(pausedIn))
	w.must("launch")
	is(w, "deleted by hand, then a start", true)
	w.must("apply", "launch")
	is(w, "the fix runs", false)
	if w.current().Current != "1.1.0" || w.status().Paused {
		t.Errorf("%+v %+v", w.current(), w.status())
	}

	// The fix does not come up: the old version is back, and paused. The next fix ends it.
	w = pausedPC()
	guard(w, "1.1.0")
	w.offer(w.fix("1.1.0", "bad"))
	w.must("check", "launch")
	is(w, "the fix did not come up", true)
	if w.current().Current != "1.0.0" || w.starts() != "1.1.0,1.1.0,1.0.0" || !w.status().Paused {
		t.Errorf("%+v %+v", w.current(), w.status())
	}
	w.must("check")
	is(w, "and is not offered again", true)
	if st := w.status(); st.Reason != "version_failed" || !st.Paused {
		t.Errorf("%+v", st)
	}
	w.offer(w.fix("1.1.1", "good"))
	w.must("check", "launch")
	is(w, "the second fix runs", false)

	// The fix cannot be fetched.
	w = pausedPC()
	w.say("1.1.0", false, "1.1.0")
	delete(w.files, "wc-1.1.0.zip")
	code(t, "no package", do(w.store, w.fetch, "check"), "package_missing")
	is(w, "no package", true)

	// A second fix comes before the first was installed.
	w = pausedPC()
	guard(w, "1.2.0")
	w.say("1.1.0", false, "1.1.0")
	w.must("check")
	w.say("1.2.0", false, "1.2.0")
	w.must("check")
	is(w, "two fixes", true)
	w.must("launch")
	is(w, "the second one runs", false)
	if w.current().Current != "1.2.0" {
		t.Errorf("%+v", w.current())
	}

	// Paused again while the fix waits: the fix needs a fix.
	w = pausedPC()
	w.say("1.1.0", false, "1.1.0")
	w.must("check")
	w.say("1.1.0", true, "1.1.0")
	w.must("check", "launch")
	is(w, "paused again", true)
	w.say("1.1.0", false, "1.1.0")
	w.must("check")
	is(w, "a false alarm", false)

	// The fix is taken back: what runs is good after all.
	w = pausedPC()
	w.say("1.1.0", false, "1.1.0")
	w.must("check")
	w.say("1.0.0", false)
	w.must("check")
	is(w, "the fix is taken back", false)

	// By hand: a version before the fix changes nothing; the fix ends the pause when its list was seen, or at the next check.
	w = pausedPC()
	w.say("1.2.0", false, "1.2.0")
	w.must("check", "setup "+w.setupFile("1.1.0", "good"))
	os.Remove(w.store.path(readyIn))
	w.must("launch")
	is(w, "by hand, before the fix", true)
	w.must("setup "+w.setupFile("1.2.0", "good"), "launch")
	is(w, "the fix by hand, its list seen", false)
	w = pausedPC()
	w.must("setup "+w.setupFile("1.1.0", "good"), "launch")
	is(w, "the fix by hand, no list seen", true)
	w.say("1.1.0", false, "1.1.0")
	w.must("check")
	is(w, "and its list", false)
}

// The lowest good version stands in every later list: a PC that never saw the pause itself is paused by it all the same.
func TestPausedBelow(t *testing.T) {
	is := func(w *world, what string, on bool) {
		t.Helper()
		if w.has(pausedIn) != on || w.status().Paused != on {
			t.Errorf("%s: paused.json %v, status %+v, state %+v", what, w.has(pausedIn), w.status(), w.store.state())
		}
	}
	// Off during the pause; the fix is out when it comes back.
	w := installed(t)
	w.say("1.0.0", false)
	w.must("check")
	w.say("1.0.0", true)
	w.say("1.1.0", false, "1.1.0")
	w.must("launch", "check")
	is(w, "off during the pause", true)
	w.must("launch")
	is(w, "the fix runs", false)
	w.say("1.2.0", false, "1.1.0")
	w.must("check")
	is(w, "a later version is offered", false)

	// Installed from an old setup file, long after: the fix was followed by another version.
	w = newWorld(t)
	w.must("setup "+w.setupFile("1.0.0", "good"), "launch")
	w.say("1.2.0", false, "1.1.0")
	w.must("check")
	is(w, "an old setup file", true)
	w.must("setup "+w.setupFile("1.1.0", "good"), "launch")
	is(w, "the lowest good version by hand", false)

	// An old version by any way back: the new one does not come up.
	w = installed(t)
	w.publish("1.1.0", "bad")
	l := w.list("1.1.0", w.files["wc-1.1.0.zip"])
	l.PausedBelow = "1.1.0"
	w.offer(l, w.files["wc-1.1.0.zip"])
	w.must("check", "launch")
	is(w, "back at the old version", true)
	if w.current().Current != "1.0.0" || w.starts() != "1.1.0,1.1.0,1.0.0" {
		t.Errorf("%+v", w.current())
	}
	// and by a pointer that somebody changed
	w = installed(t)
	w.say("1.1.0", false, "1.1.0")
	w.must("check", "launch")
	is(w, "the fix runs", false)
	w.store.writeJSON(pointerIn, pointer{Current: "1.0.0"})
	w.must("launch")
	is(w, "the pointer put back", true)

	// Lowered: we said so in a newer list. An older one cannot say it.
	w = installed(t)
	w.say("1.0.0", false)
	before := w.files["updates.list"]
	w.say("1.2.0", false, "1.2.0")
	w.must("check")
	is(w, "below 1.2.0", true)
	for _, broken := range []string{stateIn, pausedIn} { // either file may be lost
		now := w.files["updates.list"]
		os.WriteFile(w.store.path(broken), []byte("{"), 0o600)
		w.files["updates.list"] = before
		code(t, broken+" is lost, and an old list", do(w.store, w.fetch, "check"), "list_serial")
		is(w, broken+" is lost", true)
		w.files["updates.list"] = now
		w.must("check", "check")
		if st := w.store.state(); st.Paused || st.PausedBelow != "1.2.0" {
			t.Errorf("%s is lost: %+v", broken, st)
		}
	}
	old := w.text(stateIn)
	w.say("1.2.0", true, "1.2.0")
	w.must("check")
	os.WriteFile(w.store.path(stateIn), []byte(old), 0o600) // an old copy of the state
	if st := w.store.state(); !st.Paused {
		t.Errorf("an old copy of the state counts: %+v", st)
	}
	w.say("1.2.0", false, "1.0.0")
	w.must("check")
	is(w, "lowered", false)

	// The list says it, whoever is newer: nobody is paused at or above it.
	bad := w.list("1.2.0", []byte("x"))
	bad.PausedBelow = "all"
	w.files["updates.list"] = w.approved(bad)
	code(t, "no version", do(w.store, w.fetch, "check"), "list_invalid")
}

func TestStatusForTheAdministrator(t *testing.T) {
	w := installed(t)
	if st := w.status(); st != (Status{Version: "1.0.0", Channel: "stable", Reason: "not_checked"}) {
		t.Fatalf("before the first check: %+v", st)
	}
	at := func(days int, want string) Status {
		t.Helper()
		_, err := w.store.Check(context.Background(), w.fetch, day.AddDate(0, 0, days))
		st := w.status()
		if st.Reason != want || st.LastTry != stamp(day.AddDate(0, 0, days)) || (err != nil && Code(err) != want) {
			t.Errorf("day %d: %+v %v, not %s", days, st, err, want)
		}
		return st
	}
	if st := at(0, "list_missing"); st.LastGood != "" || st.Offered != "" {
		t.Errorf("%+v", st)
	}
	w.publish("1.0.0", "good")
	good := at(1, "ok")
	if good.LastGood != good.LastTry || good.Offered != "1.0.0" || good.ListIssued != stamp(day.Add(-time.Hour)) {
		t.Errorf("%+v", good)
	}
	kept := func(what string, st Status) {
		t.Helper()
		if st.LastGood != good.LastGood || st.Version != "1.0.0" {
			t.Errorf("%s moves the last good check: %+v", what, st)
		}
	}
	kept("an expired list", at(70, "list_expired"))
	w.files["updates.list"] = append(w.files["updates.list"], ' ')
	kept("a changed list", at(2, "list_damaged"))
	w.publish("1.1.0", "bad")
	delete(w.files, "wc-1.1.0.zip")
	st := at(2, "package_missing") // the list comes and its package never does
	kept("a missing package", st)
	if st.Offered != "1.1.0" {
		t.Errorf("%+v", st)
	}
	w.server.Close()
	kept("no server", at(3, "network"))
	w2 := installed(t)
	w2.publish("1.1.0", "bad")
	w2.must("check", "launch")
	if st := w2.status(); st.Version != "1.0.0" {
		t.Errorf("after it went back: %+v", st)
	}
	w2.must("check")
	if st := w2.status(); st.Reason != "version_failed" || st.Offered != "1.1.0" || st.LastGood == "" {
		t.Errorf("%+v", st)
	}
	os.WriteFile(w2.store.path(statusIn), []byte(`{"version":7`), 0o600)
	w2.publish("1.1.1", "good")
	w2.must("check", "launch")
	if st := w2.status(); st.Version != "1.1.1" || st.Reason != "ok" {
		t.Errorf("after a damaged file: %+v", st)
	}
}

func TestASlowNoBringsTheAppBack(t *testing.T) {
	w := installed(t)
	w.publish("1.1.0", "good")
	w.must("check")
	os.WriteFile(filepath.Join(w.store.version("1.1.0"), "pages", "start.html"), []byte("other"), 0o600)
	old := slowAnswer
	defer func() { slowAnswer = old }()
	slowAnswer = -1 // the app has ended itself already; not 0, because Windows' clock may not have moved on
	code(t, "a changed file", do(w.store, w.fetch, "apply"), "version_damaged")
	if w.starts() != "starter" {
		t.Error("the app stays away")
	}
}

func TestSetupWhileThePersonWorks(t *testing.T) {
	w := installed(t)
	w.appRuns()
	w.must("setup " + w.setupFile("1.1.0", "good"))
	if w.current().Current != "1.0.0" || !w.has(readyIn) || !w.store.Host.(standin).runs() {
		t.Error("a setup file ended the app, or did not get the update ready")
	}
	w.must("launch")
	if w.current().Current != "1.0.0" || w.starts() != "starter,1.0.0" {
		t.Error("switched while the app ran")
	}
}

func TestOnlyOneAtATime(t *testing.T) {
	w := installed(t)
	free, err := w.store.lock(checkIn, 0)
	if err != nil {
		t.Fatal(err)
	}
	code(t, "a second check", do(w.store, w.fetch, "check"), "busy")
	free()
}

func TestRemoval(t *testing.T) {
	w := installed(t)
	os.MkdirAll(w.store.path(`data\profile`), 0o700)
	os.WriteFile(w.store.path(`data\profile\x`), []byte("x"), 0o600)
	w.must("remove")
	left, _ := os.ReadDir(w.dir)
	for _, e := range left {
		if !strings.HasPrefix(e.Name(), "setup-") && e.Name() != "stopped" { // the test's own
			t.Errorf("%s is left", e.Name())
		}
	}
	w.must("setup "+w.setupFile("1.0.0", "good"), "launch")
}

// The power goes at every single step; afterwards the PC starts the program, and the same work is done again.
func TestPowerCuts(t *testing.T) {
	first := func(w *world) { w.must("setup "+w.setupFile("1.0.0", "good"), "launch"); w.starts() }
	// good: the program starts, and what starts is a whole version
	good := func(w *world, step int, want ...string) {
		w.t.Helper()
		if err := do(w.store, w.fetch, "launch"); err != nil {
			w.t.Fatalf("step %d: the program does not start: %v", step, err)
		}
		p := w.current()
		if !contains(want, p.Current) || !w.whole(p.Current) {
			w.t.Fatalf("step %d: %+v is current", step, p)
		}
		if got := w.starts(); !strings.HasSuffix(got, p.Current) {
			w.t.Fatalf("step %d: started %s, current is %s", step, got, p.Current)
		}
	}
	// tidy: the next check leaves nothing half done behind
	tidy := func(w *world, step int, versions int) {
		w.t.Helper()
		w.must("check")
		found := 0
		filepath.WalkDir(w.store.Root, func(path string, d fs.DirEntry, _ error) error {
			if strings.Contains(d.Name(), partMark) || strings.Contains(d.Name(), trashMark) || strings.HasSuffix(d.Name(), ".part") {
				w.t.Errorf("step %d: %s is left", step, d.Name())
			}
			if d.Name() == manifest {
				found++
			}
			return nil
		})
		if found != versions {
			w.t.Errorf("step %d: %d versions are left, not %d", step, found, versions)
		}
	}
	each := func(name string, prepare func(w *world) string, after func(w *world, step int, job string)) {
		t.Run(name, func(t *testing.T) {
			for step := 1; ; step++ {
				w := newWorld(t)
				job := prepare(w)
				done := w.cut(job, step)
				after(w, step, job)
				if done {
					if step < 5 {
						t.Fatalf("only %d steps", step)
					}
					t.Logf("cut at each of %d steps", step-1)
					return
				}
			}
		})
	}
	each("install", func(w *world) string { w.publish("1.0.0", "good"); return "setup " + w.setupFile("1.0.0", "good") },
		func(w *world, step int, job string) {
			w.must(job)
			good(w, step, "1.0.0")
			if !w.registered("1.0.0") {
				w.t.Errorf("step %d: not registered", step)
			}
			w.publish("1.0.0", "good")
			tidy(w, step, 1)
		})
	each("check", func(w *world) string { first(w); w.publish("1.1.0", "good"); return "check" },
		func(w *world, step int, job string) {
			good(w, step, "1.0.0", "1.1.0")
			w.must(job)
			good(w, step, "1.1.0")
			tidy(w, step, 2)
		})
	each("apply", func(w *world) string { first(w); w.publish("1.1.0", "good"); w.must("check"); return "apply" },
		func(w *world, step int, job string) { good(w, step, "1.1.0"); tidy(w, step, 2) })
	for _, on := range []bool{true, false} {
		each(fmt.Sprintf("paused %v", on), func(w *world) string {
			first(w)
			w.say("1.0.0", !on)
			w.must("check")
			w.say("1.0.0", on)
			return "check"
		}, func(w *world, step int, job string) {
			good(w, step, "1.0.0")
			if w.has(pausedIn) != w.store.state().pausedFor(w.current().Current) {
				w.t.Errorf("step %d: paused.json does not follow the state", step)
			}
			w.must(job)
			if w.has(pausedIn) != on || w.store.state().pausedFor(w.current().Current) != on {
				w.t.Errorf("step %d: paused is not %v", step, on)
			}
		})
	}
	each("paused below", func(w *world) string { first(w); w.say("1.1.0", false, "1.1.0"); return "check" },
		func(w *world, step int, job string) {
			if w.has(readyIn) && !w.has(pausedIn) {
				w.t.Errorf("step %d: the fix waits, and the old version is not paused", step)
			}
			w.must(job)
			if !w.has(pausedIn) {
				w.t.Errorf("step %d: not paused", step)
			}
			good(w, step, "1.1.0")
			if w.has(pausedIn) {
				w.t.Errorf("step %d: the fix is paused", step)
			}
		})
	for _, app := range []string{"good", "bad"} { // the fix comes up, or does not
		each("a paused PC gets a "+app+" fix", func(w *world) string {
			first(w)
			w.say("1.0.0", true)
			w.must("check")
			w.offer(w.fix("1.1.0", app))
			w.must("check")
			return "launch"
		}, func(w *world, step int, job string) {
			if w.current().Current == "1.0.0" && !w.has(pausedIn) && w.current().Starts == 0 && !contains(w.store.state().Failed, "1.1.0") {
				w.t.Errorf("step %d: the old version is there without the pause", step)
			}
			good(w, step, map[string]string{"good": "1.1.0", "bad": "1.0.0"}[app])
			if on := app == "bad"; w.has(pausedIn) != on || w.store.state().pausedFor(w.current().Current) != on {
				w.t.Errorf("step %d: paused is not %v", step, on)
			}
		})
	}
	each("start after an update", func(w *world) string { first(w); w.publish("1.1.0", "good"); w.must("check"); return "launch" },
		func(w *world, step int, job string) { good(w, step, "1.1.0"); tidy(w, step, 2) })
	each("a bad update", func(w *world) string { first(w); w.publish("1.1.0", "bad"); w.must("check"); return "launch" },
		func(w *world, step int, job string) { good(w, step, "1.0.0"); tidy(w, step, 1) })
	each("setup over an old version", func(w *world) string { first(w); return "setup " + w.setupFile("1.1.0", "good") },
		func(w *world, step int, job string) {
			good(w, step, "1.0.0", "1.1.0")
			w.must(job)
			good(w, step, "1.1.0")
			w.publish("1.1.0", "good")
			tidy(w, step, 2)
		})
	each("repair", func(w *world) string {
		first(w)
		os.WriteFile(filepath.Join(w.store.version("1.0.0"), "pages", "start.html"), []byte("other"), 0o600)
		return "setup " + w.setupFile("1.0.0", "good")
	}, func(w *world, step int, job string) {
		w.must(job)
		good(w, step, "1.0.0")
		w.publish("1.0.0", "good")
		tidy(w, step, 1)
	})
	each("removal", func(w *world) string { first(w); return "remove" }, func(w *world, step int, job string) {
		if w.registered("1.0.0") { // still in Windows' list, so it can be asked for again
			w.must(job)
		}
		if _, err := os.Stat(w.store.Root); err == nil || w.registered("1.0.0") {
			w.t.Errorf("step %d: something is left", step)
		}
	})
}

func TestShortcut(t *testing.T) { // in the test's own folder, not in the Start menu
	path := filepath.Join(t.TempDir(), "Ünïcode name.lnk")
	if err := shortcut(path, os.Args[0], "stand-in"); err != nil {
		t.Fatal(err)
	}
	data, _ := os.ReadFile(path)
	wide := func(s string) (b []byte) {
		for _, r := range s {
			b = append(b, byte(r), 0)
		}
		return b
	}
	if !bytes.Contains(data, wide("stand-in")) || !bytes.Contains(data, wide(filepath.Base(os.Args[0]))) {
		t.Error("the shortcut has no app id or no program")
	}
}
