import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: { port: 3000, host: '0.0.0.0' },
  build: {
    chunkSizeWarningLimit: 1000,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined;
          if (id.includes('reactflow')) return 'reactflow-vendor';
          if (id.includes('ag-grid-react')) return 'ag-grid-react-vendor';
          if (id.includes('ag-grid-community')) return 'ag-grid-core-vendor';
          return 'vendor';
        }
      }
    }
  }
});
