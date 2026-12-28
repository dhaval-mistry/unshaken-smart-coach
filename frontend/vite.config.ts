import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'
import packages from './package.json' with { type: 'json' }

export default defineConfig({
  plugins: [react()],
  resolve: {
    // Finds our logging library in ../libs. It uses the packages installed here.
    tsconfigPaths: true,
    dedupe: Object.keys(packages.dependencies).filter((name) => name.startsWith('@opentelemetry/')),
  },
  // The page's security policy blocks inline files, so keep every asset separate.
  build: { assetsInlineLimit: 0 },
  test: { environment: 'jsdom', setupFiles: './src/test/setup.ts' },
})
