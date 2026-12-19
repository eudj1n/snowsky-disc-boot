# Plan

The plan of open work for snowsky-disc-boot (owner, 2026-10-10): an item
leaves it once it is done, since the commits keep its history; what later
work needs lives in the documents ([docs/dev/README.md](README.md),
[development](development.md) first). The contract it implements: [boot
layer contract](boot/contract.md). Decisions and evidence from before this
repository stay in snowsky-disc-web's `docs/plan.md` (its "Boot layer" and
"Public installer" sections).

## V2.73

- [ ] The layer on FiiO's V2.73 (owner, 2026-12-18: boot, server and player in the same
  form as on 2.57, with a write; the emulator made V2.73 active the same day). What it
  rests on and what changed: [V2.73 against the contract](firmware/v2.73-review.md). In
  order: the main and USB profiles (done, with `boot_guest.py` and the server's scenarios
  passed on a V2.73 image); the write reviews (done: kernel and profiles, the first write
  on a firmware an acceptance like a first chip); release 2.73.1 with the server 2.73.1,
  published as pre-releases (owner, 2026-12-19: no diskOS or Disco! for 2.73; the
  installer's archive selects its release's firmware while the repository's default stays
  2.57); the owner's player written with it (2026-12-19, HYF2GQ4U, `exercised` recorded).
  Both releases full since the owner's player ran them (server confirmed, services running).
  Left: two new guest checks, a third-party app launched under our
  `ui` package and keys held through the charge screen.

## The player and USB Boot

- [ ] The console's idle limit on a player (owner, 2026-12-08): the supervisor ends a session
  after 15 minutes without use and after 4 hours in any case
  ([USB diagnostics](usb-boot/usb-diagnostics.md)). In release 2.57.14, on the owner's player
  since 2026-12-10; still to do: a session there that runs past 15 minutes while in use and
  ends 15 minutes after the last command (the card's marker back first: the installer removed
  it). Whether the ACM gadget's tty is stamped like any tty is the open fact. In the same
  session: `console.py send` raw (2026-12-10) on the player, its speed and a file with every
  byte value.
- [ ] The installer and the menu race for the staged packages (owner, 2026-12-10): with
  packages on the card the boot menu does not start stock by itself but waits on its Packages
  screen, so the owner installed them there while the installer waited for the console; each
  `disc-boot install <folder>` then answered "not staged on the card" (an installed package
  leaves the card) and the run read "partly installed" with all six installed. The installer
  should say on the player's screen side that the cable installs them, and take a folder gone
  from the card whose package the player now runs as installed (by the menu).

- [ ] Open facts for the device (2026-10-03): what stock's "Reset all"
  removes in `/usr/data` on the player itself (the guest's reading keeps
  `/usr/data/disc-boot`: contract, "Facts this rests on"), and memory and
  priority during playback (the idle baseline is in the contract).
  disc-health's journal on the owner's player can answer the second, and
  with it whether a service's `nice` +10 and 16 MiB suffice.
- [ ] The first start's check read twice on a mismatch (2026-12-10): it reads
  `mtdblock_bbt_ro2` through the page cache, and discfw once saw the kernel
  read a page of a right image wrong at the first cold start after a write,
  the bad page kept in the cache ([facts from discfw](firmware/discfw-facts.md#nand)).
  On a mismatch, boot would drop the caches and read again before it reports
  one; the report keeps both digests.
- [ ] The power key's hold seen on the player (owner, 2026-10-06). The menu
  switches the player off when the hold (`0x108`) is let go (2026-12-10:
  discfw records 264 as Power's hold, a release at the real release, and a
  restart when the player goes off with Power still held). One hold while
  the menu asks, read over the USB console (the menu writes each key's code
  to its output), settles it on our side. The emulator does not model the
  hold.
- [ ] `userdata` read through USB Boot (2026-10-05), for a player whose
  system never stays up: then the boot log (`/usr/data/disc-boot/boot.log`)
  and stock's `/usr/data/fiio/log/process_failed.txt` are out of the USB
  console's reach. It needs a reader of `userdata`'s raw pages (today's
  readers enter only the rootfs) and its UBIFS taken apart offline.

## The installer

- [ ] The installation's card after the write, over the cable (owner,
  2026-10-09). Today the card is staged before USB Boot, through a card
  reader or the player's Working mode → USB Storage (2026-10-10). The goal:
  stage the packages, the apps and the console marker after the write, while
  the new system runs with the cable connected, and read the first start's
  check from the card. Settle on the player first that USB Storage and the
  USB console take the port in turn, and a first start's check with no
  expected digest on the card, where the installer compares the result.

## Packages and the menu

- [ ] Updates over Wi-Fi from the server's page (owner, 2026-10-09). The
  controller asks boot to install a package it staged on the card, as the
  menu does (`disc-boot install <folder>`), and boot starts a new service or
  server at once, as it has since 2.57.7. What remains here is the
  contract's rule for that request: who may ask, for which roles, and with
  what consent. The server's side (the catalog, each package by its digest,
  signed by our key) is in snowsky-disc-server's plan; it builds on
  "Packages released on their own" (Later).
