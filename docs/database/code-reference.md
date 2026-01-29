# コードリファレンス（一元参照）

データベースで使用する各種コード値の**意味・使用箇所・値の一覧**を一元的に定義するドキュメントである。  
`code_masters` テーブルの説明および各テーブルにおけるコード列の一元参照先として用いる。コードの意味・使用箇所・値の一覧はすべて本ドキュメントで完結する。

---

## 1. 目的とスコープ

- **コードの意味**: 各 `code_type` / コード列が何を表すかを §4 の各サブセクションで定義する。
- **使用箇所**: 当該コードがどのテーブル・どのカラムで使われているかを §4 の各サブセクションに記載する。
- **値の定義**: コード値と意味の一覧（値・日本語・英語）を §4 の各サブセクションにすべて記載し、本ドキュメント内で完結する。
- **code_masters**: §4 の一覧を正本として、表示用名称（`code_name`）を保持する。初期データは本ドキュメント §4 を元に生成する。

---

## 2. 参照リソース

| 種別 | パス | 内容 |
|------|------|------|
| JV-Data コード表（一次情報） | `docs/database/materials/JVData_Specifications_code.csv` | 各コードの値と内容の公式定義。コード表は「2001.競馬場コード」のように番号付きで区切られている。 |
| JV-Data IF 仕様書 | `docs/database/materials/JVData_IF_Specifications.pdf` | IF・データ形式の公式仕様。 |
| code_masters テーブル定義 | [tables-master.md §8](tables-master.md#8-code_mastersコードマスター) | テーブル構造と FK 方針。 |

**値の追加・変更時**: 本ドキュメント §4 を正本とする。JV-Data で新たな値が定義された場合は §4 の該当サブセクションに追記し、`code_masters` のシードを同期すること。

---

## 3. code_masters テーブルとの関係

- **code_masters**: 実行時にコード値→表示名（`code_name`）を参照するためのマスタテーブル。
- **本ドキュメント**: 開発・運用時の「コードの意味」「どのテーブルで使うか」「どの値があるか」の単一参照先。
- **初期データ**: 本ドキュメント §4 を正本とし、スクリプトで `code_masters` 用 INSERT を生成する。手動投入例は [tables-master.md §8](tables-master.md#8-code_mastersコードマスター) に記載する。

---

## 4. コード一覧

以下が、コード種別ごとの**意味・使用箇所・値の一覧**である。本ドキュメントで一元的に定義する。

**一覧の目次**:

- [4.1 course_cd](#41-course_cd競馬場コード--jv-2001) | [4.2 weekday_cd](#42-weekday_cd曜日コード--jv-2002) | [4.3 grade_cd](#43-grade_cdグレードコード--jv-2003) | [4.4 qualification_cd](#44-qualification_cd競走記号コード--jv-2006) | [4.5 race_class_cd](#45-race_class_cd競走条件コード--jv-2007) | [4.6 track_cd](#46-track_cdトラックコード--jv-2009)
- [4.7 track_condition_cd](#47-track_condition_cd馬場状態コード--jv-2010) | [4.8 weather_cd](#48-weather_cd天候コード--jv-2011) | [4.9 exception_cd](#49-exception_cd異常区分コード--jv-2101) | [4.10 post_margin_cd](#410-post_margin_cd着差コード--jv-2102) | [4.11 breed_cd](#411-breed_cd品種コード--jv-2201) | [4.12 horse_sex_cd](#412-horse_sex_cd性別コード馬--jv-2202)
- [4.13 coat_color_cd](#413-coat_color_cd毛色コード--jv-2203) | [4.14 horse_sign_cd](#414-horse_sign_cd馬記号コード--jv-2204) | [4.15 belonging_cd](#415-belonging_cd東西所属コード--jv-2301) | [4.16 license_cd](#416-license_cd騎乗資格コード--jv-2302) | [4.17 apprentice_cd](#417-apprentice_cd騎手見習コード--jv-2303) | [4.18 weight_class_cd](#418-weight_class_cd重量種別コード--jv-2008)
- [4.19 running_style_type](#419-running_style_type脚質コード) | [4.20 course_type_cd](#420-course_type_cdコース区分コード) | [4.21 region_cd](#421-region_cd地域コード騎手調教師)

**注意**: 変更前値を保持する `_before` カラムは、同じ code_type の値域を共有する。

---

### 4.1 course_cd（競馬場コード / JV 2001）

レースが行われる競馬場を識別するコード。中央競馬は 01–10、地方競馬は 30 番台以降、海外は A0 番台以降で定義される。

**使用箇所**: `races.course_cd`, `race_entries.course_cd`, `courses.course_cd`

**中央競馬（01–10）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 00 | 未設定・未整備時の初期値 | Not Set |
| 01 | 札幌競馬場 | SAPPORO |
| 02 | 函館競馬場 | HAKODATE |
| 03 | 福島競馬場 | FUKUSHIMA |
| 04 | 新潟競馬場 | NIIGATA |
| 05 | 東京競馬場 | TOKYO |
| 06 | 中山競馬場 | NAKAYAMA |
| 07 | 中京競馬場 | CHUKYO |
| 08 | 京都競馬場 | KYOTO |
| 09 | 阪神競馬場 | HANSHIN |
| 10 | 小倉競馬場 | KOKURA |

**地方競馬（30–61）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 30 | 門別競馬場 | MONBETSU |
| 31 | 北見競馬場 | KITAMI |
| 32 | 岩見沢競馬場 | IWAMIZAWA |
| 33 | 帯広競馬場 | OBIHIRO |
| 34 | 旭川競馬場 | ASAHIKAWA |
| 35 | 盛岡競馬場 | MORIOKA |
| 36 | 水沢競馬場 | MIZUSAWA |
| 37 | 上山競馬場 | KAMINOYAMA |
| 38 | 三条競馬場 | SANJYO |
| 39 | 足利競馬場 | ASHIKAGA |
| 40 | 宇都宮競馬場 | UTSUNOMIYA |
| 41 | 高崎競馬場 | TAKASAKI |
| 42 | 浦和競馬場 | URAWA |
| 43 | 船橋競馬場 | FUNABASHI |
| 44 | 大井競馬場 | OHI |
| 45 | 川崎競馬場 | KAWASAKI |
| 46 | 金沢競馬場 | KANAZAWA |
| 47 | 笠松競馬場 | KASAMATSU |
| 48 | 名古屋競馬場 | NAGOYA |
| 49 | 紀三井寺競馬場 | KIMIIDERA |
| 50 | 園田競馬場 | SONODA |
| 51 | 姫路競馬場 | HIMEJI |
| 52 | 益田競馬場 | MASUDA |
| 53 | 福山競馬場 | FUKUYAMA |
| 54 | 高知競馬場 | KOCHI |
| 55 | 佐賀競馬場 | SAGA |
| 56 | 荒尾競馬場 | ARAO |
| 57 | 中津競馬場 | NAKATSU |
| 58 | 札幌競馬場（地方競馬） | SAPPORO(NAR) |
| 59 | 函館競馬場（地方競馬） | HAKODATE(NAR) |
| 60 | 新潟競馬場（地方競馬） | NIIGATA(NAR) |
| 61 | 中京競馬場（地方競馬） | CHUKYO(NAR) |

**海外（A0 番台以降）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| A0 | その他の外国 | Other |
| A2 | 日本 | Japan / JPN |
| A4 | アメリカ | United States of America / USA |
| A6 | イギリス | Great Britain / GB |
| A8 | フランス | France / FR |
| B0 | インド | India / IND |
| B2 | アイルランド | Ireland / IRE |
| B4 | ニュージーランド | New Zealand / NZ |
| B6 | オーストラリア | Australia / AUS |
| B8 | カナダ | Canada / CAN |
| C0 | イタリア | Italy / ITY |
| C2 | ドイツ | Germany / GER |
| C5 | オマーン | Oman / OMN |
| C6 | イラク | Iraq / IRQ |
| C7 | アラブ首長国連邦 | United Arab Emirates / UAE |
| C8 | シリア | Syrian / SYR |
| D0 | スウェーデン | Sweden / SWE |
| D2 | ハンガリー | Hungary / HUN |
| D4 | ポルトガル | Portugal / POR |
| D6 | ロシア | Russia / RUS |
| D8 | ウルグアイ | Uruguay / URU |
| E0 | ペルー | Peru / PER |
| E2 | アルゼンチン | Argentina / ARG |
| E4 | ブラジル | Brazil / BRZ |
| E6 | ベルギー | Belgium / BEL |
| E8 | トルコ | Turkey / TUR |
| F0 | 韓国 | Korea / KOR |
| F1 | 中国 | China / CHN |
| F2 | チリ | Chile / CHI |
| F8 | パナマ | Panama / PAN |
| G0 | 香港 | Hong Kong / HK |
| G2 | スペイン | Spain / SPA |
| H0 | 西ドイツ | West Germany / GER |
| H2 | 南アフリカ | South Africa / SAF |
| H4 | スイス | Switzerland / SWI |
| H6 | モナコ | Monaco / MCO |
| H8 | フィリピン | Philippines / PHI |
| I0 | プエルトリコ | Puerto Rico / PUE |
| I2 | コロンビア | Colombia / COL |
| I4 | チェコスロバキア | Czechoslovakia / CZE |
| I6 | チェコ | Czech Republic / CZE |
| I8 | スロバキア | Slovakia / SLO |
| J0 | エクアドル | Ecuador / ECU |
| J2 | ギリシャ | Greece / GR |
| J4 | マレーシア | Malaysia / MAL |
| J6 | メキシコ | Mexico / MEX |
| J8 | モロッコ | Morocco / MOR |
| K0 | パキスタン | Pakistan / PAK |
| K2 | ポーランド | Poland / POL |
| K4 | パラグアイ | Paraguay / PRY |
| K6 | サウジアラビア | Saudi Arabia / SDA |
| K8 | キプロス | Cyprus / CYP |
| L0 | タイ | Thailand / THA |
| L2 | ウクライナ | Ukraine / UKR |
| L4 | ベネズエラ | Venezuela / VEN |
| L6 | ユーゴスラビア | Yugoslavia / YUG |
| L8 | デンマーク | Denmark / DEN |
| M0 | シンガポール | Singapore / SIN |
| M2 | マカオ | Macau / MAC |
| M4 | オーストリア | Austria / AUT |
| M6 | ヨルダン | Jordan / JOR |
| M8 | カタール | Qatar / QAT |
| N0 | 東ドイツ | East Germany / GER |
| N2 | バーレーン | Bahrain / BHR |
| N4 | カザフスタン | Kazakhstan / KAZ |
| N6 | モーリシャス | Mauritius / MUS |

---

### 4.2 weekday_cd（曜日コード / JV 2002）

レースが行われる曜日を表すコード。

**使用箇所**: `races.weekday_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 未設定・未整備時の初期値 | Not Set |
| 1 | 土曜日 | Saturday |
| 2 | 日曜日 | Sunday |
| 3 | 祝日 | National Holiday |
| 4 | 月曜日 | Monday |
| 5 | 火曜日 | Tuesday |
| 6 | 水曜日 | Wednesday |
| 7 | 木曜日 | Thursday |
| 8 | 金曜日 | Friday |

---

### 4.3 grade_cd（グレードコード / JV 2003）

レースの格付け（グレード）を表すコード。

**使用箇所**: `races.grade_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| A | G1（平地競走） | Grade 1 (Flat) |
| B | G2（平地競走） | Grade 2 (Flat) |
| C | G3（平地競走） | Grade 3 (Flat) |
| D | グレードのない重賞 | Graded Stakes (Non-Graded) |
| E | 重賞以外の特別競走 | Listed (Non-Graded Stakes) |
| F | J･G1（障害競走） | J-G1 (Steeple) |
| G | J･G2（障害競走） | J-G2 (Steeple) |
| H | J･G3（障害競走） | J-G3 (Steeple) |
| L | L（リステッド） | Listed (L) |
| （スペース） | 一般競走 または未設定 | Maiden/Allowance or Not Set |

---

### 4.4 qualification_cd（競走記号コード / JV 2006）

競走の出走資格・記号を表すコード。3バイトで「産地・購買条件等」「性別制限」「交流競走関係等」の組み合わせを表す。

**使用箇所**: `races.qualification_cd`

**基本（0xx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 000 | 記号なし または未設定 | No Mark |
| 001 | (指定) | DSN |
| 002 | 見習騎手／若手騎手 | — |
| 003 | [指定] | DES |
| 004 | (特指) | SD |
| 020 | 牝 | F&M |
| 021 | 牝 (指定) | F&M DSN |
| 023 | 牝 [指定] | F&M DES |
| 024 | 牝 (特指) | F&M SD |
| 030 | 牡・セン | C･G |
| 031 | 牡・セン (指定) | C･G DSN |
| 033 | 牡・セン [指定] | C･G DES |
| 034 | 牡・セン (特指) | C･G SD |
| 040 | 牡・牝 | C･F |
| 041 | 牡・牝 (指定) | C･F DSN |
| 043 | 牡・牝 [指定] | C･F DES |
| 044 | 牡・牝 (特指) | C･F SD |

**混合（Axx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| A00 | (混合) | MIX |
| A01 | (混合)(指定) | MIX DSN |
| A02 | (混合) 見習騎手／若手騎手 | MIX |
| A03 | [混合](指定) | MIX DES |
| A04 | (混合)(特指) | MIX SD |
| A10 | (混合) 牡 | MIX C |
| A11 | (混合) 牡 (指定) | MIX C |
| A13 | (混合) 牡 [指定] | MIX C DES |
| A14 | (混合) 牡 (特指) | MIX C SD |
| A20 | (混合) 牝 | MIX F&M |
| A21 | (混合) 牝 (指定) | MIX F&M DSN |
| A23 | (混合) 牝 [指定] | MIX F&M DES |
| A24 | (混合) 牝 (特指) | MIX F&M SD |
| A30 | (混合) 牡・セン | MIX C･G |
| A31 | (混合) 牡・セン (指定) | MIX C･G DSN |
| A33 | (混合) 牡・セン [指定] | MIX C･G DES |
| A34 | (混合) 牡・セン (特指) | MIX C･G SD |
| A40 | (混合) 牡・牝 | MIX C･F |
| A41 | (混合) 牡・牝 (指定) | MIX C･F DSN |

**父内国産（Bxx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| B00 | (父) | (D) |
| B01 | (父)(指定) | (D) DSN |
| B03 | [父](指定) | (D) DES |
| B04 | (父)(特指) | (D) SD |

**市場取引馬（Cxx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| C00 | (市) | (A) |
| C01 | (市)(指定) | (A) DSN |
| C03 | [市](指定) | (A) DES |
| C04 | (市)(特指) | (A) SD |

**抽選馬（Dxx, Exx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| D00 | (抽) | (S) |
| D01 | (抽)(指定) | (S) DSN |
| D03 | [抽](指定) | (S) DES |
| E00 | [抽] | — |
| E01 | [抽](指定) | DSN |
| E03 | [抽][指定] | DES |

**市場取引馬・抽選馬（Fxx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| F00 | (市)(抽) | (A)(S) |
| F01 | (市)(抽)(指定) | (A)(S) DSN |
| F03 | (市)[抽](指定) | (A)(S) DES |
| F04 | (市)(抽)(特指) | (A)(S) SD |

**抽選馬・配布馬（Gxx, Hxx, Ixx, Jxx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| G00 | (抽) 関西配布馬 | — |
| G01 | (抽) 関西配布馬 (指定) | DSN |
| G03 | (抽) 関西配布馬 [指定] | DES |
| H00 | (抽) 関東配布馬 | — |
| H01 | (抽) 関東配布馬 (指定) | DSN |
| I00 | [抽] 関西配布馬 | — |
| I01 | [抽] 関西配布馬 (指定) | DSN |
| I03 | [抽] 関西配布馬 [指定] | DES |
| J00 | [抽] 関東配布馬 | — |
| J01 | [抽] 関東配布馬 (指定) | DSN |

**市場取引馬・抽選馬・配布馬（Kxx, Lxx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| K00 | (市)(抽) 関西配布馬 | — |
| K01 | (市)(抽) 関西配布馬 (指定) | DSN |
| K03 | (市)(抽) 関西配布馬 [指定] | DES |
| L00 | (市)(抽) 関東配布馬 | — |
| L01 | (市)(抽) 関東配布馬 (指定) | DSN |
| L03 | (市)(抽) 関東配布馬 [指定] | DES |

**九州産馬（Mxx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| M00 | 九州産馬 | — |
| M01 | 九州産馬 (指定) | DSN |
| M03 | 九州産馬 [指定] | DES |
| M04 | 九州産馬 (特指) | SD |

**国際（Nxx）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| N00 | (国際) | INT |
| N01 | (国際)(指定) | INT DSN |
| N03 | [国際](指定) | INT DES |
| N04 | (国際)(特指) | INT SD |
| N20 | (国際) 牝 | INT F&M |
| N21 | (国際) 牝 (指定) | INT F&M DSN |
| N23 | (国際) 牝 [指定] | INT F&M DES |
| N24 | (国際) 牝 (特指) | INT F&M SD |
| N30 | (国際) 牡・セン | INT C･G |
| N31 | (国際) 牡・セン (指定) | INT C･G DSN |
| N40 | (国際) 牡・牝 | INT C･F |
| N41 | (国際) 牡・牝 (指定) | INT C･F DSN |
| N44 | (国際) 牡・牝 (特指) | INT C･F SD |

**記号説明**

- **(市)**: 公認せり市場で売買されたサラブレッド系の馬
- **(抽)**: JRAが市場で購買し、抽選で馬主へ売却・配布したサラブレッド系内国産馬
- **[抽]**: JRAが市場で購買し、抽選で馬主へ売却・配布したアラブ系内国産馬
- **(父)**: 父がサラブレッド系内国産馬であるサラブレッド系の馬
- **(混合)**: 内国産馬に(外)が混合して出走できる競走
- **(国際)**: 内国産馬に(外)および[外]が混合して出走できる競走
- **(指定)**: JRAが指定する地方競馬所属の馬・騎手が出走・騎乗できる競走
- **[指定]**: 地方競馬所属の騎手が騎乗できる競走
- **(特指)**: 認定競走で第1着となった馬および地方競馬所属の騎手が騎乗できる競走

---

### 4.5 race_class_cd（競走条件コード / JV 2007）

競走の条件（賞金クラス・勝数クラス）を表すコード。

**使用箇所**: `races.race_class_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 000 | 未設定 | Not Set |
| 001 | １００万円以下 | 1,000,000 & LESS |
| 002 | ２００万円以下 | 2,000,000 & LESS |
| 003 | ３００万円以下 | 3,000,000 & LESS |
| 005 | ５００万円以下　１勝クラス | 5,000,000 & LESS 1 Win Class |
| 010 | １０００万円以下　２勝クラス | 10,000,000 & LESS 2 Wins Class |
| 016 | １６００万円以下　３勝クラス | 16,000,000 & LESS 3 Wins Class |
| 099 | ９９００万円以下 | 99,000,000 & LESS |
| 100 | １億円以下 | 100,000,000 & LESS |
| 701 | 新馬 | NEWCOMER |
| 702 | 未出走 | UNRACED |
| 703 | 未勝利 | MAIDEN |
| 999 | オープン | OPEN |

---

### 4.6 track_cd（トラックコード / JV 2009）

コースの種類・向き・周回を表すコード。芝/ダート/障害、直線/左回り/右回り、内回り/外回り等。

**使用箇所**: `races.track_cd`, `race_entries.track_cd`, `courses.track_cd`, `races.track_cd_before`, `race_entries.track_cd_before`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 00 | 未設定・未整備時の初期値 | Not Set |
| 10 | 平地　芝　直線 | Turf Str. |
| 11 | 平地　芝　左回り | Turf |
| 12 | 平地　芝　左回り　外回り | Turf |
| 13 | 平地　芝　左回り　内－外回り | Turf |
| 14 | 平地　芝　左回り　外－内回り | Turf |
| 15 | 平地　芝　左回り　内２周 | Turf |
| 16 | 平地　芝　左回り　外２周 | Turf |
| 17 | 平地　芝　右回り | Turf |
| 18 | 平地　芝　右回り　外回り | Turf |
| 19 | 平地　芝　右回り　内－外回り | Turf |
| 20 | 平地　芝　右回り　外－内回り | Turf |
| 21 | 平地　芝　右回り　内２周 | Turf |
| 22 | 平地　芝　右回り　外２周 | Turf |
| 23 | 平地　ダート　左回り | Dirt |
| 24 | 平地　ダート　右回り | Dirt |
| 25 | 平地　ダート　左回り　内回り | Dirt |
| 26 | 平地　ダート　右回り　外回り | Dirt |
| 27 | 平地　サンド　左回り | Sand |
| 28 | 平地　サンド　右回り | Sand |
| 29 | 平地　ダート　直線 | Dirt Str. |
| 51 | 障害　芝　襷 | Turf |
| 52 | 障害　芝　ダート | Turf→Dirt |
| 53 | 障害　芝・左 | Turf |
| 54 | 障害　芝 | Turf |
| 55 | 障害　芝　外回り | Turf |
| 56 | 障害　芝　外－内回り | Turf |
| 57 | 障害　芝　内－外回り | Turf |
| 58 | 障害　芝　内２周以上 | Turf |
| 59 | 障害　芝　外２周以上 | Turf |

---

### 4.7 track_condition_cd（馬場状態コード / JV 2010）

馬場の状態を表すコード。芝とダートで欧字名が異なる。

**使用箇所**: `races.track_condition_cd`, `race_entries.track_condition_cd`, `races.track_condition_cd_before`, `race_entries.track_condition_cd_before`

| 値 | 内容（日本語） | 内容（英語・芝） | 内容（英語・ダート） |
|----|----------------|------------------|----------------------|
| 0 | 未設定・未整備時の初期値 | Not Set | Not Set |
| 1 | 良 | Good to Firm | Standard |
| 2 | 稍重 | Good | Good |
| 3 | 重 | Yielding | Muddy |
| 4 | 不良 | Soft | Sloppy |

---

### 4.8 weather_cd（天候コード / JV 2011）

レース施行時の天候を表すコード。

**使用箇所**: `races.weather_cd`, `races.weather_cd_before`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 未設定・未整備時の初期値 | Not Set |
| 1 | 晴 | Fine |
| 2 | 曇 | Cloudy |
| 3 | 雨 | Rainy |
| 4 | 小雨 | Drizzle |
| 5 | 雪 | Snow |
| 6 | 小雪 | Light Snow |

---

### 4.9 exception_cd（異常区分コード / JV 2101）

出走馬の異常・処分を表すコード。

**使用箇所**: `race_entries.exception_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 異常なし | No Exception |
| 1 | 出走取消 | Scratched |
| 2 | 発走除外 | Excluded at Start |
| 3 | 競走除外 | Excluded from Race |
| 4 | 競走中止 | Did Not Finish |
| 5 | 失格 | Disqualified |
| 6 | 落馬再騎乗 | Fell and Remounted |
| 7 | 降着 | Disqualified and Placed |

---

### 4.10 post_margin_cd（着差コード / JV 2102）

着差（馬身差）を表すコード。3桁（馬身整数・分子・分母）。スペースはアンダースコアで表記。

**使用箇所**: `race_entries.post_margin_cd`, `race_entries.post_margin_plus_cd`, `race_entries.post_margin_plus_plus_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| ___ | 未設定 | Not Set |
| _14 | 1/4馬身 | 1/4 |
| _12 | 1/2馬身 | 1/2 |
| _34 | 3/4馬身 | 3/4 |
| 1__ | １馬身 | １ |
| 112 | １1/2馬身 | １1/2 |
| 114 | １1/4馬身 | １1/4 |
| 134 | １3/4馬身 | １3/4 |
| 2__ | ２馬身 | ２ |
| 212 | ２1/2馬身 | ２1/2 |
| 214 | ２1/4馬身 | ２1/4 |
| 3__ | ３馬身 | ３ |
| 312 | ３1/2馬身 | ３1/2 |
| 4__ | ４馬身 | ４ |
| 5__ | ５馬身 | ５ |
| 6__ | ６馬身 | ６ |
| 7__ | ７馬身 | ７ |
| 734 | ７3/4馬身 | ７3/4 |
| 8__ | ８馬身 | ８ |
| 9__ | ９馬身 | ９ |
| A__ | アタマ | HD |
| D__ | 同着 | DH |
| H__ | ハナ | NS |
| K__ | クビ | NK |
| T__ | 大差 | DS |
| Z__ | １０馬身 | １０ |

---

### 4.11 breed_cd（品種コード / JV 2201）

馬の品種を表すコード。

**使用箇所**: `horses.breed_cd`, `race_entries.breed_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 未設定 | Not Set |
| 1 | サラブレッド | Thoroughbred |
| 2 | サラブレッド系種 | Thoroughbred Type |
| 3 | 準サラブレッド（廃止） | — |
| 4 | 軽半血種 | — |
| 5 | アングロアラブ | Anglo-Arabian |
| 6 | アラブ系種 | Arabian Type |
| 7 | アラブ | Arabian |
| 8 | 中半血種 | — |

---

### 4.12 horse_sex_cd（性別コード・馬 / JV 2202）

馬の性別を表すコード。

**使用箇所**: `horses.horse_sex_cd`, `race_entries.horse_sex_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 未設定 | Not Set |
| 1 | 牡馬 | Colt/Stallion |
| 2 | 牝馬 | Filly/Mare |
| 3 | セン馬 | Gelding |

---

### 4.13 coat_color_cd（毛色コード / JV 2203）

馬の毛色を表すコード。

**使用箇所**: `horses.coat_color_cd`, `race_entries.coat_color_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 00 | 未設定 | Not Set |
| 01 | 栗毛 | chestnut |
| 02 | 栃栗毛 | dark chestnut |
| 03 | 鹿毛 | bay |
| 04 | 黒鹿毛 | dark bay |
| 05 | 青鹿毛 | brown |
| 06 | 青毛 | black |
| 07 | 芦毛 | grey |
| 08 | 栗粕毛 | — |
| 09 | 鹿粕毛 | — |
| 10 | 青粕毛 | — |
| 11 | 白毛 | white |

---

### 4.14 horse_sign_cd（馬記号コード / JV 2204）

馬の記号（産地・購買条件等）を表すコード。

**使用箇所**: `horses.horse_sign_cd`, `race_entries.horse_sign_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 00 | 下記以外 | Other |
| 01 | (抽) | (S) |
| 02 | [抽] | — |
| 03 | (父) | (D) |
| 04 | (市) | (A) |
| 05 | (地) | (R) |
| 06 | (外) | (F) |
| 07 | (父)(抽) | (D)(S) |
| 08 | (父)(市) | (D)(A) |
| 09 | (父)(地) | (D)(R) |
| 10 | (市)(地) | (A)(R) |
| 11 | (外)(地) | (F)(R) |
| 12 | (父)(市)(地) | (D)(A)(R) |
| 15 | (招) | (I) |
| 16 | (招)(外) | (I)(F) |
| 17 | (招)(父) | (I)(D) |
| 18 | (招)(市) | (I)(A) |
| 19 | (招)(父)(市) | (I)(D)(A) |
| 20 | (父)(外) | — |
| 21 | [地] | [R] |
| 22 | [外](地) | [F](R) |
| 23 | [父](地) | [D](R) |
| 24 | [市](地) | [A](R) |
| 25 | (父)[市](地) | (D)[A](R) |
| 26 | [外] | [F] |
| 27 | [父](外) | [D](F) |
| 31 | (持)（廃止） | — |
| 40 | (父)(外)(地) | (D)(F)(R) |
| 41 | (父)[外](地) | (D)[F](R) |

---

### 4.15 belonging_cd（東西所属コード / JV 2301）

馬・騎手・調教師の所属（東西・招待）を表すコード。

**使用箇所**: `horses.belonging_cd`, `jockeys.belonging_cd`, `trainers.belonging_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 下記以外 | Other |
| 1 | 関東 | JRA East |
| 2 | 関西 | JRA West |
| 3 | 地方招待 | NAR Invitation |
| 4 | 外国招待 | Overseas Invitation |

---

### 4.16 license_cd（騎乗資格コード / JV 2302）

騎手の騎乗資格（平地・障害）を表すコード。

**使用箇所**: `jockeys.license_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 資格なし | No License |
| 1 | 平・障 | Flat & Jump |
| 2 | 平地 | Flat |
| 3 | 障害 | Jump |

---

### 4.17 apprentice_cd（騎手見習コード / JV 2303）

騎手の見習い減量を表すコード。

**使用箇所**: `race_entries.apprentice_cd`, `race_entries.apprentice_cd_before`, `jockeys.apprentice_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 下記以外 | Other |
| 1 | ☆ | ☆ (1Kg減) |
| 2 | △ | △ (2Kg減) |
| 3 | ▲ | ▲ (3Kg減) |
| 4 | ★ | ★ (4Kg減・女性) |
| 9 | ◇ | ◇ (2Kg減・女性・101回以上または5年以上) |

---

### 4.18 weight_class_cd（重量種別コード / JV 2008）

重量の決め方（ハンデ・別定・馬齢・定量）を表すコード。

**使用箇所**: `races.weight_class_cd`, `race_entries.weight_class_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 未設定・未整備時の初期値 | Not Set |
| 1 | ハンデ | Handicap |
| 2 | 別定 | Special Weight |
| 3 | 馬齢 | Weight for Age |
| 4 | 定量 | Special Weight（馬齢・性別による） |

---

### 4.19 running_style_type（脚質コード）

馬の脚質（走法）を表すコード。分析用。

**使用箇所**: `race_entries.running_style_type`, `horses_detail.running_style_type`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 1 | 逃げ | Front Runner |
| 2 | 先行 | Stalker |
| 3 | 差し | Closer |
| 4 | 追込 | Deep Closer |
| 5 | 自在 | Versatile |

---

### 4.20 course_type_cd（コース区分コード）

コースの区分を表すコード。JV 仕様書で定義。

**使用箇所**: `races.course_type_cd`, `races.course_type_cd_before`

（値の一覧は JV 仕様書を参照し、必要に応じて追記すること）

---

### 4.21 region_cd（地域コード・騎手・調教師）

騎手・調教師の地域（東西）を表すコード。belonging_cd と関連する場合がある。

**使用箇所**: `jockeys.region_cd`, `trainers.region_cd`

（値の一覧は JV 仕様書を参照し、必要に応じて追記すること）

---

## 5. code_masters との対応

- **コード値の正本**: 本ドキュメント §4 がコード値と意味の正本である。参照はすべて本ドキュメントで完結する。
- **code_masters の投入**: §4 の一覧を元に INSERT 文を生成する。手動投入例・スクリプト例は [tables-master.md §8](tables-master.md#8-code_mastersコードマスター) を参照。
- **JV コード表番号**: 2001（競馬場）, 2002（曜日）, 2003（グレード）, 2006（競走記号）, 2007（競走条件）, 2008（重量種別）, 2009（トラック）, 2010（馬場状態）, 2011（天候）, 2101（異常区分）, 2102（着差）, 2201（品種）, 2202（性別）, 2203（毛色）, 2204（馬記号）, 2301（東西所属）, 2302（騎乗資格）, 2303（騎手見習）。

---

## 6. 他ドキュメントからの参照

各テーブル定義でコード列の説明を書く場合は、重複を避け次のように本ドキュメントへ誘導することを推奨する。

- 例: 「`course_cd`: 競馬場コード。意味・値の一覧は [コードリファレンス](code-reference.md) を参照。」
- 例: 「`grade_cd`: グレードコード（G1/G2/G3 等）。詳細は [code-reference.md §4.3](code-reference.md#43-grade_cdグレードコード--jv-2003) を参照。」

これにより、コードの意味・使用箇所・値はすべて本ドキュメントに集約できる。

---

## 7. 更新ルール

- **新規コード列の追加**: 本ドキュメント §4 に code_type のサブセクション（意味・使用箇所・値の一覧）を追加する。  
- **新規コード値の出現**: JV-Data で新たな値が出現した場合は §4 の該当 code_type の表に追記し、code_masters のシードを同期する。  
- **使用箇所の変更**: テーブル・カラムの追加・削除時に §4 の「使用箇所」を更新する。
