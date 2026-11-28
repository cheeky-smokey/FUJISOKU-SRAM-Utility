// FUJISOKU SRAM Utility - 設定・定数・共通定義
//
// つないだ部品に合わせて書き換えるのは、先頭の「オプション部品」だけ。
// それより下は配線と部品の仕様で決まる値 (docs/hardware.md と対応)。
#ifndef FSU_CONFIG_H
#define FSU_CONFIG_H

#include <Arduino.h>

#define FSU_VERSION "3.0"

// =====================================================================
// オプション部品 (1 = 使う、0 = 使わない)
//   必須: MCP23S17 x 2、FUJISOKU カードのスロット
//   カードの吸い出し・書き込み・比較は Web アプリ (PC) でできるので、ほかの部品はなくてもよい
// =====================================================================

// SD カード (本体だけでの保存・照合・書き戻し)。既定は 0 (カードの保存は Web アプリで PC にできる)。
//   1 にするには SdFat ライブラリが要る。起動時にカードが無くても、処理の合間に抜き差ししても動く。
//   0 のときは SdFat ライブラリは不要で、sd コマンドと B L V S W は ERR DISABLED を返す。
#ifndef USE_SD
#define USE_SD 0
#endif

// 20 文字 x 4 行のキャラクタ LCD (I2C)。
//   0 にすると LiquidCrystal I2C ライブラリも不要になる。
//   1 のままでも、起動時に LCD が見つからなければ表示を飛ばして動く (Web アプリには同じ内容が出る)。
#ifndef USE_LCD
#define USE_LCD 1
#endif

// SPI SRAM 23LC512 (本体だけでのコピー・比較の一時置き場、/CS = D6)。
//   1 のときは起動時に SPI SRAM があるかを確かめる。見つからなければ SPI SRAM を使う操作は ERR NOSPI を返す。
//   0 にすると SPI SRAM のコードが入らず、対象 s と R C X E S W T は ERR DISABLED を返す。
#ifndef USE_SPI_SRAM
#define USE_SPI_SRAM 1
#endif

// カードの検出 (カードの F37 /CARD DET → D2)。
//   1 にすると、カードが入っていないときはカードを使う操作が ERR NOCARD を返し、処理中に抜かれたら止める。
//   0 にすると、いつも入っているものとして扱う (D2 を配線していない基板)。
#ifndef USE_CARD_DET
#define USE_CARD_DET 1
#endif

// カードの電池電圧 (カードの F2 BATT-DET → A2)。A2 と GND の間に 1 MΩ の抵抗をつける
//   (つけないと、電池が無くてもカードの中の漏れ電流で 3〜4 V に見える)。
//   1 にすると、電圧を Web アプリと LCD に出し、BATT_NONE_MV 以下は「電池なし」、BATT_LOW_MV 以下は「少ない」と警告する。
#ifndef USE_BATT_DET
#define USE_BATT_DET 1
#endif

// 電池の判定電圧 [mV] (A2 で測った表示の値と比べる)。BATT_NONE_MV < BATT_LOW_MV にすること
//   電圧 <= BATT_NONE_MV                 → 「電池なし」(No battery)   既定 0.50 V
//   BATT_NONE_MV < 電圧 <= BATT_LOW_MV   → 「少ない」(Low battery)    既定 1.70 V
//   BATT_LOW_MV より上                   → 正常
//   作者の基板 (A2 に 1 MΩ) の実測: 電池なし 0.24 V、新品の電池 2.75 V
//   1.70 V は、テスターで測った電池の電圧で約 2 V (CR2016 は約 2.05 V、BR2325 は約 1.94 V。docs/hardware.md §6.1)
#ifndef BATT_NONE_MV
#define BATT_NONE_MV 500
#endif
#ifndef BATT_LOW_MV
#define BATT_LOW_MV 1700
#endif

// =====================================================================
// 設定
// =====================================================================

// LCD の I2C アドレス (PCF8574 バックパック)。作者の基板は 0x27。ほかのバックパックでは 0x3F のこともある
#ifndef LCD_I2C_ADDR
#define LCD_I2C_ADDR 0x27
#endif
#define LCD_COLS 20
#define LCD_ROWS 4

// 結果画面を表示しておく時間 [ms] (過ぎたら待機画面に戻る)
#ifndef RESULT_HOLD_MS
#define RESULT_HOLD_MS 15000
#endif

