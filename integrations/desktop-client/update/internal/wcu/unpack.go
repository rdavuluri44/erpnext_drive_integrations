package wcu

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

const (
	filesMax    = 5000
	unpackedMax = 2 << 30
	manifest    = "files.json" // written last into a version's folder: without it the version does not count
)

var reservedRE = regexp.MustCompile(`(?i)^(con|prn|aux|nul|conin\$|conout\$|clock\$|com[0-9¹²³]|lpt[0-9¹²³])(\..*)?$`)

func reserved(name string) bool { return reservedRE.MatchString(name) }

// safeName: a plain relative path that means the same file to Windows as it does to us.
func safeName(name string) bool {
	if name == "" || len(name) > 200 || !fs.ValidPath(name) || strings.ContainsAny(name, "\\:*?\"<>|") {
		return false
	}
	for _, part := range strings.Split(name, "/") {
		if strings.TrimRight(part, " .") != part || strings.HasPrefix(part, " ") || reserved(part) || part == "" {
			return false
		}
	}
	for _, r := range name {
		if r < ' ' || r > '~' { // our own files have plain names; nothing here can be mistaken for something else
			return false
		}
	}
	return true
}

type fileInfo struct {
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

type contents struct {
	Version string              `json:"version"`
	Package string              `json:"package"` // the SHA-256 of the signed package it was unpacked from
	Files   map[string]fileInfo `json:"files"`
}

// CheckZip refuses an archive with anything in it that is not an ordinary file with a safe name.
func CheckZip(r io.ReaderAt, size int64) (*zip.Reader, uint64, error) {
	z, err := zip.NewReader(r, size)
	if err != nil {
		return nil, 0, Error("package_damaged")
	}
	seen, total := map[string]bool{}, uint64(0)
	for _, f := range z.File {
		low := strings.ToLower(f.Name)
		if !safeName(f.Name) || !f.Mode().IsRegular() || f.Flags&1 != 0 || seen[low] || low == manifest {
			return nil, 0, Error("package_unsafe")
		}
		seen[low] = true
		if f.UncompressedSize64 > unpackedMax || len(seen) > filesMax {
			return nil, 0, Error("package_unsafe")
		}
		if total += f.UncompressedSize64; total > unpackedMax {
			return nil, 0, Error("package_unsafe")
		}
	}
	for low := range seen { // a file whose name is another file's folder
		for dir := low; ; {
			i := strings.LastIndexByte(dir, '/')
			if i < 0 {
				break
			}
			if dir = dir[:i]; seen[dir] {
				return nil, 0, Error("package_unsafe")
			}
		}
	}
	for _, need := range []string{"wc.exe", "update.exe", "config.json"} {
		if !seen[need] {
			return nil, 0, Error("package_incomplete")
		}
	}
	return z, total, nil
}

// unpack writes a checked archive into dir, which must not exist, every file flushed to the disk, the manifest last.
func (s *Store) unpack(z *zip.Reader, version, sum, dir string) error {
	if err := os.Mkdir(dir, 0o700); err != nil {
		return disk(err)
	}
	c := contents{Version: version, Package: sum, Files: map[string]fileInfo{}}
	for _, f := range z.File {
		s.step("unpack a file")
		path := filepath.Join(dir, filepath.FromSlash(f.Name))
		if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
			return disk(err)
		}
		in, err := f.Open()
		if err != nil {
			return Error("package_damaged")
		}
		out, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
		if err != nil {
			in.Close()
			return disk(err)
		}
		h := sha256.New()
		n, err := io.Copy(io.MultiWriter(out, h), io.LimitReader(in, int64(f.UncompressedSize64)+1))
		in.Close()
		late := errors.Join(out.Sync(), out.Close())
		if err != nil {
			return diskOr(err, "package_damaged")
		}
		if late != nil {
			return disk(late)
		}
		if n != int64(f.UncompressedSize64) {
			return Error("package_damaged")
		}
		c.Files[f.Name] = fileInfo{n, hex.EncodeToString(h.Sum(nil))}
	}
	data, err := json.Marshal(c)
	if err != nil {
		return err
	}
	return s.write(filepath.Join(dir, manifest), data)
}

// from tells whether a version's folder is whole and came out of the package with this SHA-256 (from a signed list).
func (s *Store) from(version, sum string) bool {
	c, err := s.contents(version)
	return err == nil && s.usable(version) && sum != "" && c.Package == sum
}

func (s *Store) contents(version string) (contents, error) {
	wait := heldTries
	return s.contentsIn(version, &wait)
}

func (s *Store) contentsIn(version string, wait *tries) (c contents, err error) {
	data, err := wait.read(filepath.Join(s.version(version), manifest), "version_incomplete")
	if err == nil && (json.Unmarshal(data, &c) != nil || c.Version != version || len(c.Files) == 0) {
		err = Error("version_incomplete")
	}
	return c, err
}

// verify reads every file of a version again and compares it with its manifest, and the manifest's package with the
// one that the approved list names. That finds a damaged folder, and one from another package. It does not stop a program
// that runs as the same Windows user: that one can write the files and the manifest alike, and this program too.
func (s *Store) verify(version, sum string) error {
	dir := s.version(version)
	wait := heldTries
	c, err := s.contentsIn(version, &wait)
	if err != nil {
		return err
	}
	if sum == "" || c.Package != sum {
		return Error("version_unsigned")
	}
	for name, want := range c.Files {
		if !safeName(name) {
			return Error("version_damaged")
		}
		n, sum, err := wait.sumOf(filepath.Join(dir, filepath.FromSlash(name)))
		if err != nil {
			return heldOr(err, "version_damaged")
		}
		if n != want.Size || sum != want.SHA256 {
			return Error("version_damaged")
		}
	}
	return nil
}

func (n *tries) sumOf(path string) (int64, string, error) {
	f, err := n.open(path)
	if err != nil {
		return 0, "", err
	}
	defer f.Close()
	h := sha256.New()
	size, err := io.Copy(h, f)
	return size, hex.EncodeToString(h.Sum(nil)), err
}
