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
    es2022: true,
    node: true,
  },
  ignorePatterns: ["dist/", "node_modules/"],
  overrides: [
    {
      files: ["src/**/*.ts"],
      env: { es2022: true },
    },
  ],
};
