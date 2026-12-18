import { defineConfig } from 'vitest/config'

// Kept separate from vite.config.ts: Vitest bundles its own Vite copy, and
// mixing the two configs breaks the app's type-checked build.
export default defineConfig({
  test: {
    environment: 'jsdom',
    globals: false,
  },
})
