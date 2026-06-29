const js = require("@eslint/js");
const globals = require("globals");

module.exports = [
  // 直接放入官方推荐规则，替代原来的 extends
  js.configs.recommended,
  {
    files: ["**/*.{js,cjs,mjs}"],
    languageOptions: {
      globals: globals.node,
      ecmaVersion: "latest"
    }
  }
];