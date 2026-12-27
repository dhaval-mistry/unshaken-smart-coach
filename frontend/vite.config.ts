import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  // The page's security policy blocks inline files, so keep every asset separate.
  build: { assetsInlineLimit: 0 },
  test: { environment: 'jsdom', setupFiles: './src/test/setup.ts' },
})
