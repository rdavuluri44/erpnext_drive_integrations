package wcu

import (
	"context"
	"crypto/sha256"
	"crypto/tls"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"time"

	"golang.org/x/sys/windows"
)

// Fetcher downloads over https from the host of the update address only.
type Fetcher struct {
	TLS   *tls.Config   // tests only
	Stall time.Duration // no byte for this long ends a download; what came stays for the next try
}

func (f Fetcher) get(ctx context.Context, address string, from int64) (*http.Response, error) {
	first, err := url.Parse(address)
	if err != nil || first.Scheme != "https" {
		return nil, Error("not_https")
	}
	conf := f.TLS.Clone()
	if conf == nil {
		conf = &tls.Config{}
	}
	conf.MinVersion = tls.VersionTLS12
	client := http.Client{
		Transport: &http.Transport{TLSClientConfig: conf, TLSHandshakeTimeout: 20 * time.Second, DisableCompression: true,
			ResponseHeaderTimeout: 30 * time.Second, DisableKeepAlives: true, ForceAttemptHTTP2: true},
		CheckRedirect: func(r *http.Request, via []*http.Request) error {
			if r.URL.Scheme != "https" || r.URL.Host != first.Host || len(via) > 3 {
				return Error("redirect")
			}
			return nil
		},
	}
	r, err := http.NewRequestWithContext(ctx, http.MethodGet, address, nil)
	if err != nil {
		return nil, Error("network")
	}
	r.Header.Set("User-Agent", "wc-update")
	r.Header.Set("Cache-Control", "no-cache")
	if from > 0 {
		r.Header.Set("Range", fmt.Sprintf("bytes=%d-", from))
	}
	resp, err := client.Do(r)
	var code Error
	if errors.As(err, &code) {
		return nil, code
	}
	if err != nil {
		return nil, unreachable(err)
	}
	return resp, nil
}

// List gets the update list as it was published, unchecked.
func (f Fetcher) List(ctx context.Context, address string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, time.Minute)
	defer cancel()
	resp, err := f.get(ctx, address, 0)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, Error("list_missing")
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, listMax+1))
	if err != nil {
		return nil, unreachable(err)
	}
	return data, nil
}

// Package downloads into dir and gives the file back open, with its size and SHA-256 checked. Nobody can write to the
// file while it is open, so what is unpacked is what was checked. A download that was cut off goes on where it stopped.
func (f Fetcher) Package(ctx context.Context, listAddress string, p Package, dir string) (*os.File, error) {
	base, err := url.Parse(listAddress)
	if err != nil {
		return nil, Error("not_https")
	}
	path := filepath.Join(dir, p.SHA256+".part")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, disk(err)
	}
	if file, err := openChecked(path, p); err == nil {
		return file, nil
	}
	out, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return nil, disk(err)
	}
	defer out.Close()
	have, err := out.Seek(0, io.SeekEnd)
	if err != nil {
		return nil, disk(err)
	}
	if have >= p.Size { // whole but wrong: from the start again
		have = 0
	}
	stall := f.Stall
	if stall == 0 {
		stall = time.Minute
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	timer := time.AfterFunc(stall, cancel)
	defer timer.Stop()
	resp, err := f.get(ctx, base.ResolveReference(&url.URL{Path: p.Name}).String(), have)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	switch {
	case resp.StatusCode == http.StatusPartialContent && have > 0 &&
		resp.Header.Get("Content-Range") == fmt.Sprintf("bytes %d-%d/%d", have, p.Size-1, p.Size):
	case resp.StatusCode == http.StatusOK:
		have = 0
	case have > 0:
		os.Truncate(path, 0) // the server cannot go on from here: the next try starts again
		return nil, Error("package_missing")
	default:
		return nil, Error("package_missing")
	}
	if err := out.Truncate(have); err != nil {
		return nil, disk(err)
	}
	if _, err := out.Seek(have, io.SeekStart); err != nil {
		return nil, disk(err)
	}
	buf := make([]byte, 256<<10)
	for {
		n, err := resp.Body.Read(buf)
		timer.Reset(stall)
		if have += int64(n); have > p.Size {
			out.Truncate(0)
			return nil, Error("package_size")
		}
		if _, werr := out.Write(buf[:n]); werr != nil {
			return nil, disk(werr)
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			return nil, unreachable(err)
		}
	}
	if have < p.Size && resp.ContentLength >= 0 { // all that the server has: the file there is too short
		return nil, Error("package_size")
	}
	if have < p.Size {
		return nil, Error("server_wrong")
	}
	if err := errors.Join(out.Sync(), out.Close()); err != nil {
		return nil, disk(err)
	}
	file, err := openChecked(path, p)
	if err != nil {
		os.Remove(path)
	}
	return file, err
}

// openAlone opens a file that nobody may change or delete until it is closed.
func openAlone(path string) (*os.File, error) {
	name, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return nil, err
	}
	var h windows.Handle
	err = retry(func() (err error) {
		h, err = windows.CreateFile(name, windows.GENERIC_READ, windows.FILE_SHARE_READ, nil, windows.OPEN_EXISTING,
			windows.FILE_ATTRIBUTE_NORMAL|windows.FILE_FLAG_SEQUENTIAL_SCAN, 0)
		return err
	})
	if err != nil {
		return nil, err
	}
	return os.NewFile(uintptr(h), path), nil
}

func openChecked(path string, p Package) (*os.File, error) {
	if s, err := os.Stat(path); err != nil {
		return nil, disk(err)
	} else if s.Size() != p.Size {
		return nil, Error("package_size")
	}
	file, err := openAlone(path)
	if err != nil {
		return nil, disk(err)
	}
	if err := sameSum(file, p); err != nil {
		file.Close()
		return nil, err
	}
	return file, nil
}

func sameSum(r io.Reader, p Package) error {
	h := sha256.New()
	n, err := io.Copy(h, r)
	if err != nil {
		return diskOr(err, "package_checksum")
	}
	if n != p.Size || hex.EncodeToString(h.Sum(nil)) != p.SHA256 {
		return Error("package_checksum")
	}
	return nil
}
