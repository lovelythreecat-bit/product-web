import { homepageAssets } from './scripts/homepage-assets'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'
// Publish the explicitly approved homepage illustrations; keep other public files private.
// Real user case imagery continues to use the permission-controlled site API.
export default defineConfig({plugins:[vue(),homepageAssets()],build:{copyPublicDir:false,rollupOptions:{output:{manualChunks(id){
 if(id.includes('/element-plus/es/components/table/')) return 'element-table'
 if(id.includes('/vue/') || id.includes('/@vue/') || id.includes('/vue-router/')) return 'vue'
}}}},server:{host:'127.0.0.1',port:15173,strictPort:true,
 proxy:{'/api':{target:'http://127.0.0.1:18000',changeOrigin:false}}
}})
