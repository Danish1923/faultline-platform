import { spawn, spawnSync } from 'node:child_process';
const port = 3105;
const server = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-p', String(port)],
  { stdio: 'ignore', windowsHide: true });
try {
  let ready = false;
  for (let i = 0; i < 120; i++) {
    try { const r = await fetch('http://127.0.0.1:' + port); if (r.ok) { ready = true; break; } }
    catch {}
    if (server.exitCode !== null) break;
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  if (!ready) throw new Error('Built server did not start');
  const test = spawnSync(process.execPath, ['node_modules/@playwright/test/cli.js', 'test'], {
    stdio: 'inherit', env: { ...process.env, PLAYWRIGHT_BASE_URL: 'http://127.0.0.1:' + port }
  });
  process.exitCode = test.status ?? 1;
} finally {
  server.kill();
}
