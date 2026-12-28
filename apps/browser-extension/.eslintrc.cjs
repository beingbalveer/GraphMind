module.exports = {
  root: true,
  parser: "@typescript-eslint/parser",
  parserOptions: {
    ecmaVersion: 2022,
    sourceType: "module",
  },
  plugins: ["@typescript-eslint"],
  extends: ["eslint:recommended", "plugin:@typescript-eslint/recommended"],
  env: {
    browser: true,
    es2022: true,
    webextensions: true,
  },
  ignorePatterns: ["dist/", "node_modules/", "public/"],
  overrides: [
    {
      files: ["scripts/**/*.mjs", "vitest.config.ts"],
      env: { node: true },
    },
    {
      files: ["tests/**/*.ts"],
      env: { node: true },
    },
  ],
};
