# Sign-in on a computer with two characters from the phone app: the sign-in service's part (P422)

`phone_signin.py` runs inside authentik (`ak shell`). What the whole does and why: [guide](../../../docs/guides/phone-code-signin.md). Today's sign-in is not changed.

| It makes | For |
|---|---|
| the flow `computer-proof` | the phone: passkey question, answer, and the proof kept for 90 seconds; signs nobody in |
| the flow `computer-signin` | the computer's browser: note and number in, signed in |
| the flow `computer-unlock` | a locked thin client: the same, with a login of one minute that opens nothing and ends no other session of the person |
| the application `phone-signin-commands` | the business system: strike a proof out, ask whether the guards stand |

**The guards are today's.** All steps and rules of today's sign-in stand in these flows, with the same stages and policies. `apply` keeps one fingerprint of them. If a guard changes or a rule of the phones' keys is
missing (`app-keys-handle`, `app-keys-signin`, `app-keys-suspended`, `app-keys-session`), this way closes at once, until `apply` ran again. It is also closed while the login claim doesn't name
`computer-signin`. Today's sign-in goes on. Other findings of `check` don't close it by themselves.

**The strike** ends the proof and the login that was made with it: the login keeps the proof's hash (`unformat_code`) among its details, so no other login of the person is touched. It answers no while a
used proof's login can't be found yet, and is asked again.

## Profile

Private, in the operations repository. No secret in it.

| Key | What |
|---|---|
| `expect_base_url` | the sign-in service's https address; another one is refused |
| `signin_flow` | today's sign-in flow |
| `site`, `public_key` | what `phone_signin.site` and `phone_signin.public_key` of the business system say (`bench --site <site> execute erpnext_drive_integrations.private_network.phone_signin.public_key`) |
| `caller_group` | the group of the business system's service account; the account must be no administrator |
| `kept_seconds` (90; 60 to 120), `fresh_seconds` (60; 20 to 90) | how long a proof and a note are good |
| `refusal`, `answer_rules`, `login_rules`, `signin_page_tool` | as in `signin-page/` |
| `computer_only` | rules that judge the browser, so they don't stand in the phone's flow |
| `never` | accounts that never use this way |
| `key_rules` | more rules that must stand there; none of the four can be left out |

Keep the default names of the flows and `name`: the tool of the phones' keys knows them.

## Installing it

1. The sign-in tools first: `app-keys/`, `browser-block/`, `thinclient-only/`, `signin-page/`.
2. `plan(profile)`, `apply(profile, receipt_path)`.
3. `login-claim/` again with `computer-signin` in its `login_flows`. Where the phones' keys' tool put its own claim `app-keys-device-claim` on the business system's provider, `login-claim/` stops and names it: read it, then
   put its hash under `reviewed_mappings`. It gives `unformat_device` only.
4. `check(profile)` must be `[]`. Then the owner can turn the switch on in the business system.

**After `apply` of any other sign-in tool, run `apply` here again.** Until then this way is closed; that is meant so.

`rollback(receipt_path)` removes all of it.

## Known limit

The business system counts calls for each PC and window by reading and then writing. Two calls at the same instant can count as one. It is only a brake against floods; an exact count would need Redis' own counter.

## Tests

`test_guards.py` runs on a throwaway authentik with the real tools beside it, never on one in use. With `/app-keys` mounted it takes the real rules of the phones' keys, otherwise stand-ins.

`test_with_app_keys.py` runs both real tools, this one and `app-keys/configure_app_keys.py`, in turn on a throwaway authentik of its own: apply, apply again, check, rollback.

`test_readers_last.py` runs all the sign-in tools together, on one of its own: the outside readers (`../outside-reader`) go in last, with the page without a name already on, and out again.
The order, both ways: the page off, the readers, then `signin-page`, `app-keys`, `browser-block`, `thinclient-only`, this tool and `login-claim` once more, the page on. Every apply runs twice and the staff sign in after it. `test_readers_first.py` is the same with the readers in before the page is made.

Written with AI assistance (Claude Code).
