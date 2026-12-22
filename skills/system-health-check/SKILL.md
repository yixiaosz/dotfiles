---
name: system-health-check
description: Run a read-only system health check on an Ubuntu/Debian systemd machine (desktop, laptop, or server), scan recent logs for error/warning spam, and write a dated maintenance report. Use when asked to check system status, review logs, diagnose log spam or recurring warnings, or perform routine OS maintenance.
---

# System Health Check

A repeatable, **read-only** health check for Ubuntu/Debian systemd machines
(desktop, laptop, or server). Detect what the host supports, run relevant
checks, rank findings by severity against recent baselines, and optionally
record a dated maintenance log entry.

## Principles

- **Read-only by default.** Diagnose and propose; never remediate, install,
  purge, or edit system state unless the user explicitly asks.
- **Capability-gated & defensive.** Adapt to the host's hardware and installed
  tools; skip unavailable checks gracefully and note why.
- **Bounded & stable commands.** Always bound `journalctl` with `--since`
  (default: 4 days; adjust if asked), use `grep -a` on log files, and prefix
  parsed output with `LC_ALL=C`.
- **Privileged access.** Try `sudo -n true` once (no TTY, so never run
  interactive `sudo`). Exclude your own failed `sudo -n` journal line from
  auth-failure findings. When non-root, infer from unprivileged/daemon sources
  first, label provenance honestly (never write `SMART PASSED` without root
  `smartctl -H`), and never run `pkexec` without user consent.
- **Trend-aware & noise-separated.** Compare numbers against prior log entries
  (regressions drive severity), and keep harmless desktop/GTK log spam separate
  as `NOISE`.

## Workflow

### 1. Baseline & host context

- Read up to the 3 most recent entries in `~/Documents/OS-maintenance/*.txt`
  before running checks to match the log format, track carried/recurring WARNs
  and actions, and capture numeric baselines (SMART, battery, disk %, error
  counts). On a first run, use `template.txt` in this skill's directory and
  write `no baseline - first run`.
- Gather basic context (`date`, `hostname`, `uptime`, `sudo -n true`), form
  factor (battery in `/sys/class/power_supply/BAT*`), block devices (`lsblk`,
  excluding loops/roms), `disk` group membership, and available tools/daemons.

### 2. Run relevant checks

Cover the areas supported on this host:

- **Logs:** Priority 0–3 counts and top warning/error units over the window,
  critical/alert lines, kernel OOM/I/O/hardware errors, and auth failures (fall
  back to readable `/var/log/*` files if journal access is limited). If
  `~/.config/system-health-check/benign.txt` exists (one regex per line, `#`
  comments allowed), exclude matches from spam rankings and report the
  suppressed count separately.
- **Units & boot:** Failed units, `systemctl is-system-running`, boot timing,
  and slowest units.
- **Storage & SMART:** Disk and inode usage (excluding `tmpfs`, `devtmpfs`,
  `squashfs`), journal disk usage, and SMART per disk (NVMe/SATA/eMMC) via
  `sudo -n smartctl`, `disk`-group `smartctl`, or the `smartd` fallback below.
- **Memory & CPU:** RAM/swap, top CPU/memory processes, and PSI
  (`/proc/pressure/*` if available).
- **Updates & hygiene:** APT update stamp, upgradable packages,
  `reboot-required`, unattended-upgrades log, snap/flatpak updates if present,
  `dpkg --audit`, held packages, and systemd timers.
- **Power, thermals, network (if applicable):** Battery health/charge/thresholds
  (`upower`, sysfs, `tlp`), thermals (`sensors`, or both `thermal_zone*` and
  `hwmon` if `sensors` is absent), Wi-Fi/interface error counters, and
  `timedatectl`.
- **Security-light:** Auth failures, recent logins, listening sockets (`ss`;
  non-root `ss -tulpn` omits root process names, so cross-reference unnamed
  ports with `ps`), and firewall state.

### 3. Diagnose & rank

- Filter WARN/CRIT items against `benign.txt` first (matches become `NOISE`).
- **Recurring** (in the last 3 logs): note how long it has been present, the
  prior action, and current status; treat worsened issues as new.
- **New:** inspect unit/log context, state likely root cause and impact, and
  give concrete remediation with a watch-vs-act recommendation.
- Keep anomalies from inferred sources at their real severity—do not downgrade
  to `INFO` just because root did not run.

Severity rubric:
- **CRIT** — functional impact, data risk, or security exposure (failed units,
  degraded state, full disk/inodes, SMART failure, unauthorized access).