- [ ] The clean test on the owner's player (owner, 2026-10-08/09):
  "Everything ours" in the menu, then FiiO's Local upgrade, then the user's
  installation from that new state, the first installation of the packages
  on a card without `.disc` (neither the Local upgrade nor stock's "Reset
  all" removes `/usr/data/disc-boot`, so this is the only way to that
  state). Done on 2026-10-19 without the Local upgrade: "Everything ours",
  then the installation over a known boot layer
  ([first-install-over-console](observations/first-install-over-console.md)).
  Left: the same from stock after the Local upgrade. Reinstall diskOS then
  too: the player's diskOS 1.2.0 package predates `title` and `homepage`, so
  the manager shows it as `diskos` without a link.

- [ ] A removal asked in the menu takes the version installed from the card
  in the same session (seen on the owner's player, 2026-12-11, with
  disc-ymd). The menu listed the installed disc-ymd 0.2.0-rc.1 and the staged
  0.2.0-rc.2 as two rows. The owner asked to remove the first and installed
  the second. The card's `result.json` said "installed disc-ymd 0.2.0-rc.2".
  Then the removal, which goes by the package's name at the launcher's next
  start (the menu's hand-over), took disc-ymd whole: both slots and its data
  were gone, and the UI went back to stock. Installing a staged package over
  an installed one of its name is already the update, but the menu does not
  say so. To decide (owner): for example, a staged version cancels a removal
  of its name asked before it, or the installed row offers no removal while
  a newer one waits on the card. In the same run the boot-loop guard chose
  stock after three platform starts the UI never confirmed (two hangs of
  rc.1, then the start that installed rc.2). That is as designed, and Play
  brings `platform` back.

## Later

- Packages released on their own, without a cascade (owner, 2026-10-10;
  paused by the owner on 2026-10-19, not started). Today a new server,
  disc-health or disc-network needs a boot release, whose packages change
  only in their manifests (2.57.8: the menu and disc-health 2.57.7's
  binaries under a new version and digest, reinstalled on players). Three
  couplings cause it: the own packages take the boot release's version
  (`release.py`); the catalog lives in this repository and the installer's
  archive; `install.py --packages` reads the archive's copy.

  Decided on 2026-10-19 (owner), should it be taken up: no repository of
  its own for the catalog and no tags of their own for the packages (four
  release streams in one repository are more than this project wants to
  manage); the catalog stays `catalog/packages.json` on `2.x`, read live
  at `https://raw.githubusercontent.com/eudj1n/snowsky-disc-boot/refs/heads/2.x/catalog/packages.json`,
  unsigned for now (HTTPS to the repository and each entry's digest; a
  signature file can be added beside it without a change of format), and
  one release stream `v2.57.N` stays. Three small stages, in this order:
  1. A package is published again only when it changed: the menu, disc-health
     and disc-network carry versions of their own in their `package.json`
     sources (1.0.0 to begin with); `release.py` takes each package's build
     id from its sources and, when the catalog's entry already names that
     build, keeps the entry (its url, digest and version) instead of
     building and attaching a new zip; a changed package with an unchanged
     version fails the release. The installer's archive takes each package by
     its digest from wherever the catalog names it.
  2. The live catalog: `install.py --packages` and the packages step of the
     full installation fetch the catalog from `2.x` (the archive's snapshot
     without a network or with `--offline`), check its format, filter by
     `profiles` and `bootApi`, and say which catalog was used; the fetched
     copy is kept in the data folder beside the downloads. The server's apps
     stay as they are (`catalog/apps.json` of the chosen server package).
  3. `install.py --self-update`: the latest release from GitHub's API,
     compared with the archive's version; the installer's archive fetched,
     checked against the release's `SHA256SUMS` and `releases/<v>.json` on
     `2.x`, unpacked beside the current one, and the image's build id
     compared, so that it says whether the player needs a new write.
  Deferred until a package needs them: a `boot: ">=2.57.N"` range in the
  catalog's entries (compared by the release's three numbers; `bootApi` and
  `profiles` carry compatibility today) with the release's number carried in
  the image for boot to check; separate tags for the packages, should the
  one stream become the bottleneck. Updates over Wi-Fi (above) build on
  stage 2.