// MCP23S17 と SPI SRAM を操作するときの SPI クロック [Hz] (MCP23S17 の上限は 10 MHz)
#ifndef SPI_BUS_HZ
#define SPI_BUS_HZ 4000000
#endif

// SD カードの SPI クロックの上限 [Hz]。SD カードはレベル変換 (秋月 129507: TI TXS0104E、最大 24 Mbps) を
// 通して 3.3 V でつなぐ。ジャンパ線や XH のケーブルを通るので、SdFat の既定 (50 MHz) より下げて MCP23S17 と同じ 4 MHz にする
#ifndef SD_SPI_HZ
#define SD_SPI_HZ 4000000UL
#endif

// /CARD DET の向き: 1 = カードが入ると Low (D2 は内蔵プルアップ)
#ifndef CARD_DET_ACTIVE_LOW
#define CARD_DET_ACTIVE_LOW 1
#endif

// A2 の測定範囲 [mV] (UNO R4 は 5V が基準)。テスターで測った 5V の値にすると電圧が正確になる
#ifndef BATT_ADC_FULL_MV
#define BATT_ADC_FULL_MV 5000
#endif

// SD カードの生存確認の間隔 [ms] (カードが READY のときだけ行う)
#ifndef SD_ALIVE_CHECK_MS
#define SD_ALIVE_CHECK_MS 1500
#endif

// =====================================================================
// データ量・識別子
// =====================================================================
#define CARD_SIZE 0x8000UL       // 本体だけの処理 (コピー・比較・消去・SD) が扱う範囲 0x0000-0x7FFF (32 KB)
#define CARD_MAX_SIZE 0x100000UL // PC からの rd / wr / fill でカードに使える範囲 (A0-A19 = 1 MB)
#define SPI_SRAM_SIZE 0x10000UL  // SPI SRAM 23LC512 (64 KB)
#define CHUNK_BYTES 64           // PC とのやりとりの 1 行あたりのバイト数
#define BLOCK_BYTES 256          // SD / コピー処理の 1 ブロック
#define ERASE_VALUE 0xFF         // 消去で書く値

// バックアップ中に使う一時ファイル名 (成功したら本来の名前に付け替える)
#define SD_TMP_NAME "FSU_TMP.TMP"

// 転送対象 (dev 引数)。コマンドでは f / s
#define DEV_SPI_SRAM 0   // s: SPI SRAM (USE_SPI_SRAM のときだけ)
#define DEV_FUJISOKU 1   // f: FUJISOKU カード

// SD カードの状態
#define SD_STATE_UNKNOWN 0
#define SD_STATE_ABSENT 1
#define SD_STATE_READY 2

// 処理結果
#define RES_OK 0
#define RES_NG 1
#define RES_ERR 2
#define RES_CANCEL 3

// =====================================================================
// Arduino のピン
//   SPI: D13 SCK / D12 MISO / D11 MOSI (MCP23S17、SPI SRAM、SD カードで共有)
//   I2C: A4 SDA / A5 SCL (LCD)
//   D8: SD 用レベル変換 (TXS0104E) の OE
//   D10: シールドの 5 V SPI ピンヘッダ (J5) の CS2 (ユーザー用、スケッチは High にしておくだけ)
//   D0、D1、D3、D9、A0、A1、A3 は未使用
// =====================================================================
#define PIN_CS_SD 7        // SD カードの /CS。USE_SD = 0 でも High にしておく (モジュールが付いたままでも邪魔しない)
#define PIN_SD_OE 8        // SD 用レベル変換 (秋月 129507 AE-TXS0104E-BO) の OE。High で通す。USE_SD = 0 なら Low (SD を切り離す)
#define PIN_SPI_CS2 10     // J5 (5 V SPI ピンヘッダ) の CS2。ほかの SPI 機器用の空きの /CS。起動時に High (非選択) にする
#define PIN_CS_SPI_SRAM 6  // SPI SRAM の /CS。USE_SPI_SRAM = 0 でも High にしておく
#define PIN_MCP_RESET 5    // MCP23S17 の /RESET (2 個共通)
#define PIN_CS_MCP 4       // MCP23S17 の /CS (2 個共通。ハードウェアアドレスで区別する)
#define PIN_MCP_INT 3      // 未接続 (MCP23S17 の INT は使わない。入力にしておくだけ)
#define PIN_CARD_DET 2     // カードの /CARD DET (F37)。内蔵プルアップの入力
#define PIN_BATT_DET A2    // カードの BATT-DET (F2)。アナログ入力

