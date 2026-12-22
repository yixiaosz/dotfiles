---
name: system-health-check-mac
description: Run a read-only system health check on macOS (Apple Silicon or Intel, laptop or desktop), scan the unified log for error/fault spam, inspect services, storage, memory, power, network, and security posture, then write a dated maintenance report. Use when asked to check Mac system status, review logs, diagnose log spam or recurring warnings, or perform routine macOS maintenance.
---

# System Health Check (macOS)

A repeatable, **read-only** health check for macOS (laptop or desktop, Apple
Silicon or Intel). Detect host capabilities, run a compact core snapshot, rank
findings by severity, and optionally record a dated maintenance log entry.

## Principles

- **Read-only by default.** Diagnose and propose; never remediate, install,
  purge, or edit system state unless the user explicitly asks. Remove temporary
  log captures after parsing; maintenance-log writes require confirmation.
- **Capability-gated & defensive.** Adapt to the host's hardware and optional
  tools; skip unavailable checks gracefully and record why.
- **Always use `/usr/bin/log`.** `log` is a zsh builtin on macOS; invoke
  `/usr/bin/log` explicitly.
- **Bounded & stable commands.** Default detailed log window is **1 hour** with
  `--last`, `--predicate`, and `--style ndjson`. Scan older history only to
  establish onset/duration of an identified finding (with narrow predicates) or
  when explicitly asked. Prefix parsed output with `LC_ALL=C`.
- **One privileged probe.** Test `sudo -n true` once during preflight and never
  retry failures (avoids auth-log noise).
- **Triage before deep-diving.** Run one compact core snapshot first; deep-dive
  only into new, worsened, carried, or user-requested findings.
- **System updates are out of scope.** Do not run `softwareupdate` or
  `brew outdated`; state this once under `FINDINGS`.
- **Noise vs faults.** Classify chatter as `NOISE` only when transient or
  explained with no functional impact. Sustained, concentrated retry loops stay
  `WARN` even when the Mac feels normal.

## Workflow

### 1. Baseline & preflight

- Read the latest dated entry in `~/Documents/OS-maintenance/*.txt` (consult
  older entries only when a carried finding needs its original context). Carry
  forward open actions and compare material metric trends. If no entries exist,
  use `template.txt` in this skill's directory and include
  `INFO: no baseline - first run` under `FINDINGS`.
- Gather host context (`date`, `hostname`, `sw_vers`, `uname -m`, `uptime`,
  `hw.model`, `hw.memsize`, `kern.boottime`, battery presence via
  `pmset -g batt`, boot disk via `diskutil info /`, optional `jq`/`python3`/
  `brew`) and probe `sudo -n true` once.
- **Privileged checks:** If `sudo -n` succeeds, run the 5 commands below once
  non-interactively (do not retry failures). Otherwise hand this block to the
  user immediately, continue unprivileged checks, and incorporate any returned
  output before drafting:

```sh
sudo /usr/bin/log show --last 1h --style compact --predicate 'process == "sudo"'
sudo lsof -nP -iTCP -sTCP:LISTEN
sudo systemsetup -getremotelogin
sudo pfctl -s info
sudo powermetrics --samplers thermal,cpu_power -n 1 -i 1000
```

### 2. Core snapshot & targeted checks

- **Unified log & crash reports:** Capture
  `/usr/bin/log show --last 1h --style ndjson --predicate 'messageType == error OR messageType == fault'`
  **once** to a temp file (clean up with `trap`/`rm`), and derive all counts,
  top sources, fault samples, kernel/hardware warnings, timestamps, and
  representative messages from that capture. If capture fails or `jq` is absent,
  report as skipped — never interpret an empty capture as zero errors. If
  `~/.config/system-health-check-mac/benign.txt` exists, apply its patterns and
  report total, suppressed, and residual counts plus top residual sources; treat
  unmatched high-volume chatter as unclassified until assessed. Check
  `/Library/Logs/DiagnosticReports/*.ips` over a **4-day** window for Jetsam or
  panic reports.
- **Services & boot:** Check `launchctl list` non-zero exited jobs,
  `systemextensionsctl list`, and `pmset -g stats`. **Gotchas:** `launchctl`
  status `-9` (SIGKILL) is normal for on-demand Apple agents (`INFO` unless
  third-party); system extensions stuck in
  `terminated waiting to uninstall on reboot` are `WARN`; inventory
  LaunchAgents/Daemons only for failed/suspicious jobs; **never** enumerate
  login items with `osascript` (Automation/TCC prompt hangs non-interactive
  sessions).
