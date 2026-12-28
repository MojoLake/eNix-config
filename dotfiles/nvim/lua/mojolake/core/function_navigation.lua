local M = {}

local function_nodes = {
    function_definition = true, -- C, C++, Python, Lua
    function_declaration = true, -- JavaScript, TypeScript, Lua
    function_expression = true,
    generator_function = true,
    generator_function_declaration = true,
    arrow_function = true,
    method_definition = true,
    method_declaration = true,
    constructor_declaration = true,
    lambda_expression = true,
    lambda = true,
    function_item = true, -- Rust
    closure_expression = true,
    function_literal = true, -- Go
    ["function"] = true, -- Older JavaScript parsers
    fn_decl = true, -- Zig
};

function M.goto_start()
    local ok, node = pcall(function()
        local parser = vim.treesitter.get_parser(0)
        if not parser then
            return nil
        end
        parser:parse()
        return vim.treesitter.get_node({ ignore_injections = false })
    end)
    if not ok or not node then
        vim.notify("Function navigation needs a Tree-sitter parser for this filetype", vim.log.levels.WARN)
        return
    end

    while node do
        if function_nodes[node:type()] then
            local row, col = node:start()
            vim.cmd("normal! m'") -- Preserve the origin in the jump list.
            vim.api.nvim_win_set_cursor(0, { row + 1, col })
            vim.cmd("normal! zv")
            return
        end
        node = node:parent()
    end
    vim.notify("Cursor is not inside a function", vim.log.levels.INFO)
end

vim.keymap.set("n", "[f", M.goto_start, { desc = "Go to enclosing function start" })

return M
