# SS001 v1.23 純正HEX起点・開発再スタート

## 基準

- 純正HEX `stock/SS001_v1.23.hex` を変更せず、これを唯一の初期動作基準とする。
- 旧版 `../outputs/` と `../work/` は参考資料として保管する。旧43モジュールを一括統合しない。
- 純正USB、HID、ゲームパッド、センサー割込み、TT入力の処理は維持し、必要最小限の追加設定処理を段階的に設計する。
- 追加機能は感度・デッドゾーン・保持時間・デジタル/アナログ切替と、設定保存・読戻し・再起動時復元。
- ROM容量の上限は16,192 byte（アプリケーション領域 `0x0000`～`0x3F3F`）。純正HEXにはこの上限より上の明示データがあり、loader/ROM保護の認定が必要。

## 開発ゲート

1. **R0** 純正HEXのSHA256、Intel HEXチェックサム、基準ROMを検査する。
2. **R1** 純正USBのSETUP/GET/SET経路、割込み復帰、HID Descriptor、RAM所有権を確定する。
3. **R2** 追加設定の4項目codecを単体実装し、範囲外や破損入力の拒否を検証する。
4. **R3** 物理EEPROMの書込範囲・二重スロット・rollbackを確認後、保存と起動復元を接続する。
5. **R4** 純正USB/ゲームパッド動作を維持する最小フックを設計し、差分と容量を確認する。
6. **R5** RAM/stack、USB再列挙、設定読戻し、電源断復元、TT入力を実機検証する。

毎回 `python rom_gate.py <candidate.hex>` で増分差分を確認し、`python -m unittest discover -s tests -v` で境界テストを実行する。ROM未記録領域が物理的に使用できるとは限らない。検証用HEXの生成・実機書込みは上記ゲートを通過してから行う。

## 初期状態

- R0のみ検証対象。初期候補は純正HEXと同一内容。
- 現行省ROM新規コード0 byte、変更差分0 byte。
- 設定機能、EEPROM保存、Beef Board Configurator実機接続は未統合。
- `hardwareBringupApproved=false`、`productQualified=false`。

## 2026-11-22 再開発の初回実装

- `tt_codec.py` を新規作成。感度1～10、デッドゾーン0～255、保持0～255 ms、デジタル/アナログ切替の4項目を8-byteの暫定レコードで往復変換。CRC-8と異常値拒否を実装した。感度・デッドゾーンの値とEEPROM/HID上のバイト配置は今後Configuratorおよび純正挙動と照合するため、まだ固定仕様ではない。
- `rom_gate.py` で最高使用アドレスと記録上のアプリ領域spanを表示。純正HEXは最高アプリ記録アドレス `0x3797`、上限以上の純正記録最終アドレス `0x3FF9`。未記録1,962 byteは利用認定されていない。
- `python -m unittest discover -s tests -v` は8件PASS、`python rom_gate.py --report baseline-audit.json` は純正HEXとの変更0 byteでPASS。これはオフライン構文・差分検査でありROM配置・実機動作認定ではない。
- 最小codecはPythonのPC側検証モデルで、8051 ROM増分は未測定。新規検証HEXは未生成。USBフック、EEPROM保存、電源断復元、Configurator通信は未実装。

## 2026-11-22 09時台 8051コード初回容量測定

- `firmware/tt_codec.c` と `firmware/tt_codec.h` を追加。4項目の暫定8-byte形式とCRC-8に対応する、独立した8051用エンコード・デコードコードを作成。
- 固定XDATAポインタ構成をSDCC 4.6.0 `-mmcs51 --model-small --opt-code-size -c` でコンパイルPASS。`build/tt_codec.rel` の `CSEG size 0x1F3` = **499 byte**、`DSEG size 0xD` = **13 byte**。外部ライブラリ、実際のリンク、OEM HEXとの重ね合わせ分を含まない部分容量である。
- Pythonの境界/破損テスト8件PASS。8051バイナリを実行する相互運用検証は未実施。
- OEM USB/コントローラーの呼出し規約とRAM所有権は引き続き未確定。追加ROMの最終占有量と物理書込み領域を認定するまで検証HEXへ統合しない。

