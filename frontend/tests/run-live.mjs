import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
const config = Object.fromEntries(readFileSync('../.env', 'utf8').replace(/^\uFEFF/, '').split(/\r?\n/)
  .filter(line => line && !line.startsWith('#') && line.includes('='))
  .map(line => [line.slice(0, line.indexOf('=')), line.slice(line.indexOf('=') + 1)]));
const result = spawnSync(process.execPath, ['node_modules/@playwright/test/cli.js', 'test', 'tests/live.spec.ts'], {
  stdio: 'inherit', env: { ...process.env, PLAYWRIGHT_BASE_URL: 'http://127.0.0.1:3000',
    FAULTLINE_LIVE_EMAIL: config.ADMIN_EMAIL, FAULTLINE_LIVE_PASSWORD: config.ADMIN_PASSWORD }
});
process.exitCode = result.status ?? 1;
