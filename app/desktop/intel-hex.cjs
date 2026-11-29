function validateIntelHex(text) {
  let base = 0;
  let count = 0;
  let eof = false;
  const used = new Set();

  for (const raw of String(text).trim().split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    if (eof || !/^:([0-9a-fA-F]{2})+$/.test(line)) {
      throw new Error('Intel HEXの形式が正しくありません。');
    }

    const record = Buffer.from(line.slice(1), 'hex');
    if (record.length < 5 || record.length !== record[0] + 5 ||
        (record.reduce((sum, value) => sum + value, 0) & 255) !== 0) {
      throw new Error('Intel HEXの長さまたはチェックサムが不正です。');
    }

    const address = record.readUInt16BE(1);
    const type = record[3];
    const length = record[0];

    if (type === 0) {
      for (let index = 0; index < length; index++) {
        const absoluteAddress = base + address + index;
        if (absoluteAddress >= 0x20000 || used.has(absoluteAddress)) {
          throw new Error('Intel HEXのアドレス範囲外、または重複があります。');
        }
        used.add(absoluteAddress);
        count++;
      }
    } else if (type === 1 && length === 0 && address === 0) {
      eof = true;
    } else if ((type === 2 || type === 4) && length === 2 && address === 0) {
      base = record.readUInt16BE(4) * (type === 2 ? 16 : 65536);
    } else if ((type === 3 || type === 5) && length === 4 && address === 0) {
      // Start address records are not used by the SS001 updater.
    } else {
      throw new Error('未対応または不正なIntel HEXレコードです。');
    }
  }

  if (!eof || !count) throw new Error('Intel HEXの終了レコードまたは書き込みデータがありません。');
  return count;
}

module.exports = { validateIntelHex };
