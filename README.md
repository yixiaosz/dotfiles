# Yixiao's Dotfiles

## Quick setup on a fresh Ubuntu server

I made this `setup_ubuntu.sh` script to bootstrap the whole CLI environment in one go: it updates and upgrades apt packages, installs base packages (zsh, vim, git, tmux, btop, etc., plus symlinking `fdfind` to `fd`), sets up Oh My Zsh + zsh-autosuggestions, installs uv / OpenCode / Neovim via their official installers, symlinks the dotfiles (`zshrc`, `tmux.conf`, `vimrc`, `nvim/`, `skills/`) into place, installs vim-plug and Vim plugins headlessly, runs a headless `:Lazy restore` for Neovim, and switches the login shell to zsh. It prints a plan and asks for confirmation before making any changes.

```shell
# Clone the repo to ~/dotfiles (the script expects this exact path)
git clone https://github.com/yixiaosz/dotfiles.git ~/dotfiles

# Make the script executable and run it with bash
chmod +x ~/dotfiles/setup_ubuntu.sh
bash ~/dotfiles/setup_ubuntu.sh
```

Log out and back in afterwards for the shell change to take effect. The script is safe to re-run — steps that are already done are skipped.

## Installation

Clone the repository:

```shell
# Clone the repo
git clone https://github.com/yixiaosz/dotfiles.git

# Check what do you need
cd ./dotfiles && ls -a

# (optional) Remove the .git folder so you can initialize your own later
rm -rf ./.git
```

## Prerequisites

On a vanilla Ubuntu setup, install zsh and oh-my-zsh before using the `zshrc`.

```shell
# Install zsh
sudo apt update && sudo apt install -y zsh

# Install oh-my-zsh
sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)"
```

If the installer did not switch your default shell, do it manually, then log out and back in for the change to take effect.

```shell
chsh -s $(which zsh)
```

## Usage

Configuration files in this repository are stored without the leading dot (`.`) to prevent accidental loading. To use a specific configuration, either copy it to your home directory or create a symbolic link.

### Option A: Copy the file

Copy `vimrc` to your home directory as `.vimrc`.
> **Note:** Check for and back up any existing configuration files before overwriting.

```shell
cp -i ~/dotfiles/vimrc ~/.vimrc
```

### Option B: Create a symbolic link

Link `vimrc` to your home directory as `.vimrc`. This allows updates in the repository to be reflected immediately.

> **Note:** Ensure no file currently exists at the destination before linking.

```shell
ln -s ~/dotfiles/vimrc ~/.vimrc
```

## More details

<details>
<summary><h3>Global gitignore</h3></summary>

Link `gitignore_global` into your home directory, then configure Git to use it.

```shell
ln -s ~/dotfiles/gitignore_global ~/.gitignore_global
git config --global core.excludesfile ~/.gitignore_global
```

You can also add it manually by editing the `.gitconfig` file.

```shell
[core]
    excludesfile = ~/.gitignore_global
``` 

#### Verify the git configuration

If you see the path to the `.gitignore_global` file, such as `/Users/[username]/.gitignore_global`, it's successfully configured.

```shell
git config core.excludesfile
```

</details>
<details>
<summary><h3>Oh-my-zsh</h3></summary>

I use oh-my-zsh to manage my zsh plugins. Make sure you check out the `plugins=()` section in the `zshrc` and install the included plugins. 

Built-in plugins such as `ssh-agent` and `colored-man-pages` ship with oh-my-zsh, but custom plugins must be cloned manually since there is no plugin manager. 

I use the following custom plugin(s):
- `zsh-autosuggestions` (highly recommended)

```shell
git clone https://github.com/zsh-users/zsh-autosuggestions ${ZSH_CUSTOM:-~/.oh-my-zsh/custom}/plugins/zsh-autosuggestions
```

</details>
<details>
<summary><h3>TX-02 and Nerd Font icons</h3></summary>

Install TX-02 separately on each desktop. To add the LazyVim icons, run this
once **on the computer running the terminal**, even when Neovim runs over SSH:

```sh
bash ~/dotfiles/bin/install-tx02-icons.sh
```

The script verifies the download and installs only **Symbols Nerd Font Mono**.
It leaves TX-02 unchanged. You can rerun it after pulling updates.

- **Linux / Alacritty:** The script installs the font under `~/.local/share/fonts/`,
  links [the TX-02 fallback rule](fontconfig/60-tx-02-symbols.conf) into
  `~/.config/fontconfig/conf.d/`, and verifies the icon mappings. Requires
  `curl`, `tar`, `xz` and Fontconfig. Existing `fonts.conf` settings are preserved.
- **macOS / Alacritty:** The script installs the font under `~/Library/Fonts/`.
  macOS controls font fallback through Core Text and ignores the Linux rule.