## 2026-11-22 15:14 JST C/Python codec整合性検証

- 今回の成果: 新構成の tests/test_native_codec.py を追加し、MinGW GCCでビルドしたC codecとPython基準モデルの512組の設定レコードを照合した。8-byteレコード、CRC、設定読戻しが一致し、破損8パターンの拒否および異常設定の拒否を確認した。テスト総数は10件PASS。
- 8051用SDCC 4.6.0 の単体再コンパイルはPASS。CSEG 499 byte、DSEG 13 byteで前回から増加なし。純正HEXとの差分は0 byte。
- P0継続: 純正USB/ゲームパッド制御の呼出し規約、ConfiguratorのHID形式、AT24C128領域認定と電源断後復元、ROM配置とloader保護、完全リンクの実測。Cのホスト実行結果を8051実機動作の証明とはしない。
- 総合開発度12%据置（再開発基準）。hardwareBringupApproved=false、productQualified=false。

## 2026-11-22 15時台 最小codec ROM最適化測定

- 4-byte設定構造体の書戻しをフィールド別代入へ変える実測試行を実施。SDCC 4.6.0 small-modelのCSEGは499 byteから505 byteへ6 byte増加したため撤回し、元の構造体代入へ復元した。
- 復元後の再ビルドはCSEG 499 byte、DSEG 13 byte。PCホストの相互運用試験を含む10件の自動テストPASS。純正HEX変更0 byte、製品HEX未生成。
- 次のP0は純正USB SETUP/EP0とゲームパッドIRQの呼出規約検証、EEPROMとHID接続時のROM増分の厳密な測定。総合開発度12%据置、hardwareBringupApproved=false、productQualified=false。

## 2026-11-22 15時台 純正HEX起点の保存処理モデル追加

### 今回の成果
- restart-from-stock-20261122/settings_journal.py に設定保存の最小二重スロットPCモデルを追加。8-byteレコード、CRC-8検証、交互スロット、8-bit世代カウンタの周回、壊れたスロットからの復元、書込後読み戻し一致検査を実装。
- 保存中断を0～7 byteで模擬し、直前の正常レコードを復元できることをオフライン検証。自動テストは従来10件から16件へ増加し全件PASS。
- rom_gate.py による純正HEX監査PASS、変更0 byte。新モデルはPython側であり8051コードのROM追加は今回0 byte。既存8051 codecの単体測定はCSEG499 byte、DSEG13 byte。

### 優先課題
1. P0 純正USB SETUP/EP0/HIDとコントローラーIRQのABI、RAM使用、記録されていないROM領域の利用可否を確定する。
2. P0 保存ジャーナルを必要最小限の8051コードに移植し、AT24C128の実アドレス、書込保護、電源断復元を実測する。
3. P0 Beef Board Configuratorと対応するHIDコマンド形式を特定し、4設定の送信・読戻し・保存を統合する。
4. P0 完全リンク時のROM/RAM/stack、純正ゲームパッド互換性とloader領域を検証して試験用HEXを生成する。

### 総合開発度
- 14%（再スタート基準の暫定工程評価）。PC保存モデルのみ追加済み。実EEPROM、製品HEX、実機は未認定。hardwareBringupApproved=false、productQualified=false。

## 2026-11-22 15時台 再開発8051保存スロット選択

### 今回の成果
- restart-from-stock-20261122/firmware/tt_journal.c と tt_journal.h を追加。既存tt_decodeを再利用し、二重保存スロットのCRC/設定妥当性、世代の周回順序、破損時の正常スロット選択を8051で実装。
- SDCC4.6.0 small-modelの単体コンパイルPASS。journal単体CSEG 214 byte、DSEG 6 byte、XSEG 10 byte。codecの既存CSEG499 byteと合算した単体コード合計は713 byte。完全リンク・ライブラリ容量は未測定。
- MinGW C実装とPython参照モデルを512組で相互照合、17テストすべてPASS。純正HEX変更0 byte、ROM監査PASS。

