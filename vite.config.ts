import { defineConfig } from 'vite';
import { resolve } from 'node:path';

// Source lives in frontend/. The build goes to static_build/ (generated, untracked) which Django
// serves through STATICFILES_DIRS. `base: '/static/'` matches Django's STATIC_URL.
export default defineConfig({
  root: 'frontend',
  base: '/static/',
  publicDir: false,
  server: { port: 5173, strictPort: true, cors: { origin: ['http://localhost:8000', 'http://127.0.0.1:8000'] } },
  build: {
    outDir: resolve(__dirname, 'static_build'),
    emptyOutDir: true,
    manifest: true,
    // Fonts stay separate files (cacheable, fetched only for the subsets a page uses) instead of base64 inside the CSS.
    assetsInlineLimit: (file) => (/\.(woff2?|ttf)$/.test(file) ? false : undefined),
    // The lazy three.js chunk is about 515 kB minified (130 kB gzip) by design.
    chunkSizeWarningLimit: 600,
    rollupOptions: { input: [resolve(__dirname, 'frontend/ts/main.ts'), resolve(__dirname, 'frontend/ts/staff.ts'), resolve(__dirname, 'frontend/ts/checkin.ts')] },  // staff.ts: login and 2FA pages (CSS only)
  },
});