- **Storage:** Root `df -hP /`, `mdutil -s /`, and `diskutil info <disk>` on
  the boot physical store (mapped from `diskutil info /`, commonly `disk0` on
  Apple Silicon — reports `SMART Status: Verified` without root). **Gotcha:**
  skip `df -i` (not meaningful on APFS). Run APFS/storage/local-snapshot
  deep-dives only for low-disk, purgeable-space, or snapshot findings.
- **Memory & CPU:** `memory_pressure` (macOS analogue to Linux PSI),
  `vm.swapusage`, `vm.loadavg`, and top CPU/memory processes. Add `vm_stat` or
  one-sample `top` only when abnormal.
- **Power, thermal, network:** On laptops, collect baseline battery/thermal
  state (`pmset -g batt`, `SPPowerDataType` cycles/health/capacity,
  `pmset -g therm`). Deep-dive sleep/wake assertions/logs and network stats
  (`ifconfig`, `networksetup`, `scutil --dns`, `netstat -s`, `SPAirPortDataType`)
  only for anomalies or requests (AirDrop and remote-tool sleep assertions are
  usually intentional).
- **Security & backup:** Collect baseline on all hosts (`fdesetup status`,
  `csrutil status`, `spctl --status`,
  `/usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate`,
  `tmutil destinationinfo` + `tmutil latestbackup` if configured). Run targeted
  `authd`/`sshd`/`sudo` log checks, `last`/`who`, unprivileged `lsof`, or
  `pkgutil`/`brew doctor` only for a relevant concern or request (still no
  update checks).

### 3. Triage & rank

Severity rubric:
- **CRIT** — functional impact, data risk, or security exposure (kernel panic,
  Jetsam kill storm, failed third-party launch jobs, disk full, SMART failure,
  unauthorized access).
- **WARN** — degradation likely to matter (low disk, rising error counters,
  repeated service failures, FileVault off on a laptop, firewall off, stale
  system extensions waiting to uninstall, sustained retry loops).
- **INFO** — noteworthy but harmless (no Time Machine destination, `-9`
  on-demand Apple agents, intentional sleep assertions, deprecated/cosmetic
  notices).
- **NOISE** — transient or explained high-volume spam with no functional impact;
  report source, volume, and first/last seen outside the problem list.

### 4. Report & maintenance log

#### Report format requirements

Plain text only. No markdown headings, tables, or bold. Aim for 30-45 lines,
excluding manual command blocks and same-day `UPDATES`.

**Header (exactly three lines, then a blank line):**

```
System log maintenance - <YYYY-MM-DD>
Host: <hostname> (<macOS version>, <chip/model>)
Monitoring window: last <N> <unit>
```

**Sections** — uppercase labels on their own line, no colon: `FINDINGS`,
`CAUSE`, `ACTION`; optional `UPDATES` for same-day follow-ups.

- **FINDINGS:** `- ` bullets hard-wrapped at ~78 columns (2-space hanging
  indent). First bullet = overall assessment (normal/degraded + top finding,
  without listing every clean check). Inline severity prefixes (`- WARN:`,
  `- CRIT:`, `- INFO:`, `- NOISE:`). Combine healthy storage/SMART, memory/swap,
  battery/thermal, and security state into one `INFO` baseline bullet; omit
  unchanged network/listener/package inventories unless relevant. Label carried
  items with age and current status in one bullet (don't repeat original root
  cause). Quantify findings and material deltas (counts, rates, units, prior
  dates). Collapse confirmed spam into one `NOISE` bullet (total, suppressed,
  residual, top sources, duration, impact). State once that system updates are
  out of scope.
- **CAUSE:** Short bullets only for new, worsened, or non-obvious findings. Flag
  unconfirmed single measurements; don't restate healthy states or noise already
  explained in `FINDINGS`.
- **ACTION:** Only new or still-open follow-ups with age. Verify, close, or
  escalate carried actions instead of copying them forward indefinitely.
- **Closing line (always last):**
  - If privileged results ran or were supplied by user:
    `No remediation performed by this check. Privileged results supplied by the user.`
  - If privileged checks were skipped:
    `No remediation performed by this check. Privileged checks skipped - manual commands above.`

#### Maintenance log

- Directory: `~/Documents/OS-maintenance/` (`mkdir -p` if missing); file:
  `<YYYY-MM-DD>.txt` from `date +%Y-%m-%d`.
- Content: the same plain-text `FINDINGS`/`CAUSE`/`ACTION` block matching the
  latest historical entry's header, section names, and wrapping (or
  `template.txt` on first run).
- For same-day rechecks or user-performed actions, append a short `UPDATES`
  block with timestamped bullets instead of a second full report, ending with
  the applicable closing line so it remains last.
- **Write only after the user confirms.** Show the drafted entry or update
  first.
