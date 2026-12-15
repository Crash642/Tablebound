// Targeted A-06 check in WebView2 (not part of the default e2e run): desktop/check_webview2_a06.ps1
import { defineConfig } from '@playwright/test';
export default defineConfig({ testDir: './webview2', workers: 1, timeout: 60_000 });
