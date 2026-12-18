# Boot layer contract

Status: accepted by the owner (2026-10-02) and implemented: boot API 2 since
release 2.57.7 (2026-10-09). No image, NAND write or device step follows from
it without a separately authorized step. This repository is snowsky-disc-boot;
the gateway that was snowsky-disc-web is snowsky-disc-server, a package of
this layer.

## Products

| Product | What it is | How it changes |
| --- | --- | --- |
| snowsky-disc-boot | The layer added to the user's own V2.57 rootfs: boot modes, the package loader with slots and rollback, recovery from the card, the USB console | Rarely; only through USB Boot (it lives in the read-only squashfs) |
| snowsky-disc-server | Today's gateway (`disc-service`): admission, the stock bridge, store, apps on the card, its own updates | As a file, through the boot layer's slots |
| snowsky-disc-player | The browser page | On the card (`Apps/`), as today |

The boot layer is a platform: it starts whatever package the user installed,
ours or a third party's, at the installer's own risk. diskOS-like projects can
ship their UI as a package instead of a firmware fork.

**Boot owns** which slot runs, readiness, rollback, the boot-loop guard, the
modes and the recovery path. **The server owns** where an update comes from,
its signature and authorization (serial number, request ID, control owner),
staging it into the inactive slot and asking boot to switch. A broken server
cannot roll itself back, so starting and rolling back never live in a package.

Boot has no network, no HTTP, no downloads and no required signature of ours.

## Owner's decisions (2026-10-02)

1. Modes: a persisted default plus **Volume Up held at power-on = the other
   mode for this boot**, as diskOS does (not "the platform only with the key").
2. The `ui` role (replacing the stock UI) is part of the contract from the
   start, so it never needs a second USB Boot.
3. No server inside the boot image: the boot layer installs nothing of ours by
   itself; the user installs packages through a clear installation process.
4. The USB console keeps its card marker; the installer writes it.
5. Names: `snowsky-disc-boot` / `-server` / `-player`. Once the guest had
   answered what it could, the work moved into this repository; the server
   follows when the boot layer is done.
6. Several UIs with a choice at power-on (multi-boot) are built into the
   image before its first write to a device (2026-10-03): the mechanism in
   the image, the screen that asks as a package ("Several UIs and the
   boot menu").
7. That package is ours, `disc-menu`, built and released with this
   repository, and not part of the image (decision 3 holds): the installer
   stages it by default and the user may leave it out (2026-10-03).

Closed with this draft: **updates of the whole image from the card are not
viable.** The second MTD pair is FiiO's recovery system, not a second main
slot: `rootfs2` is 25 MiB against the main `rootfs` of 128 MiB (our squashfs is
about 81 MB), and stock's own scripts are named for the round trip
(`network_main_os_update_recovery.sh`, `network_recovery_update_main_os.sh`,
`recovery_to_main_os.sh`). Writing it would destroy FiiO's recovery; rewriting
the running main rootfs risks a device that only USB Boot recovers. Stock's
update paths verify FiiO's signature (`openssl dgst` with
`/etc/ota_bin/ecc_public.pem`). The boot image itself is therefore written
only through USB Boot; everything above it becomes files.

## Facts this rests on

- MTD layout (combined-004 observation): uboot 2, kernel 8, rootfs 128,
  kernel2 8, rootfs2 25, ota 1, mac 1, userdata 83 MiB.
- Stock init (V2.57 rootfs, read in the guest): `rcS` runs `S??*` in order;
  `S21mount_ubifs` mounts `/usr/data`; `S98FIIO` prepares `/usr/data/fiio`
  and backgrounds `/usr/project/fiio_init.sh`. That script starts `mq_ui`,
  then `mq_player`, by name through `PATH`, and **every 5 s checks both with
  `pgrep -x`**: if either is missing it kills both (and the network and
  Bluetooth daemons) and starts both again. `rcK` stops `S??*` in reverse
  order with `stop`. Stock's own shutdowns (idle power-off, the empty
  battery, a long Power press) are `poweroff -f`, which syncs and powers off
  **without** `rcK`: nothing in boot depends on `stop` for durability (every
  change of state is written atomically when it happens). The card is not
  mounted while `rcS` runs. `/sbin` comes before `/usr/bin` in the `PATH`
  stock's scripts see (below).
- diskOS: its 1.2.0 release supports V2.57 and was reviewed in the emulator
  project (snowsky-disc-qemu `research/docs/reports/diskos-v257.md`): its UI
  runs and plays through stock's player there, but its image patches
  `fiio_init.sh`, decides the boot in its own `S96` hook and starts the player
  through its own link, which a `ui` package of this layer replaces ("Acceptance: two independent packages").
