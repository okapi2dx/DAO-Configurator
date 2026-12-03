const { createHash } = require('node:crypto');
const fs = require('node:fs/promises');
const path = require('node:path');
const { parseIntelHex } = require('./intel-hex.cjs');

const DEVICE_IMAGE_BYTES = 0x4000;
const APPLICATION_BYTES = 0x3f40;
const MAX_HEX_FILE_BYTES = 2 * 1024 * 1024;

async function loadSS001Firmware(filePath) {
  const file = await fs.open(filePath, 'r');
  let hex;
  try {
    const stat = await file.stat();
    if (!stat.isFile() || stat.size > MAX_HEX_FILE_BYTES) {
      throw new Error('SS001 HEXファイルのサイズが正しくありません。');
    }
    const buffer = Buffer.alloc(stat.size + 1);
    const { bytesRead } = await file.read(buffer, 0, buffer.length, 0);
    if (bytesRead !== stat.size) throw new Error('HEXファイルが読み込み中に変更されました。');
    hex = buffer.subarray(0, bytesRead);
  } finally {
    await file.close();
  }
  const records = parseIntelHex(hex.toString('utf8'), DEVICE_IMAGE_BYTES);
  const reset = (records.get(1) ?? 255) * 256 + (records.get(2) ?? 255);
  if (records.get(0) !== 0x02 || reset < 3 || reset >= APPLICATION_BYTES ||
      records.get(reset) === undefined || records.get(reset) === 0xff) {
    throw new Error('SS001形式の起動ベクターを確認できませんでした。');
  }
  const transferImage = Buffer.alloc(DEVICE_IMAGE_BYTES, 0xff);
  let reservedBytes = 0;
  for (const [address, value] of records) {
    transferImage[address] = value;
    if (address >= APPLICATION_BYTES) reservedBytes++;
  }
  return {
    transferImage,
    metadata: {
      name: path.basename(filePath),
      recordedBytes: records.size,
      applicationBytes: APPLICATION_BYTES,
      reservedBytes,
      applicationSha256: createHash('sha256').update(transferImage.subarray(0, APPLICATION_BYTES)).digest('hex'),
      transferSha256: createHash('sha256').update(transferImage).digest('hex')
    }
  };
}

module.exports = { loadSS001Firmware };
