return {
      "nvim-treesitter/nvim-treesitter",
      build = ":TSUpdate",
      event = { "BufReadPost", "BufNewFile" },
      config = function()
        require("nvim-treesitter.configs").setup({
          ensure_installed = {
            "c",
            "cpp",
            "rust",
            "javascript",
            "typescript",
            "tsx",
            "html",
            "css",
            "lua",
            "markdown",
            "markdown_inline",
            "zig",
          },
          highlight = { enable = true },
          indent = {
            enable = true,
            disable = { "c", "cpp" },
          },
        })
      end,
--     nvim-ts-auto
-- tag').setup()
}
