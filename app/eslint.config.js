// ESLint flat config: Expo's rules, Prettier owns formatting, plus the project's own bans.
const { defineConfig } = require('eslint/config');
const expoConfig = require('eslint-config-expo/flat');
const prettierConfig = require('eslint-config-prettier');

// A colour written as a literal anywhere but the tokens file is a defect (plan, Global
// Constraints: every colour comes from src/ui/tokens.ts). Matches #rgb, #rgba, #rrggbb,
// #rrggbbaa and rgb()/rgba()/hsl()/hsla() strings.
const COLOUR_LITERAL = String.raw`/^\s*(#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})|(rgba?|hsla?)\(.*\))\s*$/`;
const COLOUR_MESSAGE = 'Use a colour from src/ui/tokens.ts instead of a literal.';

module.exports = defineConfig([
  expoConfig,
  prettierConfig,
  {
    ignores: ['android/*', 'ios/*', '.expo/*', 'coverage/*', 'dist/*', 'src/types/*'],
  },
  {
    // eslint-config-expo registers the TypeScript plugin for TypeScript files only.
    files: ['**/*.ts', '**/*.tsx'],
    rules: { '@typescript-eslint/no-explicit-any': 'error' },
  },
  {
    rules: {
      'no-restricted-syntax': [
        'error',
        { selector: `Literal[value=${COLOUR_LITERAL}]`, message: COLOUR_MESSAGE },
        { selector: `TemplateElement[value.raw=${COLOUR_LITERAL}]`, message: COLOUR_MESSAGE },
      ],
    },
  },
  {
    // Any app with the right to read the phone's log could read it there (threat model 2.14).
    files: ['src/**/*.ts', 'src/**/*.tsx'],
    rules: { 'no-console': 'error' },
  },
  {
    files: ['src/**/*.tsx'],
    ignores: ['src/ui/DensityCanvas.tsx'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          name: '@shopify/react-native-skia',
          importNames: ['Canvas'],
          message: 'Use DensityCanvas: a plain Canvas is wrong once the display size changes.',
        },
      ],
    },
  },
  {
    // The one place colour values are written down, its test (which pins the approved palette),
    // and the native config, which Node loads before bundling and so cannot import the tokens
    // (app.config.test.ts pins its copies).
    files: ['src/ui/tokens.ts', 'src/ui/tokens.test.ts', 'app.config.ts'],
    rules: { 'no-restricted-syntax': 'off' },
  },
]);