// =====================================================================
// MCP23S17 (GPIO エキスパンダ)
// =====================================================================
// チャネル = ハードウェアアドレス (A2 A1 A0 ピンの値)
#define MCP_CH_ADDR 6  // ch6: GPA = A0-A7、GPB = A8-A15
#define MCP_CH_DATA 7  // ch7: GPA = D0-D7
#define MCP_CH_CTRL 7  // ch7: GPB = 制御線 (下の CTRL_*)

// SPI のオペコード: 0 1 0 0 A2 A1 A0 R/W
#define MCP_OP_WRITE(ch) (0x40 | ((ch) << 1))
#define MCP_OP_READ(ch) (0x41 | ((ch) << 1))

// レジスタアドレス (IOCON.BANK = 1 の配置)
#define MCP_IODIR_A 0x00  // 向き (1 = 入力、0 = 出力)
#define MCP_GPPU_A 0x06   // プルアップ (1 = 有効)
#define MCP_GPIO_A 0x09   // 読むとピンの状態、書くと出力ラッチ
#define MCP_OLAT_A 0x0A   // 出力ラッチ
#define MCP_IODIR_B 0x10
#define MCP_GPPU_B 0x16
#define MCP_GPIO_B 0x19
#define MCP_OLAT_B 0x1A
#define MCP_IOCON_BANK0 0x0A  // リセット直後 (BANK = 0) の IOCON のアドレス

// IOCON の設定値
#define IOCON_BANK 0x80  // レジスタをポート A / B ごとにまとめる (上の配置になる)
#define IOCON_HAEN 0x08  // ハードウェアアドレスを有効にする (同じ /CS の 2 個を区別する)
#define IOCON_ODR 0x04   // INT ピンをオープンドレインにする
#define MCP_IOCON_VALUE (IOCON_BANK | IOCON_HAEN | IOCON_ODR)  // 0x8C

#define MCP_ALL_INPUT 0xFF
#define MCP_ALL_OUTPUT 0x00

// =====================================================================
// ch7 GPB: カードの制御線とアドレスの上位 (ビット = 1 で High)。v3.0 (62256 なし) の割り当て
// =====================================================================
//   B0  カードの CE2 (High で選択)              カードの F5
//   B1  カードの /OE                            F7
//   B2  カードの /CE1                           F4
//   B3  カードの /WE                            F6
//   B4  A16、B5 A17、B6 A18、B7 A19             F32、F33、F34、F35 (0x00000-0x0FFFF では 0)
#define CTRL_CS2 0x01
#define CTRL_CARD_nOE 0x02
#define CTRL_CARD_nCE1 0x04
#define CTRL_nWE 0x08
#define CTRL_ADDR_HI 0xF0      // A16-A19
#define CTRL_ADDR_HI_SHIFT 12  // アドレスのビット 16-19 → B4-B7

// 状態ごとの値 (A16-A19 は 0。アドレスを出すときに足す)
//   待機       0x0F: /CE1 = H、CS2 = H、/OE = H、/WE = H (非選択)
//   カード選択 0x0B: /CE1 = L、CS2 = H
//   カード解放 0x0E: /CE1 = H、CS2 = L (1 バイトごとの後始末。CE2 も下げて二重に非選択にする)
#define CTRL_IDLE (CTRL_CS2 | CTRL_CARD_nOE | CTRL_CARD_nCE1 | CTRL_nWE)
#define CTRL_CARD_SELECT (CTRL_IDLE & ~CTRL_CARD_nCE1)
#define CTRL_CARD_RELEASE (CTRL_IDLE & ~CTRL_CS2)

// =====================================================================
// SPI SRAM 23LC512 (64 KB、/CS = D6)。本体だけの処理で使うのは 0x0000-0x7FFF
// =====================================================================
#define SRAM23_READ 0x03   // 読み出し: 03 アドレス上位 下位 → データ
#define SRAM23_WRITE 0x02  // 書き込み: 02 アドレス上位 下位 データ
#define SRAM23_RDMR 0x05   // モードレジスタ読み出し
#define SRAM23_WRMR 0x01   // モードレジスタ書き込み
#define SRAM23_MODE_MASK 0xC0
#define SRAM23_MODE_BYTE 0x00
#define SRAM23_MODE_PAGE 0x80
#define SRAM23_MODE_SEQUENTIAL 0x40  // 電源投入時の値。起動時にこれに揃える

#endif  // FSU_CONFIG_H
