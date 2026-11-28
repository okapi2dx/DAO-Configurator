# DAO Configurator

DAO SS001向けConfiguratorとEntryファームウェアの開発・検証資料を管理する非公開リポジトリです。

## 配布ファイル

| ファイル | 内容 |
| --- | --- |
| `DAO-Configurator-V1.00.exe` | Windows x64 Portableアプリ |
| `DAO_SS001_ENTRY-V1.00.hex` | DAO SS001 Entry向けファームウェアHEX |

アプリとファームウェアは GitHub Releases から取得できます。SHA-256は [`release/SHA256SUMS.txt`](release/SHA256SUMS.txt) を参照してください。

## 構成

- `app/` — Configuratorのソースコード
- `build_*.py` / `verify_*.py` — ファームウェア生成・検証スクリプト
- `oem_profile_templates/` — 監査済みOEMプロファイルのテンプレート
- `SS001_v1.23_stock.hex` — 固定ハッシュで扱う純正ファームウェア
- `SS001_v1.23_oem_hook_offline.hex` — オフライン検証用HEX
- `INTEGRATION_STATUS_JA.md` — 開発経過、検証結果、未完了項目
- `release/` — 配布用ファームウェアとチェックサム

## 2026-11-28の検査結果

- Svelte check — エラー0、警告0
- Configuratorテスト — 30件PASS
- Desktopテスト — 25件PASS
- DAO 2 Python unittest — 39件PASS
- DAO統合UIスモークテスト — PASS（USB/HIDはモック）

ファームウェアのオフライン試験結果と実機確認状況は `INTEGRATION_STATUS_JA.md` を確認してください。テスト合格は、配布HEXの全実機条件での動作保証を意味しません。

## バージョン表記

配布ファイル名は指定に合わせてV1.00としています。アプリの実行ファイルに記録された内部バージョンは1.0.1です。