### 次の重要課題
1. P0 純正USB、ゲームパッド、センサーIRQのABI・レジスタ/RAM所有権、ROM書込可能域の調査。
2. P0 AT24C128物理領域を認定し、EEPROM read/write/verifyを最小コードで実装。実機で電源断後の復元確認。
3. P0 Beef Board Configuratorと互換HID GET/SETを確認して、感度・デッドゾーン・保持時間・デジタル/アナログ切替を連携。
4. P0 完全リンクによるROM/RAM/stack評価、loader保護、試験HEXおよび復旧手順。

### 総合開発度
- 16%（再スタート基準の暫定評価）。保存スロット選択のMCU単体コードまで実装。実保存、USB接続、実機・製品HEXは未完了。hardwareBringupApproved=false、productQualified=false。

## 2026-11-22 15時台 8051用保存レコード生成の追加

### 今回の成果
- firmware/tt_journal.c/.h に、二重スロットの現行データ判定から非アクティブ保存先と次世代の8-byte設定レコードを生成する tt_journal_stage() を追加。EEPROM読書き自体は未接続。
- Pythonのstage()とホストCを512パターン照合し一致。自動テスト合計18件PASS。SDCC4.6.0で8051用journal CSEG335 byte、DSEG12 byte、XSEG15 byteを計測（前回journal 214 byte、+121 byte）。codec 499 byteとの単体合算は834 byte。最終リンクのROMではない。
- 純正HEX変更0 byte、ROM監査PASS。

### 次の優先課題
1. P0 純正USB/HID/コントローラーのABI、RAM所有権、コード領域確定。
2. P0 AT24C128の物理保存先とI2C read/write/readbackを確定し、電源断復元試験。
3. P0 Beef Board Configuratorの実HID形式に合わせて感度・デッドゾーン・保持時間・デジタル/アナログ切替を送受信。
4. P0 完全リンクROM/RAM/stack測定、loader保護、検証用HEX作成。

### 総合開発度
- 18%（再スタート基準・暫定）。MCU側の保存レコード生成まで実装。実EEPROMとUSB連携は未実施。hardwareBringupApproved=false、productQualified=false。

## 2026-11-22 15時台 4項目の二重スロット保存処理を結合

### 今回の成果

- `firmware/tt_persist.c/.h` を追加し、既存の8-byte codecとjournalを利用して、起動時の2スロット読出し・世代比較・4設定の復元、および新設定の非アクティブスロット保存・読み戻し8 byte完全照合を一つの8051用経路にした。
- 物理AT24C128のアドレスとGPIO/I2C制御が未認定のため、`tt_slot_read/write` の境界を残す。書込みアダプタの契約は「マーカーを最初に無効化、データ1～7 byte書込み、最後にマーカーを確定」。実機アダプタは未実装。
- `tests/test_persist.py` を追加。MinGW製ホストDLLと模擬EEPROMで新規保存、4項目復元、連続260回の世代周回、CRC破損復旧、書込み0～7 byte時点の中断、読出し故障による保存拒否、読み戻し不一致、異常設定拒否を検証。自動テスト計25件PASS。
- SDCC 4.6.0 MCS51 small-modelで単体コンパイルPASS。`tt_persist` CSEG **275 byte** (0x113), XSEG **41 byte** (0x29), BSEG 1 bit、DSEG 0 byte。codec 499 + journal 335 + persist 275 = **単体CSEG合算1,109 byte**。I2Cアダプタ、純正呼出し、ライブラリ、完全リンクとROM配置を含まない。
- `rom_gate.py` PASS。純正HEX差分0 byte。USB/HID・ゲームパッド・実EEPROMでの動作は未検証。

### 次の優先課題

