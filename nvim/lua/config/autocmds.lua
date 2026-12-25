vim.api.nvim_del_augroup_by_name("lazyvim_wrap_spell")

-- Keep the terminal background when the light/dark setting changes.
local function highlights()
    vim.api.nvim_set_hl(0, "SignColumn", { link = "LineNr" })
    vim.api.nvim_set_hl(0, "FoldColumn", { link = "LineNr" })
    -- Separate floating help and completion from the text beneath them.
    -- The terminal palette is active, so set the 256-color equivalents too.
    local light = vim.o.background == "light"
    local popup = { bg = light and "#e4e4e4" or "#3a3a3a", ctermbg = light and 254 or 237 }
    vim.api.nvim_set_hl(0, "NormalFloat", popup)
    vim.api.nvim_set_hl(0, "FloatBorder", vim.tbl_extend("force", popup, { fg = "#808080", ctermfg = 244 }))
    vim.api.nvim_set_hl(0, "Pmenu", { link = "NormalFloat" })
    vim.api.nvim_set_hl(0, "PmenuSel", { reverse = true })
    vim.api.nvim_set_hl(0, "OverLength", { underline = true })
end
highlights()
vim.api.nvim_create_autocmd("ColorScheme", { pattern = "vim", callback = highlights })

-- Highlight text past column 80 only in regular code buffers.
local column_limit = vim.api.nvim_create_augroup("ColumnLimit", { clear = true })
vim.api.nvim_create_autocmd({ "BufEnter", "WinEnter", "FileType", "TermOpen" }, {
    group = column_limit,
    callback = function()
        if vim.bo.buftype ~= "" or vim.bo.filetype == "markdown" or vim.bo.filetype == "html" then
            vim.cmd("match none")
        else
            vim.cmd([[match OverLength /\%81v.*/]])
        end
    end,
})

-- Skeleton file for new Java programs, with class name substituted
vim.api.nvim_create_autocmd("BufNewFile", {
    group = vim.api.nvim_create_augroup("JavaSkeleton", { clear = true }),
    pattern = "*.java",
    callback = function()
        vim.cmd("0r ~/dotfiles/java.skeleton")
        vim.cmd([[%s/ClassName/\=expand('%:t:r')/g]])
    end,
})