- Experiments with the SNOWSKY Echo Mini (owner, 2026-10-17; later). Nothing
  is known of it here yet: its SoC, storage, firmware and update path, and
  whether it has a boot ROM's USB mode, decide what of the boot layer can
  carry over. Like the DISC, it starts with reading what it is, and would
  enter through reviewed profiles of its own, never version checks in code.

- diskOS 1.2.1 and diskOS Disco! 2.6.1 run on the owner's player since
  2026-12-10 (boot release 2.57.14, beside the server 2.57.11; each started
  from the menu and confirmed, the owner reported both working,
  [packages/diskos.md](packages/diskos.md)): still to do, the catalog
  entries' `verified` in the next release, 2.57.13's pre-release mark
  removed by the owner, and Bluetooth and Wi-Fi under Disco! seen. On the
  guest (2026-10-22, frames of its boot) diskOS 1.2.1 shows "Player didn't
  respond" on its splash for about 2 s before its home screen: to be seen on
  the player. Open from
  1.2.1's earlier guest runs (2026-10-14): its UI ended about a minute after
  a start with Play that installed from the card in 2 of 4 such starts, then
  ran after stock's loop restarted the pair; in the 2026-10-22 runs (one
  such start each) boot recorded no failure, and stock's own restart count
  was not read. Open too: whether disc-network should change
  nothing under a UI that manages networks itself (diskOS and Disco! keep
  several networks through `wpa_cli`: adds without removing,
  `enable_network all`, their own "Forget This Network"; disc-network would
  remove them and, out of reach, replace the list with one).

