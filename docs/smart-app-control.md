# Smart App Controlへの対応調査・変更内容

調査日：2026年11月15日。対象は使用者の個人用Windows 11 PC。開発PCはWindows 10 Education（19045）。

## 結論

署名済みの公式Python 3.14.10で、既存のFlaskアプリとPC内の設定・管理画面を動かす構成を採用しました。
使用者は公式インストーラーを画面操作で一度実行し、以後は初回設定・デスクトップから起動します。
pip・Git・コマンド入力・保護機能の無効化は前提にしません。職員情報と勤務表はPC内のSQLiteへ保存します。

これは使用者のWindows 11 PCで動作が確定したという報告ではありません。
そのPCのSmart App Controlの判断、ファイル関連付け、既定ブラウザからの初回起動は別途確認が必要です。
署名済みPythonが、このアプリ自身の発行者を認証するわけではありません。

## 現行EXE版の調査

- 言語：Python＋Flask、HTML/CSS/JavaScript。
- ビルド：PyInstaller 6.22.3、Python 3.13.7。
- アプリは --onedir、セットアップは --onefile。独自のTkinterセットアップで、Inno Setup・Electronではありません。
- 配布ZIP：セットアップEXEと「はじめに.txt」。
- セットアップ内：release.zip（NurseScheduler.exe、_internal、package.json）。
- 保存先：%LOCALAPPDATA%/NurseScheduler/data/staff.sqlite3。本体とは別に保存。
- 現行版も127.0.0.1で起動し、ブラウザで操作します。
- セットアップとNurseScheduler.exeのAuthenticode状態はいずれもNotSigned。
- 旧ビルドのEXE/DLL/PYD計71個は、69個がValid、2個がNotSigned。
- 未署名はNurseScheduler.exeとMarkupSafeの_speedups.cp313-win_amd64.pyd。
- tools/build_windows.pyにコード署名工程はありません。
- ハッシュ一致は破損検出であり、発行者の証明ではありません。

