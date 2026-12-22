# Changelog

What changes for you in the DISC boot layer, release by release. A release is
named after FiiO's firmware and our number for it: 2.57.5 is the fifth boot
layer for FiiO's 2.57. Each published release is a `v<version>` tag with its
files on the [releases page](https://github.com/eudj1n/snowsky-disc-boot/releases).
Entries stay short; why is in the developer documents (`docs/dev/`), how in
the commits.

## Unreleased

- The installer and the guides now say what FiiO's 2.73 does with the cable
  connected: switched off, it shows its charging screen instead of going off,
  so the cable is disconnected before switching off for USB Boot; and after
  the write its start can stop at that screen, where holding the power key
  for about two seconds starts the system.

## [2.73.1] — 2026-12-19

The first boot layer for FiiO's firmware 2.73. Published as a pre-release on
the emulator's acceptance; a full release since the owner's player was
written with it (2026-12-19: the server confirmed, the services running).
Update the player to FiiO's
2.73 first: the installer writes only the system's own part and checks it is
2.73's. diskOS and diskOS Disco! are not offered for 2.73.

- The installer for 2.73 offers its menu, health journal, networks service
  and DISC server 2.73.1. On a player no one has installed 2.73 on yet it asks
  you to type `FIRST` before it writes; send the run's report afterwards.
- Players with any memory chip FiiO's 2.57 system supports and the installer
  can write (fourteen makes, not only the two seen so far) can install. On a
  chip nobody has installed on yet, the installer asks you to type `FIRST`
  before it writes; send the run's report afterwards. A player whose
  bootloader is the same as the known ones but built on another day is no
  longer refused.
- The boot menu switches the player off when you let go of the power key you
  held, not while you still hold it: a player switched off with the key still
  down can start again at once.

- The installer will not drive the player while diskOS's installer or
  discfw's flasher does: it takes the same lock as they do and stops at its
  start, naming them.

## [2.57.14] — 2026-12-10

- The installer offers DISC server 2.57.11 with Disc Player 1.2.0:
  ListenBrainz's popular tracks, similar artists and albums and the
  listeners' genres (each once you allow that source in the page), My wave
  as an automatic playlist, and a page that reads only what changed since it
  last looked.
- The USB console (for development, with its card marker) stays open while it is
  used: it closes after 15 minutes without use, and after 4 hours in any case.
  Before, it closed 15 minutes after the start however busy it was, and only a
  restart of the player brought it back.

## [2.57.13] — 2026-10-22

- The installer's catalog offers diskOS 1.2.1 (1.2.0 before) and, new, diskOS
  Disco! 2.6.1, zmd22's fork of diskOS. Neither is ticked by default; both can
  be installed at once, and the boot menu then offers FiiO's interface, diskOS
  and Disco! at power-on. Both, and the two side by side, were checked on the
  emulator only (each passed the two-package acceptance beside the server),
  not on a player; Disco!'s author had not tried 2.6.1 on a DISC at its
  release, and Bluetooth and Wi-Fi under it are unseen. diskOS and Disco!
  share their settings; Disco! advises "Reset diskOS Settings" after switching
  between them. Published as a pre-release until both have run on a player.
  The boot layer, the menu and the services are the same programs as in
  2.57.12.
- The installation guide says to leave the player running for about three
  minutes after a start with new packages, until they count as confirmed.

## [2.57.12] — 2026-10-21

- The installer offers DISC server 2.57.10 with Disc Player 1.1.0: headphone
  corrections from AutoEq written to your equalizer presets, lyrics with word
  timings from lrc.red (each once you allow that source in the page), and an
  album identify window that fits the screen. A player installed before
  takes them from the page's manager or from the card; the boot layer, the
  menu and the services are the same programs as in 2.57.11.

## [2.57.11] — 2026-10-19

- The first installation needs no Play at power-on: once the new system's
  first start has checked the written image, the installer asks it, over the
  same cable, to install the packages you chose from the card, removes the
  USB console's marker from the card and restarts the player with them. Its
  last screen says what was installed; should the console not answer, a start
  with Play installs them as before. Accepted on a player on 2026-10-19: the
  four packages went in within a minute of the write's end.
- "Everything ours" in the menu's Packages screen was run on a player for the
  first time: at the next start the player came up with FiiO's interface, and
  the installer wrote it again from that state.

## [2.57.10] — 2026-10-18

- Players with a HeYangTek HYF2GQ4U memory chip (FiiO puts at least two chips
  in the DISC; the second one was found in a new player on 2026-10-18): the
  installer reads the chip's ID first and takes the programs built for that
  chip, and writes such players as it writes the others (the first installation
  on one was accepted the same day). A chip it does not know stops the run
  before anything is read further, and the report says which.
- A read that fails in USB Boot is reported by its reason, not by the last line
  the tool printed.
- The bootloader review knows the second player's SPL build (the same program,
  built on another day).
