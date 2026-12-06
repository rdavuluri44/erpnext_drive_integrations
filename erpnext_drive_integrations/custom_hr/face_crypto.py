"""The face download, sealed to one field attendance phone's attested key (P135). No Frappe here.

The phone's key is made in its hardware keystore and never leaves it; the server learns its public half from the
attestation certificate chain (`face_phone.register`). The face numbers are encrypted with a fresh random key for
every answer, and that key is sealed to the phone's public key, so only that phone can read the answer:

* **RSA key** (2048 bits or more) -> `RSA-OAEP-256+A256GCM`: the 32-byte content key is wrapped with RSA-OAEP,
  SHA-256 as the OAEP digest and MGF1 with SHA-1. MGF1-SHA-1 is what Android's keystore supports on every
  version (a choice of MGF1 digest came only with Android 15); it does not weaken OAEP.
* **EC key on P-256** -> `ECDH-ES-P256+HKDF-SHA256+A256GCM`: an ephemeral P-256 key pair per answer; the shared
  secret of ECDH (the 32-byte x-coordinate) goes through HKDF-SHA256 with an empty salt and the info
  `custom_hr face download v1` to the 32-byte content key. The ephemeral public key is sent as X.509
  SubjectPublicKeyInfo (DER).

The content is AES-256-GCM with a random 12-byte nonce and the additional data `aad` (sent in the clear, the app
passes the exact bytes back to the decryption). `ciphertext` is the encrypted bytes followed by the 16-byte tag, as
Java's `Cipher.getInstance("AES/GCM/NoPadding")` gives and expects. Every binary value is standard Base64 with padding.
API.md gives the same format for the app.
"""
import base64
import os

FORMAT = 'custom_hr.face-download.v1'
RSA_ALG = 'RSA-OAEP-256+A256GCM'
EC_ALG = 'ECDH-ES-P256+HKDF-SHA256+A256GCM'
HKDF_INFO = b'custom_hr face download v1'
MINIMUM_RSA_BITS = 2048


class KeyUnsupported(ValueError):
    pass


def b64(data):
    return base64.b64encode(data).decode('ascii')


def unb64(text):
    return base64.b64decode(text, validate=True)


def load_public_key(der):
    """The phone's public key (SubjectPublicKeyInfo DER) if it is one we can seal to, else KeyUnsupported."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    try:
        key = serialization.load_der_public_key(bytes(der))
    except (ValueError, TypeError):
        raise KeyUnsupported('The phone key cannot be read.')
    if isinstance(key, rsa.RSAPublicKey):
        if key.key_size < MINIMUM_RSA_BITS:
            raise KeyUnsupported('The phone key is too short.')
        return key
    if isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1):
        return key
    raise KeyUnsupported('The phone key must be RSA (2048 bits or more) or EC on P-256.')


def key_kind(der):
    from cryptography.hazmat.primitives.asymmetric import rsa
    return 'RSA' if isinstance(load_public_key(der), rsa.RSAPublicKey) else 'EC'


def _hkdf(secret):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=HKDF_INFO).derive(secret)


def _oaep():
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA1()), algorithm=hashes.SHA256(), label=None)


def seal(plaintext, public_key_der, aad):
    """The envelope (a dict, JSON-ready) that only the holder of the private key can open."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = load_public_key(public_key_der)
    nonce = os.urandom(12)
    envelope = {'format': FORMAT, 'nonce': None, 'aad': b64(aad)}
    if isinstance(key, rsa.RSAPublicKey):
        content_key = AESGCM.generate_key(bit_length=256)
        envelope.update(alg=RSA_ALG, wrapped_key=b64(key.encrypt(content_key, _oaep())))
    else:
        ephemeral = ec.generate_private_key(ec.SECP256R1())
        content_key = _hkdf(ephemeral.exchange(ec.ECDH(), key))
        envelope.update(alg=EC_ALG, ephemeral_public_key=b64(ephemeral.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)))
    envelope['nonce'] = b64(nonce)
    envelope['ciphertext'] = b64(AESGCM(content_key).encrypt(nonce, bytes(plaintext), bytes(aad)))
    return envelope


def open_sealed(envelope, private_key):
    """The phone's side, for the tests and as the reference for the app: the plaintext of an envelope."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if envelope.get('format') != FORMAT:
        raise ValueError('unknown format')
    if envelope['alg'] == RSA_ALG:
        content_key = private_key.decrypt(unb64(envelope['wrapped_key']), _oaep())
    elif envelope['alg'] == EC_ALG:
        ephemeral = serialization.load_der_public_key(unb64(envelope['ephemeral_public_key']))
        content_key = _hkdf(private_key.exchange(ec.ECDH(), ephemeral))
    else:
        raise ValueError('unknown algorithm')
    return AESGCM(content_key).decrypt(unb64(envelope['nonce']), unb64(envelope['ciphertext']), unb64(envelope['aad']))


# What the attested key may be used for (KeyMint AuthorizationList tags and values): the face download is sealed to
# it, so it must be able to open it inside the phone's hardware. attestation.verify does not check key purposes.
TAG_PURPOSE, TAG_DIGEST, TAG_PADDING = 1, 5, 6
PURPOSE_DECRYPT, PURPOSE_AGREE_KEY = 1, 6
PADDING_RSA_OAEP, DIGEST_SHA_2_256 = 2, 4


def key_can_receive(leaf_der):
    """(True, None) when the attested key (the chain's first certificate) may open a face download, by the purposes,
    paddings and digests its hardware enforces: an RSA key DECRYPT with OAEP and SHA-256, an EC key AGREE_KEY.
    Otherwise (False, why). Read with the attestation module's own DER reader."""
    from cryptography import x509
    from erpnext_drive_integrations.custom_hr import attestation
    try:
        cert = x509.load_der_x509_certificate(bytes(leaf_der))
        raw = cert.extensions.get_extension_for_oid(attestation.KEY_DESCRIPTION_OID).value.value
        hardware = attestation._key_description(raw)['hardware']

        def numbers(tag):
            element = hardware.get(tag)
            if element is None:
                return set()
            attestation._expect(element, 0, 17, True)  # SET OF INTEGER
            return {attestation._universal(raw, item, 2) for item in attestation._children(raw, element[3], element[4])}
        from cryptography.hazmat.primitives.asymmetric import rsa
        is_rsa = isinstance(cert.public_key(), rsa.RSAPublicKey)
        purposes = numbers(TAG_PURPOSE)
        if is_rsa:
            if PURPOSE_DECRYPT not in purposes:
                return False, 'the RSA key is not made to decrypt'
            if PADDING_RSA_OAEP not in numbers(TAG_PADDING) or DIGEST_SHA_2_256 not in numbers(TAG_DIGEST):
                return False, 'the RSA key does not allow OAEP with SHA-256'
            return True, None
        if PURPOSE_AGREE_KEY not in purposes:
            return False, 'the EC key is not made for key agreement'
        return True, None
    except Exception:  # anything unreadable is not a key we seal faces to
        return False, 'the key description cannot be read'


def pack_template(template):
    """A face template as Base64 of 512 little-endian float32 numbers (2,048 bytes), as the phone keeps it."""
    import struct
    values = [float(x) for x in template]
    return b64(struct.pack(f'<{len(values)}f', *values))


def unpack_template(text):
    import struct
    raw = unb64(text)
    if len(raw) % 4:
        raise ValueError('not float32')
    return list(struct.unpack(f'<{len(raw) // 4}f', raw))