- Keys (diskOS, validated on a device 2026-08-13): a key held from power-on
  is invisible to the input layer (`mq_player` grabs `event0`; `EVIOCGKEY`
  sees no edge before the input core). The pin level is readable through
  `/dev/mem`: X2000 GPIO port B at `0x10010100`, register `PxPIN`, active
  low; bit 13 Volume Up, 14 Volume Down, 15 Play. Volume Down with USB at
  power-on is the chip's mask ROM (never a boot-layer gesture). The source
  is the stock V2.57 kernel (reviewed offline 2026-10-03, [kernel
  review](../nand/nand-kernel-review.md#keys)): its board tree's `x2000_key` node
  puts Volume Up, Volume Down and Play on GPB13, GPB14 and GPB15, and its
  key driver takes a raw level of 0 as pressed; `kernel_review.py` refuses a
  kernel whose tree moves Volume Up or Play. Confirmed on the owner's V2.57
  player (2026-10-03, read-only over the engineering USB console;
  `work/device-read/key-read.json`, ignored): resting word `0xF6EFF327`, and with each key held 20 of 20 reads
  gave Volume Up `0xF6EFD327` (bit 13), Volume Down `0xF6EFB327` (bit 14)
  and Play `0xF6EF7327` (bit 15), active low. Port B also carries the
  charger, card and power-detect pins (GPB0, GPB6, GPB20), so its whole word
  varies (`0xF6EFE127` was the V2.40 read); boot reads bits 13 and 15 only.
- Stock's player can delete the mounted card (read in the V2.57 `mq_player`
  and run on the guest, 2026-10-03; diskOS 1.1.3 found the same on V2.09,
  V2.28 and V2.40). Its mount routine (`util/src/mount_storage_dev.c`,
  `0x4c42b8`) runs `umount /tmp/sdcard`, ignores the answer and runs
  `rm -rf /tmp/sdcard` (`0x4c4390`–`0x4c43f4`); it is called from
  `on_sdcard_event` (card events) and from `loop_mode_handle_thread` (mode
  changes). While anything holds a file on the card open (a server
  streaming a track, say) the unmount fails and the removal empties the
  mounted card: on the guest one open file and a card event took a card
  from three files to none. Stock's UI is built with the same routine.
  Stock starts both programs by name through `PATH` (`fiio_init.sh`, its
  first start and its watch loop), and BusyBox 1.31.1's `sh` finds `rm`
  through `PATH` (checked on the guest), so a guard first in their `PATH`
  takes the removal (below, "The card guard"). The removal also follows a
  failed unmount when stock's player starts, because it unmounts and mounts
  the card at each start: on the guest a restart of stock's player in stock
  mode ran it twice while the mount kept its id, and the guard refused it
  both times (2026-10-03). A card event with no card file open leaves the
  card whole. The guest ran combined-010's image, which has no guard and was
  then on the owner's player: with its gateway streaming a track, one card
  event emptied the card (four files of four, read from the backing image with
  the guest off).
- Read on the owner's V2.57 player (2026-10-03, over the console;
  `work/device-read/menu-facts.json`, ignored):
  - Stock's `mq_player` owns the hardware watchdog: `cmd_watchdog start
    10000` when it starts, fed by its own thread, stopped on a clean exit;
    `mq_ui` never touches it. Once it has started, 10 s without a player
    reset the device.
  - `fiio_init.sh` starts `mq_ui`, then `mq_player` 2 s later. Its loop
    checks both every 5 s; when either is gone it kills both, with the
    Wi-Fi and Bluetooth helpers (`udhcpc`, `wpa_supplicant`, `bluetoothd`,
    …), turns the backlight off and starts them again the same way; the new
    player lights the screen. The backlight is lit from power-on (the boot
    logo, also in USB Boot).
  - The player holds `event0` and gets the keys there: Volume + `0xfb`,
    Volume − `0xfc`, Play `0xfa`; the UI holds `event1`. A process that takes
    `event0` (`EVIOCGRAB`) gets every key and the player none; after the
    release the player handles them as before (a test program from `/tmp`).
  - The power key (GPE31, the same `x2000_key` driver) reports on `event0`
    too, as gestures: `0x103` for a press and `0x108` for a hold. Stock's UI
    answers them with its standby and its power-off (`poweroff -f`), as
    snowsky-disc-qemu reads stock's UI. While the menu asks, neither stock's
    UI nor its player runs, so only the menu can answer the hold ("The
    menu's turn"). The kernel reports a hold when it detects it (value 1),
    repeats it about every 40 ms and sends the hold's own code with value 0 at
    the real release; a power-off while Power is still held can start the
    player again at once, and a hold of about 6 s with no USB cable resets
    the RTC (discfw's [`docs/HARDWARE.md`](https://github.com/olegantonyan/discfw/blob/main/docs/HARDWARE.md)
    and [`docs/STOCK_KERNEL.md`](https://github.com/olegantonyan/discfw/blob/main/docs/STOCK_KERNEL.md),
    "Buttons", read 2026-12-10). Our own reading on the device is still to
    come, and the emulator does not model it (the guest stops). A power key
    held for about ten seconds switches the player off in hardware.
  - Idle: 71 of 117 MiB available, no swap; `mq_ui` 16 MiB resident (24 at
    its peak), `mq_player` 9 (12).
  - `/usr/data` (UBIFS on the 83 MiB `userdata` partition) had 58 MiB free
    of 67.6 before any package was installed. `/dev/mem` is present, which
    the key read needs.
- The emulator (snowsky-disc-qemu `d7f1b9b`, now `690a55c`) runs stock's `rcS`,
  `fiio_init.sh` and its watch loop, models the port B word in `/dev/mem`
  with keys held from power-on, and power events (reboot and off through
  `rcK`, a cut, `poweroff -f`), with `/usr/data` as an 83 MiB file system.
- Settled on the guest (2026-10-02):
  - `PATH`: `rcS` sources `/etc/profile`, so the hooks and `fiio_init.sh`
    see `/bin:/sbin:/usr/bin:/usr/sbin` (corrected in the emulator's
    stock-init guest; BusyBox init's own `PATH` is
    `/sbin:/usr/sbin:/bin:/usr/bin`). Either way `/sbin` comes before
    `/usr/bin`, and stock has no `mq_ui` outside `/usr/bin`: a `/sbin/mq_ui`
    takes stock's launches without changing a stock file (run in the
    emulator's stock-init guest; the device remains).
  - The library's databases (`song.db`, `dic.db`, `sysconfig.db`,
    `theme.db`) are open in `mq_player`, none in `mq_ui`: replacing the UI
    leaves the library and the server's data level with the player.
  - "Reset all" (System settings) involves no MCU (snowsky-disc-qemu
    `research/docs/reports/reset-all.md`, read in both programs and run in a
    stock-init guest): it rewrites `wpa_supplicant.conf`, removes the Wi-Fi
    and Bluetooth folders, `song.db` and `theme.db`, resets the settings row
    and reboots through `rcK`. `/usr/data/disc-boot/` and the packages' data
    stay; had they gone, boot would run no package and the user would install
    them again with Play.

## Modes and gestures

| At power-on | Effect |
| --- | --- |
| Nothing | The persisted default mode (after installation: `platform`) |
| Volume Up | The other mode, for this boot only |
| Play (with or without Volume Up) | Recovery: install the packages staged on the card, then `platform` |

- `stock`: boot starts no package and leaves the UI launch to stock. The USB
  console still follows its marker, so a broken platform stays repairable.
- `platform`: boot starts the installed `controller` package and the
  services ("Roles") and, for an installed `ui` package, launches it instead
  of stock's `mq_ui`.
- A failed or unavailable key read counts as "not held"; it never switches.
- **Boot-loop guard:** a platform boot with an installed controller or `ui`
  package (or a recovery) counts as unconfirmed until the controller and the
  chosen UI have confirmed their packages (services never count: one that
  fails stops alone); with 3 counted and the default `platform`, boot chooses
  `stock` (reason `boot-loop`). A key still chooses (Volume Up, Play). Stock
  boots are not counted. Confirming means running 180 s in that boot: a
  version restored by a rollback is marked confirmed at once, yet the count
  clears only after it has run its 180 s again (seen on the guest). Once the
  guard has chosen stock, every start without a key stays in stock (stock
  boots are not counted, so the count stays); a start with Play brings
  `platform` back, and the count then clears as soon as the controller and the
  chosen UI are ready, when both were confirmed before, else when they are
  confirmed. This was the owner's way back to the menu after six quick
  restarts (2026-10-07).
- The default is changed by a package's request (below) or by the console;
  there is no card file for it.

`disc-boot early` (the `S22disc-boot` hook, after `S21mount_ubifs`) reads
the keys and decides once; `/run/disc-boot/boot.json` keeps the decision for
the rest of the boot.

## Roles

Boot API 2 (owner, 2026-10-08/09) has four roles:

- `controller`, at most one: the server (snowsky-disc-server). It owns the
  player's protocol, listens on the network and updates itself through its
  manager. It lives in `controller/`; its status is `controller.json`.
- `service`, any number with distinct names: background jobs (disc-health,
  disc-network) that listen on no network port and report through a status
  file of their own. Each has its own slots, state and requests in
  `service/<name>/`, its own lifecycle, an autostart flag and limits
  ("Lifecycle of a controller or service package"). Listening on no port
  is a rule of the catalog's acceptance; boot does not enforce it.
- `ui`, any number with distinct names: one of them, or stock's UI, runs
  instead of stock's `mq_ui` in each platform boot; stock's `mq_player`
  always stays ("Several UIs and the boot menu").
- `menu`, at most one: asks at power-on which UI runs.

### From boot API 1

Boot API 1 (the boot layer up to 2.57.6) had one `service` role, the
server, in `service/`. The move needs no reinstallation:

- The first boot of a boot program of API 2 renames `service/` to
  `controller/` (one rename, under the state lock) and says so in the boot
  log (`layout: service/ of boot API 1 became controller/`). When
  `controller/` is there already (a boot layer of API 1 ran in between),
  `service/` stays as it is and the log says so.
- A package of boot API 1 with the role `service` (disc-server up to
  2.57.5) is the controller: installed, verified and run as one, and told
  the role it names (`DISC_BOOT_ROLE=service`). While it runs, boot writes
  its status to `service.json` as well, where that server reads it.
- That server checks its updates with `disc-boot verify service DIR`: a
  controller's package passes as `service` too, so it can take its next
  version, which names the `controller` role with `bootApi` 2 and reads
  `controller.json` (boot then removes `service.json`). It finds every other
  path in its environment, so its binary needs no change for the move.
- On the card, `.disc/boot/install/service/` holding a `package.json` itself
  is the controller as the installers up to 2.57.6 staged it; beside
  `install/controller/` it is refused. The installers of boot API 2 stage
  the controller in `install/controller/` and remove that old folder.
- A service names `bootApi` 2: a `service` package of `bootApi` 1 is the
  controller, and staged as a service it is refused.

## Packages

A package names its role ("Roles"). Distributed as a zip; staged and
installed as a folder with `package.json`:

```json
{
  "schema": 1,
  "name": "disc-server",
  "version": "2026.10.02-05a1422",
  "role": "controller",
  "bootApi": 2,
  "arch": "mips32el-linux-static",
  "profiles": ["2.57"],
  "entry": "bin/disc-server",
  "args": [],
  "ready": 30,
  "files": {
    "bin/disc-server": { "size": 4844948, "sha256": "…", "mode": "0755" }
  }
}
```

- `name` `[a-z0-9-]{1,32}`; `version` 1–64 characters; every string is
  printable ASCII (`\uXXXX` escapes are refused); a key given twice is
  refused; keys boot does not know are ignored.
- `bootApi` is the lowest API the package needs (2 for the controller and a
  service, which API 1 does not know); `arch` must be boot's own
  (`mips32el-linux-static` on the player); `profiles` lists the firmware
  profiles (`2.57`) the package supports, 1–8 of them; `ready` is 1–120
  seconds (30 when absent); `args` at most 32 strings of up to 256 bytes.
- Every file is listed with its size, lower-case SHA-256 and mode `0755` or
  `0644`; a path is relative, at most 8 folders deep and 200 bytes, of
  letters, digits and `._+@-`, without `.` or `..`. The entry is a listed
  `0755` file. A slot holding anything unlisted (besides `package.json` and
  folders), a link or a special file is refused.
- Bounds: manifest 64 KiB, 256 files, 32 MiB per package; an installation
  checks free space first and keeps 16 MiB of `/usr/data` for stock.
- `memory`, optional, 1–64 MiB (16 when absent): a service's address space,
  set as its process's `RLIMIT_AS` before the entry starts, so that a
  background job never crowds stock's audio (owner, 2026-10-09). The other
  roles have no such bound; their manifests follow the same rule.
- A `ui` or `menu` package's entry is named `mq_ui`, because stock's watch
  loop finds the UI by that exact name (the menu runs in its place); an entry
  that starts another program starts it as `mq_ui` too ("Process names").
- `title`, optional, 1–32 printable ASCII: the name a boot menu shows for
  the package (owner, 2026-10-03); without it the menu shows `name`.
- `homepage`, optional: the project's page, an `https://` address of at
  most 200 bytes, of letters, digits and `.-` in the host and
  `._~%+@:/-` in the path, without a query or a fragment
  (`https://github.com/eudj1n/snowsky-disc-server`). Every public package
  names one (owner, 2026-10-06: preparing the public releases). Boot never
  acts on it: it names it in the role's status and in `ui.json`'s
  `installed`, and leaves out one that breaks the rule rather than refuse
  the package (an older boot program ignores the key, so a package that
  carries it needs no newer one); `scripts/package.py` and
  `scripts/catalog.py` refuse a malformed one, and the server's manager
  shows it as a link.
