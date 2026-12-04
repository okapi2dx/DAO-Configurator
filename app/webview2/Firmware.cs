using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

sealed class Firmware
{
    const int TransferSize = 0x4000;
    const int ApplicationSize = 0x3f40;
    const int FileLimit = 2 * 1024 * 1024;
    public byte[] Bytes { get; private set; }
    public ImageMetadata Metadata { get; private set; }

    public static Firmware Read(string path)
    {
        var bytes = new byte[TransferSize];
        for (int i = 0; i < bytes.Length; i++) bytes[i] = 0xff;
        var seen = new bool[TransferSize];
        long addressBase = 0;
        bool end = false;
        int count = 0;
        int reserved = 0;
        using (var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
        using (var reader = new StreamReader(file))
        {
            if (file.Length > FileLimit) throw new InvalidDataException("SS001 HEXファイルのサイズが正しくありません。");
            string raw;
            while ((raw = reader.ReadLine()) != null)
            {
                string line = raw.Trim();
                if (line.Length == 0) continue;
                if (end || line.Length > 521 || !Regex.IsMatch(line, @"^:(?:[0-9a-fA-F]{2})+$"))
                    throw new InvalidDataException("Intel HEXの形式が正しくありません。");
                int[] record = new int[(line.Length - 1) / 2];
                for (int i = 0; i < record.Length; i++)
                    record[i] = Int32.Parse(line.Substring(1 + i * 2, 2), NumberStyles.HexNumber, CultureInfo.InvariantCulture);
                if (record.Length < 5 || record.Length != record[0] + 5 || (record.Sum() & 255) != 0)
                    throw new InvalidDataException("Intel HEXの長さまたはチェックサムが不正です。");

                int length = record[0], address = record[1] * 256 + record[2], type = record[3];
                if (type == 0)
                {
                    if (address + length > 65536) throw new InvalidDataException("Intel HEXのデータがセグメント境界をまたいでいます。");
                    for (int i = 0; i < length; i++)
                    {
                        long absolute = addressBase + address + i;
                        if (absolute >= TransferSize || seen[absolute])
                            throw new InvalidDataException("Intel HEXのアドレス範囲外、または重複があります。");
                        seen[absolute] = true;
                        bytes[absolute] = (byte)record[4 + i];
                        count++;
                        if (absolute >= ApplicationSize) reserved++;
                    }
                }
                else if (type == 1 && length == 0 && address == 0) end = true;
                else if ((type == 2 || type == 4) && length == 2 && address == 0)
                    addressBase = (record[4] * 256L + record[5]) * (type == 2 ? 16 : 65536);
                else if (!((type == 3 || type == 5) && length == 4 && address == 0))
                    throw new InvalidDataException("未対応または不正なIntel HEXレコードです。");
            }
        }
        if (!end || count == 0) throw new InvalidDataException("Intel HEXの終了レコードまたは書き込みデータがありません。");
        int reset = bytes[1] * 256 + bytes[2];
        if (bytes[0] != 2 || reset < 3 || reset >= ApplicationSize || !seen[reset] || bytes[reset] == 0xff)
            throw new InvalidDataException("SS001形式の起動ベクターを確認できませんでした。");
        using (var sha = SHA256.Create())
            return new Firmware
            {
                Bytes = bytes,
                Metadata = new ImageMetadata
                {
                    name = Path.GetFileName(path),
                    applicationBytes = ApplicationSize,
                    recordedBytes = count,
                    reservedBytes = reserved,
                    applicationSha256 = Hex(sha.ComputeHash(bytes, 0, ApplicationSize)),
                    transferSha256 = Hex(sha.ComputeHash(bytes))
                }
            };
    }

    static string Hex(byte[] bytes) { return BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant(); }

    public sealed class ImageMetadata
    {
        public string name { get; set; }
        public int recordedBytes { get; set; }
        public int applicationBytes { get; set; }
        public int reservedBytes { get; set; }
        public string applicationSha256 { get; set; }
        public string transferSha256 { get; set; }
    }
}
