package main

import (
	"encoding/binary"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"strings"
	"testing"
	"time"
)

const browserPage = `<!doctype html><body><div id="x" style="width:200px;height:100px"></div><script type="module">
const said = [], tell = x => fetch('/said', {method: 'POST', body: x});
let ended = false, seen = '';
const canvas = () => document.querySelector('#x canvas');
const at = (x, y) => [...canvas().getContext('2d').getImageData(x, y, 1, 1).data.slice(0, 3)].join();
try {
  const {open} = await import('/assets/viewer.js');
  await open('RELAY', '1'.repeat(64), document.getElementById('x'),
    {onCovered: x => said.push(x), onEnded: x => { ended = true; tell(said.join() + ' ' + seen + ' ' + x); }});
  const look = setInterval(() => {
    if (ended) { clearInterval(look); return; }
    if (!canvas() || canvas().width !== 100) return;
    const now = at(10, 10) + '/' + at(90, 40);
    if (now !== '255,0,0/0,0,255') return;
    seen = now; clearInterval(look);
    canvas().dispatchEvent(new MouseEvent('mousedown', {bubbles: true, button: 0, clientX: 5, clientY: 5}));
    canvas().dispatchEvent(new KeyboardEvent('keydown', {bubbles: true, key: 'a', code: 'KeyA'}));
    fetch('/seen', {method: 'POST'});
  }, 50);
} catch (e) { tell('failed ' + e); }
</script>`

// TestInABrowser: the Desk's own viewer, with noVNC as we ship it, in a real browser through the relay. On GitHub only:
// RELAY_CHROME names the browser. The page is localhost, the relay another name and port, as for a thin client.
func TestInABrowser(t *testing.T) {
	chrome := os.Getenv("RELAY_CHROME")
	if chrome == "" {
		t.Skip("RELAY_CHROME is not set")
	}
	r := newRig(t, 2, nil)
	said, seen := make(chan string, 9), make(chan bool, 9)
	mux := http.NewServeMux()
	mux.HandleFunc("/", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/html")
		io.WriteString(w, strings.Replace(browserPage, "RELAY", strings.Replace(r.web.URL, "http", "ws", 1)+path+passFor(1, testTicket), 1))
	})
	mux.HandleFunc("/said", func(_ http.ResponseWriter, q *http.Request) { b, _ := io.ReadAll(q.Body); said <- string(b) })
	mux.HandleFunc("/seen", func(http.ResponseWriter, *http.Request) { seen <- true })
	mux.Handle("/assets/", http.StripPrefix("/assets/", http.FileServer(http.Dir("../../erpnext_drive_integrations/public/support_help"))))
	page := httptest.NewUnstartedServer(mux)
	r.l.http.Transport = toERP{strings.TrimPrefix(r.site.URL, "http://")}
	_, port, _ := net.SplitHostPort(page.Listener.Addr().String())
	r.l.site = "http://localhost:" + port // the page's own address is the only origin
	page.Start()
	defer page.Close()

	// Not t.TempDir(): Chrome's own children may still write for a moment after it was ended, and that is no fault of the relay.
	profile, err := os.MkdirTemp("", "relay-chrome-")
	if err != nil {
		t.Fatal(err)
	}
	defer os.RemoveAll(profile)
	cmd := exec.Command(chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-first-run", "--user-data-dir="+profile, r.l.site)
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	defer func() { cmd.Process.Kill(); cmd.Wait() }()

	var d net.Conn
	select {
	case d = <-r.device:
	case s := <-said:
		t.Fatal(s)
	case <-time.After(60 * time.Second):
		t.Fatal("the browser did not come")
	}
	defer d.Close()
	d.SetDeadline(time.Now().Add(60 * time.Second))
	must(t, d, deviceLine())
	d.Write([]byte(version))
	must(t, d, version)
	d.Write([]byte{1, 1})
	must(t, d, "\x01")
	d.Write([]byte{0, 0, 0, 0})
	must(t, d, "\x01")
	d.Write(serverInit(100, 50))
	got := make(chan byte, 1000)
	format := make(chan []byte, 1)
	go func() { // what the device gets: whole messages, nothing but the three kinds
		defer close(got)
		for {
			k := make([]byte, 20)
			if _, err := io.ReadFull(d, k[:1]); err != nil {
				return
			}
			switch k[0] {
			case 0:
				io.ReadFull(d, k[1:])
				format <- k
			case 2:
				io.ReadFull(d, k[1:4])
				io.CopyN(io.Discard, d, 4*int64(binary.BigEndian.Uint16(k[2:])))
			case 3:
				io.CopyN(io.Discard, d, 9)
			default:
				got <- k[0]
				return
			}
			got <- k[0]
		}
	}()
	wait := func(kind byte) {
		t.Helper()
		for k := range got {
			if k == kind {
				return
			}
			if k != 0 && k != 2 {
				t.Fatal("the device got", k)
			}
		}
		t.Fatal("the browser left")
	}
	wait(3)
	pf := <-format // the picture as noVNC wants it
	pixel := func(red, blue uint32) []byte {
		out := make([]byte, 4)
		binary.LittleEndian.PutUint32(out, red<<pf[14]|blue<<pf[16])
		return out
	}
	word := "support-covered-v1 part"
	d.Write(append(be([]byte{3, 0, 0, 0}, uint32(len(word))), word...))
	half := func(x uint16, colour []byte) []byte {
		out := be(x, uint16(0), uint16(50), uint16(50), int32(0))
		for range 50 * 50 {
			out = append(out, colour...)
		}
		return out
	}
	d.Write(append(append(be([]byte{0, 0}, uint16(2)), half(0, pixel(255, 0))...), half(50, pixel(0, 255))...))
	select {
	case <-seen:
	case s := <-said:
		t.Fatal(s)
	case <-time.After(20 * time.Second):
		t.Fatal("the picture was not seen")
	}
	wait(3) // it asks for the next
	time.Sleep(300 * time.Millisecond)
	for len(got) > 0 {
		if k, ok := <-got; ok && k > 3 {
			t.Fatal("a click or a key arrived:", k)
		}
	}
	r.stop("ended_person")
	d.Close()
	select {
	case s := <-said:
		if s != "part 255,0,0/0,0,255 ended_person" {
			t.Fatal(s)
		}
	case <-time.After(20 * time.Second):
		t.Fatal("the end was not told")
	}
}

// toERP sends the relay's questions to the made-up ERP, whatever the site is called.
type toERP struct{ host string }

func (h toERP) RoundTrip(r *http.Request) (*http.Response, error) {
	r.URL.Host = h.host
	return http.DefaultTransport.RoundTrip(r)
}