1. **P0** 純正USB割込み/EP0/ゲームパッド制御のABI、HID記述子、XRAM/IRAM所有範囲を確定する。既存調査ではIRAM 0x7E/0x7Fの衝突が示されているため流用しない。
2. **P0** AT24C128のアドレス、I2Cピン/書込み保護、二重スロットの予約領域と電源断時の実挙動を確定し、最小`tt_slot_read/write`アダプタを作成・容量計測する。
3. **P0** Beef Board Configuratorの実際のHID通信形式と4項目の適用先を確定し、GET/SET・保存・読戻し・再起動復元まで接続する。
4. **P0** 全ベクタ・ROM/RAM/stack・loader保護を完全リンクで検証後、バックアップ/復旧手順を準備して検証HEXを生成する。

### 総合開発度

- **20%（再スタート基準・暫定工程評価）**。ホスト模擬EEPROMで4項目保存・読戻しとMCU側の抽象保存経路を検証した段階。製品HEX未生成、実機書込みなし、`hardwareBringupApproved=false`、`productQualified=false`。

## 2026-11-22 15:35 JST Configurator 4項目HID変換の省ROM化

### 今回の成果

- Beef Board Configuratorの既存8-byte Featureデータ（Report ID 1）に合わせて作成済みの `firmware/tt_hid_payload.c/.h` を改良。感度1～10を `gainMilli` 100～1000に厳密対応させ、デッドゾーン0～50、保持0～255 ms、デジタル/アナログ切替を変換する。旧UIの反転・入力遅延は0以外を拒否し、設定レコードを不意に変更しない。
- `gainMilli` の16-bit減算・加算処理を、下位/上位の8-bit加算と桁上がりに変更。SDCC 4.6.0 `--model-small --opt-code-size` 単体CSEG **505→474 byte（31 byte削減）**。OSEGは8→9 byte、CONSTは0 byte。codec499 + journal335 + persist275 + HID474 = **合計1,583 byte**（単体CSEGのみ、完全リンクではない）。
- Configuratorの実TypeScriptエンコーダとの64件乱数相互照合、Cの模擬EEPROMによる保存・読戻し・再変換、`gainMilli` 0～1100の1,101値の厳密な許否を含む自動テスト**30件PASS**。`rom_gate.py` PASS、純正HEXのSHA256・差分0 byte。
- 旧診断REV9644/9645のマウス側 Report ID 0・64-byte Featureと、Configurator現行 Report ID 1・8-byteデータは異なる。純正USBの受信実長・ready、IRQ/ABI、HID記述子を未認定のため、今回の変換処理はオフライン部品の段階。

### 次の重要課題（優先順）

1. **P0** 純正USB EP0/SETUPの受信実長・ready・割込みABIとゲームパッド/TTセンサーのRAM所有権を確定。静的監査では受信実長・ready取得元が未確定。旧試作で衝突したIRAM `0x7E/0x7F`、XDATA `0x8080..0x8083` は使わない。
2. **P0** AT24C128の純正updater・loaderから独立した物理二重スロット、I2Cピン、書込保護・読戻しを実証する。旧診断`0x3F80..0x3F8F`の再接続後読戻し実績は製品領域認定の根拠にならない。
3. **P0** 純正USB/ゲームパッド動作を維持する最小GET/SETと4項目TT設定適用を結合。Feature ID 1と既存IDなし64-byte経路の相違を解消し、PCからの保存・読戻し・電源断後復元を実機検証。
4. **P0** 全機能の完全リンクROM/RAM/stack、loader境界とバックアップ/復旧を認定した後で検証HEXを生成する。

### 総合開発度

- **20%（再スタート基準・暫定、据置）**。省ROM化とPC接続形式のオフライン変換を検証。R1/R3物理/R4/R5は未通過、製品HEX・実機書込みなし。`hardwareBringupApproved=false`、`productQualified=false`。

## 2026-11-22 15時台 追加検証・容量可視化