セットアップが一度動いても、その内部のNurseScheduler.exeが許可されるとは限りません。
Microsoftは、ロードされるバイナリを含めて各機能を確認するよう案内しています。
[Smart App Controlの動作](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions)、
[開発者向け検証方法](https://learn.microsoft.com/en-us/windows/apps/develop/smart-app-control/test-your-app-with-smart-app-control)

## 候補の比較

| 候補 | 実現性・必要な開発作業 | 使用者の操作 | 費用 |
| --- | --- | --- | --- |
| 正規のコード署名を導入 | 発行審査、秘密鍵保護、内部バイナリの署名・検証、署名後にマニフェスト作成、外側のセットアップ署名、タイムスタンプ、毎リリースの検証が必要 | 署名済みセットアップを実行 | 例：証明書年US$129＋クラウド署名年US$180。税・為替・追加署名等は別。日本在住の個人に発行できるか購入前確認 |
| 公式Python＋純粋Pythonのアプリ（採用） | Pythonの署名検査、追加ライブラリ同梱、未署名C拡張やTcl/Tkを起動経路から除外、画面で導入と移行 | 初回は公式PythonのInstall→初回設定。通常はデスクトップを開く | ランタイム・依存ライブラリの利用料なし。保守作業は必要 |
| 公式の埋め込みPythonをそのまま同梱 | 署名済みランタイムは得られるが、クリックで起動する入口・設定画面を別に整える必要がある。独自の未署名ランチャーを追加すると同じ問題を残す | 構成次第。単にZIPを入れ替えるだけでは不足 | ランタイム利用料なし |
| Electron等へ再パッケージ | 画面方式を変えても発行者の署名問題は残る。書換えや依存関係増加も生じる | 通常はセットアップ | 開発・保守作業増。署名費用は別 |
| 外部サーバーで運用 | 今回の「PC内で処理・保存」という条件には合わないため不採用 | URLで操作 | ホスティング・運用費等 |

署名費用の出典：
[証明書の掲載価格](https://secure.ssl.com/certificates/code-signing/buy)、
[個人向けIVの説明](https://www.ssl.com/products/software-integrity/code-signing/)、
[eSigner料金](https://www.ssl.com/guide/esigner-pricing-for-code-signing/)。
上記は一例で、購入・契約・本人確認の申請は実施していません。

Azure Artifact SigningのPublic Trustは、日本の組織は対象ですが、個人開発者は米国・カナダ在住者に限定されています。
日本在住の個人が低額プランに契約すれば直ちに使える、とは案内しません。
[Microsoftの利用条件](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart)

## 起動に必要なファイルの確認と、今回の変更

公式Pythonは3.14.10を使用します。インストーラーの公式掲載SHA-256と取得ファイルを照合し、
AuthenticodeがValid、発行者がPython Software Foundationであることを確認しました。
[公式リリース・チェックサム](https://www.python.org/downloads/release/python-31410/)、
[Pythonの署名説明](https://www.python.org/downloads/)

インストーラーSHA-256：
92480239264744fe0386a1bd8275786fefa126e3129e56a68e22b52c73329965

検証用に埋め込み版に加え、通常インストーラーが使用するcore/exe/lib/launcherの公式MSIを取得し、
署名を確認して管理用イメージとして一時フォルダーへ展開しました。
WindowsへのPythonのインストールや、ファイル関連付けの変更は行っていません。
通常版の本体・標準ライブラリとPython Launcherで確認したEXE/DLL/PYD計39個はすべてValidでした。
署名の検査はWindowsのクラウド評価や使用者PCのポリシーでの実行可否そのものを証明しません。

追加確認したTcl/TkのMSIは署名有効でしたが、展開したlibtommath.dll・tcl90.dll・tcl9tk90.dll・zlib1.dllはNotSignedでした。
そのため初回設定と管理画面をTcl/TkからPC内ブラウザへ変更しました。
同梱の回答ファイルはInclude_tcltk=0、Include_pip=0、ユーザー単位の導入、ファイル関連付け有効を指定します。
[公式の回答ファイル・オプション仕様](https://docs.python.org/3.14/using/windows.html)

設定画面の起動経路：
01_初回設定.pyw → 公式Python Launcher/pythonw.exe → python_distribution.py → python_manager.py → PC内ブラウザ

通常の起動経路：
PC内で生成したショートカット → 公式pythonw.exe → python_distribution.py → 同梱の純粋Python依存 → Flaskアプリ → PC内ブラウザ

- アプリのEXEを新たに作成せず、既存のNurseScheduler.exeを起動しません。
- MarkupSafeの任意の.pydを除外し、公式の_native.pyを使用します。
- アプリ用payloadにEXE/DLL/PYD・実DB・実Excelは含みません。
- Pythonの標準バイナリは改変しません。依存ライブラリのライセンスと来歴を保持します。
- python.exeを別名のアプリEXEに偽装する、許可リストへ登録する、MOTWを削除する、実行ポリシーを変更する操作はしません。
- 初回設定・終了・前の版への復帰・旧版からの移行は、ローカル管理画面で行えます。
- 管理画面は127.0.0.1の一時ポートのみで待ち受けます。アクセス用トークン・HttpOnly/SameSite Cookie・CSRF・Host/Origin検査を使用します。
- 管理画面は外部スクリプト等を使用せず、30分未操作で終了します。
- ブラウザ実操作で、no-referrerがOrigin:nullを生じ正当な送信を拒否することを確認し、same-originへ修正しました。Origin検査は緩めていません。
- 使用者がコマンドを入力する手順は採用しません。

## データと機能の維持

新しい保存先：%LOCALAPPDATA%/NurseSchedulerPython/data/staff.sqlite3。
既存EXE版の保存先は変更・削除しません。
「以前のEXE版のデータを引き継ぐ」は、旧DBを読取専用で接続して整合したコピーを取り、
既存の復元処理でスキーマ・整合性を検査してから新しい保存先へ保存します。
全月のスタッフ・勤務表等をコピーし、元DBは残します。移行用コピーも新しいbackupsへ保管します。
移行先に入力済みデータがある場合は上書きせず、内容確認付きの既存の「バックアップ・復元」を案内します。
移行後に起動できない場合は移行先を元の状態へ戻します。

勤務表作成の業務ルール、HTML/CSS/JavaScript、入力・保存・印刷の処理は変更していません。
コードとデータを分け、更新・復帰前にSQLiteバックアップを作成します。
不具合時にアプリの版を戻しても、勤務データを自動で巻き戻しません。データ形式に互換性のない更新では別途対応が必要です。

コード上の接続先はPC内127.0.0.1で、職員データを外部API等へ送る処理は追加していません。
ブラウザの同期・拡張機能や、使用者自身が行うファイル共有等はアプリ外の設定です。

## 検証の範囲

- Windows 10 Education 19045、公式Python 3.14.10、専用の一時保存先と架空データを使用。
- 実用側コードの全541件のテストに合格。初回設定・移行・上書き防止・復帰・管理画面の認証／CSRF等を含みます。
- 通常インストーラー由来のPythonを、site-packagesを読み込まない -I -S で起動し、同梱依存だけで検証。
- ZIPからの新規起動、空DB、スタッフ保存、自動バックアップ、更新、前の版への復帰、終了を確認。
- Edgeの実操作で、初回設定、旧版からの移行、ヘルプカレンダー、ヘルプ込みの勤務表更新・保存、PDF印刷、Excel候補読み取り、バックアップ取得、終了・再起動を確認しました。
- PDFから架空スタッフの氏名と勤務表の内容を抽出して確認しました。
- ブラウザ検証でJavaScriptエラー0件、ページから外部への要求0件でした。ブラウザ操作の詳細と最終ZIPのハッシュは「Python版_確認結果.json」を参照してください。
- 本物の職員情報や勤務表DBを読み書きするテストはしていません。
- アプリのZIP・ソース自体にはコード署名は付いていません。ZIPのハッシュは発行者証明の代わりにはなりません。

## 使用者のWindows 11 PCで未確認の事項

1. Smart App Controlとその他の保護機能を有効にしたまま公式インストーラーが動くこと。
2. 回答ファイルの設定が反映され、.pywの関連付けが機能すること。
3. 初回設定がブラウザで開き、設定・移行・デスクトップからの起動ができること。
4. そのPCのアカウント権限、OneDriveデスクトップ、既定ブラウザ、追加の保護設定との組合せ。
5. 実データはバックアップを保管したうえで移し、使用者の実際の条件で勤務表と印刷を確認すること。
6. Windows 11のCodeIntegrityログに新しいブロックがないこと。

ブロックされた場合は、セキュリティ機能や警告の設定を変えず、対象ファイル名と画面・CodeIntegrityログを確認します。
その場合の追加候補は正規コード署名等であり、「Pythonなら必ず許可される」とは判断しません。
