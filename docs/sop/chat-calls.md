# Calls in chat: only over the private network

**Status:** draft, applies when built (P140; on the test site first). · **Owner of this SOP:** admin ·
**Last reviewed:** 31 December 2026

## Purpose

Chat has voice and video calls with screen sharing (Element Call, on our own call server). A call's sound and pictures run
**only over the private network** (owner, 25 December 2026). The call server has no way in from the internet: no relay, no
public port. This replaces "over the tailnet or through a relay from anywhere" (owner, 1 December 2026: "let people have
both options").

A device without the private network can open the chat page and see that there is a call, but gets no sound and no picture.

## Who

- **Employee:** makes calls from a computer or thin client that is on the private network.
- **Admin:** decides about calls with people on other Matrix servers.
- **Operator** (runs the servers): deploys the call server and proves that it is closed.

## When

- Employee: any call in chat.
- Operator: at every deployment of the chat stack with calls on, after a change of the server's addresses, and when the
  admin changes the setting below.

## Steps

**Start or join a call (employee).** Open Chat, open the room or the person, and press the call button. A browser asks
once for the camera and the microphone; allow both. To share a screen, use the screen button in the call.

**Prove that the call server is closed (operator, on the chat server, after each deployment).**
1. Run `sudo python3 integrations/chat/check_calls.py` from the deployed revision.
2. All four lines must say `ok`: `listeners` (the call server listens on the private network only), `node` (this server's
   node carries `tag:erp`, without which no client reaches a call), `federation` (no other Matrix server is answered)
   and `files` (the chat server takes a picture and refuses a program; if not, no upload works in Chat, and the release does not count).
3. A line with `WRONG` says what is open or missing. Stop the call server (`call`) until it is corrected, if something is open.
4. The server's firewall lets UDP `7882` in from the private network's interface (`tailscale0`) only. `check_calls.py` does not see the
   firewall.

**Before a deploy of the chat stack, an update of the chat page included (operator).** Do it when no call is running: the deploy also starts the token
service again (below).

**After an update of the chat page (operator).** Make the test call under "Checks". People who still have the old page open can go on: old and
new pages meet in the same call. After a security update ask everybody to load Chat again, because an open page keeps the old program. The token service's address (`CI_CHAT_CALL_AUTH_LIVEKIT_URL`) is made by the renderer from the call host; what a
profile says for it is not used.

**Do not restart the token service (`call-auth`) while people are in a call (operator).** It remembers only in its own memory who is in a call. A restart
throws nobody out. But someone whose computer then goes off without hanging up can stay in the list for up to an hour.
1. Restart it, or deploy the chat stack, when no call runs.
2. If it happened during a call: ask everybody in the call to hang up and join again. Then all is as before. A call between two ends for both when one hangs up: call again.
3. Somebody who is in the list but not there goes by themselves within the hour. Nothing has to be repaired.

**Calls with people on other Matrix servers (admin, then operator).** The setting "Calls with people on other Matrix
servers" is on the settings page of the business system. It is **No** by default, and No needs nothing. **Yes opens the
call server to the internet.** The setting only records the admin's choice: the business system has no way to change the chat
server, so nothing opens or closes until the operator has deployed it.
1. Admin: change the setting, and tell the operator.
2. Operator, for **Yes**: in the private profile set `CI_CHAT_CONFIGURE_FEDERATION` = `on` and
   `CI_CHAT_CONFIGURE_CALL_PUBLIC_ADDRESS` = this server's own public IPv4 address. Let UDP `7882` in on that address in the
   server's firewall. Render, deploy the chat stack, restart `synapse` and `call`.
3. Operator, for **No**: set the first to `off`, empty the second, close UDP `7882` in the firewall, and deploy the same way.
4. Operator: prove it with `check_calls.py`; for Yes with `--public <the address>`.
5. Tell the admin when it is done. Until then the setting shows what was chosen, not what runs.

The company's own rooms stay closed to outside people either way: such a call needs a room or chat a person made themselves.

## Checks

- A test call of two people on the private network: each sees the other's video within a few seconds, and the sound is
  clear for a minute.
- One of the two closes the browser without hanging up: within two minutes the other no longer sees them in the call.
- The same from a device without the private network: no sound and no picture.
- `check_calls.py` ends with four times `ok`.

## Record

- Admin: the change of the setting is kept by the settings page itself (who, when, from what to what).
- Operator: the deployment and the result of `check_calls.py`, in the private release record.
- Nothing is recorded about the calls themselves (no recordings exist).

## When it goes wrong

- **No call button:** calls are switched off for the site, or the room is read-only. Tell the admin.
- **The call does not open for one person while others are in it:** only people in the room can join its call
  (P140, 22 December 2026). Ask someone in the room, or the admin, to add you to the room, then join again.
- **The browser never asked for the camera or microphone, or refused:** allow them for the chat page in the
  browser's site settings, then leave and join the call again.
- **The call opens, but nobody hears or sees anything, or it never connects:** the device is not on the private network,
  or the server's node lacks `tag:erp`. Tell the admin; the operator runs `check_calls.py`.
- **No call works for anybody, and the log of `call-auth` answers 400:** its `LIVEKIT_URL` is not the address the chat server names. Render and deploy the chat stack again.
- **No call works for anybody:** the operator looks in the log of `call`. "CALLS CLOSED" means that the server has no address
  on the private network yet (or not the public one that is set). The call server waits for it and starts by itself.
- **The container `call` is unhealthy with "CALLS OPEN":** it listens where it must not. The operator stops `call`, corrects the
  deployment and starts it again.

## Private companion

The servers' addresses, the firewall and the release record are in the private operations repository.