- **WARN** — degradation likely to matter (overdue patching, low disk, rising
  error counters, repeated service failures).
- **INFO** — noteworthy but harmless (transient firmware messages, deprecated
  settings, cosmetic assertions).
- **NOISE** — high-volume log spam with no functional impact; report source,
  volume, and first/last seen outside the problem list.

### 4. Report, verify if needed, & log

- Present the report using the fixed template below.
- Whenever any check was inferred or skipped for lack of root, offer both
  agent-run `pkexec` (on consent) and ready-to-paste `sudo` commands. Clearly
  recommend root verification if inferred data is anomalous, stale, missing, or
  uncertain.
- Draft the maintenance log entry and write it only after the user confirms.

## Non-root fallbacks & Ubuntu gotchas

- **Freshness & provenance:** Before trusting root-daemon files, confirm the
  service is active and timestamps are fresh (~2 poll intervals). Report the
  source and snapshot time; treat stale snapshots as unconfirmed.
- **SMART via `smartd`:** Check `smartmontools.service`, its journal (including
  `-p warning`), and `/var/lib/smartmontools/attrlog.*.csv` (tab-separated
  `id;norm;raw;` fields) / `smartd.*.state`. **Gotcha:** `smartd` journal temp
  lines show *normalized* values, not °C—real °C is the **raw** value of attr
  194 or 190. Never guess vendor-specific attribute IDs (check prior logs or
  `drivedb`). NVMe drives often lack ATA attrlogs; report them as unverified.
- **UFW:** **Gotcha:** `ufw.service` is `active (exited)` on stock Ubuntu even
  when disabled. Read `/etc/ufw/ufw.conf` (`ENABLED=yes|no`), `/etc/default/ufw`,
  and `journalctl -u ufw`; only root (`ufw status verbose` / `nft` / `iptables`)
  confirms the live kernel ruleset.
- **Failed logins, crashes, kdump:** `/var/log/btmp` with size `0` proves zero
  failed logins even when `lastb` is unreadable (non-zero unreadable `btmp`
  warrants root `lastb`). `/var/crash` is usually listable and user-owned
  `.crash` headers before `CoreDump:` are readable unprivileged. `kdump-config
  status` and `/proc/cmdline` (`crashkernel=`) usually work without root.

## Report template

```
# System Health Report - <YYYY-MM-DD>
Host: <hostname> (<distro>, uptime, form factor)

## Summary
<one or two lines: overall state, top finding, anything CRIT>

## Findings (ranked)
1. [SEVERITY] <source> - <count> events, first <ts> / last <ts>
   History: <recurring since <date> / new>
   Trend: <regressed / stable / improved, key numbers>
   Cause: <root cause>
   Action: <recommended action or "none - noise">

## Skipped / unavailable
<skipped checks and why (tool absent, not applicable, root-only), plus source
and snapshot time for inferred checks>

## Privileged verification (if root unavailable)
<Offer to run the missing/inferred checks via `pkexec` on consent, and provide
ready-to-paste `sudo` commands for the user's terminal. Note clearly if any
finding is anomalous, stale, or uncertain and needs root confirmation.>
```

### Running `pkexec` after consent

- Batch all needed read-only checks into **one** `pkexec sh -c '...'` call so
  the user gets a single polkit prompt.
- Allow enough timeout for GUI approval and let the user know the prompt is up.
- If `pkexec` fails (headless/no polkit agent, cancelled, or timed out), fall
  back to the ready-to-paste `sudo` commands. On success, integrate the
  verified results into your reply and drafted log.

## Maintenance log

- Directory: `~/Documents/OS-maintenance/` (`mkdir -p` if missing).
- File: `<YYYY-MM-DD>.txt` from `date +%Y-%m-%d`.
- Content: a **brief** plain-text entry — Findings, Cause, Action. Replicate
  the structure of the most recent historical entry exactly (header, section
  names, wrapping); when no entries exist, use `template.txt` in this skill's
  directory.
- **Write only after the user confirms.** Show the drafted entry first; if
  today's file already exists, append.
- Provenance in the entry must match reality: write `SMART PASSED` only for
  root `smartctl -H` output, and `collected via pkexec` / `supplied by user`
  only when root output was actually obtained. Otherwise record inferred
  sources and snapshot times explicitly (e.g. `per smartd attrlog at HH:MM
  (inferred)`, `ENABLED=no in ufw.conf`).
