import { defineConfig } from '@playwright/test'
export default defineConfig({
 testDir:'./tests/e2e', fullyParallel:false, workers:1, forbidOnly:true,
 retries:0, reporter:'list', timeout:60000, globalSetup:'./tests/e2e/setup.ts',
 use:{baseURL:'https://127.0.0.1:15173',ignoreHTTPSErrors:true,trace:'off'},
 projects:[{name:'desktop',use:{viewport:{width:1440,height:1000}}},{name:'mobile',use:{viewport:{width:390,height:844},isMobile:true,hasTouch:true}}]
})
