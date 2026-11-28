const fs = require('node:fs/promises');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { spawn } = require('node:child_process');
const { validateHex } = require('./native-flash.cjs');

// Exact files from the GAMO2 SS001 V1.23 update archive. Verify BOTH items:
// the vendor updater is an executable and must not be launched from arbitrary
// downloaded locations without authenticating the supplied bytes.
const EXPECTED_HASHES = Object.freeze({
  hex: 'fdfa6ab7abd55a7370a438dc9571b266aad1783882858ec94b3f6f1cd9454d3c',
  exe: 'b84447627cce03c7600d135fc6001c75995f48118928feea74d515c412e23970'
});

async function sha256(file, maxSize) {
  const stat = await fs.stat(file);
  if (!stat.isFile() || stat.size > maxSize || !stat.size) throw new Error('SS001ファイルのサイズが正しくありません。');
  const data = await fs.readFile(file);
  return createHash('sha256').update(data).digest('hex');
}

function createSS001Updater(spawnProcess = spawn, expectedHashes = EXPECTED_HASHES) {
  let selected = null;

  async function verify(hexFile, updaterFile) {
    const [hexHash, updaterHash] = await Promise.all([
      sha256(hexFile, 2 * 1024 * 1024),
      sha256(updaterFile, 4 * 1024 * 1024)
    ]);
    if (hexHash !== expectedHashes.hex) {
      throw new Error('SS001 V1.23のHEXと一致しません。GAMO2公式のファイルを選択してください。');
    }
    if (updaterHash !== expectedHashes.exe) {
      throw new Error('DAOupdate.exeの照合に失敗しました。公式アーカイブのツールを使用してください。');
    }
  }

  return {
    async select(hexFile) {
      selected = null;
      if (!hexFile) return null;
      if (path.basename(hexFile).toLowerCase() !== 'ss001_v1.23.hex') {
        throw new Error('SS001_v1.23.hexを選択してください。');
      }
      const updaterFile = path.join(path.dirname(hexFile), 'DAOupdate.exe');
      await verify(hexFile, updaterFile);
      const bytes = validateHex(await fs.readFile(hexFile, 'utf8'));
      selected = { hexFile, updaterFile };
      return { name: path.basename(hexFile), bytes, version: '1.23', verified: true, updaterName: 'DAOupdate.exe' };
    },
    async launch() {
      if (!selected) throw new Error('検証済みのSS001ファームウェアを選択してください。');
      const { hexFile, updaterFile } = selected;
      // Revalidate immediately before execution; both files may have changed
      // since the user selected the HEX in the file dialog.
      await verify(hexFile, updaterFile);
      return new Promise((resolve, reject) => {
        let child;
        try {
          child = spawnProcess(updaterFile, [], {
            cwd: path.dirname(hexFile),
            shell: false,
            windowsHide: false,
            detached: true,
            stdio: 'ignore'
          });
        } catch (error) { reject(error); return; }
        child.once('error', reject);
        child.once('spawn', () => {
          child.unref?.();
          resolve({ success: true });
        });
      });
    }
  };
}

module.exports = { createSS001Updater, EXPECTED_HASHES };
