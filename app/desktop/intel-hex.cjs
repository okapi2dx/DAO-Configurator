function parseIntelHex(text, limit = 0x20000) {
  let base = 0;
  let eof = false;
  const data = new Map();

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
      if (address + length > 0x10000) {
        throw new Error('Intel HEXのデータがセグメント境界をまたいでいます。');
      }
      for (let index = 0; index < length; index++) {
        const absoluteAddress = base + address + index;
        if (absoluteAddress >= limit || data.has(absoluteAddress)) {
          throw new Error('Intel HEXのアドレス範囲外、または重複があります。');
        }
        data.set(absoluteAddress, record[4 + index]);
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

  if (!eof || !data.size) throw new Error('Intel HEXの終了レコードまたは書き込みデータがありません。');
  return data;
}

module.exports = { parseIntelHex };
