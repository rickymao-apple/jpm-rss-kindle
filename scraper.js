// Backwards-compatible entry point. Python and its matching Chromium own both scraping stages.
const {spawnSync} = require('node:child_process');
const {existsSync} = require('node:fs');
const {join} = require('node:path');
const local = join(__dirname, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const python = process.env.PYTHON || (existsSync(local) ? local : 'python3');
const result = spawnSync(python, [join(__dirname, 'crawler.py'), ...process.argv.slice(2)], {stdio:'inherit'});
if (result.error) console.error(result.error.message);
process.exitCode = result.status ?? 1;
