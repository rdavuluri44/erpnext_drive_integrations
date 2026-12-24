# A critical browser fix is late for the Windows client

**Status:** draft, applies when built (P198; never used) · **Owner of this SOP:** operator; the owner decides ·
**Last reviewed:** 24 December 2026

## Purpose

The Windows client carries its own browser engine (CEF, made from Chromium). We release a fix as soon as CEF has it, but CEF
follows Chrome by days: four to six for the updates of 1 and 8 December 2026. Between the two, a known flaw is open on our
PCs. Whether people go on working is the owner's decision (owner, 24 December 2026), not the operator's.

## Who

The operator watches and prepares; the owner decides; the admin carries out a pause.

## When

Chrome publishes a fix marked **critical**, or says that a flaw **is being used in attacks**, and CEF has no build with it on
the same day. Every working day the operator looks at the [Chrome releases](https://chromereleases.googleblog.com/) (extended
stable, desktop): the daily watch does not read them. It does read the
[CEF builds](https://cef-builds.spotifycdn.com/index.html) and reports a newer build of our branch with the Chromium in it.

**While a fix is missing,** write the Chromium version that has it, and why, as `chromium_minimum` of `cef` in
`deployment/upstream-watch.json`, and **raise `chromium_min`** in `integrations/desktop-client/app/cef.lock.json` to the same
version, in one pull request ([release](windows-client-release.md), B1). From then on no release with an older engine can be made
or signed, also not the 45-day signing of the version people have: plan for its date. The watch then reports "no release to people" until the version we pin has
it. The day CEF has a build with it, that build is reported as urgent, whatever was decided about waiting.

## Steps

1. **Read the notice:** the flaw's number, how serious, whether it is used in attacks, the Chromium version that fixes it.
2. **Compare** with the Chromium version we ship (`integrations/desktop-client/app/cef.lock.json`).
3. **Tell the owner the same day,** in a few lines: what the flaw lets someone do; that it is or is not used in attacks; how long
   CEF has taken lately; what protects us meanwhile (only our own sites load, other addresses open in the person's own browser,
   Chromium's sandbox is on); what a pause costs. One recommendation:
   - used in attacks, and our own pages could carry it (for example through a mail or a picture): pause;
   - otherwise: go on, look again every day.
4. **The owner decides: go on, or pause.**
5. **A pause:** tell people first: what to use meanwhile (their own browser with the phone sign-in, updated the same day; or
   a thin client), and that they need not do anything. Then follow "Pause" below.
6. **When CEF has the fix:** make a release at once ([release](windows-client-release.md), section B), with `--too-old-after` set
   to a near date, so nobody stays on the old one. The updates come over the ordinary internet, so a pause does not stop them,
   provided the address of the updates is not one of `hosts`.
7. **End the pause:** when a test PC has the new version, follow "End the pause" below, and tell people.

### Pause

There is no switch for it in the program, and the update list can stop old versions only when a newer one exists. So the
ERP is taken away from the Windows clients in the private network's access policy. Nothing else changes: phones, thin
clients, updates, LocalSend and support viewing go on.

On the control server, as root, in the host folder (`/opt/headscale`). The commands on the file were tried on a sample
policy; the rest is read from the code of Headscale 0.29.8 and not yet tried on a server.

1. Keep the present policy, and make the new one, which lacks exactly one line:

   ```
   cp -p policy.hujson policy.hujson.before-pause
   grep -vF '"src": ["tag:desktopclient"], "dst": ["tag:erp:443"]' policy.hujson.before-pause > policy.hujson.pause
   diff policy.hujson.before-pause policy.hujson.pause
   ```

   `diff` must show one removed line, the one with `tag:desktopclient` and `tag:erp:443`. Anything else: stop.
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

**What people see** (read from the code; not yet tried with a real pause). The program stays connected to the private
network, but the ERP is no longer among the devices it knows, so every new connection is refused at once.

| The person | sees |
|:--|:--|
| has the Desk open | the page stays as it is until it loads again (reload, sign-in); what they click or save meanwhile fails. Ask people to save before the pause starts |
| the Desk loads again in the same run of the program | "No connection. Trying again by itself.", or the last copy of the Inbox and tasks with "No connection. This is the last copy." |
| starts the program during the pause | "Starting", after 8 seconds "Waiting for the network", for as long as the pause lasts |

No page says that it is a pause: only our message to people does. The program tries again every 30 seconds.

### End the pause

1. In the same folder. If a release changed the policy meanwhile, use that release's file instead of the kept one:

   ```
   cat policy.hujson.before-pause > policy.hujson
   docker kill -s HUP <container>
   docker logs --since 1m <container>
   ```

2. The Desk comes back by itself, within about 30 seconds of the new policy; nobody has to restart the program for it.
3. Check, then delete `policy.hujson.pause` and `policy.hujson.before-pause`.

## Checks

- During a pause: a test Windows client that is started new shows "Waiting for the network"; a phone and a thin client
  still open the ERP.
- Afterwards: the policy equals the repository's again, and the old version stops on its date.

## Record

The flaw, the dates (Chrome's fix, CEF's build, our release), what the owner decided and why, the pause's start and end. A
decision to go on with a known critical flaw is an exception and is recorded as one.

## When it goes wrong

- **CEF has no build after a week:** ask the owner again. Look whether another supported CEF branch has the fix.
- **People cannot work during a pause:** the owner may end it for some by letting them use a browser.

## Private companion

Who to tell and how; the control server's address; the text sent to people.