- FiiO's V2.68 (main OS 268, recovery 18): FiiO's catalog offers it only
  from 267 (2026-12-07; the emulator's [issue #70](https://github.com/eudj1n/snowsky-disc-qemu/issues/70) watches for a route from
  257). Work no longer waits for it (owner, 2026-12-11: its date is not
  known; on 2026-12-08 heavy work had been put off until it came). When it
  comes: its profile, its kernel's SPI NAND table read again for the chips'
  profiles, as 2.57's was ([the kernel's other chips](nand/nand-chip-review.md#the-kernels-other-chips--2026-12-10)),
  its SPL against the `boot_builds` rule, and the packages accepted again on it.

- The catalog's next diskOS and Disco! (1.2.3 and 3.7.2 read,
  [packages/diskos.md](packages/diskos.md#upstream-since-the-catalogs-versions-read-2026-12-08)),
  accepted on 2.57: the guest, then the owner's player (owner, 2026-12-11:
  not waiting for V2.68).

- A user's first write on one of the twelve chips read from the kernel
  (2026-12-10): their `report.json` (`firstOnChip`) and run folder make the
  chip's record in `firmware/images`, `exercised.<chip>`, and an observation;
  the chip's datasheet, if one can be had, reviewed against its profile.

- The writer's verify reading the ECC status (2026-12-08): `my_write5`
  compares each page's data but not the chip's C0, so an uncorrectable page
  is found by the first start's check, not retried by the writer. diskOS
  1.2.3's fix decodes the GigaDevice status for every chip, which misreads
  the XTX XT26G02C (its base gate does the same since 1.2.0, likely the
  E320 of diskOS's issues [#40](https://github.com/b0hemia/diskos/issues/40) and [#56](https://github.com/b0hemia/diskos/issues/56)) ([writer review](installer/deployment-writer-review.md#the-verifys-ecc-status-diskos-123-reviewed-2026-12-08)):
  not to be taken as it is. With the measured writer below, our build would
  decode C0 by the chip the identity session found (`firmware/chips/<id>.json`,
  `ecc`), refuse what the stock driver refuses, and be accepted by a write on
  each chip's player.

- The DISC as a USB host (2026-10-20, paused): stock V2.57 already has a host
  mode, its Working Mode's "USB AUDIO" (`0666 3`, `0642 5`, `0657 8` to the
  player, [packages/diskos.md](packages/diskos.md#stocks-usb-host-mode-as-disco-drives-it)).
  Next, offline from the firmware's rootfs: what `0642 5` does underneath
  (the dwc2 role switch, the aw35615 Type-C controller, the sgm41513's OTG
  5 V), on the firmware current then, rather than writing the role or the
  controller's `control` by hand on the player. discfw has driven it from its
  own user space and written down most of the answer (the role's sysfs path,
  the boost the kernel turns on and never off, the AW35615's `reinitialize`
  that a read triggers: [facts from discfw](firmware/discfw-facts.md#usb-host)),
  to be confirmed on stock's own mode before anything of ours uses it.

- An update of the image by the running system from the card (owner,
  2026-10-08): FiiO's own update takes about 2 minutes, ours over USB Boot
  about 10. The new rootfs would be written on the player as FiiO's recovery
  does, with the first start's check as its proof; USB Boot stays the first
  installation and the way back from any state. To weigh against the reasons
  the contract gives for closing this on 2026-10-02 (the end of "Owner's
  decisions"): `rootfs2` is FiiO's recovery, not a second slot; rewriting the
  running main rootfs risks a player that only USB Boot recovers; stock's
  update paths check FiiO's signature (`/etc/ota_bin/ecc_public.pem`).
  discfw's update meets the second reason: a trial start of the new rootfs
  from a loop-mounted copy under a watchdog, then a write of the blocks that
  differ with `mtd2` not mounted ([facts from discfw](firmware/discfw-facts.md#an-update-by-the-running-system));
  for us the copy would be on the card (our 96 MiB region is more than
  `userdata`), and the loop mount needs a `/linuxrc` of ours.

- The emulator repository keeps only its qemu part (owner, 2026-10-02): a
  separate session after the boot layer's emulator work, one PR into its
  `2.x` (where `codex/disc-web` was merged as #36, `f70a066`, keeping our
  reference revisions `a0cf54d` and `992d156` reachable). What our
  repositories import from it and must keep or move along:
  `emulator.runtime` (keys, peripherals, boot_ready), `emulator/scripts`
  (`lib.sh` and the boot scripts), `firmware.tools.firmware_inventory` (this
  builder's OTA input), `controller.fiio_link`, `research.diagnostics`
  (`probe_keys`, `player_memory`) and `ci/cleanup.sh`. The DISC Web
  prototype, `experiments/`, `library/` and the speech work are not used.

- A full-image digest on the player in USB Boot (owner, 2026-10-05). Today
  an image is known by its first 256 KiB before a write and proven by the
  first start's check after it; the readback through the ROM (about 25
  minutes) runs only when that check does not come back. A SHA-256 of every
  block computed on the player, with only the digests sent over USB, would
  remove both limits: before a write the whole rootfs must hash to stock or
  one of our images, and after it to the written image, from any state. Two
  candidates: diskOS 1.2.0's `my_write6`, which hashes on the device, as the
  writer to review; or the payloads run from the cached alias (kseg0), which
  first needs a review of the cache state the ROM and the SPL leave (the
  transport has no cache flush request); uncached, a whole image's hash takes
  about 6.7 minutes (the 1 MiB sample took 4.2 s, 2026-10-07; [writer
  transport](usb-boot/writer-transport.md#the-hash-on-the-player)). Sampling
  blocks was weighed and refused (owner, 2026-10-05): a NAND write fails in
  one block or page, and a squashfs shows the damage only when that file is
  read.

- A measured writer: our reproducible build of `my_write5` with
  `my_write6`'s timing in its erase, program and verify of each block, to see
  where the writer's 246 s go (the chip's timings say about 1–1.5 minutes).
  Count stands still in USB Boot payloads: clear Cause.DC or use the OST
  ([rootfs collector](nand/rootfs-collector.md#the-read-by-digest-rootfs-digest)).

- Ready-to-run installers for macOS and Windows (Windows needs a WinUSB
  driver for the USB Boot device); a browser installer over WebUSB.

- An optional "official" label for packages signed by us.