- A `ui` package may name `player`, a listed `0755` file: its own launcher
  of stock's player (diskOS's sets up its card protection there and tells
  its UI so). Boot runs it as `mq_player` while that package's UI runs (not
  after a fallback to stock's UI), with the package's environment; it must
  end in stock's player started as `mq_player`
  (`exec -a mq_player /usr/bin/mq_player "$@"`, "Process names")
  and never keep the player from starting:
  when stock restarts the pair, the watchdog the previous player started
  keeps running, and 10 s without a player reset the device.
  A controller or service package with `player` is refused.
- A package may carry its own shared libraries in `lib/`; boot puts that
  folder ahead of stock's `LD_LIBRARY_PATH`. Helper programs (diskOS's SSH
  tooling, say) are ordinary listed files of the package, found through
  `$DISC_BOOT_SLOT`, never installed into the rootfs.
- `disc-boot verify ROLE DIR` checks a folder as boot would (manifest, fit,
  every file) and answers in JSON: a server checks a staged update with it
  before asking for its activation (`service` takes a controller's package
  too: "From boot API 1"). On a computer, `scripts/package.py`
  writes a folder's `package.json`, checks it with the same rules and
  messages, zips it and stages it on a card.

## Catalogs

What the installer offers comes from catalogs, in a cascade (owner,
2026-10-03): this repository's `catalog/packages.json` names the boot
layer's packages, and a server package carries `catalog/apps.json`, the apps
it offers for the card's `Apps/` (snowsky-disc-server, "Apps"). Apps stay on
the card and the server's manager installs them; a catalog only names them.
Contributed packages and apps join a catalog as entries after the same
acceptance, never as files kept here.

One form for both (`schema` 1, `kind` `packages` or `apps`, `entries`):

- `name`, `version`, `license`, `default` (offered selected), `notes`
  (optional), `verified` (at least `date` and `acceptance`; for a package
  also the boot build, the emulator and the firmware it was accepted with).
- `source`: the archive, `{"url": <https address or null>, "sha256", "size"}`.
  The digest is the identity: the installer takes a local file with that
  size and digest, or downloads the url (null until it is published) and
  keeps it only when both match.
- Or, for a package built on the user's computer from someone else's
  release, a recipe: `{"recipe": "diskos-release", "archives": [...],
  "member", "memberSha256"}`. diskOS's own release carries its UI as
  `payload/mq_ui` in its installer archives (tar.gz), its fork Disco!'s as
  `mq_ui` at the root of its complete zip; the installer takes it from any
  listed archive (a tar.gz or a zip, told apart by its content), checks its
  digest and adds the boot layer's entry (the boot choice diskOS 1.2.x and
  Disco! 2.6.x expect), so nothing of either is redistributed from here
  ([packages/diskos.md](../packages/diskos.md)).
- A package entry adds `role`, `profiles`, `bootApi` and an optional
  `title`; an app entry adds `api`, the server API it needs. Either may
  name its `homepage` (the rule of `package.json`); a recipe passes it on
  to the package it builds.

`scripts/catalog.py` checks a catalog of either kind and turns an entry into
a package folder checked as `disc-boot` checks it.

## Slots and state (`/usr/data/disc-boot/`)

```text
/usr/data/disc-boot/
  state.json            {"default": "platform"|"stock", "unconfirmed": n,
                         "ui": "<name>"|"stock"|null, "next": "<name>"|"stock"|null}
  controller/a/ controller/b/  the two slots of the controller
  controller/state.json {"current": "a"|"b"|null, "confirmed": bool, "previous": "a"|"b"|null,
                         "previousManifest": "<sha256 of its package.json>"|null}
  controller/request    a package's request, written atomically
  service/<name>/…      the same for each service, under its name; its state.json
                        adds "autostart": bool (true when absent)
  menu/…                the same for the menu role
  ui/<name>/…           the same for each ui package, under its name; ui/<name>/remove
                        a removal another package asked for, done at the launcher's next start
  data/<name>/          a package's own persistent data, kept across updates
  boot.log, boot.log.1  the boot log: each boot's id and uptime, the early
                        decision's output and exit status, boot.json, each start
                        of the pair by the wrappers and the start hook's status,
                        and the boot program's decisions ("What the boot log
                        keeps"); 256 KiB, then boot.log.1 (the early hook rotates it)
```

Every change is a new file, synced, then renamed into place (UBIFS keeps a
rename atomic through power loss); changes of state happen under a lock. A
slot is tentative until confirmed; `previous` is the last confirmed slot,
the one a rollback returns to, and `previousManifest` the SHA-256 of its
`package.json` when it became so. The previous slot is the inactive one, so
a package that stages an update there replaces that version: boot then
rolls back to it neither on request (`rollback refused: the previous version
was replaced`) nor when a tentative version fails (that one stops and says
why). A server stages updates only while its own version is confirmed. An
unreadable state runs nothing for that role and says so.

## Lifecycle of a controller or service package

