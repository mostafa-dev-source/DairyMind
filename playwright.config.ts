
import { defineConfig } from '@playwright/test';
import { existsSync } from 'node:fs';

const windows = process.platform === 'win32';
const pythonPath = windows ? '.venv\\Scripts\\python.exe' : '.venv/bin/python';
const python = existsSync(pythonPath) ? pythonPath : 'python';
const edge = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const executablePath = process.env.DAIRYMIND_BROWSER_PATH ?? (windows && existsSync(edge) ? edge : undefined);

export default defineConfig({
  testDir: './browser',
  timeout: 45000,
  workers: 1,
  use: {
    baseURL: 'http://127.0.0.1:8123',
    viewport: { width: 1440, height: 1000 },
    launchOptions: { executablePath, args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: python + ' -m uvicorn dairymind.api:app --host 127.0.0.1 --port 8123',
    url: 'http://127.0.0.1:8123/api/health',
    env: { OMP_NUM_THREADS: '2', DAIRYMIND_DB: 'runtime/browser-' + process.pid + '.sqlite3' },
    timeout: 90000,
  },
});
