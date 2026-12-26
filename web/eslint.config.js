import js from '@eslint/js'
import globals from 'globals'
import tseslint from 'typescript-eslint'
import reactHooks from 'eslint-plugin-react-hooks'
export default tseslint.config(js.configs.recommended, ...tseslint.configs.recommended, reactHooks.configs['recommended-latest'], { files: ['src/**/*.{ts,tsx}'], languageOptions: { globals: globals.browser } }, { ignores: ['dist/**'] })