1. Start (`disc-boot start`, the `S99disc-boot` hook, which returns at once):
   a supervisor process for each package, the controller's first and each
   installed service's once the controller is ready or settled otherwise
   (none installed, failed, restarting), at most 120 s later. Each verifies
   its current slot (manifest, fit, every file and its mode), then runs the
   entry in a session of its own with the arguments and the environment
   below, in `$DISC_BOOT_DATA`, at a lower priority than stock: `nice` +5
   for the controller, +10 for a service, whose address space is bounded by
   its `memory`. A service whose `autostart` is off does not start (its
   status says `disabled`); the menu's Services screen changes the flag,
   from the next start.
2. **Ready:** the package creates `$DISC_BOOT_RUN/ready` within `ready`
   seconds, or boot stops it and counts a failure.
3. **Confirmed:** ready and still running 180 s later; a tentative slot
   becomes the confirmed one and, once the controller and the chosen UI are
   confirmed, the boot-loop count clears. Only the slot that ran is
   confirmed: a version installed over a running one (the menu's
   installation) is not confirmed by the run of the one before. The
   supervisor looks at the role's state each second; when another slot has
   become the current one, it stops the running package and starts that slot
   at once, as the recovery's installation would have, under its own
   confirmation (the owner's player, 2026-10-09: two services installed from
   the menu ran their previous version on, which then confirmed them). A service's failures never count
   for the boot-loop guard: a failing service stops alone, with the reason in
   its status, and the player, the server and the UI run on.
4. **Failures:** a tentative slot gives way to the previous confirmed one at
   its first failure (or stops, with the reason, when there is none). A
   confirmed one restarts after 2 s, at most 3 times in 10 minutes, then
   stays stopped and the status says why (stock keeps working).
5. **Stop** (`disc-boot stop`, from `rcK`): SIGTERM to each package's
   session, 5 s, then SIGKILL.

Timings are initial values, tuned on the guest and the device.

### Requests from a package

A package writes `$DISC_BOOT_REQUEST` (JSON, atomically, at most 4 KiB) and
exits:

- `{"action": "activate"}`: the inactive slot (`$DISC_BOOT_INACTIVE`, which
  the package filled and checked itself) becomes the tentative current one;
  boot verifies it again first and refuses it whole otherwise.
- `{"action": "rollback"}`: back to the previous confirmed slot.
- `{"action": "default", "mode": "stock" | "platform"}`.
- `{"action": "remove", "purge": false}`: the role's slots and state go;
  `purge` also removes `data/<name>/`.

A service asks only about itself: `activate`, `rollback` or `remove` (all of
its `service/<name>/`); any other request from it is refused.

Boot applies a request only after the package has exited, removes the file
and records the outcome (`lastRequest`) in the role's status; a refused or
unreadable request changes nothing, and the current package starts again
without a failure counted. The `ui` role's requests apply at the launcher's
next start (stock restarts the UI, and with it the player, when it exits).

## The `ui` role

Three pieces keep stock's UI independent of the boot program (and two more
do the same for its player):

- `/sbin/mq_ui`, a shell script ahead of `/usr/bin` in the `PATH`
  `fiio_init.sh` runs with (its first start and every restart from its watch
  loop): it starts the launcher only when `/run/disc-boot/ui-launch` exists,
  and stock's `/usr/bin/mq_ui` otherwise, either as `mq_ui`
  ("Process names").
- `/run/disc-boot/ui-launch`, written by `disc-boot early` only in `platform`
  mode with a `ui` package installed (and by a recovery that installed one).
  In `stock` mode, after Volume Up, without a package or when the boot
  program fails before deciding, stock's UI starts without it.
- `/opt/disc-boot/mq_ui`, a link to `disc-boot`, which acts as the launcher
  by that name: it applies a pending request, checks the slot and execs the
  package as `mq_ui`. A forked watcher waits for `ready`, then confirms the
  slot after 180 s of running; a package not ready in time is killed, so
  stock's loop starts again. After 3 starts within 2 minutes without
  confirmation a tentative package gives way to the previous one; otherwise
  the launcher falls back to stock's UI for the rest of the boot
  (`/run/disc-boot/ui/fallback`), since every crash also restarts
  `mq_player`.
- `/sbin/mq_player`, the same kind of script for stock's player: with
  `ui-launch` and no fallback it starts `/opt/disc-boot/mq_player`, another
  link to `disc-boot`, and stock's `/usr/bin/mq_player` otherwise, either
  as `mq_player`. By that
  name the boot program checks the `ui` slot and execs the package's
  `player` launcher as `mq_player`, through the link
  `/run/disc-boot/ui/mq_player` (the process takes its name from the path
  executed, and its `argv[0]` is `mq_player`); without one, or when anything fails
  (stock mode, an unreadable state, a slot that fails its check), it execs
  stock's player at once and says why in `/run/disc-boot/ui/player.json`.
  Every crash of the player restarts the UI too, so the UI's own count of
  starts bounds a launcher that fails.
- The wrappers fail open. Nothing they do before the `exec` (the boot log's
  line, the `player-ran` mark) may keep stock's program from starting, so
  each of those steps is a plain command whose failure is ignored. A POSIX
  shell (BusyBox ash, dash) ends a script when a redirection on a special
  built-in such as `:` fails; the first image's player wrapper did that
  without a run folder (2026-10-04). `tests/conformance/test_wrappers.py`
  checks both wrappers under dash, BusyBox 1.31.1 ash and bash in POSIX mode.
  When the boot program cannot run at all, stock runs and the early hook's
  log says `Permission denied`, `early exit 126` (the guest, 2026-10-05).

### Stock's order after the menu

`fiio_init.sh` starts stock's UI, then its player 2 s later, and the two then
share a `flock` of `/usr/data/fiio/process_lock.txt` (a blocking `LOCK_EX`)
and their POSIX queues (`/dev/mqueue/ui`, `/dev/mqueue/player`). When the menu
answers, the UI starts at once in the menu's process; the player's launcher,
which waited for the answer, starts stock's player 2 s after it, so the pair
keeps stock's order (owner's player, 2026-10-05/06: stock's UI hung on its
logo once and died at every start of the pair twice after the menu's choice).

### What the boot log keeps

Besides the early hook's and the wrappers' lines, the boot program adds to
`/usr/data/disc-boot/boot.log`, with the uptime, each line on the disk
(`fsync`) before it goes on, so a power-off loses none:

- every change of a role's state (`menu asking`, `ui/<name> confirmed`,
  `service failed: …`), what the player's launcher starts and why, the choice
  each UI launcher reads and each start of stock's UI or player;
- in platform mode, at each start of the pair, the last lines the previous UI
  wrote (stock's UI keeps no log of its own; stock's player keeps
  `fiio_player.log`), the kernel's fatal-signal lines (`print-fatal-signals`;
  the last 8 new ones, with a count of those left out),
  the holders and waiters of stock's process lock (`/proc/locks`), processes in
  uninterruptible sleep and stock's queues. The UI's output goes to
  `/run/disc-boot/out`, a tmpfs of 1 MiB of its own: a full one refuses writes,
  which no program dies of. The player's output stays where stock sends it: the
  emulator waits for its network thread's line there.

The log is in `/usr/data` because nothing else keeps an early boot's lines
through a reset (owner, 2026-10-05): `/run` is a tmpfs; the card's boot
report waits 45 s; the card is mounted later by stock's player, which
remounts it at each of its starts, and a FAT file system written through
resets is at risk. `/usr/data` is UBIFS, mounted by `S21mount_ubifs` before
`S22disc-boot` opens the boot's section. Every logging step is a plain
command whose failure is ignored.

### Process names

Stock's watch loop (`fiio_init.sh`) finds the pair with `pgrep -x mq_ui` and
`pgrep -x mq_player` every 5 s and, missing either, kills both and starts
them again. BusyBox's `pgrep` (1.31.1 on the player) matches `argv[0]`
first and the process name only when the pattern is nowhere in `argv[0]`:
a program started by its path (`/usr/bin/mq_ui`) is not found, and the
loop restarts the pair every few seconds, with stock's player killed before
it handles a key (the owner's player, 2026-10-04 and 05, both images:
`docs/dev/observations/first-write-observation.md`). So whatever runs as the UI or the player
is started from a file of that name (the kernel takes the process name from
the path executed) with `argv[0]` `mq_ui` or `mq_player`:

