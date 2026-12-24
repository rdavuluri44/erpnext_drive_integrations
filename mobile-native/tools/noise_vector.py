"""Makes the fixed-key handshake vector of HybridTest.theHandshakeMatchesAnIndependentNoiseLibraryWithFixedKeys.

Kept as data so the vector can be made again by anyone (owner's K11 review, 17 Dec 2026): an independent Noise library
runs Noise_KNpsk0_P256_AESGCM_SHA256 with its own handshake and cipher state; only the P-256 curve is plugged in here
(the library ships 25519 and 448 only). Not run by checkAll or CI.

Pinned versions (the ones the vector was made with):
    noiseprotocol==0.3.1   (github.com/plizonczyk/noiseprotocol, MIT)
    cryptography==51.0.1

Run in a throw-away virtual environment, never in the project's own:
    python -m venv noisevenv
    noisevenv/Scripts/python -m pip install noiseprotocol==0.3.1 cryptography==51.0.1   (bin/python on Linux)
    noisevenv/Scripts/python -I mobile-native/tools/noise_vector.py

The adapter's choices, the same as the phone's (CTAP 2.2 section 11.5): P-256 points are sent uncompressed (65 bytes,
04 | x | y), the ECDH output is the 32-byte x coordinate, the prologue is the one byte 0x01, the psk is at position 0.
The keys count up (hex): the computer's static key 01..20, its ephemeral 21..40, the phone's ephemeral 41..60, psk 61..80.
"""
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from noise.backends.default.backend import DefaultNoiseBackend
from noise.connection import Keypair, NoiseConnection
from noise.functions.dh import DH
from noise.functions.keypair import KeyPair

UNCOMPRESSED = serialization.PublicFormat.UncompressedPoint
X962 = serialization.Encoding.X962


class KeyPairP256(KeyPair):
    @classmethod
    def from_private_bytes(cls, private_bytes):
        private = ec.derive_private_key(int.from_bytes(private_bytes, 'big'), ec.SECP256R1())
        public = private.public_key()
        return cls(private, public, public.public_bytes(X962, UNCOMPRESSED))

    @classmethod
    def from_public_bytes(cls, public_bytes):
        public = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public_bytes)
        return cls(public=public, public_bytes=public.public_bytes(X962, UNCOMPRESSED))


class P256(DH):
    klass = KeyPairP256
    dhlen = 65  # the library reads a public key of dhlen bytes from a message: an uncompressed point

    def generate_keypair(self):
        raise RuntimeError('fixed keys only')

    def dh(self, private_key, public_key):
        return private_key.exchange(ec.ECDH(), public_key)  # the x coordinate, 32 bytes


class Backend(DefaultNoiseBackend):
    def __init__(self):
        super().__init__()
        self.diffie_hellmans['P256'] = P256
        self.keypairs['P256'] = KeyPairP256


NAME = b'Noise_KNpsk0_P256_AESGCM_SHA256'
COMPUTER_STATIC = bytes(range(1, 33))
COMPUTER_EPHEMERAL = bytes(range(33, 65))
PHONE_EPHEMERAL = bytes(range(65, 97))
PSK = bytes(range(97, 129))


def connection(computer):
    c = NoiseConnection.from_name(NAME, backend=Backend())
    c.set_psks(psk=PSK)
    c.set_prologue(b'\x01')
    if computer:
        c.set_as_initiator()
        c.set_keypair_from_private_bytes(Keypair.STATIC, COMPUTER_STATIC)
        c.set_keypair_from_private_bytes(Keypair.EPHEMERAL, COMPUTER_EPHEMERAL)
    else:
        c.set_as_responder()
        c.set_keypair_from_public_bytes(Keypair.REMOTE_STATIC, KeyPairP256.from_private_bytes(COMPUTER_STATIC).public_bytes)
        c.set_keypair_from_private_bytes(Keypair.EPHEMERAL, PHONE_EPHEMERAL)
    c.start_handshake()
    return c


def main():
    computer, phone = connection(True), connection(False)
    first = computer.write_message(b'')
    phone.read_message(first)
    second = phone.write_message(b'')
    computer.read_message(second)
    assert computer.handshake_finished and phone.handshake_finished
    to_phone = computer.noise_protocol.cipher_state_encrypt.k
    to_computer = computer.noise_protocol.cipher_state_decrypt.k
    assert phone.noise_protocol.cipher_state_decrypt.k == to_phone and phone.noise_protocol.cipher_state_encrypt.k == to_computer
    for name, value in (
        ('COMPUTER_STATIC_PUBLIC', KeyPairP256.from_private_bytes(COMPUTER_STATIC).public_bytes),
        ('PHONE_EPHEMERAL_PUBLIC', KeyPairP256.from_private_bytes(PHONE_EPHEMERAL).public_bytes),
        ('MESSAGE1', bytes(first)), ('MESSAGE2', bytes(second)),
        ('KEY_COMPUTER_TO_PHONE', to_phone), ('KEY_PHONE_TO_COMPUTER', to_computer),
    ):
        print(name, value.hex())


if __name__ == '__main__':
    main()
