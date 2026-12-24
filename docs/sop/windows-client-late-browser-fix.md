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
stable, desktop) and the [CEF builds](https://cef-builds.spotifycdn.com/index.html): the daily watch does not cover CEF yet
(P198).

## Steps

1. **Read the notice:** the flaw's number, how serious, whether it is used in attacks, the Chromium version that fixes it.
2. **Compare** with the Chromium version we ship (`integrations/desktop-client/app/cef.lock.json`).
3. **Tell the owner the same day,** in a few lines: what the flaw lets someone do; that it is or is not used in attacks; how long
   CEF has taken lately; what protects us meanwhile (only our own sites load, other addresses open in the person's own browser,
   Chromium's sandbox is on); what a pause costs. One recommendation:
   - used in attacks, and our own pages could carry it (for example through a mail or a picture): pause;
   - otherwise: go on, look again every day.
4. **The owner decides: go on, or pause.**
5. **A pause:** there is no switch for it in the program. The update list can stop old versions only when a newer one exists.
   So the admin takes the rule that lets `tag:desktopclient` reach `tag:erp:443` out of the private network's policy, and loads
   it. Windows clients then show "No connection". Tell people first: what to use meanwhile (their own browser with the phone
   sign-in, updated the same day; or a thin client), and that they need not do anything.
6. **When CEF has the fix:** make a release at once ([release](windows-client-release.md), section B), with `--too-old-after` set
   to a near date, so nobody stays on the old one. The updates come over the ordinary internet, so a pause does not stop them,
   provided the address of the updates is not one of `hosts`.
7. **End the pause:** put the policy rule back after a test PC has the new version, and tell people.

## Checks

- During a pause: a test Windows client cannot open the Desk.
- Afterwards: the policy equals the repository's again, and the old version stops on its date.

## Record

The flaw, the dates (Chrome's fix, CEF's build, our release), what the owner decided and why, the pause's start and end. A
decision to go on with a known critical flaw is an exception and is recorded as one.

## When it goes wrong

- **CEF has no build after a week:** ask the owner again. Look whether another supported CEF branch has the fix.
- **People cannot work during a pause:** the owner may end it for some by letting them use a browser.

## Private companion

Who to tell and how; the control server's address; the text sent to people.