- `firmware/tt_feature_service.c/.h` でSS001専用8-byte Feature payloadのSET→模擬保存・GET→復元を結合。Beef Configurator側の `beef-config/src/lib/types/ss001-tt-profile.ts` に対応するWebHID送受信部とNodeモックテストを追加。実機接続やメインUIへの配線は未実装。
- `python rom_component_budget.py` により5モジュールをSDCC4.6.0で再コンパイル。CSEG合計**1,668 byte**、Stock未記録1,962 byteとの差294 byteは**認定済み空き容量ではない**。レポートは `build/rom-component-budget.json`。
- `python audit_stock_usb_descriptors.py` によりStock内のUSB Device Descriptor3候補（054C:0268、1CCF:8048、034C:0368）とHID Descriptor7候補を確認。アクティブなものとFeatureレポートの形式は未確定。レポートは `build/stock-usb-descriptor-inventory.json`。
- `python -m unittest discover -s tests -q` **41件PASS**、`python rom_gate.py --report baseline-audit.json` PASS、NodeモックテストPASS、Configurator `npm run check` 0 errors/0 warnings。`hardwareBringupApproved=false`、`productQualified=false`、総合開発度**20%暫定据置**。

## 2026-11-22 16時台 更新
- 純正ゲームパッド HID はIDなし5-byte InputでFeatureなし。純正互換を重視したIDなし8-byte Featureの記述子16-byte追加案を静的監査。実適用未認定。
- 8051単体CSEG合計1,642 byte（5モジュール、完全リンク前）。Pythonテスト47件PASS、Configurator ID0/1モックPASS。純正HEX変更0 byte、実機USB/EEPROM未認定。総合開発度20%暫定。


## 2026-11-22 16時台 純正EP0を現行ソースから再検証

- python audit_oem_ep0_emulation.py により元HEXのSHA256照合→一時64KiB ROM→GCC現行ソース再ビルド→USB合成試験を自動化。結果は build/stock-ep0-emulator-audit.json。
- SET_REPORT SETUP 12,288件、ID EF 6,144件、短いFIFO28件、SETUP F9クリア256件、固定10/18-byte受信512件PASS。**OEM SET Feature ID 0/1は拒否**。したがってIDなし8-byte Feature記述子案のままでは保存はできず、GET/SETと受信長・readyの安全な新経路が必要。
- 47テストPASS、NodeモックPASS、Svelte check 0 error/0 warning、5部品CSEG合算1,642byte、純正HEX変更0byte。実USB・EEPROM・TT・フルリンクは未検証。総合開発度20%暫定、hardwareBringupApproved=false、productQualified=false。


## 2026-11-22 16時台 OEM EP0 144ケース追加調査

- `python audit_oem_ep0_routes.py` PASS。純正HEXを一時ROMとして再実行し、SET/GET×2モード×3 interface×6 ID×2長さの144ケースを監査。
- 純正SET_REPORTはID0/1を拒否。GET_REPORTは模擬的に全IDでFIFO送信するが、有効なFeature読戻しとは未認定。モード1・ID F5で要求8/64 byteに対し18/74 byteの模擬FIFO書込みを検出。
- `build/stock-ep0-routes-audit.json` に証拠を保存。テスト49件PASS、ROMゲート差分0、SDCC部品合計1,642 CSEG byte、Configurator Node/Svelte PASS。
- 次のP0は最小USB EP0受信実長/readyとIRQ ABI・RAM所有→完全ROM/RAM/stackリンク→物理AT24C128→TT 4設定の実機保存・読戻し・再起動復元。製品HEX未生成、総合開発度20%暫定。

## 2026-11-22 16時台 独立リンクROM/RAM監査

