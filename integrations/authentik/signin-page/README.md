# The passkey at once, a name only for who wants to (P198)

The sign-in page starts the passkey as it opens: the browser shows its QR code, the person scans it and is in. No name is typed. The owner chose this
on 28 December 2026 ("A it is"), and took two lines off every page of the sign-in: "Powered by authentik" and the language choice.

| When | The page says | The person can |
| --- | --- | --- |
| It opens | nothing new: the browser's own window with the QR | scan and confirm |
| The browser's window was closed, or its time ran out | "Not signed in." | "Show QR", as often as needed |
| A key that is not known or of a kind not allowed | the QR opens again at once | close it: "Not signed in." and "Show QR" |
| A known key of somebody who may not sign in | today's refusal | start again |
| At any time | "Use email instead" | today's way: the name, then the passkey |

## How it works

- **The old flow is not changed.** It stays the way with a name.
- **The new flow** (`cloud-signin`) asks for a passkey with nobody known; authentik finds the person by the key. Behind it stand all steps of the old
  flow, with the same stages and policies, also what follows the login. What the old flow asks about the person at its passkey step stands before the login,
  as a refusal; a rule that reads the key's answer (`answer_rules`) stays on the passkey step. A step of the old flow between the name and the passkey that only leads aside comes right behind the passkey, before every refusal. `check` compares both flows and names every difference; `guards` lists them side by side.
- **Who gets the new page:** only a browser that shows itself as one (`Sec-Fetch-Site`). The phone app, an old browser and anything unknown get the
  old flow by one redirect, also when the rule breaks.
- **A login still held in the browser:** opening the page ends nothing, whatever its address says. When nobody is signed in at the business system (`anybody=1`), or with
  `prompt=login`, anybody's key is asked for. Another person's proven key ends the held login, with its sessions in the applications, and starts a new one; the same
  person's goes on. Closed or refused: all stays as it was. Asked again on purpose (`max_age` alone), only the same person's keys count.
