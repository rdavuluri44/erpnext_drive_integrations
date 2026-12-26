# A critical browser fix is late for the Windows client

**Status:** draft, applies when built (P198; never used) · **Owner of this SOP:** operator; the owner decides ·
**Last reviewed:** 26 December 2026

## Purpose

The Windows client carries its own browser engine (Electron, made from Chromium; until the third build CEF). We release a fix as soon as Electron has it, but
Electron follows Chrome by days (CEF took four to six for the updates of 1 and 8 December 2026; Electron's own time is not measured yet). Between the two, a known flaw is open on our
PCs. Whether people go on working is the owner's decision (owner, 24 December 2026), not the operator's.

## Who

The operator watches and prepares; the owner decides; an administrator approves the pause on their phone ([updates approved on a phone](../guides/updates-approved-on-a-phone.md)); the admin changes the private network's policy.

## When

Chrome publishes a fix marked **critical**, or says that a flaw **is being used in attacks**, and Electron has no release with it on
the same day. Every working day the operator looks at the [Chrome releases](https://chromereleases.googleblog.com/) (extended
stable, desktop): the daily watch does not read them. Look at
[Electron's releases](https://releases.electronjs.org/) too: each names its Chromium.

**While a fix is missing,** write the Chromium version that has it, and why, as `chromium_minimum` of the engine's entry in
`deployment/upstream-watch.json`, and **raise `chromium_min`** in `integrations/desktop-client/app/electron.lock.json` to the same
version, in one pull request ([release](windows-client-release.md), A1). From then on no release with an older engine can be made. **Approving the version people have again after 45 days still
works; the phone does not look at the engine:** whether it may go on is the owner's decision (below). The watch then reports "no release to people" until the version we pin has
it. The day a release with it is out, it is reported as urgent, whatever was decided about waiting.

## Steps

1. **Read the notice:** the flaw's number, how serious, whether it is used in attacks, the Chromium version that fixes it.
2. **Compare** with the Chromium version we ship (`integrations/desktop-client/app/electron.lock.json`).
3. **Tell the owner the same day,** in a few lines: what the flaw lets someone do; that it is or is not used in attacks; how long
   Electron has taken lately; what protects us meanwhile (only our own sites load, other addresses open in the person's own browser,
   Chromium's sandbox is on); what a pause costs. One recommendation:
   - used in attacks, and our own pages could carry it (for example through a mail or a picture): pause;
   - otherwise: go on, look again every day.
4. **The owner decides: go on, or pause.**
5. **A pause:** tell people first: what to use meanwhile (their phone, as the pause's page says; or
   a thin client), and that they need not do anything. Then follow "Pause" below.
6. **When Electron has the fix:** make a release at once ([release](windows-client-release.md), section A). After a pause: as under "End the
   pause". Without one, so that nobody stays on the old version: once a test PC runs the fix, approve it again with `paused_below` = the fix's
   version and publish that `updates.list`. The phone shows "Pause: every version older than <it>". From its next check an older version shows the pause's page until the fix
   runs there, so tell people first to save their work. The fix then installs itself.
7. **End the pause:** when a test PC has the new version, follow "End the pause" below, and tell people.

**Before the first release, and before any pause: can a paused PC still reach the updates?** `update_url` must be an address on the
**ordinary internet, at a name of its own**: not the ERP's, not any other name in `hosts`, not a private address (`100.x.y.z`, `10.`, `192.168.`).
The updater fetches directly, never through the private network, so the policy below does not touch it; an address that exists
only on the private network would never deliver the fix. Packing refuses a name of `hosts` and a private address.
It cannot see what a name resolves to: open `update_url` from a computer that is **not** on the private network.

### Pause

Two things together, **in this order:**

1. **The pause list** (approved by an administrator on their phone). It puts "<name> is paused for a security update. Use your phone
   for now." in place of the Desk (owner, 25 December 2026; replaces "Use the ERP in your browser for now."), so people know why and what to do. But a PC hears of it only at its next check: 2
   minutes after a start, otherwise within 4 hours; and never when it cannot reach the updates.
2. **The private network's policy** (the admin), right after it. It takes the ERP and the calls away from every Windows client at
   once, also from one that has not heard of the pause. Alone it would leave people with "Waiting for the network" and no
   reason. It does not hinder the list: updates come over the ordinary internet.

When the flaw is being used in attacks, do not wait for the PCs' checks between the two. **Before both:** tell people, and that
**calls in Chat stop too**, running ones as well. Ask them to save **now, also in Files, Mail and the editor**. The pause
itself asks about unsaved work first and waits for it, 30 minutes at most; then it comes anyway and what is not saved is lost. But
once the private network's policy has cut the ERP off, saving can fail. So people save **before** the policy.

The list alone is not enough either: an update server, or whoever stands in front of it, can hold a pause back (but cannot make
one). The policy does not depend on it.

**1. The pause list**

1. An administrator, on their own computer: "Pause" on `/admin-updates`, and a reason (it stays in the business system). The button is there whenever a version is out, also while a new one waits.
2. On the phone: the version is the one that is out, the code the one in the release record, and the line says **"Pause: every version"**. Fingerprint.
3. The new `updates.list` goes out by the server's timer within about 5 minutes; the operator looks at it from outside. It needs no package and no build.
4. The approval counts for 60 days. Still paused then: do it again before that day, for PCs that come later. A PC
   that is paused stays so.

**2. The policy**

On the control server, as root, in the host folder (`/opt/headscale`). Tried on 25 December 2026 with the real Headscale 0.29.8 on
GitHub's runner; `docker exec` and `docker kill` themselves, and our own server, not yet.

1. Keep the present policy, and make the new one, which lacks exactly two lines:

   ```
   cp -p policy.hujson policy.hujson.before-pause
   grep -vF -e '"src": ["tag:desktopclient"], "proto": "tcp", "dst": ["tag:erp:443"]' -e '"src": ["tag:desktopclient"], "proto": "udp", "dst": ["tag:erp:7882"]' policy.hujson.before-pause > policy.hujson.pause
   diff policy.hujson.before-pause policy.hujson.pause
   ```

   `diff` must show exactly two removed lines, both with `tag:desktopclient` and `tag:erp`: one with tcp 443, one with udp 7882.
   Anything else: stop. **Both must go:** with only the first one out, the ERP's machine stays a known device and the calls' port
   stays open (seen).
2. Let the running server check it. `<container>` is the Headscale container's name (`HEADSCALE_CONTAINER`):

   ```
   docker exec -i <container> headscale policy check --file /dev/stdin < policy.hujson.pause
   ```

   It must say "Policy is valid".
3. Put it in place and load it. Write **into** the file, never `mv` or `sed -i`: the container has this one file mounted,
   and would keep reading the old one.

   ```
   cat policy.hujson.pause > policy.hujson
   docker kill -s HUP <container>
   docker logs --since 1m <container>
   ```

   The log says "Received SIGHUP, reloading ACL policy" and no error. With an error the old policy stays in force.
4. Look at a test Windows client (Checks).

Phones, thin clients, updates, LocalSend and support viewing go on. **Do not end the Windows clients one by one on the control server**
for a pause: each would need a new approval, and a renewal at the same moment could bring an ended one back. If one must go, remove it on
the Devices page ([devices](private-network-devices.md)).

**What people see** (expected from the code; not yet tried with a real pause):

| The person | sees |
|:--|:--|
| on a PC that has read the pause list | the pause's page with "Close"; a running call ends |
| there, with unsaved work in the Desk | first "<name> will pause for a security update at 14:30. Save your work in <app> before then, or it will be lost.", with the real time and "Keep working" or "Close anyway" (owner, 25 December 2026). After "Keep working" the pause comes when the work is saved, and **after 30 minutes in any case** (owner, 25 December 2026); then what is not saved is lost. With the network's policy out, saving to the ERP fails meanwhile |
| on a PC that has not yet, with the Desk open | the page stays until it loads again; what they click or save meanwhile fails; a running call breaks off |
| on such a PC, when the Desk loads again | "No connection. Trying again by itself.", or the last copy with "No connection. This is the last copy." |
| on such a PC, starting the program | "Starting", then "Waiting for the network", until its check 2 minutes later |

### End the pause

**With a fixed version:**

1. Build and approve the version with the fix ([release](windows-client-release.md), A). The phone must show
   "Pause: every version older than <the fix>": the business system adds that by itself. The list then names the fix as the lowest good version (`paused_below`), and every
   later list keeps it: a PC that was off during the pause, or is set up from an old file, is paused at its first check. No date is
   needed for that.
2. Publish the package first, `updates.list` last.
3. When a test PC runs the fixed version, put the policy back:

   ```
   cat policy.hujson.before-pause > policy.hujson
   docker kill -s HUP <container>
   docker logs --since 1m <container>
   ```

   If a release changed the policy meanwhile, use that release's file instead of the kept one. In this order the old version does
   not get the ERP back before its replacement is out.
4. **Each PC stays paused until the fixed version has come up there**, also when the download fails or the new version does not
   start. **Nobody needs to do anything:** a paused program looks for the fix every 4 hours, installs it by itself and comes back as it
   was, in front or put away. Who cannot wait closes the program with "Quit" beside the clock and opens it: it looks 2 minutes
   later. A PC that is off gets it at its next start.
5. Tell people that they can go on, and that calls work again. Check, then delete `policy.hujson.pause` and
   `policy.hujson.before-pause`.

**A false alarm, or the owner lets the present version go on:** "End the pause" on `/admin-updates`; the phone shows "Pause: none", or "Pause: every version older than ..." when older versions were
paused before for a flaw: those stay paused. When the new `updates.list` is out, put the policy back. PCs on that version go on at their next check. **Nothing checks its engine here any more** (the
old tool refused one older than `chromium_min`): look yourself, and have the owner's word.

## Checks

- During a pause: a test Windows client shows the pause's page after its check (start it and wait 2 minutes), and its
  `update-status.json` says `"paused": true`. A phone and a thin client still open the ERP.
- Afterwards: the policy equals the repository's again, and the phone showed the lowest good version.

## Record

The flaw, the dates (Chrome's fix, Electron's release, our release), what the owner decided and why, the pause's start and end. A
decision to go on with a known critical flaw is an exception and is recorded as one.

## When it goes wrong

- **A PC stays paused after the fix is out:** its `update-status.json` says why. `version_failed`: the fix does not start on that PC;
  publish a newer one (it is tried again after each good look). An old `last_good`: it cannot reach the updates. `ok`: quit the
  program and open it.
- **A later list does not name the lowest good version:** the business system carries it on by itself, so its records were changed or restored. Approve again with
  `paused_below` = the fix's version and publish. Find out why.
- **No phone that counts is at hand:** the network's policy alone stops the client; people then see no reason. Call them.
- **A PC does not pause:** it cannot reach the updates, or our list is not good (`list_` code in `update.log`). The policy still
  keeps it from the ERP.
- **Electron has no release after a week:** ask the owner again. Look whether another supported line of Electron has the fix.
- **People cannot work during a pause:** they use their phone or a thin client. With the browser block on (P198, off by default), a person on its list cannot use a browser on a
  PC either: the owner takes them off the list or gives a pass, if that is wanted.

## Private companion

Who to tell and how; the control server's address; the text sent to people.