- After the write, the restart no longer leaves the installer waiting when the
  USB library does not return once the player has left the bus.

## [2.57.9] — 2026-10-11

- The boot menu forgets a Wi-Fi network: with disc-network installed,
  Services → Wi-Fi networks, then Play twice on the network. When FiiO's
  interface holds that network, another one the player keeps takes its place.
- After writing the player, the installer asks whether the new system started
  only when the system's own check does not come back; a check that matches
  answers it.
- The installer's developer options `--history`, `--resume` and
  `--restore --run` are gone; `--restore` takes the player back to stock from
  any state, as before.
- The program that restarts the player after a write stops waiting by itself
  even where the player's clock stands still.
- The server 2.57.8 by default: it is now the boot layer's controller; a boot
  layer before 2.57.7 cannot install it.

## [2.57.8] — 2026-10-10

- disc-network, offered by default: the player remembers up to 8 Wi-Fi
  networks it joined. When the network FiiO's interface keeps is out of reach,
  it puts a remembered one in range in its place, so the player joins it
  without asking the password again. FiiO's interface keeps one network, as
  it expects. The passwords stay on the player; a reset of the player clears
  them too.
- `install.py --packages` updates the packages without USB Boot: it puts them
  on the card, and the boot menu installs them.
- The server 2.57.7 by default: its page lists the services beside it and
  FiiO's own interface with the firmware's version.
- The installer and the guide say what is true since the boot menu's
  Packages screen: once the menu is installed, it offers the packages on the
  card at a start; Play at power-on is needed only the first time.

## [2.57.7] — 2026-10-09

- Besides the server, the player can run services: small background programs,
  each started and watched on its own. A service that fails stops alone and
  never sends the player back to FiiO's interface. The server you installed
  moves to its new place at the first start by itself: nothing to reinstall.
- disc-health, the first service, offered ticked by the installer: every 10
  minutes it notes the battery and its temperature, the free space, card errors
  and crashes, keeps a few days of them on the player and reports the latest
  for the server's diagnostics. It works offline and changes nothing.
- The boot menu has two more screens, at the end of its list: Services turns
  each service on or off, and Packages installs what waits on the card and
  removes an interface or a service with its data, or everything of ours
  before the player changes hands. While a package waits on the card, the
  menu waits for you instead of counting down.
- The installer's report says whether the player restarted after the write.
- The boot menu waits while you use it: a minute after your last key, not
  after it appeared.
- A service or the server installed from the menu starts at once, in its
  new version, and is kept only once that version has run for three
  minutes.

## [2.57.6] — 2026-10-09

- After writing the player, the installer restarts it into the new system
  itself: the cable stays connected, and you only answer whether it started
  normally.
- The boot menu lists FiiO's own interface first, then the interfaces you
  installed.

## [2.57.5] — 2026-10-09

### One archive to install from

- Download `disc-installer-2.57.5.tar.gz`, unpack it and run
  `python3 install.py`: nothing to clone and no Docker. It brings the menu,
  [DISC server](https://github.com/eudj1n/snowsky-disc-server) and
  [Disc Player](https://github.com/eudj1n/snowsky-disc-player), and keeps its
  runs in your user folder, so a newer archive replaces the old one.
- The new system is built on your computer from FiiO's update with
  squashfs-tools and openssl.
- The installer reads the player in the same connection it writes in, knows
  what it holds (FiiO's own system or one of these releases) and writes
  nothing to a player it does not know. It keeps no history between runs.
- You answer only yes or no about the first start; the new system checks the
  written image itself.

### The way back

- FiiO's own update (Settings → System updates → Local upgrade, its zip at
  the card's root) returns the player to stock, checked on a player.
- `python3 install.py --restore` returns it through USB Boot from any state,
  even after a write cut short (you type `STOCK` first).

The boot layer's programs are 2.57.4's, the same build.

## [2.57.4] — 2026-10-08

- The installation needs one connection in USB Boot: a short check of the
  player's first blocks instead of a full backup, and the write right after
  it, about 15 minutes instead of an hour.
- The new system checks the written image at its first start (its system
  partition, every byte by its SHA-256), in place of reading it back.
- A start with Play leaves a package that already runs as it is, and the
  release of Play no longer answers the menu.
- After an update, the count of failed starts clears as soon as the packages
  are ready, not three minutes later.

## [2.57.3] — 2026-10-07

The first published release.

- The boot layer in FiiO's own system, built on your computer from FiiO's
  update: packages installed from the card with a start with Play, each
  checked before it runs, and the previous version kept for a failed start.
- The boot menu: with several interfaces, the player asks at power-on which
  one to start (keys or touch), FiiO's own among them, and starts your last
  answer after its countdown; it shows the installation from the card.
- Volume Up at power-on starts FiiO's interface for that start; three failed
  starts in a row bring it back by themselves.
