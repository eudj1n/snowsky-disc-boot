# Facts from discfw

[discfw](https://github.com/olegantonyan/discfw) (Oleg Antonyan, GPL-3.0) is
another open firmware for the DISC: it replaces stock's user space on `mtd2`
with a Buildroot squashfs of its own (MPD and its own UI; no `mq_player`, no
`mq_ui`, no `song.db`), keeps FiiO's bootloader, kernel 4.4.94, recovery,
`ota`, `mac` and `userdata`, loads FiiO's modules and radio firmware from the
recovery rootfs (`mtd4`) at run time, and is installed over the boot ROM's USB
mode by a flasher of its own, on a player with stock V2.57 (recovery 18). On a
player that runs it, neither this boot layer nor the server nor diskOS applies.

What it has measured and written down about the same player and kernel is a
reviewed second source. This page keeps the facts that matter to us, read on
2026-12-10 at discfw `901fb3d` (`docs/HARDWARE.md`, `docs/STOCK_KERNEL.md`,
`docs/DEVELOPMENT.md`, `flasher-app/writer/chips.h`). Facts only: its code is
GPL-3.0 and none of it is copied here. Each fact is theirs until one of our
sessions on a player (`observations/`) or our own review of the pinned files
says the same; where we have, it says so.

## NAND

- FiiO's V2.57 kernel supports 21 SPI NANDs of the DISC's geometry (2 KiB
  pages, 128 KiB blocks, 2048 blocks). For each, discfw's writer keeps what
  that kernel does: the width of the ECC status in C0 (from bit 4), the
  values it refuses a read on, the address bytes of READ FROM CACHE, and
  whether the chip has two planes (then column bit 12 = block bit 0):

  | ID | ECC bits | refused values | cache address | two planes |
  |---|---|---|---|---|
  | `c8d2`, `c852`, `c832`, `c892` | 2 | 2, 3 | 2 | no |
  | `c8b2` | 3 | 7 | **3** | no |
  | `c222` | 2 | 2, 3 | 2 | **yes** |
  | `c226`, `c2a6` | 2 | 2, 3 | 2 | no |
  | `a1e2`, `a1e5` | 2 | 2, 3 | 2 | no |
  | `e572`, `e522` | 2 | 2, 3 | 2 | **yes** |
  | `e5f2` | 3 | 2, 4, 6, 7 | 2 | **yes** |
  | `e5b2` | 3 | 2, 4, 6, 7 | 2 | no |
  | `cd72` | 2 | 2, 3 | 2 | no |
  | `0bf2` | 2 | 2, 3 | 2 | no |
  | `0b12` (XTX XT26G02C) | 4 | 15 | 2 | no |
  | `ba72` | 2 | 2, 3 | 2 | **yes** |
  | `2c24` | 3 | 2 | 2 | **yes** |
  | `c952` (HeYangTek HYF2GQ4U) | 2 | 2, 3 | 2 | no |
  | `9ca1` | 2 | 3 | 2 | no |

  Our two reviewed chips agree with it (`firmware/chips/xt26g02c.json`:
  4 bits, 15 uncorrectable; `hyf2gq4u.json`: 2 bits, 2 and 3 refused). Ours
  read and write each page with a 2-byte column and no plane bit, as diskOS's
  writer (`my_write5`) does: right for the 14 rows without a bold mark, wrong
  for `c8b2` and the six two-plane chips. [Player variants](player-variants.md)
  says what admitting a chip takes.
- A block is bad when byte 0 of its first page's spare area is not `FF`, read
  with ECC on; the kernel keeps no bad-block table and reads `mtd2` through
  `mtdblock_bbt_ro`, which skips the bad ones. Our chip profiles' factory
  marker (page 0, column 2048) is the same rule.
- Once, at the first cold start after a write, the kernel read a page of the
  rootfs wrong (16 bytes one byte off) with the NAND's data right: the bad
  page stayed in the page cache until the caches were dropped. Our first
  start's check reads the same device through the page cache, so such a page
  would read as a mismatch of a right image (the [plan](../plan.md) keeps a
  drop and a second reading).

## Keys and power

- `x2000_key` on `event0` sorts the pushes itself. A short and a double push
  arrive after the gesture, as a press and an immediate release. A hold
  arrives when it is detected (value 1), repeats about every 40 ms (value 2)
  and is released (value 0) at the real release.

  | Key | push | double push | hold |
  |---|---|---|---|
  | Play | 250 (`0xfa`) | 269 | 268 |
  | Volume + | 251 (`0xfb`) | 266 | 263 |
  | Volume − | 252 (`0xfc`) | 267 | 262 |
  | Power | 265 screen on, 259 (`0x103`) screen off | none | 264 (`0x108`) |

  Our menu's codes (Volume ±, Play, `0x108`) are these. Since 2026-12-10 it
  switches the player off at the hold's release, because:
- A power-off while Power is still held can start the player again at once;
  discfw powers off only after the key is let go.
- Power held about 6 s with no USB cable resets the RTC; while USB is
  connected, Power does nothing in the boot ROM's USB mode. About 1 s starts
  the player.
- The kernel's restart path (`reboot(2)`) leaves the player dark and stopped;
  discfw restarts with the watchdog instead (the sequence of FiiO's
  `soc_watchdog.ko`). Ours restarts with the watchdog too, from USB Boot
  ([restart](../usb-boot/restart.md)).
- After a kernel panic, the kernel restarts the player after 10 s.

## USB host

Our paused item ([plan](../plan.md), "The DISC as a USB host") read stock's
own mode offline; discfw drives it from its own user space:

- The role is `/sys/class/usb_role/13500000.otg_new-role-switch/role`
  (`none`, `host`, `device`); the ACM gadget can stay bound, and a device
  enumerates about 0.1 s after `host` is written.
- The AW35615 is dual-role with Try.SNK. A USB-C sink goes `2 Unattached` →
  `9 TrySink` → `6 AttachedSource` in about 0.5 s; the kernel itself then
  turns on the charger's 5 V boost (SGM41513 `REG01` bit 5, PB27 = 1), the
  role staying `device`.
- The kernel never turns the boost off: after the device is gone, 5 V stays
  on the port. `_IO('I', 0x29)` on `/dev/sgm41513` turns it off (the full
  charge profile, PB27 = 0); `_IO('I', 0x2c)` turns it on.
- A *read* of `/sys/bus/i2c/devices/2-0022/control/reinitialize` reinitializes
  the AW35615: never read that directory whole (`grep -r`, a collector).
  `typec_state` is safe to read.
- `snd-usb-audio` is built in (UAC1, UAC2); a FiiO KA5 played 44.1–768 kHz.

## An update by the running system

discfw updates itself without the cable, in the order our item ([plan](../plan.md),
"An update of the image by the running system") lacks:

1. The new squashfs is downloaded to `userdata` (`/usr/data/discfw/boot/`),
   checked, and a one-time flag set.
2. At the next start its `/linuxrc` arms the watchdog for 300 s and
   loop-mounts that copy as the root instead of `mtd2`; any failure before the
   switch boots `mtd2` as before.
3. Once its UI has run 30 s without a crash, it disarms the watchdog and
   writes only the blocks of `mtd2` that differ, with `mtd2` not mounted,
   reading each back through `mtdblock_bbt_ro2`; a power cut during the write
   boots the trial copy again.

So the running system never rewrites the rootfs it runs from. For us: our
image is the whole 96 MiB region (stock's rootfs and the boot layer), more
than `userdata`'s 83 MiB, so a trial copy would be on the card; and our
`/linuxrc` is stock's.

## Other

- The bootloader checks no signature and no checksum of the kernel; `mtd5`
  (`ota`) selects the normal or the recovery pair. FiiO's update files are
  signed (ECDSA P-256) and encrypted with a fixed password, which is why
  neither discfw nor we install through FiiO's updater.
- discfw builds with uClibc-ng and a 32-bit `time_t`: with musl's 64-bit time
  the ALSA and input ioctls of kernel 4.4 fail, they write. Our programs are
  musl (soft-float); the menu reads `event0` through musl on players without
  trouble, and none of ours uses ALSA.
- On exFAT a `stat` of each entry takes about 35 ms on a cold cache (a folder
  of 784 entries 27 s, its `readdir` 4 ms): list with `readdir` and `d_type`.
- discfw's flasher and diskOS's installer take one run-lock
  (`/tmp/diskos-installer.lock`); ours takes it too since 2026-12-10
  ([installation procedure](../installer/installation-procedure.md)).
- discfw's way back to stock writes stock's `mtd2`, rebuilt from FiiO's
  update file: on a player with our boot layer, that removes it too, as
  ours does ([the way back](../../way-back.md)). Our installer writes only
  over an image it knows by the first blocks of the rootfs, so it stops on a
  player that runs discfw; only its way back to stock (`--restore`) takes a
  player in any state.
