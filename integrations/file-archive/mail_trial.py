#!/usr/bin/env python3
"""Trial (P397): what becomes of an old mail when its attachment is taken out. No mail server: generated mails and the
`openssl` program only.

    mail_trial.py

Three ways are looked at: a note in the attachment's place, filler of the same length in its place (the mail server finds
the parts of a stored mail by their position), and the untouched mail put away as a whole and brought back. For each: is
the text still readable, does the sender's signature on the whole mail (DKIM, RFC 6376: the hash of the body) still hold,
does a signed mail (S/MIME) still verify. It fails when something the guide says about this trial
(docs/guides/file-archive.md) is not so.

Written with AI assistance (Claude Code).
"""
import base64
import email
import email.policy
import hashlib
import os
import pathlib
import re
import subprocess
import tempfile

WORDS = 'The plan is attached. We meet on Monday.'
FILE = bytes(range(256)) * 1200         # 300 KB, an attachment as large mails have them


def built():
    mail = email.message.EmailMessage(policy=email.policy.SMTP)
    mail['From'], mail['To'], mail['Subject'] = 'vendor@example.net', 'ravi@example.com', 'Plan'
    mail['Message-ID'], mail['Date'] = '<plan-1@example.net>', 'Mon, 08 Jan 2024 10:00:00 +0000'
    mail.set_content(WORDS)
    mail.add_alternative(f'<p>{WORDS}</p>', subtype='html')
    mail.add_attachment(FILE, maintype='application', subtype='pdf', filename='Plan.pdf')
    return mail.as_bytes()


def signed(raw, work):
    """The same mail with an S/MIME signature of a certificate made here."""
    def ssl(*arguments):
        subprocess.run(['openssl', *arguments], cwd=work, check=True, capture_output=True, env=QUIET)
    (work / 'inner').write_bytes(raw)
    ssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', 'key', '-out', 'cert', '-days', '2', '-subj', '/CN=trial')
    ssl('cms', '-sign', '-binary', '-in', 'inner', '-signer', 'cert', '-inkey', 'key', '-out', 'signed')
    return (work / 'signed').read_bytes()


def verifies(raw, work):
    (work / 'try').write_bytes(raw)
    return subprocess.run(['openssl', 'cms', '-verify', '-binary', '-in', 'try', '-CAfile', 'cert', '-purpose', 'any',
                           '-out', os.devnull], cwd=work, capture_output=True, env=QUIET).returncode == 0


QUIET = {**os.environ, 'MSYS2_ARG_CONV_EXCL': '*', 'MSYS_NO_PATHCONV': '1'}


def body_hash(raw):
    """DKIM's `bh`, simple form: the SHA-256 of the body as it was sent."""
    body = raw.split(b'\r\n\r\n', 1)[1]
    return hashlib.sha256(re.sub(rb'(\r\n)*\Z', b'\r\n', body)).digest()


def file_part(raw):
    """(start, end) of the attachment's encoded bytes."""
    coded = base64.encodebytes(FILE).replace(b'\n', b'\r\n')
    start = raw.index(coded[:200])
    end = raw.index(b'--', start)
    return start, end


def text_of(raw):
    return email.message_from_bytes(raw, policy=email.policy.default).get_body(('plain',)).get_content().strip()


def attachment_of(raw):
    for part in email.message_from_bytes(raw, policy=email.policy.default).walk():
        if part.get_filename() == 'Plan.pdf':
            return part.get_content()
    return None


def main():
    wrong = []

    def say(what, found, wanted):
        print(f"{'  ok ' if found == wanted else 'WRONG'} {what}: {found}")
        if found != wanted:
            wrong.append(what)

    with tempfile.TemporaryDirectory(prefix='mail-trial-') as folder:
        work = pathlib.Path(folder)
        raw = built()
        smime = signed(raw, work)
        say('before: the signed mail verifies', verifies(smime, work), True)
        for name, mail in (('plain', raw), ('signed', smime)):
            start, end = file_part(mail)
            note = mail[:start] + base64.b64encode(b'In the archive') + b'\r\n' + mail[end:]
            filler = mail[:start] + re.sub(rb'[^\r\n]', b'A', mail[start:end]) + mail[end:]
            for way, changed in (('a note in its place', note), ('filler of the same length', filler)):
                print(f'--- {name} mail, {way}: {len(mail)} -> {len(changed)} bytes')
                if name == 'plain':
                    say('the text is readable', text_of(changed) == WORDS, True)
                say("the sender's DKIM signature still holds", body_hash(changed) == body_hash(mail), False)
                if name == 'signed':
                    say('the signature still verifies', verifies(changed, work), False)
                say('it is the same mail to a store that names it by its content',
                    hashlib.sha256(changed).digest() == hashlib.sha256(mail).digest(), False)
            if name == 'plain':
                say('filler opens as a file, silently with other bytes',
                    attachment_of(filler) not in (None, FILE) and len(attachment_of(filler)) == len(FILE), True)
            back = note[:start] + mail[start:end] + note[start + len(note) - len(mail) + end - start:]
            say('the whole untouched mail, kept and brought back, is the same byte for byte', back == mail, True)
            say('and its signatures hold', body_hash(back) == body_hash(mail) and (name == 'plain' or verifies(back, work)), True)
    if wrong:
        raise SystemExit(f'{len(wrong)} findings are not as the guide says: {wrong}')


if __name__ == '__main__':
    main()
