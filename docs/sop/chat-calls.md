# Calls in chat: the tailnet when quality matters

**Status:** draft, applies when built (P140; on the test site first). The staff part of "Get on the tailnet" also
waits for staff devices on the tailnet (P29, or a Tailscale plan with more seats). · **Owner of this SOP:** admin ·
**Last reviewed:** 25 December 2026

## Purpose

Chat has voice and video calls with screen sharing (Element Call, on our own call server). A call reaches the
call server one of two ways (owner, 1 December 2026: "let people have both options"):

- **Direct, over the tailnet or the office network:** the best quality (UDP straight to the call server).
- **Through the relay, from anywhere on the internet:** works behind any firewall, but the sound and picture are
  carried over a TCP stream through two extra hops, so they lag more and break up on a weak or busy line.

The app picks the direct way by itself whenever it can reach it. Nobody has to choose for an ordinary call. When
quality matters (a client call, a long meeting, sharing a screen others must read, a poor line), people switch on
the tailnet before joining. Skipped, the call still works, only worse.

## Who

- **Employee:** switches the tailnet on before a call that matters, and off afterwards if they like.
- **Admin:** gives an employee's device tailnet access for calls, and takes it away when they leave
  ([leaver offboarding](leaver-offboarding.md)).

## When

- Employee: before a call that matters, or when a call is choppy.
- Admin: when an employee who makes such calls joins, gets a new device, or leaves.

## Steps

**Start or join a call (employee).** Open Chat in the Desk (or the chat app), open the room or the person, and
press the call button. The browser asks once for the camera and the microphone; allow both. To share a screen,
use the screen button in the call; the browser asks which screen or window.

**Switch to the tailnet when quality matters (employee).**
1. Before joining, open the Tailscale app on the device and switch it on (it shows "Connected").
2. Join the call as usual. If you were already in the call, leave it and join again, so the app finds the direct
   way.
3. Afterwards you may switch the Tailscale app off; chat and calls still work without it, through the relay.

**Get on the tailnet (admin, once per device).**
1. Add the device to the tailnet as the private companion describes (who may approve, which group the device goes
   in). The device's access is limited to the call server's two media ports (UDP 7882, TCP 7881): it reaches no
   other server and no admin tool.
2. Ask the employee to sign in to the Tailscale app on the device and switch it on once; check in the tailnet's
   admin page that the device shows as connected and carries the calls tag.
3. Remove the device from the tailnet when the employee leaves or the device is replaced.

**Let the relay reach the call server (operator, once per server, and when its address changes).** Only for a server without a
public IPv4 address.
1. Read the server's own address on the private network, on the server: `ip -4 addr show dev tailscale0`. Take that one, not the
   office or home network's: a router can give the server another address by itself.
2. Put it into the private profile as `CI_CHAT_CONFIGURE_CALL_RELAY_ADDRESSES`. The interface must be named in
   `CI_CHAT_CONFIGURE_CALL_INTERFACES`.
3. Render and deploy the chat stack, then restart `call`. Its log must not say "CALL RELAY CLOSED".
4. Make the second test call below.

**Restart `call` after any change of the server's addresses**, also when one is only taken away. The addresses are checked when `call`
starts, not while it runs: if a named address leaves the server and another computer gets it, the relay passes calls' UDP port 7882 to
that computer until the restart.

## Checks

- A test call of two people on the tailnet: the call shows each other's video within a few seconds, and the
  sound is clear for a minute.
- The same call with the tailnet off, from outside the office: it still connects, through the relay, **and both hear each other**.
- The employee's device reaches nothing but the call server on the tailnet.

## Record

- Admin: which device was given tailnet access for calls, when, and when it was removed, in the private
  companion's device list. Kept while the device has access, and one year after.
- Nothing is recorded about the calls themselves by this procedure (no recordings exist).

## When it goes wrong

- **No call button:** calls are switched off for the site, or the room is read-only. Tell the admin.
- **The call does not open for one person while others are in it:** only people in the room can join its call
  (P140, 22 December 2026). Ask someone in the room, or the admin, to add you to the room, then join again.
- **The browser never asked for the camera or microphone, or refused:** allow them for the chat page in the
  browser's site settings, then leave and join the call again.
- **The call opens, but from outside nobody hears or sees anything, or it never connects:** tell the admin. The operator looks in the
  call server's log for "CALL RELAY CLOSED": the address in `CI_CHAT_CONFIGURE_CALL_RELAY_ADDRESSES` is not on the server, or came up too
  late. Correct it (above), or restart `call`. Until then: switch on the tailnet.
- **Choppy or frozen picture:** switch on the tailnet (above) and join again. If it stays bad on the tailnet,
  tell the admin with the time of the call.
- **Cannot connect at all, with or without the tailnet:** tell the admin; the call server or its relay may be
  down (the admin checks the call server and the relay host).

## Private companion

The tailnet's admin page, who may approve devices, the device group and access rule for calls, and the device
list are in the private operations repository.
