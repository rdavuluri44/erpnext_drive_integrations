// An https server on this PC for the end-to-end test, with a certificate of its own, made new at each start:
//
//	testserver FOLDER CERTIFICATE-FILE PORT
//
// Never part of a release. Written with AI assistance (Claude).
package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"log"
	"math/big"
	"net/http"
	"os"
	"time"
)

func main() {
	signer, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		log.Fatal(err)
	}
	t := &x509.Certificate{SerialNumber: big.NewInt(time.Now().UnixNano()), Subject: pkix.Name{CommonName: "wc-update test"},
		NotBefore: time.Now().Add(-time.Hour), NotAfter: time.Now().Add(6 * time.Hour), DNSNames: []string{"localhost"},
		KeyUsage: x509.KeyUsageDigitalSignature | x509.KeyUsageCertSign, IsCA: true, BasicConstraintsValid: true,
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth}}
	raw, err := x509.CreateCertificate(rand.Reader, t, t, signer.Public(), signer)
	if err != nil {
		log.Fatal(err)
	}
	if err := os.WriteFile(os.Args[2], raw, 0o600); err != nil {
		log.Fatal(err)
	}
	s := http.Server{Addr: "127.0.0.1:" + os.Args[3], Handler: http.FileServer(http.Dir(os.Args[1])),
		TLSConfig: &tls.Config{Certificates: []tls.Certificate{{Certificate: [][]byte{raw}, PrivateKey: signer}}}}
	log.Fatal(s.ListenAndServeTLS("", ""))
}