- the wrappers start the launcher or stock's program from its own path with
  `exec -a` and the bare name (BusyBox ash, the player's shell, has it; a
  shell without it, such as dash, starts by the path); the path stays the
  program's, so the kernel's process name is right and the emulator, which
  finds stock's player by `/usr/bin/mq_player` in `cmdline`, still finds it;
  the card guard stays first in the started program's `PATH`;
- the boot program passes the name itself (`execv` with `argv[0]` set);
- a package does the same: `exec -a mq_player /usr/bin/mq_player "$@"` in a
  script (diskOS's entry does so for its UI), `argv[0]` set in a program.

Under qemu-user `cmdline` begins with the interpreter, so `pgrep` on the
guest always falls back to the process name and cannot show this;
`tests/integration/boot_guest.py` reads `argv[0]` from `cmdline` (its third
field there) and checks the pair the way the player's `pgrep` does, and
`tests/conformance/test_wrappers.py` checks the wrappers' `argv[0]` with
compiled stand-ins.

## Several UIs and the boot menu (multi-boot)

Designed 2026-10-03 (owner's decision 6) and built the same day in the boot
program (`tests/conformance/test_boot.py`); its guest acceptance comes before
the image is first written to a device. Several `ui` packages can be installed and each boot runs
one of them or stock's UI; a `menu` package, when installed, lets the
user pick at power-on. Only the mechanism is in the image (the choice, the
launchers, the fallbacks); the screen that asks is a package and changes
without USB Boot. That package is ours, `disc-menu`, built and released with
this repository and staged by the installer by default (owner's decision 7);
any `menu` package fits the same contract. Boot works without one: the
default or a `ui-next` choice runs. Nothing had been released, so the API
stayed 1 and the single-package layout got no migration (boot API 2 later
moved the server to the `controller` role: "From boot API 1").

### Packages and storage

- `ui`: any number of packages with distinct names, within `/usr/data`'s
  bounds (an installation still keeps 16 MiB for stock). Each has its own
  slots, state and requests: `ui/<name>/a/`, `ui/<name>/b/`,
  `ui/<name>/state.json`, `ui/<name>/request`; `data/<name>/` as today.
- `menu`: at most one, in `menu/a/` and `menu/b/`, verified,
  installed and rolled back like a `ui` package; its entry is named `mq_ui`
  (stock's loop watches it by that name) and it has no `player`.
- `state.json` gains `ui`, the default (a `ui` package's name or `stock`),
  and `next`, a choice for the next platform boot only, or null.
- A `ui` package lives under its name: one installed or activated under
  another name is refused ("the package is named …").

### The choice

Each platform boot runs one UI, recorded in `/run/disc-boot/ui/choice.json`
(`ui`: a name or `stock`; `by`; a note), taken from the first of:

1. The menu's answer for this boot (`by: menu`).
2. `next`, which `disc-boot early` consumes (`by: next`).
3. The default (`by: default`); without one set, the first installed `ui`
   package by name, and stock's UI when none is.
4. Stock's UI when the chosen package is not installed (`by: fallback`, with
   the reason). A package that fails its check falls back as in "The `ui`
   role".

`disc-boot early` settles 2–4; the menu can still choose before any UI
runs. With stock's UI chosen and no menu, boot gives the launcher no
permission: stock's UI starts from the wrapper alone, as without packages. Volume Up at power-on still means stock *mode* for this boot (no
package runs, nor the menu) and Play still installs from the card; the
menu's `stock` entry is stock's UI with the controller and the services running.

### The menu's turn

- In `platform` mode, with a menu installed and no choice by `next`, the
  `mq_ui` launcher starts the menu first. `/run/disc-boot/ui/choices.json`
  lists `{"ui": "stock", "version": "<firmware profile>"}` first (owner,
  2026-10-09: FiiO's own interface leads, so the project does not look built
  around diskOS, a project of its own), then every installed `ui` package
  (`ui`, `title` or else its name, `version`, `confirmed`), and the
  `default` of this boot.
- The menu writes `$DISC_BOOT_RUN/choice` (`{"ui": "<name>"|"stock"}`)
  atomically and hands over (owner, 2026-10-03): it execs
  `$DISC_BOOT_LAUNCHER`, the UI launcher, in its own process, which checks
  and records the answer and starts the chosen UI at once. Everything the
  menu opened must close on that exec (`O_CLOEXEC`), its hold of `event0`
  with it.
- The menu answers `{"ui": "poweroff"}` for the power key held (code
  `0x108` from `event0`; owner, 2026-10-06) once it is let go (the hold's
  release; owner, 2026-12-10), never while boot installs, and not for a hold
  that began before the menu started:
  boot syncs the disks and switches the player off as stock's UI does
  (`poweroff -f`, no init scripts). The menu writes each key's code to its
  output.
- A valid answer becomes the default UI (`state.json`'s `ui`; owner,
  2026-10-07): the menu starts on it at the next power-on and its countdown
  takes it, with no setting of its own; a package's `ui-default` request
  still sets it too. `menu.json` keeps the menu package's name, version and
  page once it has answered.
- At the boot's first start of the pair no player has run yet, so no
  watchdog runs (stock's player starts it): `/sbin/mq_player` waits for
  the choice (at most the menu's time and 10 s more) and then starts the
  chosen UI's `player`, or stock's. The pair is never restarted: the
  screen stays lit, Wi-Fi and Bluetooth stay up. Once a player has run in
  the boot (`/run/disc-boot/player-ran`, marked by every start of a player,
  the wrapper's own start of stock's included), stock's player starts at
  once beside the menu, and when the chosen UI brings its own `player` the
  launcher exits instead of starting it, so that stock's watch loop
  restarts the pair (within its 5 s check and 2 s between the two, inside
  the watchdog's 10 s; dark until the new player lights the screen).
- A menu that exits after answering, rather than hand over, gets the pair
  restarted by stock's loop the same way; the answer stands.
- It may answer at once (a remembered choice, a timeout of its own). Boot
  stops it 60 s after its start or the owner's last use, and takes the
  default: the menu counts each key, each touch and each second of an
  installation it shows in `/run/disc-boot/menu/active`, and each change
  gives it 60 s again (the owner's player, 2026-10-09: the menu was stopped
  while its screens were being read); the player's wait for the choice
  follows the same count; an exit without a valid answer
  counts as a menu failure, and after 2 in one boot the default runs
  without it. Its exits are never counted against a `ui` package; a valid
  answer confirms a tentative menu version (it does not run 180 s), and
  a failing tentative version gives way to the previous one.
- The keys drive it. When stock's player runs beside it (a player ran
  earlier in the boot), the menu takes `event0` for itself (`EVIOCGRAB`),
  since that player reads the same keys there and would otherwise change
  the volume or start playback; taking it when no player runs is harmless.
  A key already down when it starts counts only after its release. Stock's
  key driver reports Play's gestures (single `0xfa`, double `0x10d`, hold
  `0x10c`) when the key is let go, so after a start with Play (`boot.json`'s
  reason `recovery`) Play's gestures in the first 2 s the menu can answer are
  the recovery's release, not an answer (2026-10-07); Volume and the touch
  panel are not held back. The touch panel (`event1`) is the UI's own and
  may choose as well.
- Its countdown to the default is its own; `disc-menu`'s is 5 s (owner,
  2026-10-03).

### Requests

- From the controller, a `ui` package or the menu: `{"action": "ui-default", "ui": "<name>"|"stock"}` and
  `{"action": "ui-next", "ui": "<name>"|"stock"}`; a name that is not
  installed is refused. Our server's page can offer both.
- `{"action": "remove", "purge": bool}` keeps its meaning for the package
  that asks. `{"action": "ui-remove", "ui": "<name>", "purge": bool}` from
  the controller or the `menu` package removes another `ui` package (the
  server's manager); removing the default makes `stock` the default.
- Requests about the choice apply to the next boot; a removal applies at
  the next start of the launcher, never under the running UI. Since the
  controller keeps running, `disc-boot early` and each start of the launcher
  also take the requests about the choice (`ui-*`) that any package left,
  before anything of a package starts.

### The menu's screens

The owner's concept (2026-10-07): the server manages only its own web apps
and its own updates; the boot layer's packages (menus, interfaces, services)
are installed and removed in the menu on the player, and boot stays the only
installer. The server's manager shows these packages read-only. Play at
power-on stays the recovery.

The owner's decisions of 2026-10-09. The menu has three
screens; the second and the third are rows at the end of the first list
("Services ›", "Packages ›"), and each of them begins with "‹ Back":

- **Start with**: the UIs, as above. While a package waits on the card
  (staged, and not refused at its last installation), the countdown stands
  and a row "N on the card" opens Packages.
- **Services**: each installed service with its autostart, which Play turns
  on or off, from the next start on (boot reads it when it starts the
  services). With disc-network installed, a row "Wi-Fi networks ›" opens its
  networks (owner, 2026-10-11): those its report names, each connected, in
  range or neither; Play asks and a second Play within 5 s has disc-network
  forget one. Before disc-network runs (it starts after the controller), the
  screen says so and holds only "‹ Back", which returns to Services.
- **Packages**: the packages staged on the card, each installed by Play as the
  recovery installs it (its progress in `install.json`, on the menu's ring);
  then the `ui` and `service` packages: Play asks and a second Play within
  5 s removes one with its data, a `ui` package at the launcher's next start
  (the menu's hand-over), a service at the next start before the services
  run; last "Everything ours", with two questions: at the next start, before
  anything of ours runs, boot removes everything in `/usr/data/disc-boot` and
  the card's `.disc` folder (music and `Apps` stay). The network disc-network
  last put in stock's place stays in stock's configuration, as one stock
  connected to would (it keeps one network). The controller and the menu are removed only with everything
  ours or by the installer.
- Play at power-on stays the recovery: it installs everything staged without
  asking.

`ui/choices.json` (at most 8 KiB), written by the launcher before the menu's
turn and again after each command, adds what these screens show:
`services` (`[{name, title, version, autostart, removing}]`), `packages`
(`[{role, name, title, version, removing}]`) and `staged` (`[{folder, role,
name, title, version, refused}]`; the card read where stock mounted it, or
through a read-only mount of the boot layer's own for the look; when the
device is already mounted with other flags, a second read-only mount is
refused, since a second mount shares the superblock and must take its flags
(the guest, 2026-10-09), and the look then mounts the card with the
recovery's flags, and only reads). The menu
changes things through the boot program (`$DISC_BOOT_PROGRAM`), whose
commands answer `{"ok", "note"}` and write `ui/choices.json` again:
`autostart <service> on|off`, `remove ui|service <name>`, `install <folder>`
(a folder `staged` names, such as `service/disc-network`) and
`remove-everything`. The networks are disc-network's, not boot's: the menu
reads its report (`service/disc-network/status.json` under
`$DISC_BOOT_STATUS`, again each second while the screen shows) and asks it
directly, writing `{"forget": "<id>"}` (the report's id) to
`service/disc-network/forget.json`, which disc-network takes at once
([disc-network](../packages/network.md#forgetting-one-network)).

### Failures and the boot-loop guard

- Confirmation, rollback and fallback stay per package, as in "The `ui`
  role": a tentative version of the chosen UI gives way to its previous
  one, otherwise stock's UI runs for the rest of the boot (never another
  package).
- The boot-loop count clears once the controller and the chosen UI are
  confirmed (never waiting for a service); the menu's answer is part of the boot, not a condition.
  When both were confirmed before, it clears as soon as they are ready in
  this start: only a package not yet confirmed keeps a start counting until
  its confirmation (2026-10-07: quick restarts of a player whose packages
  were all confirmed reached the guard).

### Recovery, environment and status

- Play installs every staged folder: `.disc/boot/install/ui/<name>/` (several,
  in the order of their names; the folder's name must be the package's) and
  `.disc/boot/install/menu/`. The first `ui` package installed becomes the
  default when there is none. A `package.json` directly in
  `.disc/boot/install/ui/` (the earlier layout) is refused with a note.
- `DISC_BOOT_ROLE` may be `menu`; its `$DISC_BOOT_RUN` is
  `/run/disc-boot/menu/`.
- `ui.json` keeps the chosen UI's status (`stock-ui` when stock's UI was
  chosen) and adds `choice` and `installed` (each package's name, version,
  homepage, slot, confirmed); a status file holds at most 8 KiB; `menu.json` is the menu's role status (`asking`,
  `answered`, `failed`, `absent`); `disc-boot status` adds both and the
  choice.

### Before it is built

- Settled on the device (2026-10-03, "Facts this rests on"): the watchdog
  belongs to stock's player, so the pair's restart after a choice is
  stock's own; the menu may take `event0` and give it back.
- Built and checked in the boot program's conformance tests (2026-10-03).
- Accepted on the guest with probe packages (shell scripts): two `ui` probes
  and a menu probe; a choice by the menu, by `ui-next` and by the
  default; a menu that hangs, fails or answers a name not installed; a
  chosen UI that fails; Volume Up and Play unchanged; the boot-loop guard.
  `boot_guest.py` and `two_packages.py` again on the new layout.
- `disc-menu` with its screen on the guest (emulator `690a55c`, which serves
  static programs' screen and input since snowsky-disc-qemu #54/#55):
  accepted 2026-10-03 with the keys, the countdown and a touch ([development](../development.md#the-boot-menu)).

## The card guard

`/opt/disc-boot/guard/rm` is first in the `PATH` of stock's player and UI
(both wrappers put it there, in every mode, and a `ui` package and its
player launcher inherit it). It refuses an `rm` that names the card's mount
point (from the firmware profile) or a folder above it, in any spelling
(trailing or repeated slashes, `.` and `..`, a relative path, a link); the
mount point itself is removed only when it is an empty folder (`rmdir`,
which a mounted card refuses), which is what stock meant. Everything else,
files and folders on the card included (stock's own file manager deletes
them with `rm -rf`), goes to the real `rm` unchanged. A refusal answers 0, as
stock ignores the answer, and is logged to `/run/disc-boot/guard.log`
(capped at 64 KiB). It guards this removal, not every way to lose data; a
controller or service package starts with its own `PATH` and does not need it.
V2.73's player no longer runs that removal (it unmounts with `rmdir`): the guard stays and
has nothing to refuse there, which the profile says with `stock_card_removal: false`
([V2.73 against the contract](../firmware/v2.73-review.md)).

## Recovery from the card (Play at power-on)

- Staged folders: `.disc/boot/install/controller/`, `.disc/boot/install/menu/`,
  `.disc/boot/install/service/<name>/` for each service and
  `.disc/boot/install/ui/<name>/` for each ui package, each with
  `package.json` and its files (the earlier `install/service/` of the
  controller: "From boot API 1"). The installer or the page puts them there
  (`scripts/package.py stage` places each by its role and name), in the
  order controller, menu, services, UIs.
- The installation comes before the pair (owner, 2026-10-07): stock mounts
  the card only once `mq_player` runs, and the player waits for the
  installation, so boot reads the card where stock mounted it or, within
  90 s, mounts the expected device itself at `/run/disc-boot/card` (`vfat`,
  then `exfat`, `iocharset=utf8`, as stock; one superblock, so stock's own
  mount later is unaffected) and unmounts it after a `sync`. It verifies
  each staged package completely (modes do not count on the card's file
  system), copies it into the role's inactive slot, verifies the copy with
  modes, makes it the tentative current one, removes the staged folder and
  writes `.disc/boot/result.json` (per role, and per name under `service`
  and `ui`: installed, or why not). A refused package stays on the card. The package
  that runs already, byte for byte (the same `package.json`, its slot still
  checking), is not installed again: its slot keeps its confirmation, the
  staged folder leaves the card and the note says "already installed". Each
  step reaches the boot log.
- `/run/disc-boot/install.json` tells the progress:
  `{"state": "waiting"|"installing"|"done", "done", "total", "current"}`.
  With Play the UI launcher always runs (`ui-launch`). It waits for `done`
  (at most 180 s) when no menu asks, and then starts what this boot's choice
  settled with what was installed, stock's UI included; when a menu asks,
  the menu shows the installation, asks nothing until `done` (its 60 s run
  from then), and offers the list boot writes again after it. The player's
  launcher waits for `done` too. The installation stops nothing: with Play
  every `mq_ui` process is the launcher, also before it marks its wait
  (`ui/install-wait`). The packages then run as in `platform` mode.
- Without the gesture boot never installs or runs anything from the card.
  The installer's own session counts as the gesture for the packages the
  user chose on the computer (owner, 2026-10-19): after the first start's
  check it runs `disc-boot install <folder>` for each folder it staged, in
  the recovery's order, over the USB console, then removes the console's
  marker from the card and restarts the player. Boot itself still acts only
  on a command or on Play; nothing in the image changes, so packages cannot
  tell (`bootApi` unchanged).
- Play's timing at power-on stays as it is (owner, 2026-10-08), even though
  it is awkward to press together with the power key. Once the menu is
  installed, its Packages screen installs what waits on the card without
  Play; the first installation goes in over the cable (above), so Play is
  for a player installed without the console's answer, or for a recovery.

## Environment of a package

| Variable | Meaning |
| --- | --- |
| `DISC_BOOT_API` | The boot layer's API version (2) |
| `DISC_BOOT_ROLE` | The role the package names: `controller`, `service`, `ui` or `menu` (a controller of boot API 1 names `service`) |
| `DISC_BOOT_PROFILE` | The firmware profile (`2.57`) |
| `DISC_BOOT_SLOT` | The running slot (read-only by contract) |
| `DISC_BOOT_INACTIVE` | Where an update is staged |
| `DISC_BOOT_REQUEST` | Where requests go |
| `DISC_BOOT_DATA` | `data/<name>/`, persistent; the controller's or a service's working folder and `HOME` |
| `DISC_BOOT_RUN` | `/run/disc-boot/<role>/`, a service's `/run/disc-boot/service/<name>/`; volatile; `ready` goes here, and a service's own `status.json` (at most 4 KiB: what it reports, which the server shows) |
| `DISC_BOOT_STATUS` | `/run/disc-boot/`, the status files below |
| `DISC_BOOT_CARD` | The card's mount point (it may be absent) |
| `DISC_BOOT_PROGRAM` | The boot program (`/opt/disc-boot/disc-boot`), for `verify` of a staged update |
| `DISC_BOOT_LAUNCHER` | The menu only: the UI launcher (`/opt/disc-boot/mq_ui`) it hands over to |

A controller or service package starts from a clean environment (these, `PATH`, `HOME`
and `LD_LIBRARY_PATH`); its standard output and error go to
`$DISC_BOOT_RUN/log`, capped at 64 KiB; standard input is `/dev/null`, and
no other descriptor is open (none of the boot program's). A `ui` or `menu`
package keeps the environment stock's `fiio_init.sh` gives its UI, with these
added and its `lib/` first in `LD_LIBRARY_PATH`.

A package must not write MTD devices, change FiiO's files in `/usr/data`
(`fiio/`, `sn.txt` and the rest; disc-network changes stock's Wi-Fi networks
through stock's own wpa_supplicant, never its file: the owner's decision of
2026-10-09, [disc-network](../packages/network.md)), signal stock processes, take stock's ports
or create a USB gadget while the console owns the controller. Boot cannot
enforce this: packages run as root, at the installer's risk.

## The check after an installation (the first start)

The installer that writes an image puts its SHA-256 and length on the card,
`.disc/boot/expected-rootfs.json` (`{"schema": 1, "sha256", "bytes"}`). At
each start, in any mode, boot looks for it once stock has mounted the card
(at most 90 s), in a process of its own at a low priority that nothing waits
for. When there is no outcome for that image yet, it reads that many bytes of
the device its kernel booted from: `root=` in `/proc/cmdline`, which must be
a `/dev/mtdblock_bbt_ro<N>` (the partition's good blocks in order, bad ones
skipped, as the kernel mounts the root file system: `nand-kernel-review.md`),
hashes them, and writes the outcome to the card,
`.disc/boot/rootfs-check.json`, and to `/run/disc-boot/rootfs-check.json`:
`{"schema": 1, "expected", "actual", "bytes", "device", "match", "seconds",
"error", "build"}`, with a line in the boot log. Another root device, one
shorter than the image or a read error is an error, never a match. The
installer reads the outcome over the USB console; a match stands for the
readback through USB Boot and for the owner's look at the start, so the
installer asks nothing (owner, 2026-10-11). When it is missing or differs the
owner answers whether the system started: a yes is the readback through USB
Boot, a no the way back to stock.

The check guards against a faulty write, not against a deliberate
substitution, which the reviewed write path already excludes. Any corruption
changes the hash, including corruption of the checking code. The writer
itself reads back and compares every block it programs (`my_write5`); this
check proves the result as the kernel reads it, in seconds with the CPU's
caches, instead of about 25 minutes of readback through the ROM (owner,
2026-10-07).

## Status (`/run/disc-boot/`)

- `boot.json`: the boot layer's API and build, the profile, the mode and its
  reason (`default`, `key`, `boot-loop`, `recovery`), the key read, the count
  of unconfirmed boots before this one, whether the state was readable, the
  card.
- `controller.json`, `ui.json`, `menu.json`, and `service/<name>.json` for
  each service: the role's state (`starting`, `ready`, `confirmed`,
  `restarting`, `rolled-back`, `failed`, `stopped`, `absent`, `stock-mode`,
  `fallback`, `not-ready`; `stock-ui` for the ui role, `asking` and
  `answered` for the menu, `disabled` for a service whose autostart is off,
  with its `autostart`), the package's name, version
  and `homepage` (null when it names none),
  the slot, confirmed or not, failures, a note, the last request's outcome
  and `previous`: `{slot, name, version, manifest}` of the version a
  rollback returns to while its slot still holds it, else null (written
  with the rest of the status; a package compares `manifest` with
  `$DISC_BOOT_INACTIVE/package.json` to see whether it staged over it since).
- `service.json`: the controller's status again while its package is of boot
  API 1 ("From boot API 1").
- `ui/choice.json`: this boot's choice of UI; `ui/choices.json`: what the
  menu was offered.
- `ui/player.json`: how stock's player last started while the launcher ran
  (`launch`: `package`, `stock`, or `waiting` while it waits for the
  menu's choice; the package; a note such as "the menu is choosing").
- `player-ran`: a player has run in this boot.
- `guard.log`: the card guard's refusals.
- `disc-boot status` prints the boot, the controller, the services (by
  name), the UI, the menu, the choice and `player` together; the server
  shows them in its diagnostics.

## USB console

Unchanged in behavior ([USB diagnostics](../usb-boot/usb-diagnostics.md), whose marker
moved to `.disc/` with combined-008): the card file `.disc/dev/usb-console`
with the exact content `DISC_WEB_LOCAL_ROOT_CONSOLE` and a newline enables it
at boot, independently of the mode. The installer writes the marker (owner,
2026-10-02) and leaves it in place after the installation (owner, 2026-10-03). USB needs the cable at the user's computer, so the marker alone
is the console's gate, as today.

## Trust

Boot checks integrity, not authorship: a package is what its manifest lists.
Consent is physical: the Play gesture for the card, or the running package's
own authorization for updates. Signatures belong to packages that update
without a person present (our server will require ours). Installing a
package hands it the device; the user guide says so, together with the way
back (Volume Up for stock, USB Boot for the stock image).

## Installation for users (outline)

1. The user's own FiiO V2.57 OTA file; the installer builds the image with
   the boot layer (no package inside) and verifies it.
2. USB Boot (Volume Down with USB): write and verify, as today's procedure.
3. The installer copies the chosen packages (our server; `disc-menu`, chosen
   by default; the player into `Apps/`) into `.disc/boot/install/`, and the
   console marker.
4. The user holds Play, presses the power key briefly and lets Play go once
   the logo shows (a power key held about ten seconds switches the player off
   in hardware); boot installs and starts the packages and writes the result
   to the card; the page then shows the server's status.

## What changes against today

- `/opt/disc-web/disc-service` and `S99disc-web` leave the image; the server
  becomes the `service` package (the `controller` since boot API 2), and its
  `--supervise` moves into boot. This
  stage renames the on-device paths explicitly (`/usr/data/disc-web.disabled`
  is replaced by the default mode); the console's marker stays.
- The image builder's invariant stays: stock objects unchanged, only listed
  additions. The boot image adds `/opt/disc-boot/` (`disc-boot`, the
  `mq_ui` and `mq_player` links to it, the card guard `guard/rm`, the
  console `disc-usb-console`, `boot-report.sh`), `/sbin/mq_ui`,
  `/sbin/mq_player`, and the hooks `S22disc-boot`, `S99disc-boot` and
  `S99disc-usb`. The console and the report moved from `/opt/disc-web/` with
  the boot program (2026-10-02); the console's hook name, gadget and marker stay.

## Tests

- Host (`test_boot`): a fixture build of `disc-boot` (`-DDISC_BOOT_FIXTURE`,
  never packaged) runs under a temporary root with keys, the card's mount and
  stock's UI as files and shortened timings, against shell-script packages:
  modes, the boot-loop guard, every manifest refusal, the controller's and
  the services' lifecycles, the move from boot API 1, requests, recovery and
  the launcher behind the real wrapper. The
  same tests run on Linux against the MIPS build under `qemu-user`.
- Packed tree (`tests/integration/boot_layer.py`): the image's hooks and
  wrappers on its own stock BusyBox with the production build and its real
  timings, stock's `PATH` lookup of `mq_ui` and `mq_player` included, and
  stock's "umount, then rm -rf" on a busy mount through the guard.
- Guest (V2.57), once the emulator runs stock's init: power loss between
  steps (kill and reboot), `stock` and `platform` boots, a `ui` package under
  stock's watch loop; the roles of boot API 2 (`tests/integration/roles_guest.py`:
  the move from API 1, the old server's update to a controller, services
  with Play, autostart, stock mode). qemu-user ignores a guest's
  `RLIMIT_AS`: a service's memory bound takes effect on the player only.
- The key read sits behind one function; until the emulator models the GPIO
  pins it is tested on the host and confirmed on the device once.

## Acceptance: two independent packages (owner, 2026-10-02)

The contract holds when projects that know nothing of each other run side by
side through it: **diskOS's UI as the `ui` package and our server as the
`service` package (the controller since boot API 2), with the player on the card**, first on the guest, then on
the device. diskOS (MIT; its UI under `ui/` is GPL-3.0) is built from its
own sources, locally; nothing of it enters this repository or is passed on.

What diskOS's image adds today and how each part maps:

| diskOS image today | As a package |
| --- | --- |
| Its `mq_ui` in `/opt/diskos`, copied to `/usr/data` and checked against a baked manifest by `S97diskos_install` | The `ui` package's entry; boot verifies and installs it |
| A patch of `fiio_init.sh` that runs `/usr/data/mq_ui` and `/usr/data/mq_player` (a link to its UI binary, which as `mq_player` sets up its card guard, tells its UI and execs stock's player) | Boot's `/sbin/mq_ui` launcher, and `/sbin/mq_player` running the package's `player` (the same binary); stock's player itself untouched |
| `/tmp/.diskos_boot_select`, written by its `S96` hook, without which its UI runs stock's | Written by the package's own `mq_ui` entry, which then runs diskOS's binary as `mq_ui` (`exec -a`): boot already chose (open: a release that takes boot's mode) |
| Its own Volume Up check and "Default UI" file | Boot's modes; diskOS's check becomes redundant (harmless: with the key held boot already runs stock's UI) |
| Dropbear and `diskos-debug.sh` under `/usr/project` | Listed files of the package, found through `$DISC_BOOT_SLOT` |
| Dev variant's always-on USB serial shell | Boot's console (one gadget owner) |

Stock's control ports 12100 and 12103 belong to `mq_player` (observed on
the guest), so the server's bridge does not depend on the UI process, and
`song.db` stays open in stock's player under diskOS's UI.

Accepted on the guest (2026-10-03; `tests/integration/
two_packages.py` with diskOS 1.2.0 built locally by `diskos_package.py`; its
UI itself running since the emulator at `690a55c`, below): both installed
with Play and confirmed, stock's player started by diskOS's
own launcher (its verdict `guard=1 local=1`, its guard and then boot's first
in the player's `PATH`), the server answering and serving the player page
it installed, a busy card kept through stock's card event, the pair killed
and brought back by stock's loop with the server's process untouched, stock
mode with both installed, and a broken diskOS update giving way to the
confirmed one without touching the server. What diskOS would change to fit
(upstreamable; none blocks the package):

- Its UI insists on its own `S96` record; a release could take boot's
  choice (the record, or `DISC_BOOT_ROLE=ui`) instead.
- It has no readiness signal: the entry declares `ready` when it starts the
  UI, so boot's confirmation means "running for 180 s", not "drawn".
- Its launcher sets stock's `SYSCONFIG.WORK_MODE` to 0 (local playback) at
  every start of the player, a change of FiiO's settings that the rule
  above ("must not change FiiO's files") does not allow a package; it resets
  a work mode the user chose. A package's own risk today; the open question
  is whether boot's contract should name it or diskOS ask first.
- It keeps its files in `/usr/data` directly (`diskos.conf`, `diskos/`, its
  logs) rather than `$DISC_BOOT_DATA`, and finds its helpers at fixed
  `/opt/diskos/bin/` paths (the artwork decoder, its updates' keys), absent
  in a package: those features are off as a package.
- On the guest diskOS's UI first never got past its start: the emulator
  dropped `argv[0]` (snowsky-disc-qemu #52), then answered the screen's
  and input's `ioctl`s only to dynamically linked programs (#54), and its
  readiness missed a UI that pans once (#55). The first run did not see it:
  it checked the process and the launcher's verdict, and its screenshots
  were empty. With the emulator at `690a55c` the acceptance, which now
  requires the UI to hold the touch panel, passed all six steps without a
  workaround.

diskOS's own "Screen off" (1.2.0, `ui/main.c`, PW-10) cuts the panel's rail
itself (`bl_power=4`) after its screensaver and screen-off times. Only a touch
wakes the panel, read on a raw `event1` descriptor of its own; by design it
ignores the player's wake signals ("random wake"), and the power key brings
the panel back only when the player itself blanked it. On the owner's player
(2026-10-06/07) the power key did not wake it, twice, and a touch did. This is
diskOS's behaviour, not the boot layer's: the menu takes only `event0`, never
`event1`.

## Still open

- What "Reset all" removes in `/usr/data` on the device. The guest's reading
  keeps `/usr/data/disc-boot` (see the facts), and the emulator does not
  complete it.
- Memory and priority limits that keep stock's audio smooth during playback.
  The idle baseline is in the facts. Boot API 2 gives a service `nice` +10 and
  16 MiB unless it names its own; disc-health's journal on the owner's player
  is to confirm them.
- An optional "official" label for packages signed by us (shown, never
  required).
