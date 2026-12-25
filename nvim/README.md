# LazyVim for a Vim workflow

Start `nvim` in a project directory. The editor uses Neovim's built-in `vim`
colorscheme and the terminal's background. The bottom line shows mode, branch,
file, diagnostic counts and cursor position. Vim has its own separate `vimrc`.

## First five minutes

1. **Learn shortcuts.** Press `Space` in Normal mode and pause for WhichKey.
   Try `Space f` to see file commands. `Esc` dismisses the hints.
2. **Open a file.** Press `Space Space`, type part of a filename, then press
   `Enter`. Use `Space ,` to switch open buffers. The sidebar is disabled.
3. **Search a project.** Press `Space /`, type a phrase and preview the matches.
   `Ctrl-N` and `Ctrl-P` move through results. `Enter` opens a match.
   Use plain `/` to search only the current file.
4. **Explore Python or Lua.** Put the cursor on a function call. Press `K` for
   documentation, `gd` for the definition and `Ctrl-O` to jump back. `Space c r`
   renames a symbol across its references. Review edits before saving.
5. **Resume work.** Open a second file with `:vsplit filename`. Move between
   splits with `Ctrl-H/J/K/L`. Save your files and quit with `:qa`. Start `nvim`
   in the same directory and press `Space q s` to restore the layout. Sessions
   save automatically on exit; `Space q d` skips saving the current session.

`s`/`S`, `H`/`M`/`L`, `j`/`k`, `n`/`N` and `Ctrl-T` keep their Vim meanings.
Formatting on save, Git change markers and inline diagnostic text are off.

## While typing

Brackets and quotes pair automatically. Completion offers symbols, snippets,
paths and words from open buffers. Use `Ctrl-N`/`Ctrl-P` to select, `Enter` to
accept, `Ctrl-E` to dismiss, and `Tab`/`Shift-Tab` to move between snippet fields.
The `:` command line stays at the bottom and uses native command completion.

## Shell commands

- Type `:!ls -la` to see output and exit status in a temporary terminal tab.
  Scroll or search as usual. Use `:q` or `q` to return to your file.
- `:!!` repeats the last command run this way. The history entry starts with `Shell`.
- For interactive input, press `i`. Press `Ctrl-\` then `Ctrl-N` to return to Normal mode.
- `:read !cmd` and filters like `:%!sort` keep their usual behavior.

## Configuration

- [Plugin choices](lua/plugins/editor.lua): remove an `enabled = false` override
  to restore that LazyVim plugin. Restart and check `:Lazy` for plugin status.
- [Editing options](lua/config/options.lua), [keymaps](lua/config/keymaps.lua),
  [highlights and the Java template](lua/config/autocmds.lua), [shell output](lua/config/shell.lua).
- `:Mason` shows installed language tools. Pyright requires Node.js and npm.
  Tree-sitter handles syntax highlighting independently of language servers.
  Project text search uses `rg` (ripgrep).