- `python audit_linked_tt_rom.py` で5モジュール＋模擬EEPROM保存＋起動経路をSDCC4.6.0で一時リンク。`build/linked-tt-rom-feasibility.json` にモジュールSHA256とROM/RAMレポートを保存。OEM HEXは無改変。
- 単体CSEG合計1,642 byte、模擬保存・入口206 byte、起動・リンク込みROM **2,182 byte**。純正アプリ未記録1,962 byteを見かけ上220 byte超えるが、未記録領域の安全性およびOEM USB/コントローラー流用は未証明。製品ROMの合否判定は保留。
- `.map` DSEG 120 byte、XRAM 88 byte（0x0001..0x0058）、SP=0x37、stack開始0x38、確保可能200 byteを取得。SDCCの区画数値は純正コードと共存できる証拠ではない。実USB、I2C、TT IRQ、loader配置の完全リンクが必要。
- `tests/test_linked_tt_rom.py` を追加し50件PASS。HID gainの代替算術3案の単体CSEGは458～477 byteで現行448 byteを上回るため現行を維持。Configurator NodeモックとSvelte check PASS。総合開発度**20%（暫定）**、`hardwareBringupApproved=false`、`productQualified=false`。実機HEX未生成。

## 2026-11-22 16:30 JST 追加省ROM最適化・監査

- 二重スロット復旧時のコピー削減・書込先判定の簡潔化、codec値域判定を含む5部品CSEGは **1,583 byte**（前回1,642から59削減）。journal **280**、codec **495**、persist **275**、HID **448**、feature service **85** byte。
- 独立リンクROM **2,123 byte**、模擬XRAM **83 byte**、DSEG 120 byte。純正未記録1,962 byteに対して見かけ上 **+161 byte**。この計測はOEM USB/I2C/TTルーチン再利用や製品配置の証明ではない。
- 世代境界・無効スロットの回帰試験を含め **51テストPASS**、独立リンク・部品ROM・純正HEXゲートPASS、Configurator NodeモックPASS、Svelte check 0 errors/0 warnings。純正HEX改変0 byte。
- P0は純正EP0/IRQ/受信FIFO/RAM所有権、純正USB/ゲームパッドを活用した完全リンク、物理AT24C128、Configurator実画面・実TT4設定保存、実機安全ゲート。総合開発度 **20%暫定据置**、検証HEX未生成、`hardwareBringupApproved=false`、`productQualified=false`。
## 2026-11-22 16:41 JST 省ROM/純正IRQ静的監査更新

- 5モジュールCSEG **1,564 byte（前回1,583から19減）**。journal275、persist271、HID438、codec495、service85 byte。独立リンクROM（模擬EEPROMと起動込）**2,104 byte**、XRAM83、DSEG120。純正未記録1,962 byteとの差+142は実機ROM適合の判定値ではない。
- python audit_oem_iram_ownership.py で純正命令境界6,135件の静的監査。USB経路のIRAM明示書込25アドレスと他IRQとの重複10アドレスを確認。build/oem-iram-ownership-audit.json に保存。間接RAM/XDATA・stack/IRQ ABIは未解決。
- python -m unittest discover -s tests -q **52件PASS**、ROM・EP0監査PASS、Nodeモック/Svelte check PASS。純正HEX無改変。P0は純正EP0の最小GET/SET、RAM/実ROMリンク、AT24実保存、Configurator実UIと純正TT制御への4設定接続。**総合開発度20%暫定**、検証HEXなし、hardwareBringupApproved=false。

## 2026-11-22 16時台 純正XDATA調査・Configurator SS001設定画面

- 純正IRQのMOVX即値DPTRアドレス候補を追加監査。USB IRQで即値DPTR直後のMOVX **8箇所**（0xFFDC書込候補）、未解決MOVX **131箇所**。IRAM/stack/DPTR経由アドレスとRAM所有権は未認定。
- Beef Configuratorの専用「SS001設定（検証用）」メニューで、独立WebHID接続と感度・デッドゾーン・保持時間・デジタル/アナログ設定の読込・保存・読戻し画面を実装。SET前のFeature GETでSS001マーカーとバージョン検査を必須化。純正v1.23はFeature未対応のため書込不可。
- Python/ホストC **52件PASS**、OEM EP0合成 **144件PASS**、WebHID NodeモックPASS、Svelte check 0 errors/0 warnings、純正HEX変更0byte。CSEG **1,564 byte**、独立模擬ROM **2,104 byte**、実USB/I2C/純正TTリンクは未完。総合開発度 **20%暫定据置**、hardwareBringupApproved=false、productQualified=false。
