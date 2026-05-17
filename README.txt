Warsim Translator
=================

Warsim: The Realm of Aslona のテキストをリアルタイムで翻訳して別ウィンドウに表示するツールです。


使い方
------

1. Warsim.exe と同じディレクトリに本ツールを配置して起動する
   （または config.json の warsim_path でパスを指定する）
2. Warsim のウィンドウで通常どおりゲームを操作する
3. 翻訳ウィンドウ下部の入力欄にコマンドを入力して Enter または Send ボタンで送信する


設定ファイル（config.json）
---------------------------

初回起動時に自動生成されます。テキストエディタで編集してください。

  {
    "warsim_path": "",
    "target_language": "ja",
    "font_family": "BIZ UDGothic",
    "font_size": 10,
    "debug_log": false,
    "passthrough": false,
    "alpha_ratio_threshold": 0.4,
    "alpha_run_threshold": 4
  }

設定項目:

  warsim_path    文字列   デフォルト: ""
                 Warsim.exe のフルパス。空文字の場合は自動検出（後述）。

  target_language 文字列  デフォルト: "ja"
                 翻訳先の言語コード（Google翻訳の言語コードを指定）。

  font_family    文字列   デフォルト: "BIZ UDGothic"
                 翻訳ウィンドウで使用するフォント名。

  font_size      数値     デフォルト: 10
                 フォントサイズ（ポイント）。

  debug_log      真偽値   デフォルト: false
                 true にすると debug.log に詳細ログを出力する。

  passthrough    真偽値   デフォルト: false
                 true にすると起動元のターミナルに Warsim の原文出力をそのまま転送する。

  alpha_ratio_threshold  数値  デフォルト: 0.4
                 翻訳対象と判定する英字割合の閾値（0.0〜1.0）。
                 行中の英字数 ÷ 文字数がこの値を超えると翻訳する。

  alpha_run_threshold    数値  デフォルト: 4
                 翻訳対象と判定する最長連続英字数の閾値。
                 連続する英字がこの文字数以上あると翻訳する。

  ※ どちらか一方でも条件を満たせば翻訳する。両方を満たさない行はアスキーアートと
     みなして翻訳せずにそのまま表示する。


warsim_path の自動検出
----------------------

warsim_path が空文字または省略された場合、以下の順で Warsim.exe を探します。

  1. 本ツールと同じディレクトリにある Warsim.exe
  2. Steam の標準インストールパス
     C:\Program Files (x86)\Steam\steamapps\common\Warsim The Realm of Aslona\Warsim.exe


target_language の指定例
------------------------

  "ja"    日本語
  "zh-CN" 中国語（簡体字）
  "ko"    韓国語
  "fr"    フランス語
  "de"    ドイツ語
  "es"    スペイン語

その他の言語コードは Google 翻訳のサポート言語ページを参照してください。
https://cloud.google.com/translate/docs/languages
