"""P198, register WEBMAIL-9: "Reply all" names nobody twice and never the person who writes. Our three replacements in upstream's
lib/reply-recipients.ts, run in Node.js inside the parts of that function they stand in (Bulwark Webmail 1.22.1). Written with AI assistance."""
import json
import unittest
from pathlib import Path

from tests.test_webmail_mailbox_tabs import run

PATCHES = json.loads((Path(__file__).parents[1] / 'integrations/mail/source-patches.json').read_text(encoding='utf-8')).get('lib/reply-recipients.ts', [])
AROUND = '''
type ReplyAddress = { email?: string; name?: string };
type ReplyRecipientsResult = { to: ReplyAddress[]; cc: ReplyAddress[] };
type ReplySource = { from?: ReplyAddress[]; replyToAddresses?: ReplyAddress[]; to?: ReplyAddress[]; cc?: ReplyAddress[] };
const normalize = (email: string) => email.trim().toLowerCase();
const isOwnAddress = (email: string | undefined, own: string[]) => !!email && own.some((o) => normalize(o) === normalize(email));
export function buildReplyRecipients(source: ReplySource, mode: 'reply' | 'replyAll', ownEmails: string[]): ReplyRecipientsResult {
  const withEmail = (list: ReplyAddress[] | undefined) => (list ?? []).filter((r) => Boolean(r.email));
  const replyToList = withEmail(source.replyToAddresses);
  if (!replyToList.some((r) => !isOwnAddress(r.email, ownEmails)) && isOwnAddress(source.from?.[0]?.email, ownEmails)) {
    const originalTo = withEmail(source.to);
    if (originalTo.length > 0) {
      return {
        to: originalTo,
        cc: mode === 'replyAll' ? withEmail(source.cc) : [],
      };
    }
  }
  const replyTarget = replyToList.length ? replyToList : source.from!;
  if (mode === 'reply') {
    return { to: replyTarget, cc: [] };
  }
  const others = (list: ReplyAddress[] | undefined) => withEmail(list).filter((r) => !isOwnAddress(r.email, ownEmails));
  return {
    to: [...replyTarget, ...others(source.to)],
    cc: others(source.cc),
  };
}
'''


class ReplyAll(unittest.TestCase):
    def test_everybody_once_and_not_oneself(self):
        text = AROUND
        for patch in PATCHES:
            self.assertEqual(text.count(patch['from']), 1, patch['from'])
            text = text.replace(patch['from'], patch['to'])
        run({'reply.ts': text}, '''
import { buildReplyRecipients } from './reply.ts';
const a = (...names: string[]) => names.map((n) => ({ email: n.includes('@') ? n : n + '@example.org' }));
const says = (source: object, mode: 'reply' | 'replyAll' = 'replyAll', own = ['me@example.org']) => {
  const { to, cc } = buildReplyRecipients(source as never, mode, own); return [to, cc].map((l) => l.map((r) => r.email!.split('@')[0]).join(' '));
};
// the sender wrote to himself too, once in other letters
assert.deepEqual(says({ from: a('ravi'), to: a('me', ' Ravi@Example.org ', 'priya'), cc: a('priya', 'anil', 'ravi', 'anil') }), ['ravi priya', 'anil']);
assert.deepEqual(says({ from: a('ravi'), replyToAddresses: a('me', 'office'), to: a('me', 'office') }), ['office', '']);
// a mail of one's own goes on to the others
assert.deepEqual(says({ from: a('me'), to: a('priya', 'me', 'priya'), cc: a('me', 'anil', 'priya') }), ['priya', 'anil']);
assert.deepEqual(says({ from: a('me'), to: a('me'), cc: a('anil') }), ['', 'anil']);
assert.deepEqual(says({ from: a('me'), to: a('me') }), ['me', ''], 'nobody else is there: a note to oneself');
// Reply alone is as before
assert.deepEqual(says({ from: a('me'), to: a('priya', 'me') }, 'reply'), ['priya me', '']);
assert.deepEqual(says({ from: a('ravi'), to: a('me', 'ravi') }, 'reply'), ['ravi', '']);
''')


if __name__ == '__main__':
    unittest.main()
