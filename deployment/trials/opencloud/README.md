# OpenCloud trial (P126)

A trial of [OpenCloud](https://github.com/opencloud-eu/opencloud) on the test VM, run on a copy of the
test Drive's data. It is here to settle three questions before the owner chooses the next big Drive move,
OpenCloud or ownCloud Infinite Scale 9.0 (see `docs/decisions.md`, 30 November 2026):

1. **Our data in place.** Does oCIS data open under OpenCloud with spaces, files, versions, deleted
   items, members, shares and file ids kept?
2. **ONLYOFFICE.** Does ONLYOFFICE Docs open and save through OpenCloud's WOPI bridge? Does the bridge
   register itself again after a restart of OpenCloud alone (opencloud#1035)?
3. **Sign-in.** Does authentik sign people in, with groups from the claim, and do app tokens work?

This is not a production stack. `tools/prepare_runtime.py` does not render it, and the promotion
plan does not reach it.

## What it touches

- **Reads** the test Drive's data and configuration folders, to copy them.
- **Does not stop, change or restart** the test Drive, the editor or any other test stack.
- **Runs** three containers in its own Compose project, `opencloud-trial`:
  - OpenCloud 9.1.1, the production line, pinned by digest, memory limit 1 GB;
  - its WOPI bridge, 256 MB;
  - an ONLYOFFICE Docs instance from the same image as our editor stack, 1.5 GB. The bridge and ONLYOFFICE run only for the editor check (step 5), when enough memory is free, and are stopped right after it.
- **Ports:** 19200 (OpenCloud) and 19980 (ONLYOFFICE), bound to the VM's private-network address only.
  Nothing is published on the internet, and no proxy route or certificate is added.
- **Its data** lives under one trial folder on the VM, root-only, removed with the trial.

## Before

- Advisories checked 30 November 2026 (GitHub advisories for opencloud-eu/opencloud, reva and web):
  none open at 9.1.1, which ships reva 2.52.4 and web 8.2.3.
- Open bug reports at the latest release, noted and not blocking a trial:
  - opencloud#4166: "Shared by me" can crash the process.
  - opencloud#4012: users can read other users.

## Run

On the test VM, as root, from a checkout of the pushed commit:

1. `deployment/trials/opencloud/prepare.sh <drive-data> <drive-config> <trial-root> <image>`. This:
   - copies the data, leaving out its event store, search index and thumbnails;
   - renames the user database;
   - maps our `ocis.yaml` onto OpenCloud's key names (`map_config.py`, which reports key names only);
   - copies the app registry, the policy and the editor settings.
2. Write `<trial-root>/trial.env` (root-only) with the values named at the top of `compose.yaml`.
3. `docker compose --env-file <trial-root>/trial.env -f deployment/trials/opencloud/compose.yaml up -d`
4. `deployment/trials/opencloud/check_trial.py --root <trial-root> --base http://<address>:19200 --restart-check`
5. Sign-in and the editor are checked in a headless browser, as a made-up test account.

The data stays as oCIS wrote it. Decomposed storage is read with oCIS's attribute names
(`OC_METADATA_PREFIX=user.ocis.`), and the configuration keeps our ids and mount ids.

## Remove

`docker compose ... down -v`, then delete `<trial-root>`. The result is recorded in the decision log and
in the work list (P126).
