-- Only rewrite a leading :! entered on the command line. Leave :read !,
-- range filters such as :%!sort, and scripted Ex commands alone.
vim.api.nvim_create_autocmd("CmdlineLeave", {
    pattern = ":",
    callback = function()
        local line = vim.fn.getcmdline()
        if not vim.v.event.abort and line:match("^%s*!%s*%S") then
            vim.fn.setcmdline((line:gsub("^%s*!", "Shell ", 1)))
        end
    end,
})

local previous
vim.api.nvim_create_user_command("Shell", function(opts)
    if opts.args ~= "!" then
        previous = opts.args
    elseif not previous then
        vim.notify("No previous shell command", vim.log.levels.WARN)
        return
    end

    vim.cmd("tab terminal " .. previous)
    vim.bo.buflisted = false
    vim.keymap.set("n", "q", "<cmd>quit<cr>", { buffer = true, desc = "Close output" })

    -- Terminal buffers ignore bufhidden=wipe. Wait until :q releases the buffer.
    vim.api.nvim_create_autocmd("BufHidden", {
        buffer = 0,
        once = true,
        callback = vim.schedule_wrap(function(ev)
            if vim.api.nvim_buf_is_valid(ev.buf) and #vim.fn.win_findbuf(ev.buf) == 0 then
                vim.api.nvim_buf_delete(ev.buf, { force = true })
            end
        end),
    })
end, { nargs = "+", complete = "shellcmd" })
