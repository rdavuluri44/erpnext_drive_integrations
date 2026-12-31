package wcu

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

// A stand-in for Windows that keeps its registrations, starts and running programs in a folder of the test, so that
// nothing on this PC changes and a "power cut" (the test program ends itself) does not lose them.
type standin struct{ dir string }

type standProcess bool

func (p standProcess) CameUp() bool { return bool(p) }

func (h standin) Start(exe string, args ...string) (Process, error) {
	data, err := os.ReadFile(exe)
	if err != nil {
		return nil, err
	}
	name := filepath.Base(filepath.Dir(exe))
	if filepath.Base(filepath.Dir(filepath.Dir(exe))) != "versions" {
		name = "starter"
	}
	f, err := os.OpenFile(filepath.Join(h.dir, "starts"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	fmt.Fprintln(f, strings.TrimSpace(name+" "+strings.Join(args, " ")))
	return standProcess(strings.HasPrefix(string(data), "good")), nil
}

func (h standin) runs() bool { _, err := os.Stat(filepath.Join(h.dir, "runs")); return err == nil }

func (h standin) Running(string) int {
	if h.runs() {
		return 1
	}
	return 0
}

func (h standin) Stop(_ string, grace time.Duration) bool {
	os.WriteFile(filepath.Join(h.dir, "stopped"), []byte(grace.String()), 0o600)
	os.Remove(filepath.Join(h.dir, "runs"))
	return true
}
func (h standin) Free(string) uint64 { return 1 << 40 }

// Uptime is what a test wrote into the file "uptime"; an hour without one.
func (h standin) Uptime() time.Duration {
	data, _ := os.ReadFile(filepath.Join(h.dir, "uptime"))
	if d, err := time.ParseDuration(string(data)); err == nil {
		return d
	}
	return time.Hour
}

func (h standin) Register(c Config, root, version string, first bool) error {
	return os.WriteFile(filepath.Join(h.dir, "entry"), []byte(version), 0o600)
}

func (h standin) Unregister(c Config, last bool) error {
	if last {
		return gone(os.Remove(filepath.Join(h.dir, "entry")))
	}
	return nil
}

// world is one PC with a server that offers updates.
type world struct {
	t      *testing.T
	dir    string
	phone  *Phone
	conf   map[string]any
	server *httptest.Server
	mu     sync.Mutex
	files  map[string][]byte
	serial int64
	store  *Store
	fetch  Fetcher
}

var day = time.Date(2027, 1, 10, 12, 0, 0, 0, time.UTC)

func newWorld(t *testing.T) *world {
	phone := NewPhone()
	w := &world{t: t, dir: t.TempDir(), phone: phone, files: map[string][]byte{}}
	w.server = httptest.NewUnstartedServer(http.HandlerFunc(func(r http.ResponseWriter, q *http.Request) {
		w.mu.Lock()
		data, ok := w.files[strings.TrimPrefix(q.URL.Path, "/wc/")]
		w.mu.Unlock()
		if !ok {
			http.NotFound(r, q)
			return
		}
		http.ServeContent(r, q, "", time.Time{}, bytes.NewReader(data))
	}))
	w.server.Config.ErrorLog = log.New(io.Discard, "", 0)
	w.server.StartTLS()
	t.Cleanup(w.server.Close)
	w.conf = map[string]any{"product": "stand-in", "name": "Stand-in", "publisher": "Test", "server": "https://erp.example.com",
		"update_url": w.server.URL + "/wc/updates.list", "trusted_phones": TrustedPhones("stand-in", "stable", 1, phone, NewPhone())}
	pool := x509.NewCertPool()
	pool.AddCert(w.server.Certificate())
	w.fetch = Fetcher{TLS: &tls.Config{RootCAs: pool}, Stall: 5 * time.Second}
	w.store = &Store{Root: filepath.Join(w.dir, "pc"), Host: standin{w.dir}}
	return w
}

func zipOf(t *testing.T, files map[string]string) []byte {
	var b bytes.Buffer
	z := zip.NewWriter(&b)
	for name, text := range files {
		f, err := z.CreateHeader(&zip.FileHeader{Name: name, Method: zip.Deflate})
		if err != nil {
			t.Fatal(err)
		}
		f.Write([]byte(text))
	}
	z.Close()
	return b.Bytes()
}

// contentsOf is a small version of the app: app is "good" (it comes up) or "bad".
func (w *world) contentsOf(version, app string) map[string]string {
	conf, _ := json.Marshal(w.conf)
	return map[string]string{"wc.exe": app + " " + version, "update.exe": "starter " + version, "config.json": string(conf),
		"pages/start.html": version, "locales/en-US.pak": strings.Repeat("x", 5000)}
}

func (w *world) list(version string, pack []byte) List {
	w.serial++
	sum := sha256.Sum256(pack)
	return List{V: 2, Product: "stand-in", Channel: "stable", Serial: w.serial, Version: version, Issued: day.Add(-time.Hour),
		Expires: day.AddDate(0, 0, 60), Package: Package{"wc-" + version + ".zip", int64(len(pack)), hex.EncodeToString(sum[:])}}
}

func (w *world) offer(l List, pack []byte) {
	data := w.approved(l)
	w.mu.Lock()
	w.files["updates.list"], w.files[l.Package.Name] = data, pack
	w.mu.Unlock()
}

func (w *world) approved(l List) []byte { return Publish(l, w.phone.Approve(l, l.Issued), nil) }

func (w *world) publish(version, app string) {
	pack := zipOf(w.t, w.contentsOf(version, app))
	w.offer(w.list(version, pack), pack)
}

// say publishes the version again, as "pack pause" and "pack sign" do: the same package, and a pause or none.
func (w *world) say(version string, on bool, below ...string) List {
	pack := zipOf(w.t, w.contentsOf(version, "good"))
	l := w.list(version, pack)
	l.Paused = on
	for _, v := range below {
		l.PausedBelow = v
	}
	w.offer(l, pack)
	return l
}

// fix is a version that ends a pause: the ERP names it as the lowest good one.
func (w *world) fix(version, app string) (List, []byte) {
	pack := zipOf(w.t, w.contentsOf(version, app))
	l := w.list(version, pack)
	l.PausedBelow = version
	return l, pack
}

// setupFile puts a setup file together and gives its path.
func (w *world) setupFile(version, app string) string {
	pack := zipOf(w.t, w.contentsOf(version, app))
	list := w.list(version, pack).Written()
	path := filepath.Join(w.dir, "setup-"+version)
	data := bytes.Join([][]byte{[]byte("the program"), pack, list, Tail(len(pack), len(list))}, nil)
	if err := os.WriteFile(path, data, 0o600); err != nil {
		w.t.Fatal(err)
	}
	return path
}

func do(s *Store, f Fetcher, job string) error {
	word, rest, _ := strings.Cut(job, " ")
	switch word {
	case "setup":
		file, err := os.Open(rest)
		if err != nil {
			return err
		}
		defer file.Close()
		info, _ := file.Stat()
		p, ok := ReadPayload(file, info.Size())
		if !ok {
			return Error("no_payload")
		}
		c, l, err := p.Open()
		if err != nil {
			return err
		}
		return s.Setup(p, c, l)
	case "check":
		_, err := s.Check(context.Background(), f, day)
		return err
	case "apply":
		return s.Apply(0, nil)
	case "launch":
		return s.Launch(nil)
	case "remove":
		return s.Remove()
	}
	panic(job)
}

func (w *world) must(jobs ...string) {
	w.t.Helper()
	for _, job := range jobs {
		if err := do(w.store, w.fetch, job); err != nil {
			w.t.Fatalf("%s: %v", job, err)
		}
	}
}

func (w *world) appRuns() { os.WriteFile(filepath.Join(w.dir, "runs"), nil, 0o600) }

// starts gives what was started since the last call.
func (w *world) starts() string {
	data, _ := os.ReadFile(filepath.Join(w.dir, "starts"))
	os.Remove(filepath.Join(w.dir, "starts"))
	return strings.Join(strings.Split(strings.TrimSpace(string(data)), "\n"), ",")
}

func (w *world) whole(v string) bool {
	c, _ := w.store.contents(v)
	return w.store.verify(v, c.Package) == nil
}

func (w *world) status() (st Status) { w.store.readJSON(statusIn, &st); return st }

func (w *world) current() pointer { p, _ := w.store.pointer(); return p }

func (w *world) registered(v string) bool {
	data, _ := os.ReadFile(filepath.Join(w.dir, "entry"))
	return string(data) == v
}

func (w *world) has(name string) bool { _, err := os.Stat(w.store.path(name)); return err == nil }

func (w *world) text(name string) string {
	data, _ := os.ReadFile(w.store.path(name))
	return string(data)
}

// cut runs one job in a program of its own that ends itself, without any clearing up, at the given step.
// It tells whether the job came to its end before that.
func (w *world) cut(job string, step int) bool {
	w.t.Helper()
	cmd := exec.Command(os.Args[0])
	cmd.Env = append(os.Environ(), "WC_JOB="+job, "WC_DIR="+w.dir, fmt.Sprintf("WC_STEP=%d", step),
		"WC_CERT="+base64.StdEncoding.EncodeToString(w.server.Certificate().Raw))
	out, err := cmd.CombinedOutput()
	if err == nil {
		return true
	}
	if cmd.ProcessState.ExitCode() != 99 {
		w.t.Fatalf("%s, step %d: %v %s", job, step, err, out)
	}
	return false
}

func TestMain(m *testing.M) {
	if os.Getenv("WC_SLEEP") != "" { // a program for TestHelpers: it only has to be there
		time.Sleep(2 * time.Minute)
		os.Exit(0)
	}
	job := os.Getenv("WC_JOB")
	if job == "" {
		os.Exit(m.Run())
	}
	raw, _ := base64.StdEncoding.DecodeString(os.Getenv("WC_CERT"))
	cert, err := x509.ParseCertificate(raw)
	if err != nil {
		panic(err)
	}
	pool := x509.NewCertPool()
	pool.AddCert(cert)
	var at, n int
	fmt.Sscan(os.Getenv("WC_STEP"), &at)
	dir := os.Getenv("WC_DIR")
	s := &Store{Root: filepath.Join(dir, "pc"), Host: standin{dir}, Step: func(string) {
		if n++; n == at {
			os.Exit(99)
		}
	}}
	if err := do(s, Fetcher{TLS: &tls.Config{RootCAs: pool}}, job); err != nil {
		fmt.Println(err)
		os.Exit(1)
	}
	os.Exit(0)
}