- **Outside readers** (`outside_readers`) type no name either, and go on in the flow of their own tool ([outside-reader](../outside-reader/README.md)), which alone asks everything about them:
  - on their own laptop the business system marks the browser at the first sign-in (`way=email`, the word is older than this); "sign in" there asks for the laptop's own passkey at once;
  - on our own computers they scan the same QR as the staff. Right behind the key one rule of their tool knows it as an outside reader's and leads on, without a second scan;
  - their phone may be an Android phone, whose Google passkey the staff may not use. So two passkey steps stand one behind the other, each with its own list, and the page asks once. The answer of a guest's phone on a computer
    of ours is checked by the second (the readers' own), every other answer by the first. The staff's list grows by nothing;
  - the list of the kinds of passkey on this page stays the staff's: Windows Hello opens nothing here. So in a browser without the mark the laptop's own Windows Hello is refused, and "Use email instead" leads on;
  - on an error in one of the two rules the step is left out: the marked browser gets the page with the name, and the scanned key meets the refusals of the staff.
  Without the setting a marked browser gets the page with the name, as before.
- **A page that stood open:** authentik keeps it for a day. After that the first scan brings a new question, the second one signs in. The business system
  starts a sign-in once more by itself when its own ten minutes are over; Guest on a thin client stays Guest then, and is asked for the passkey once more.

## The private profile

```json
{"expect_base_url": "https://sso.example.com", "brand_domain": "authentik-default", "signin_flow": "cloud-passkey-login"}
```

| Setting | Default | Range |
| --- | --- | --- |
| `expect_base_url` | none | the https address of this sign-in service; another one is refused |
| `brand_domain` | none | the brand whose style and sign-in change |
| `signin_flow` | none | the slug of today's sign-in flow |
| `name` | `cloud-signin` | small letters, digits, `-`, `_` |
| `refusal` | `cloud-recovery-deny` | the deny stage whose words our own refusal (`cloud-signin-refused`) says; without such a stage it says authentik's own |
| `answer_rules` | `["app-keys-handle"]` | names of the rules on the old passkey step that read the key's answer and do not ask who the person is (nobody is known yet at that moment); one that reads the request and is not named here stops the tool |
| `outside_readers` | `""` | the `name` in the profile of `outside-reader/outside_reader.py` (`outside-reader`), once that tool was applied; `""`: there are none. It can be changed later with the same receipt |
| `login_rules` | `{}` | `{name: sha256 of its text}` for each expression policy on the old login step, once somebody has read it; any other text stops the tool |

Only an operator with a shell on the sign-in service changes them.

## Installing it

In `ak shell` on the sign-in service, after a backup of its database:

```python
exec(open('/path/signin_page.py').read())
profile = json.load(open('/path/profile.json'))
plan(profile)                        # "problems" must be empty; "after" names the tools to run in step 3
apply(profile, '/path/receipt.json') # nobody is sent there yet; the two lines go at once
```

The business system's part (`portal/sso.py`) goes first or together: without it a held login keeps the page to that person. Then, in this order:

| Step | Do | It is right when | The way back |
| --- | --- | --- | --- |
| 1. The rules for the phones' keys (`app-keys`) | nothing new to install; run its `check` | no way in without its rules, each policy current | its own `rollback` with the receipt of its first `apply` (one of step 5 holds the state with the rules already in) |
| 2. The claim (`login-claim`) | `apply` with today's flow in `login_flows` | its `check` is `[]`; a sign-in has the claim | its `rollback` |
| 3. This page, nobody sent there yet | with outside readers: first `outside-reader` (`apply`), then its name into `outside_readers`; `plan`, `apply` | `check` names at most other tools ("run its own tool with both"), also a claim that does not name both flows | `rollback` |
| 4. The claim again | `apply` with **both** flows, `["cloud-passkey-login", "cloud-signin"]`: only now does the new one exist. Without it Guest on a thin client keeps nothing | its `check` is `[]` | `apply` with today's flow only |
| 5. The other tools again | `app-keys`, `browser-block`, `thinclient-only`, `outside-reader`, the fingerprint of `full-rights` | each one's `check`; `app-keys` names `cloud-signin` as gated; then `check(profile)` here is `[]`; when it names the steps, `apply` here again, so that no refusal stands behind the end of somebody's login | each its own |
| 6. Try it alone | `https://<sign-in service>/if/flow/cloud-signin/` in a private window, with a phone | signed in | close it |
| 7. Everybody | `switch_on(profile)`; it refuses while step 4 or 5 is open | `check(profile)` is `[]` | `switch_off(profile)`: the old page at once |
| 8. Watch it | whoever installs it sets up `check(profile)` on a schedule, at least daily, with a message to an administrator when it is not `[]` | the schedule has run once and said so | end the schedule |

Then in a browser: sign in by QR; close the QR window, "Show QR"; "Use email instead"; the phone app signs out and in; an outside reader signs in; Guest on a thin
client asks for the passkey once.

**All the way back, in this order:** `switch_off(profile)`; the claim with today's flow only; `rollback('/path/receipt.json')`, which removes everything made here; then the
`check` of `app-keys` and of the claim. The claim's own `check` stops while it names a flow that is gone.

After every change of the old flow or its policies: `check(profile)`, and `apply` again when it names a difference. Until then the new flow has the guards of before.
The tool refuses when the old flow has a step before the name, or beside the name, the passkey or the login; a rule on the name step itself; or an end date
on a rule of the passkey step: the new flow could not have the same.

**Rules on the login step** stay there as they are: the same rules, their order, any or all, turned round or not, the answer on an error, the time. Just before it
our own step asks authentik's engine what the login step will say, and refuses when that is "no": so nobody's login ends for a sign-in that is refused. In the
old flow such a "no" only leaves the login out, and the person is back at the start.
The tool takes over groups, persons and expression policies.

A program cannot show that a text means the same here, so a person reads each expression policy first and puts its name and sha256 into `login_rules`; `plan` says the
sum. For another text, or a changed one, `plan` and `check` name it, and `apply` and `switch_on` refuse; after reading, `apply` goes on with the same receipt. The changed rule itself holds in both flows at once, for both ask the same policy. When
reading, make sure that:

- it decides by the person and the proven key. `check` sees a change of its text only, not of what it looks up (groups, attributes, tables) or code it imports. `auth_method_args` has the key in `mfa_devices` in both flows; `device` is there only in the new one (as long as the name step asks for no passkey of its own), so a
  rule that looks at `device` alone is not the same;
- it only reads. It is asked three times in one sign-in, twice just before a held login ends (here and on the old flow's step) and once at the login step: one that counts, uses up a token or asks another service could say yes and then
  no, and the held login would be gone;
- when it refuses, its own texts are not shown on the new page, for one may be the text of an error; the refusal says its own words. In the old flow authentik still shows them.

The tool refuses on its own what is always different or hidden: the request, the address, `auth_method`, the typed name, the flow's own steps, `ak_call_policy`.

A rule put on the old login step later is asked here at once, for our step asks that step live, too; whether it means the same here is only known once it was read (`login_rules`). Every other new rule or step of the old flow holds here only after `apply`.
**So on production `check(profile)` runs on a schedule, at least daily, and once more after any tool has changed the flow; when it names a difference, `apply` again.** Nothing here
sets that schedule up: it is step 8 above. When the old flow is renamed, deleted or left without a login step, nobody gets in here either: `switch_off` does not help then, bring the old flow back.

While another tool's step stands between ours and the login step and would come, the page refuses where somebody's login would have ended; `apply` puts the order right.

**A flow only for who is not signed in** (`require_unauthenticated`): the new flow is open to everybody, for authentik would send a browser with a held login straight back.
"Use email instead" leads into the old flow, which still does that while a login is held.
Whoever has the page open during `apply` may have to start again.

## Tests

- `tests/test_signin_page.py`: the rules, the texts and the business system's part.
- `../outside-reader/test_native.py`: both tools together, outside readers without a name; `test_page.py` has their page in the three browsers too.
- `test_native.py` on the pinned authentik, `test_page.py` in Chromium, WebKit and Firefox: `.github/workflows/full-rights-real.yml`.

## Limits

- The two texts are put in place by the style sheet, in English only. A screen reader may read authentik's words ("Retry authentication") too.
- After a refused key authentik asks again by itself, as it does today behind the name. No setting changes that.
- Whether a browser shows the QR at once or first its own choice of keys is the browser's decision. Older Windows shows its own choice first.
- The button of another sign-in source on the name step is not on the new page; "Use email instead" leads to it.
- Two sign-ins open at once in one browser: "Use email instead" can lead back to where the later one was going.
- The link "Use email instead" stands in the footer of the whole service: another brand without our style sheet shows it on its pages too. It leads to the page with the name.
- An administrator who acts as somebody: any proven key ends that login too.
- The rules for the phones' keys (`app-keys`) are stood in for by rules of the same places and forms in the test; the first real check is `plan` and that tool's own `check` on the test site.
- Not tried by a test: a real phone, and the QR itself; a real Windows Hello or Mac.
- The outside readers' page that stood open for more than a day, or over a restart, does not ask again: it says that it cannot go on, and the person starts at the business system again.

authentik is MIT licensed (https://github.com/goauthentik/authentik); it stays named in "About" and in `docs/open-source.md`.

Written with AI assistance (Claude).
