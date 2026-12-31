package wcu

import (
	"context"
	"errors"
	"io"
	"io/fs"
	"net"
	"net/url"
	"os"
	"time"

	"golang.org/x/sys/windows"
)

// The agreed texts (owner, 24 and 31 December 2026), and the only place for them: a text that is not here goes to the
// owner first. The app and its page "too old" show some of them too; TestTheTextsAreTheSameEverywhere compares them.
// Which check said no is in the log and never on a screen.
const (
	TextFailed      = "It did not work. Nothing was changed."
	TextNotStart    = "The program could not start. Restart the PC. If it happens again, ask your administrator."
	TextDiskFull    = "The disk is full. Nothing was changed."
	TextFreeSpace   = "The disk is full. Free some space."
	TextNoNetwork   = "No connection. Nothing was changed."
	TextDamaged     = "The file is damaged. Nothing was changed."
	TextStillOpen   = "The program is still open. Restart the PC."
	TextUpdateRuns  = "An update is running. Try again in a minute."
	TextWindows     = "This Windows is too old."
	TextEarlierBack = "The update did not work. The earlier version is back."
)

// The ends of "update.exe check" and "update.exe apply": 0 is good, 1 is no without a cause that we know. The causes start
// at 10, because a Go program that crashes ends with 2. The app's core.js has the same numbers.
const exitOther = 1
const (
	exitDiskFull = iota + 10
	exitNoNetwork
	exitDamaged
	exitStillOpen
	exitUpdateRuns
)

type cause struct {
	exit int
	text string // at an update or a setup, before anything was changed
}

// causes has the codes that name a cause for certain. Every other code keeps the general sentence.
var causes = map[Error]cause{
	"disk_full":       {exitDiskFull, TextDiskFull},
	"network":         {exitNoNetwork, TextNoNetwork},
	"still_running":   {exitStillOpen, TextStillOpen},
	"file_in_use":     {exitStillOpen, TextStillOpen},
	"busy":            {exitUpdateRuns, TextUpdateRuns},
	"windows_too_old": {exitOther, TextWindows},
	"version_failed":  {exitOther, TextEarlierBack},
}

func init() {
	// A signature, a checksum or a size that does not fit, or an archive that ends too early.
	for _, c := range []Error{"list_damaged", "approval_unknown", "approval_other", "approval_damaged", "chain_broken", "package_size",
		"package_checksum", "package_damaged", "package_incomplete", "version_incomplete", "version_damaged"} {
		causes[c] = cause{exitDamaged, TextDamaged}
	}
}

// changed is a failure after something was changed: no text for it may say that nothing was.
type changed struct{ error }

func (c changed) Unwrap() error { return c.error }

// UpdateText is for an update or a setup that failed.
func UpdateText(err error) string {
	var c changed
	if errors.As(err, &c) {
		return StartText(err)
	}
	if text := KnownText(err); text != "" {
		return text
	}
	return TextFailed
}

// KnownText is "" when the cause is not known.
func KnownText(err error) string { return causes[Error(Code(err))].text }

// StartText is for a program that does not start.
func StartText(err error) string {
	switch Code(err) {
	case "disk_full":
		return TextFreeSpace
	case "busy":
		return TextUpdateRuns
	}
	return TextNotStart
}

// ExitCode tells the app the cause.
func ExitCode(err error) int {
	if err == nil {
		return 0
	}
	if c, ok := causes[Error(Code(err))]; ok {
		return c.exit
	}
	return exitOther
}

// disk is the code of a failure on the disk, by what Windows says.
func disk(err error) error {
	switch {
	case errors.Is(err, windows.ERROR_DISK_FULL), errors.Is(err, windows.ERROR_HANDLE_DISK_FULL):
		return Error("disk_full")
	case errors.Is(err, windows.ERROR_SHARING_VIOLATION):
		return Error("file_in_use")
	}
	return Error("disk")
}

// isHeld: another program holds the file. For a virus scanner Windows also says "access denied".
func isHeld(err error) bool {
	return errors.Is(err, windows.ERROR_ACCESS_DENIED) || errors.Is(err, windows.ERROR_SHARING_VIOLATION) || errors.Is(err, windows.ERROR_LOCK_VIOLATION)
}

// heldOr: a file could not be opened or read. When it is not held, it is what other says: damaged, or not there.
func heldOr(err error, other Error) error {
	if isHeld(err) {
		return Error("file_in_use")
	}
	return other
}

// tries is how often a piece of work may still wait a tenth of a second for a held file, all its files together.
type tries int

const heldTries tries = 20

// open waits for a held file only. What is damaged does not get better, so nothing is read a second time.
func (n *tries) open(path string) (*os.File, error) {
	for {
		f, err := os.Open(path)
		if err == nil || !isHeld(err) || *n <= 0 {
			return f, err
		}
		*n--
		time.Sleep(100 * time.Millisecond)
	}
}

func (n *tries) read(path string, other Error) ([]byte, error) {
	f, err := n.open(path)
	if err != nil {
		return nil, heldOr(err, other)
	}
	defer f.Close()
	data, err := io.ReadAll(f)
	if err != nil {
		return nil, heldOr(err, other)
	}
	return data, nil
}

func read(path string, other Error) ([]byte, error) {
	n := heldTries
	return n.read(path, other)
}

// diskOr: a copy failed. Was it the disk, or what was read?
func diskOr(err error, other Error) error {
	var file *fs.PathError
	if errors.As(err, &file) {
		return disk(err)
	}
	return other
}

// unreachable is "network" only when there was no connection or it broke off. A server that was reached, with a
// certificate or an answer that is not right, is "server_wrong".
func unreachable(err error) error {
	var op *net.OpError
	var name *net.DNSError
	var whole *url.Error
	switch {
	case errors.As(err, &op) && op.Op != "remote error" && op.Op != "local error", errors.As(err, &name),
		errors.As(err, &whole) && whole.Timeout(), errors.Is(err, context.Canceled), errors.Is(err, context.DeadlineExceeded), errors.Is(err, io.ErrUnexpectedEOF), errors.Is(err, io.EOF):
		return Error("network")
	}
	return Error("server_wrong")
}
