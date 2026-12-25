import js from '@eslint/js';
import prettier from 'eslint-config-prettier';
import boundaries from 'eslint-plugin-boundaries';
import importX from 'eslint-plugin-import-x';
import a11y from 'eslint-plugin-jsx-a11y';
import hooks from 'eslint-plugin-react-hooks';
import refresh from 'eslint-plugin-react-refresh';
import vitest from '@vitest/eslint-plugin';
import testingLibrary from 'eslint-plugin-testing-library';
import playwright from 'eslint-plugin-playwright';
import ts from 'typescript-eslint';

const allow = (from, to) => ({
  from: { element: { type: from } },
  allow: { to: { element: { type: to } } },
});

const productIgnores = [
  'src/**/*.test.{ts,tsx}',
  'src/test/**',
  'src/**/*test-fixtures.ts',
  'src/**/*test-network-fixtures.ts',
];

const testInfrastructureImport = {
  group: [
    'vitest',
    'msw',
    'msw/*',
    '@testing-library/*',
    '**/test/**',
    '**/*test-fixtures*',
    '**/*test-network-fixtures*',
    '**/*.test',
    '**/*.test.*',
  ],
  message: 'Product modules must not depend on test infrastructure.',
};
const chatFeatureImport = {
  group: [
    '../chat',
    '../chat/*',
    '../../chat',
    '../../chat/*',
    '@/features/chat',
    '@/features/chat/*',
  ],
  message: 'Features expose their own domain contracts; compose the chat from pages.',
};

export default ts.config(
  { ignores: ['dist/**', 'node_modules/**', 'playwright-report/**', 'test-results/**'] },
  js.configs.recommended,
  {
    files: ['**/*.ts', '**/*.tsx'],
    extends: [ts.configs.recommendedTypeChecked],
    languageOptions: {
      parserOptions: { projectService: true, tsconfigRootDir: import.meta.dirname },
    },
    plugins: {
      'react-hooks': hooks,
      'jsx-a11y': a11y,
      'react-refresh': refresh,
      boundaries,
      'import-x': importX,
    },
    settings: {
      ...importX.flatConfigs.typescript.settings,
      'import-x/resolver': { typescript: { project: './tsconfig.json' } },
      'import/resolver': { typescript: { project: './tsconfig.json' } },
      'boundaries/root-path': import.meta.dirname,
      'boundaries/elements': [
        { type: 'app', pattern: 'src/app' },
        { type: 'pages', pattern: 'src/pages' },
        { type: 'features', pattern: 'src/features/*', capture: ['name'] },
        { type: 'shared', pattern: 'src/shared/*' },
        { type: 'test', pattern: 'src/test' },
      ],
      'boundaries/files': [{ pattern: 'src/main.tsx', category: 'entry' }],
    },
    rules: {
      ...hooks.configs.recommended.rules,
      ...a11y.configs.recommended.rules,
      'react-refresh/only-export-components': ['error', { allowConstantExport: true }],
      'import-x/no-cycle': 'error',
      '@typescript-eslint/no-unsafe-type-assertion': 'error',
      '@typescript-eslint/consistent-type-assertions': [
        'error',
        { assertionStyle: 'as', objectLiteralTypeAssertions: 'never' },
      ],
      complexity: ['error', { max: 10 }],
      'max-depth': ['error', { max: 3 }],
      'max-nested-callbacks': ['error', { max: 3 }],
      'boundaries/dependencies': [
        'error',
        {
          default: 'disallow',
          policies: [
            {
              from: { file: { categories: 'entry' } },
              allow: { to: { element: { type: 'app' } } },
            },
            allow('app', ['pages', 'features', 'shared']),
            allow('pages', ['features', 'shared']),
            allow('features', ['shared']),
            allow('shared', ['shared']),
            {
              from: { element: { type: 'features' } },
              allow: { to: { element: { type: 'features', fileInternalPath: 'index.ts' } } },
            },
          ],
        },
      ],
    },
  },
  {
    files: ['src/shared/api/generated/**/*.ts'],
    rules: {
      // Preserve OpenAPI's documented enum alongside its forward-compatible string union.
      '@typescript-eslint/no-redundant-type-constituents': 'off',
    },
  },
  {
    files: ['src/**/*.test.{ts,tsx}'],
    plugins: { vitest, 'testing-library': testingLibrary },
    rules: {
      'vitest/valid-expect': 'error',
      'vitest/no-focused-tests': 'error',
      'testing-library/no-wait-for-side-effects': 'error',
      'testing-library/no-node-access': 'error',
    },
  },
  {
    files: ['e2e/**/*.ts'],
    plugins: { playwright },
    rules: {
      'playwright/missing-playwright-await': ['error', { includePageLocatorMethods: true }],
      'playwright/no-wait-for-timeout': 'error',
      'playwright/no-focused-test': 'error',
    },
  },
  {
    files: ['src/**/*.{ts,tsx}'],
    ignores: productIgnores,
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [testInfrastructureImport],
        },
      ],
    },
  },
  {
    files: ['src/features/**/*.{ts,tsx}'],
    ignores: productIgnores,
    rules: {
      'no-restricted-imports': [
        'error',
        { patterns: [testInfrastructureImport, chatFeatureImport] },
      ],
    },
  },
  prettier,
);