- **Ghostty:** [Nerd Font icons are built in](https://ghostty.org/docs/config).
  Keep `font-family = "TX-02"`. The separate installation is usually unnecessary.

Fully quit and reopen the terminal. Each label below should have an icon:

```sh
printf '󰀫 variable   class  󱄽 snippet\n'
```

</details>
<details>
<summary><h3>Alacritty</h3></summary>

The config lives in `alacritty/alacritty.toml` and imports a theme from the `alacritty/themes/` directory, so both need to be in place.

```shell
mkdir -p ~/.config/alacritty
ln -s ~/dotfiles/alacritty/alacritty.toml ~/.config/alacritty/alacritty.toml
ln -s ~/dotfiles/alacritty/themes ~/.config/alacritty/themes
```

To switch themes, edit the `import` line at the top of `alacritty.toml`. Changes apply immediately thanks to `live_config_reload`.

> **Note:** The font is set to `TX-02` and the shell to `/usr/bin/zsh` — adjust these if your setup differs.

</details>
<details>
<summary><h3>Ghostty</h3></summary>

Link the base config and the override for your operating system to Ghostty's config location. Link only one platform-specific override.

```shell
mkdir -p ~/.config/ghostty
ln -s ~/dotfiles/ghostty/config ~/.config/ghostty/config

# Linux override
ln -s ~/dotfiles/ghostty/config.linux ~/.config/ghostty/config.linux

# macOS override
ln -s ~/dotfiles/ghostty/config.macos ~/.config/ghostty/config.macos
```

> **Note:** I made `config.linux` automatically attach Ghostty to the `main` tmux session, with the same session window setup as the `tmux-init` function in `zshrc`.

</details>
<details>
<summary><h3>Fontconfig</h3></summary>

I use en_US locale but also need to work with Simplified Chinese characters. This `fontconfig/fonts.conf` keeps the English fonts as the default while prioritizing Simplified Chinese Noto CJK fonts over Japanese variants for CJK fallback. It also excludes the ratio separator (`U+2236`) from Noto Sans CJK fonts so clock separators fall back to a narrower non-CJK glyph.

Add "Chinese (simplified)" at `Settings/System/Region & Language/Manage Installed Languages/Install / Remove Languages...` or just install Noto CJK via apt.
```shell
sudo apt install fonts-noto-cjk
```

```shell
mkdir -p ~/.config/fontconfig
ln -s ~/dotfiles/fontconfig/fonts.conf ~/.config/fontconfig/fonts.conf
```

Clear font cache
```shell
fc-cache -f
```

</details>
<details>
<summary><h3>Neovim</h3></summary>

The [Neovim walkthrough](nvim/README.md) covers this LazyVim setup, including project search, Python navigation, and shell commands. Link the whole `nvim` directory.

```shell
mkdir -p ~/.config
ln -s ~/dotfiles/nvim ~/.config/nvim
```

On first launch, lazy.nvim will install all plugins pinned in `lazy-lock.json`.

#### Syncing Neovim plugins across machines

Plugin versions are pinned in `nvim/lazy-lock.json`, which is tracked in this repo. To keep machines in sync:

- Run `:Lazy update` on your **primary machine only**, then commit and push the updated lockfile.
- On all other machines, pull and run `:Lazy restore` to check out the exact pinned commits.

> **Note:** Avoid running `:Lazy update` on more than one machine, or the lockfile will ping-pong between commits.

</details>
<details>
<summary><h3>Agentic skills</h3></summary>

Skills are stored in `skills/<name>/SKILL.md`. To make them work in, for example, opencode, I like to sym link the whole `skills/` dir to opencode's config, so new skills appear automatically.

```shell
ln -s ~/dotfiles/skills ~/.config/opencode/skills
```

Included skills:

- `system-health-check` — I use this skill to conduct read-only health check and log-spam scan for Ubuntu/Debian systemd machines. It detects available tooling and hardware, ranks findings by severity, and writes a dated report for later reference.
- `system-health-check-mac` — I use this skill to conduct a read-only health check and unified-log error/fault scan on macOS (Apple Silicon or Intel, laptop or desktop). It inspects services, storage, memory, power, network, and security posture, ranks findings by severity, and writes a dated maintenance report.
- `opencode-session-cleanup` — I use this skill to list, filter, and delete old OpenCode sessions stored in `opencode.db`, then checkpoint and VACUUM to reclaim disk space. It also sweeps orphaned `tool-output/`, `session_diff/`, and log leftovers under `~/.local/share/opencode`.
- `cover-letter-tailoring` — I use this skill to turn an informative, generic, detail-heavy, or unfinished cover letter draft (or CV + job description) into a sincere, concise, HR-readable 1-page cover letter tailored to a specific role and organisation, including web research on the organisation and a mandatory second-model naturalness and effectiveness review.
- `new-day-new-todo` — I use this skill to check `~/Documents/todo/` for today's todo file (`todo-YYYYMMDD.md`), create it if missing, and copy unchecked items from the latest earlier todo list with leftovers under `Leftovers` (never modifying earlier files, and asking or stopping on uncertainty). It also works headlessly via `~/Documents/todo/new-day-new-todo.sh`.

</details>
