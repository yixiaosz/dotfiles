return {
    -- Keep LazyVim's plugin shortcuts and LSP bindings. Vim owns the motion keys.
    { "LazyVim/LazyVim", opts = { colorscheme = "vim", defaults = { keymaps = false } } },
    { "folke/tokyonight.nvim", enabled = false },
    { "catppuccin/nvim", name = "catppuccin", enabled = false },
    { "folke/flash.nvim", enabled = false },
    { "nvim-mini/mini.ai", enabled = false },
    { "nvim-treesitter/nvim-treesitter-textobjects", enabled = false },
    { "windwp/nvim-ts-autotag", enabled = false },

    -- Keep WhichKey, the Snacks picker and Persistence. Use native `:`.
    { "folke/noice.nvim", enabled = false },
    { "akinsho/bufferline.nvim", enabled = false },
    { "folke/todo-comments.nvim", enabled = false },
    { "MagicDuck/grug-far.nvim", enabled = false },
    {
        "folke/snacks.nvim",
        keys = {
            { "<leader>e", false },
            { "<leader>E", false },
            { "<leader>fe", false },
            { "<leader>fE", false },
        },
        opts = {
            dashboard = { enabled = false },
            explorer = { enabled = false },
            indent = { enabled = false },
            scroll = { enabled = false },
            words = { enabled = false },
            notifier = { enabled = false },
            input = { enabled = false },
        },
    },

    -- One global line. Use the terminal's own colors, including for the mode.
    {
        "nvim-lualine/lualine.nvim",
        opts = function(_, opts)
            opts.options.theme = { normal = { a = { gui = "bold,reverse" }, b = {}, c = {} } }
            opts.options.icons_enabled = false
            opts.options.section_separators = ""
            opts.options.component_separators = ""
            opts.sections = {
                lualine_a = { "mode" },
                lualine_b = { "branch" },
                lualine_c = { { "filename", path = 1 } },
                lualine_x = { "diagnostics" },
                lualine_y = {},
                lualine_z = { "location" },
            }
        end,
    },

    -- Keep insert-mode completion, snippets and pairs out of the command line.
    { "nvim-mini/mini.pairs", opts = { modes = { command = false } } },
    {
        "saghen/blink.cmp",
        opts = {
            cmdline = { enabled = false },
            completion = { ghost_text = { enabled = false }, documentation = { auto_show = false } },
        },
    },

    -- Language servers still provide navigation and counts in the status line.
    { "lewis6991/gitsigns.nvim", enabled = false },
    { "folke/trouble.nvim", enabled = false },
    { "mfussenegger/nvim-lint", enabled = false },
    { "stevearc/conform.nvim", enabled = false },
    {
        "mason-org/mason.nvim",
        opts = function(_, opts)
            -- Don't install formatters on machines that only need navigation.
            opts.ensure_installed = vim.tbl_filter(function(tool)
                return tool ~= "stylua" and tool ~= "shfmt"
            end, opts.ensure_installed)
        end,
    },
    {
        "neovim/nvim-lspconfig",
        opts = {
            servers = { pyright = {} },
            inlay_hints = { enabled = false },
            diagnostics = { virtual_text = false, signs = false, underline = false },
        },
    },
}
