# コードリファレンス（一元参照）

データベースで使用する各種コード値の**意味・使用箇所・値の一覧**を一元的に定義する。`code_masters` テーブルの説明および各テーブルにおけるコード列の一元参照先として用いる。

---

## 1. 目的とスコープ

- **コードの意味**: 各 `code_type` / コード列が何を表すかを §4 の各サブセクションで定義する
- **使用箇所**: 当該コードがどのテーブル・どのカラムで使われているかを §4 の各サブセクションに記載する
- **値の定義**: コード値と意味の一覧（値・日本語・英語）を §4 の各サブセクションにすべて記載し、本ドキュメント内で完結する
- **code_masters**: §4 の一覧を正本として、表示用名称（`code_name`）を保持する

---

## 2. 参照リソース

| 種別                         | パス                                                         | 内容                         |
| ---------------------------- | ------------------------------------------------------------ | ---------------------------- |
| JV-Data コード表（一次情報） | `references/csv/JVData_Specifications_code.csv`              | 各コードの値と内容の公式定義 |
| JV-Data IF 仕様書            | `references/JVData_IF_Specifications.pdf`                    | IF・データ形式の公式仕様     |
| code_masters テーブル定義    | [../database/tables-master.md](../database/tables-master.md) | テーブル構造と FK 方針       |

---

## 3. code_masters テーブルとの関係

`code_masters` テーブルの定義（`schemas/init.sql`）:

```sql
CREATE TABLE IF NOT EXISTS code_masters (
    code_type VARCHAR(30) NOT NULL,
    code_value VARCHAR(10) NOT NULL,
    code_name VARCHAR(100) NOT NULL,
    code_name_eng VARCHAR(100),
    display_order INTEGER,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code_type, code_value)
);
```

- **code_masters**: 実行時にコード値→表示名（`code_name`）を参照するためのマスタテーブル
- **本ドキュメント**: 開発・運用時の「コードの意味」「どのテーブルで使うか」「どの値があるか」の単一参照先
- **初期データ**: 本ドキュメント §4 を正本とし、スクリプトで `code_masters` 用 INSERT を生成する

---

## 4. コード一覧

以下が、コード種別ごとの**意味・使用箇所・値の一覧**である。

**一覧の目次**:

- [4.1 course_cd](#41-course_cd競馬場コード) | [4.2 weekday_cd](#42-weekday_cd曜日コード) | [4.3 grade_cd](#43-grade_cdグレードコード)
- [4.4 track_cd](#44-track_cdトラックコード) | [4.5 track_condition_cd](#45-track_condition_cd馬場状態コード) | [4.6 weather_cd](#46-weather_cd天候コード)
- [4.7 exception_cd](#47-exception_cd異常区分コード) | [4.8 breed_cd](#48-breed_cd品種コード) | [4.9 horse_sex_cd](#49-horse_sex_cd性別コード)
- [4.10 region_cd](#410-region_cd東西所属コード) | [4.11 apprentice_cd](#411-apprentice_cd騎手見習コード) | [4.12 weight_class_cd](#412-weight_class_cd重量種別コード)
- [4.13 coat_color_cd](#413-coat_color_cd毛色コード) | [4.14 horse_symbol_cd](#414-horse_symbol_cd馬記号コード) | [4.15 race_type_cd](#415-race_type_cd競走種別コード)
- [4.16 qualification_cd](#416-qualification_cd競走記号コード) | [4.17 eligibility_cd](#417-eligibility_cd競走条件コード) | [4.18 course_type_cd](#418-course_type_cdコース区分コード) | [4.19 post_margin_cd](#419-post_margin_cd着差コード)
- [4.20 license_cd](#420-license_cd騎乗資格コード) | [4.21 gender_cd](#421-gender_cd性別区分コード) | [4.22 region_cd（騎手・調教師）](#422-region_cd東西所属コード騎手調教師) | [4.23 deletion_type](#423-deletion_type抹消区分コード) | [4.24 post_dead_heat_type](#424-post_dead_heat_type同着区分) | [4.25 post_record_update_type](#425-post_record_update_typeレコード更新区分) | [4.26 post_record_type](#426-post_record_typeレコード区分) | [4.27 training_center_type](#427-training_center_typeトレセン区分) | [4.28 running_style_type](#428-running_style_type脚質判定コード) | [4.29 blinker](#429-blinkerブリンカー使用区分)

---

### 4.1 course_cd（競馬場コード）

レースが行われる競馬場を識別するコード。中央競馬は 01–10、地方競馬は 30 番台以降、海外は A0 番台以降で定義される。

**使用箇所**: `races.course_cd`, `race_entries.course_cd`, `courses.course_cd`, `course_records.course_cd`

**中央競馬（01–10）**

| 値  | 内容（日本語） | 内容（英語） |
| --- | -------------- | ------------ |
| 01  | 札幌競馬場     | SAPPORO      |
| 02  | 函館競馬場     | HAKODATE     |
| 03  | 福島競馬場     | FUKUSHIMA    |
| 04  | 新潟競馬場     | NIIGATA      |
| 05  | 東京競馬場     | TOKYO        |
| 06  | 中山競馬場     | NAKAYAMA     |
| 07  | 中京競馬場     | CHUKYO       |
| 08  | 京都競馬場     | KYOTO        |
| 09  | 阪神競馬場     | HANSHIN      |
| 10  | 小倉競馬場     | KOKURA       |

**地方競馬（30–61）**

| 値  | 内容（日本語）         | 内容（英語）  |
| --- | ---------------------- | ------------- |
| 00  | 未設定・未整備時       | Not Set       |
| 30  | 門別競馬場             | MONBETSU      |
| 31  | 北見競馬場             | KITAMI        |
| 32  | 岩見沢競馬場           | IWAMIZAWA     |
| 33  | 帯広競馬場             | OBIHIRO       |
| 34  | 旭川競馬場             | ASAHIKAWA     |
| 35  | 盛岡競馬場             | MORIOKA       |
| 36  | 水沢競馬場             | MIZUSAWA      |
| 37  | 上山競馬場             | KAMINOYAMA    |
| 38  | 三条競馬場             | SANJYO        |
| 39  | 足利競馬場             | ASHIKAGA      |
| 40  | 宇都宮競馬場           | UTSUNOMIYA    |
| 41  | 高崎競馬場             | TAKASAKI      |
| 42  | 浦和競馬場             | URAWA         |
| 43  | 船橋競馬場             | FUNABASHI     |
| 44  | 大井競馬場             | OHI           |
| 45  | 川崎競馬場             | KAWASAKI      |
| 46  | 金沢競馬場             | KANAZAWA      |
| 47  | 笠松競馬場             | KASAMATSU     |
| 48  | 名古屋競馬場           | NAGOYA        |
| 49  | 紀三井寺競馬場         | KIMIIDERA     |
| 50  | 園田競馬場             | SONODA        |
| 51  | 姫路競馬場             | HIMEJI        |
| 52  | 益田競馬場             | MASUDA        |
| 53  | 福山競馬場             | FUKUYAMA      |
| 54  | 高知競馬場             | KOCHI         |
| 55  | 佐賀競馬場             | SAGA          |
| 56  | 荒尾競馬場             | ARAO          |
| 57  | 中津競馬場             | NAKATSU       |
| 58  | 札幌競馬場（地方競馬） | SAPPORO(NAR)  |
| 59  | 函館競馬場（地方競馬） | HAKODATE(NAR) |
| 60  | 新潟競馬場（地方競馬） | NIIGATA(NAR)  |
| 61  | 中京競馬場（地方競馬） | CHUKYO(NAR)   |

**海外（A0–N6）**

| 値  | 内容（日本語）   | 内容（英語）             |
| --- | ---------------- | ------------------------ |
| A0  | その他の外国     | Other Overseas           |
| A2  | 日本             | Japan                    |
| A4  | アメリカ         | United States of America |
| A6  | イギリス         | Great Britain            |
| A8  | フランス         | France                   |
| B0  | インド           | India                    |
| B2  | アイルランド     | Ireland                  |
| B4  | ニュージーランド | New Zealand              |
| B6  | オーストラリア   | Australia                |
| B8  | カナダ           | Canada                   |
| C0  | イタリア         | Italy                    |
| C2  | ドイツ           | Germany                  |
| C5  | オマーン         | Oman                     |
| C6  | イラク           | Iraq                     |
| C7  | アラブ首長国連邦 | United Arab Emirates     |
| C8  | シリア           | Syrian                   |
| D0  | スウェーデン     | Sweden                   |
| D2  | ハンガリー       | Hungary                  |
| D4  | ポルトガル       | Portugal                 |
| D6  | ロシア           | Russia                   |
| D8  | ウルグアイ       | Uruguay                  |
| E0  | ペルー           | Peru                     |
| E2  | アルゼンチン     | Argentina                |
| E4  | ブラジル         | Brazil                   |
| E6  | ベルギー         | Belgium                  |
| E8  | トルコ           | Turkey                   |
| F0  | 韓国             | Korea                    |
| F1  | 中国             | China                    |
| F2  | チリ             | Chile                    |
| F8  | パナマ           | Panama                   |
| G0  | 香港             | Hong Kong                |
| G2  | スペイン         | Spain                    |
| H0  | 西ドイツ         | West Germany             |
| H2  | 南アフリカ       | South Africa             |
| H4  | スイス           | Switzerland              |
| H6  | モナコ           | Monaco                   |
| H8  | フィリピン       | Philippines              |
| I0  | プエルトリコ     | Puerto Rico              |
| I2  | コロンビア       | Colombia                 |
| I4  | チェコスロバキア | Czechoslovakia           |
| I6  | チェコ           | Czech Republic           |
| I8  | スロバキア       | Slovakia                 |
| J0  | エクアドル       | Ecuador                  |
| J2  | ギリシャ         | Greece                   |
| J4  | マレーシア       | Malaysia                 |
| J6  | メキシコ         | Mexico                   |
| J8  | モロッコ         | Morocco                  |
| K0  | パキスタン       | Pakistan                 |
| K2  | ポーランド       | Poland                   |
| K4  | パラグアイ       | Paraguay                 |
| K6  | サウジアラビア   | Saudi Arabia             |
| K8  | キプロス         | Cyprus                   |
| L0  | タイ             | Thailand                 |
| L2  | ウクライナ       | Ukraine                  |
| L4  | ベネズエラ       | Venezuela                |
| L6  | ユーゴスラビア   | Yugoslavia               |
| L8  | デンマーク       | Denmark                  |
| M0  | シンガポール     | Singapore                |
| M2  | マカオ           | Macau                    |
| M4  | オーストリア     | Austria                  |
| M6  | ヨルダン         | Jordan                   |
| M8  | カタール         | Qatar                    |
| N0  | 東ドイツ         | East Germany             |
| N2  | バーレーン       | Bahrain                  |
| N4  | カザフスタン     | Kazakhstan               |
| N6  | モーリシャス     | Mauritius                |

---

### 4.2 weekday_cd（曜日コード）

レースが行われる曜日を表すコード。

**使用箇所**: `races.weekday_cd`

| 値  | 内容（日本語） | 内容（英語）     |
| --- | -------------- | ---------------- |
| 0   | 未設定         | Not Set          |
| 1   | 土曜日         | Saturday         |
| 2   | 日曜日         | Sunday           |
| 3   | 祝日           | National Holiday |
| 4   | 月曜日         | Monday           |
| 5   | 火曜日         | Tuesday          |
| 6   | 水曜日         | Wednesday        |
| 7   | 木曜日         | Thursday         |
| 8   | 金曜日         | Friday           |

---

### 4.3 grade_cd（グレードコード）

レースの格付け（グレード）を表すコード。

**使用箇所**: `races.grade_cd`, `races.grade_cd_before`

| 値           | 内容（日本語）        | 内容（英語）                |
| ------------ | --------------------- | --------------------------- |
| A            | G1（平地競走）        | Grade 1 (Flat)              |
| B            | G2（平地競走）        | Grade 2 (Flat)              |
| C            | G3（平地競走）        | Grade 3 (Flat)              |
| D            | グレードのない重賞    | Graded Stakes (Non-Graded)  |
| E            | 重賞以外の特別競走    | Listed (Non-Graded Stakes)  |
| F            | J･G1（障害競走）      | J-G1 (Steeple)              |
| G            | J･G2（障害競走）      | J-G2 (Steeple)              |
| H            | J･G3（障害競走）      | J-G3 (Steeple)              |
| L            | L（リステッド）       | Listed (L)                  |
| （スペース） | 一般競走 または未設定 | Maiden/Allowance or Not Set |

---

### 4.4 track_cd（トラックコード）

コースの種類・向き・周回を表すコード。

**使用箇所**: `races.track_cd`, `races.track_cd_before`, `race_entries.track_cd`, `courses.track_cd`, `course_records.track_cd`

| 値  | 内容（日本語）       | 内容（英語） |
| --- | -------------------- | ------------ |
| 10  | 平地　芝　直線       | Turf Str.    |
| 11  | 平地　芝　左回り     | Turf         |
| 17  | 平地　芝　右回り     | Turf         |
| 23  | 平地　ダート　左回り | Dirt         |
| 24  | 平地　ダート　右回り | Dirt         |
| 29  | 平地　ダート　直線   | Dirt Str.    |

**芝・周回別（12–22）**

| 値  | 内容（日本語）              | 内容（英語） |
| --- | --------------------------- | ------------ |
| 12  | 平地　芝　左回り　外回り    | Turf         |
| 13  | 平地　芝　左回り　内→外回り | Turf         |
| 14  | 平地　芝　左回り　外→内回り | Turf         |
| 15  | 平地　芝　左回り　内２周    | Turf         |
| 16  | 平地　芝　左回り　外２周    | Turf         |
| 18  | 平地　芝　右回り　外回り    | Turf         |
| 19  | 平地　芝　右回り　内→外回り | Turf         |
| 20  | 平地　芝　右回り　外→内回り | Turf         |
| 21  | 平地　芝　右回り　内２周    | Turf         |
| 22  | 平地　芝　右回り　外２周    | Turf         |

**ダート・サンド（25–29）**

| 値  | 内容（日本語）               | 内容（英語） |
| --- | ---------------------------- | ------------ |
| 25  | 平地　ダート　左回り　内回り | Dirt         |
| 26  | 平地　ダート　右回り　外回り | Dirt         |
| 27  | 平地　サンド　左回り         | Sand         |
| 28  | 平地　サンド　右回り         | Sand         |

**障害（51–59）**

| 値  | 内容（日本語）       | 内容（英語） |
| --- | -------------------- | ------------ |
| 51  | 障害　芝　襷         | Turf         |
| 52  | 障害　芝　ダート     | Turf→Dirt    |
| 53  | 障害　芝・左         | Turf         |
| 54  | 障害　芝             | Turf         |
| 55  | 障害　芝　外回り     | Turf         |
| 56  | 障害　芝　外→内回り  | Turf         |
| 57  | 障害　芝　内→外回り  | Turf         |
| 58  | 障害　芝　内２周以上 | Turf         |
| 59  | 障害　芝　外２周以上 | Turf         |

※00 は未設定・未整備時の初期値。

---

### 4.5 track_condition_cd（馬場状態コード）

馬場の状態を表すコード。JV-Data コード表 2010。芝馬場は `track_condition_cd`、ダート馬場は `track_moisture` に同じコード値（0–4）を格納する。

**使用箇所**: `races.track_condition_cd`, `races.track_condition_cd_before`, `races.track_moisture`, `races.track_moisture_before`, `race_entries.track_condition_cd`

| 値  | 内容（日本語）   | 内容（英語・芝） | 内容（英語・ダート） |
| --- | ---------------- | ---------------- | -------------------- |
| 0   | 未設定・未整備時 | Not Set          | Not Set              |
| 1   | 良               | Good to Firm     | Standard             |
| 2   | 稍重             | Good             | Good                 |
| 3   | 重               | Yielding         | Muddy                |
| 4   | 不良             | Soft             | Sloppy               |

---

### 4.6 weather_cd（天候コード）

レース施行時の天候を表すコード。

**使用箇所**: `races.weather_cd`, `races.weather_cd_before`

| 値  | 内容（日本語）   | 内容（英語） |
| --- | ---------------- | ------------ |
| 0   | 未設定・未整備時 | Not Set      |
| 1   | 晴               | Fine         |
| 2   | 曇               | Cloudy       |
| 3   | 雨               | Rainy        |
| 4   | 小雨             | Drizzle      |
| 5   | 雪               | Snow         |
| 6   | 小雪             | Light Snow   |

---

### 4.7 exception_cd（異常区分コード）

出走馬の異常・処分を表すコード。

**使用箇所**: `race_entries.exception_cd`, `race_entries.is_cancelled`（`1`〜`3` で TRUE）

| 値  | 内容（日本語） | 内容（英語）            | 出馬表 UI（既定） | ML 予測対象            |
| --- | -------------- | ----------------------- | ----------------- | ---------------------- |
| 0   | 異常なし       | No Exception            | 表示              | 対象                   |
| 1   | 出走取消       | Scratched               | 非表示            | 対象外                 |
| 2   | 発走除外       | Excluded at Start       | 非表示            | 対象外                 |
| 3   | 競走除外       | Excluded from Race      | 非表示            | 対象外                 |
| 4   | 競走中止       | Did Not Finish          | 表示              | 前走等で対象に含めうる |
| 5   | 失格           | Disqualified            | 表示              | 前走等で対象に含めうる |
| 6   | 落馬再騎乗     | Fell and Remounted      | 表示              | 前走等で対象に含めうる |
| 7   | 降着           | Disqualified and Placed | 表示              | 前走等で対象に含めうる |

速報反映: AV（0B14）→ `apply_av_exception`（[../operations/realtime.md](../operations/realtime.md) §4.3）。出馬表の任意表示: [../admin-ui/README.md](../admin-ui/README.md) §4.2。

---

### 4.8 breed_cd（品種コード）

馬の品種を表すコード。

**使用箇所**: `horses.breed_cd`, `race_entries.breed_cd`

| 値  | 内容（日本語）   | 内容（英語）            |
| --- | ---------------- | ----------------------- |
| 0   | 未設定・未整備時 | Not Set                 |
| 1   | サラブレッド     | Thoroughbred            |
| 2   | サラブレッド系種 | Thoroughbred Type       |
| 3   | 準サラブレッド   | —（廃止、サラ系に統合） |
| 4   | 軽半血種         | Light Half-Blood        |
| 5   | アングロアラブ   | Anglo-Arabian           |
| 6   | アラブ系種       | Arabian Type            |
| 7   | アラブ           | Arabian                 |
| 8   | 中半血種         | Middle Half-Blood       |

---

### 4.9 horse_sex_cd（性別コード）

馬の性別を表すコード。

**使用箇所**: `horses.horse_sex_cd`, `race_entries.horse_sex_cd`, `breeding_horses.sex_cd`

| 値  | 内容（日本語）   | 内容（英語）  |
| --- | ---------------- | ------------- |
| 0   | 未設定・未整備時 | Not Set       |
| 1   | 牡馬             | Colt/Stallion |
| 2   | 牝馬             | Filly/Mare    |
| 3   | セン馬           | Gelding       |

---

### 4.10 region_cd（東西所属コード）

馬・騎手・調教師の所属を表すコード。

**使用箇所**: `horses.region_cd`, `jockeys.region_cd`, `trainers.region_cd`, `race_entries.region_cd`

| 値  | 内容（日本語） | 内容（英語）        |
| --- | -------------- | ------------------- |
| 1   | 関東           | JRA East            |
| 2   | 関西           | JRA West            |
| 3   | 地方招待       | NAR Invitation      |
| 4   | 外国招待       | Overseas Invitation |

---

### 4.11 apprentice_cd（騎手見習コード）

騎手の見習い減量を表すコード。

**使用箇所**: `race_entries.apprentice_cd`, `race_entries.apprentice_cd_before`, `jockeys.apprentice_cd`

| 値  | 内容（日本語） | 内容（英語）    |
| --- | -------------- | --------------- |
| 0   | 下記以外       | Other           |
| 1   | ☆              | ☆ (1Kg減)       |
| 2   | △              | △ (2Kg減)       |
| 3   | ▲              | ▲ (3Kg減)       |
| 4   | ★              | ★ (4Kg減・女性) |
| 9   | ◇              | ◇ (2Kg減・女性) |

---

### 4.12 weight_class_cd（重量種別コード）

重量の決め方を表すコード。

**使用箇所**: `races.weight_class_cd`

| 値  | 内容（日本語）   | 内容（英語）   |
| --- | ---------------- | -------------- |
| 0   | 未設定・未整備時 | Not Set        |
| 1   | ハンデ           | Handicap       |
| 2   | 別定             | Special Weight |
| 3   | 馬齢             | Weight for Age |
| 4   | 定量             | Special Weight |

---

### 4.13 coat_color_cd（毛色コード）

馬の毛色を表すコード。JV-Data コード表 2203。

**使用箇所**: `horses.coat_color_cd`, `race_entries.coat_color_cd`, `breeding_horses.coat_color_cd`

| 値  | 内容（日本語） | 内容（英語）  |
| --- | -------------- | ------------- |
| 01  | 栗毛           | Chestnut      |
| 02  | 栃栗毛         | Dark Chestnut |
| 03  | 鹿毛           | Bay           |
| 04  | 黒鹿毛         | Dark Bay      |
| 05  | 青鹿毛         | Brown         |
| 06  | 青毛           | Black         |
| 07  | 芦毛           | Grey          |
| 08  | 栗粕毛         | —             |
| 09  | 鹿粕毛         | —             |
| 10  | 青粕毛         | —             |
| 11  | 白毛           | White         |

※00 は未設定・未整備時の初期値。

---

### 4.14 horse_symbol_cd（馬記号コード）

馬の産地・購買条件等を表す記号コード。JV-Data コード表 2204。

**使用箇所**: `horses.horse_symbol_cd`, `race_entries.horse_symbol_cd`

| 値  | 内容（日本語）     | 内容（英語） |
| --- | ------------------ | ------------ |
| 00  | 下記以外・未設定時 | Other        |
| 01  | (抽)               | (S)          |
| 02  | [抽]               | —            |
| 03  | (父)               | (D)          |
| 04  | (市)               | (A)          |
| 05  | (地)               | (R)          |
| 06  | (外)               | (F)          |
| 07  | (父)(抽)           | (D)(S)       |
| 08  | (父)(市)           | (D)(A)       |
| 09  | (父)(地)           | (D)(R)       |
| 10  | (市)(地)           | (A)(R)       |
| 11  | (外)(地)           | (F)(R)       |
| 12  | (父)(市)(地)       | (D)(A)(R)    |
| 15  | (招)               | (I)          |
| 16  | (招)(外)           | (I)(F)       |
| 17  | (招)(父)           | (I)(D)       |
| 18  | (招)(市)           | (I)(A)       |
| 19  | (招)(父)(市)       | (I)(D)(A)    |
| 20  | (父)(外)           | (D)(F)       |
| 21  | [地]               | [R]          |
| 22  | [外](地)           | [F](R)       |
| 23  | [父](地)           | [D](R)       |
| 24  | [市](地)           | [A](R)       |
| 25  | (父)[市](地)       | (D)[A](R)    |
| 26  | [外]               | [F]          |
| 27  | [父](外)           | [D](F)       |
| 31  | (持)               | —            |
| 40  | (父)(外)(地)       | (D)(F)(R)    |
| 41  | (父)[外](地)       | (D)[F](R)    |

---

### 4.15 race_type_cd（競走種別コード）

レースの種別（馬齢・障害等）を表すコード。JV-Data コード表 2005。

**使用箇所**: `races.race_type_cd`

| 値  | 内容（日本語）            | 内容（英語）                     |
| --- | ------------------------- | -------------------------------- |
| 00  | 未設定・未整備時          | Not Set                          |
| 11  | サラブレッド系2歳         | Two-Year-Olds                    |
| 12  | サラブレッド系3歳         | Three-Year-Olds                  |
| 13  | サラブレッド系3歳以上     | Three-Year-Olds & Up             |
| 14  | サラブレッド系4歳以上     | Four-Year-Olds & Up              |
| 18  | サラブレッド系障害3歳以上 | Steeple 3yo & Up                 |
| 19  | サラブレッド系障害4歳以上 | Steeple 4yo & Up                 |
| 21  | アラブ系2歳               | Two-Year-Olds Anglo-Arabs        |
| 22  | アラブ系3歳               | Three-Year-Olds Anglo-Arabs      |
| 23  | アラブ系3歳以上           | Three-Year-Olds & Up Anglo-Arabs |
| 24  | アラブ系4歳以上           | Four-Year-Olds & Up Anglo-Arabs  |

---

### 4.16 qualification_cd（競走記号コード）

レースの競走記号（指定・牝・混合等）を表すコード。3バイト。JV-Data コード表 2006。第1バイト：産地・購買条件等、第2バイト：性別制限、第3バイト：交流競走関係等。

**使用箇所**: `races.qualification_cd`

**基本・性別制限系**

| 値  | 内容（日本語）    | 内容（英語） |
| --- | ----------------- | ------------ |
| 000 | 記号なし・未設定  | Not Set      |
| 001 | (指定)            | DSN          |
| 002 | 見習騎手/若手騎手 | —            |
| 003 | [指定]            | DES          |
| 004 | (特指)            | SD           |
| 020 | 牝                | F&M          |
| 021 | 牝 (指定)         | F&M DSN      |
| 023 | 牝 [指定]         | F&M DES      |
| 024 | 牝 (特指)         | F&M SD       |
| 030 | 牡・セン          | C･G          |
| 031 | 牡・セン (指定)   | C･G DSN      |
| 033 | 牡・セン [指定]   | C･G DES      |
| 034 | 牡・セン (特指)   | C･G SD       |
| 040 | 牡・牝            | C･F          |
| 041 | 牡・牝 (指定)     | C･F DSN      |
| 043 | 牡・牝 [指定]     | C･F DES      |
| 044 | 牡・牝 (特指)     | C･F SD       |

**混合（A 系）**

| 値  | 内容（日本語）  | 内容（英語） |
| --- | --------------- | ------------ |
| A00 | (混合)          | MIX          |
| A01 | (混合)(指定)    | MIX DSN      |
| A02 | (混合) 若手騎手 | MIX          |
| A03 | [混合](指定)    | MIX DES      |
| A04 | (混合)(特指)    | MIX SD       |
| A10 | (混合) 牡       | MIX C        |
| A20 | (混合) 牝       | MIX F&M      |
| A30 | (混合) 牡・セン | MIX C･G      |
| A40 | (混合) 牡・牝   | MIX C･F      |

**父・市・抽等（B–L 系）**

| 値  | 内容（日本語）      | 内容（英語） |
| --- | ------------------- | ------------ |
| B00 | (父)                | (D)          |
| B01 | (父)(指定)          | (D) DSN      |
| B03 | [父](指定)          | (D) DES      |
| B04 | (父)(特指)          | (D) SD       |
| C00 | (市)                | (A)          |
| D00 | (抽)                | (S)          |
| E00 | [抽]                | —            |
| F00 | (市)(抽)            | (A)(S)       |
| G00 | (抽) 関西配布馬     | —            |
| H00 | (抽) 関東配布馬     | —            |
| I00 | [抽] 関西配布馬     | —            |
| J00 | [抽] 関東配布馬     | —            |
| K00 | (市)(抽) 関西配布馬 | —            |
| L00 | (市)(抽) 関東配布馬 | —            |

**九州産馬・国際（M–N 系）**

| 値  | 内容（日本語）  | 内容（英語） |
| --- | --------------- | ------------ |
| M00 | 九州産馬        | —            |
| M01 | 九州産馬 (指定) | DSN          |
| M03 | 九州産馬 [指定] | DES          |
| M04 | 九州産馬 (特指) | SD           |
| N00 | (国際)          | INT          |
| N01 | (国際)(指定)    | INT DSN      |
| N03 | [国際](指定)    | INT DES      |
| N04 | (国際)(特指)    | INT SD       |
| N20 | (国際) 牝       | INT F&M      |
| N30 | (国際) 牡・セン | INT C･G      |
| N40 | (国際) 牡・牝   | INT C･F      |

上記以外にも多数の組み合わせ（A11, A13, A14, A21, B01, N21 等）が存在する。

---

### 4.17 eligibility_cd（競走条件コード）

レースの競走条件（収得賞金・勝数クラス・新馬・未出走・未勝利・オープン等）を表すコード。3バイト。JV-Data コード表 2007。

**使用箇所**: `races.eligibility_codes`（JSONB、5要素）

| 値  | 内容（日本語）               | 内容（英語）                   |
| --- | ---------------------------- | ------------------------------ |
| 000 | 未設定・未整備時             | Not Set                        |
| 001 | １００万円以下               | 1,000,000 & Less               |
| 002 | ２００万円以下               | 2,000,000 & Less               |
| 003 | ３００万円以下               | 3,000,000 & Less               |
| 005 | ５００万円以下　１勝クラス   | 5,000,000 & Less 1 Win Class   |
| 010 | １０００万円以下　２勝クラス | 10,000,000 & Less 2 Wins Class |
| 016 | １６００万円以下　３勝クラス | 16,000,000 & Less 3 Wins Class |
| 099 | ９９００万円以下             | 99,000,000 & Less              |
| 100 | １億円以下                   | 100,000,000 & Less             |
| 701 | 新馬                         | Newcomer                       |
| 702 | 未出走                       | Unraced                        |
| 703 | 未勝利                       | Maiden                         |
| 999 | オープン                     | Open                           |

※004–098 等の中間値は JV-Data コード表 2007 に定義される。

---

### 4.18 course_type_cd（コース区分コード）

コースの区分を表すコード。値は "A "～"E "（2文字、末尾スペース含む）で、A→E になるほどコース幅が狭くなる傾向がある。JV-Data に独立したコード表はなく、構造体で定義される。

**使用箇所**: `races.course_type_cd`, `races.course_type_cd_before`

---

### 4.19 post_margin_cd（着差コード）

確定着順に付随する着差を表すコード。3バイト。JV-Data コード表 2102。事後情報のため `post_` プレフィックス付きカラムで使用する。

**使用箇所**: `race_entries.post_margin_cd`, `race_entries.post_margin_plus_cd`, `race_entries.post_margin_plus_plus_cd`

**馬身・分数**

| 値     | 内容（日本語）   | 内容（英語） |
| ------ | ---------------- | ------------ |
| \_\_\_ | 未設定・未整備時 | Not Set      |
| \_12   | 1/2馬身          | 1/2          |
| \_34   | 3/4馬身          | 3/4          |
| \_14   | 1/4馬身          | 1/4          |
| 1\_\_  | １馬身           | 1 length     |
| 112    | １1/2馬身        | 1 1/2        |
| 114    | １1/4馬身        | 1 1/4        |
| 134    | １3/4馬身        | 1 3/4        |
| 2\_\_  | ２馬身           | 2 lengths    |
| 212    | ２1/2馬身        | 2 1/2        |
| 214    | ２1/4馬身        | 2 1/4        |
| 3\_\_  | ３馬身           | 3 lengths    |
| 312    | ３1/2馬身        | 3 1/2        |
| 4\_\_  | ４馬身           | 4 lengths    |
| 5\_\_  | ５馬身           | 5 lengths    |
| 6\_\_  | ６馬身           | 6 lengths    |
| 7\_\_  | ７馬身           | 7 lengths    |
| 734    | ７3/4馬身        | 7 3/4        |
| 8\_\_  | ８馬身           | 8 lengths    |
| 9\_\_  | ９馬身           | 9 lengths    |
| Z\_\_  | １０馬身         | 10 lengths   |

**短い着差・特殊**

| 値    | 内容（日本語） | 内容（英語）   |
| ----- | -------------- | -------------- |
| A\_\_ | アタマ         | Head (HD)      |
| K\_\_ | クビ           | Neck (NK)      |
| H\_\_ | ハナ           | Nose (NS)      |
| D\_\_ | 同着           | Dead Heat (DH) |
| T\_\_ | 大差           | Distance (DS)  |

---

### 4.20 license_cd（騎乗資格コード）

騎手の騎乗資格を表すコード。JV-Data コード表 2302。

**使用箇所**: `jockeys.license_cd`

| 値  | 内容（日本語） | 内容（英語）   |
| --- | -------------- | -------------- |
| 0   | 資格なし       | None           |
| 1   | 平・障         | Flat & Steeple |
| 2   | 平地           | Flat           |
| 3   | 障害           | Steeple        |

---

### 4.21 gender_cd（性別区分コード）

騎手・調教師の性別を表すコード。

**使用箇所**: `jockeys.gender_cd`, `trainers.gender_cd`

| 値  | 内容（日本語） | 内容（英語） |
| --- | -------------- | ------------ |
| 0   | 未設定         | Not Set      |
| 1   | 男性           | Male         |
| 2   | 女性           | Female       |

---

### 4.22 region_cd（東西所属コード・騎手・調教師）

騎手・調教師の東西所属を表すコード。4.10 と同一コード体系。

**使用箇所**: `horses.region_cd`, `jockeys.region_cd`, `trainers.region_cd`, `race_entries.region_cd`

| 値  | 内容（日本語） | 内容（英語）        |
| --- | -------------- | ------------------- |
| 0   | 下記以外       | Other               |
| 1   | 関東（美浦）   | JRA East            |
| 2   | 関西（栗東）   | JRA West            |
| 3   | 地方招待       | NAR Invitation      |
| 4   | 外国招待       | Overseas Invitation |

---

### 4.23 deletion_type（抹消区分コード）

騎手・調教師の免許抹消区分を表すコード。

**使用箇所**: `jockeys.deletion_type`, `trainers.deletion_type`

| 値  | 内容（日本語） | 内容（英語） |
| --- | -------------- | ------------ |
| 0   | 現役           | Active       |
| 1   | 抹消           | Deleted      |

---

### 4.24 post_dead_heat_type（同着区分）

確定着順に同着馬が含まれるかを表すコード。事後情報。

**使用箇所**: `race_entries.post_dead_heat_type`

| 値  | 内容（日本語） | 内容（英語） |
| --- | -------------- | ------------ |
| 0   | 同着馬なし     | No Dead Heat |
| 1   | 同着馬あり     | Dead Heat    |

---

### 4.25 post_record_update_type（レコード更新区分）

レースまたは出走馬のレコード更新種別を表すコード。事後情報。

**使用箇所**: `races.post_record_update_type`, `race_entries.post_record_update_type`

| 値  | 内容（日本語） | 内容（英語）  |
| --- | -------------- | ------------- |
| 0   | 初期値         | Initial       |
| 1   | 基準タイム     | Standard Time |
| 2   | コースレコード | Course Record |

---

### 4.26 post_record_type（レコード区分）

レース結果のレコード種別を表すコード。事後情報。

**使用箇所**: `races.post_record_type`, `course_records.record_category`

| 値  | 内容（日本語） | 内容（英語）      |
| --- | -------------- | ----------------- |
| 0   | 初期値・未設定 | Initial / Not Set |
| 1   | 基準タイム     | Standard Time     |
| 2   | コースレコード | Course Record     |

---

### 4.27 training_center_type（トレセン区分）

調教記録のトレーニングセンターを表すコード。

**使用箇所**: `training_records.training_center_type`

| 値  | 内容（日本語） | 内容（英語） |
| --- | -------------- | ------------ |
| 0   | 美浦           | Miho         |
| 1   | 栗東           | Ritto        |

**備考**: JV-Data フォーマット仕様（HC/WC レコード）のトレセン区分に準拠。

---

### 4.28 running_style_type（脚質判定コード）

今回レースの脚質判定を表すコード。事後情報として確定後に設定される。

**使用箇所**: `race_entries.running_style_type`

| 値  | 内容（日本語）   | 内容（英語） |
| --- | ---------------- | ------------ |
| 0   | 初期値（未判定） | Not Set      |
| 1   | 逃げ             | Front Runner |
| 2   | 先行             | Stalker      |
| 3   | 差し             | Closer       |
| 4   | 追込             | Finisher     |

---

### 4.29 blinker（ブリンカー使用区分）

出走馬のブリンカー（遮眼革）使用を表すコード。

**使用箇所**: `race_entries.blinker`

| 値  | 内容（日本語） | 内容（英語） |
| --- | -------------- | ------------ |
| 0   | 未使用         | Not Used     |
| 1   | 使用           | Used         |

---

## 5. code_masters との対応

- **コード値の正本**: 本ドキュメント §4 がコード値と意味の正本である
- **code_masters の投入**: §4 の一覧を元に INSERT 文を生成する
- **JV コード表番号**: 2001（競馬場）, 2002（曜日）, 2003（グレード）, 2005（競走種別）, 2006（競走記号）, 2007（競走条件）, 2008（重量種別）, 2009（トラック）, 2010（馬場状態）, 2011（天候）, 2101（異常区分）, 2102（着差）, 2201（品種）, 2202（性別）, 2203（毛色）, 2204（馬記号）, 2301（東西所属）, 2302（騎乗資格）, 2303（騎手見習）

`course_type_cd`、`training_center_type`、`running_style_type`、`blinker` は独立した JV コード表がなく、構造体（SE/HC/WC 等）で定義される。

---

## 6. 他ドキュメントからの参照

各テーブル定義でコード列の説明を書く場合は、本ドキュメントへ誘導すること。

- 例: 「`course_cd`: 競馬場コード。値の一覧は [codes.md](codes.md) を参照。」
- 例: 「`grade_cd`: グレードコード。詳細は [codes.md](codes.md) を参照。」

---

## 7. 更新ルール

- **新規コード列の追加**: 本ドキュメント §4 に `code_type` のサブセクションを追加する
- **新規コード値の出現**: JV-Data で新たな値が出現した場合は §4 の該当テーブルに追記し、`code_masters` のシードを同期する
- **使用箇所の変更**: テーブル・カラムの追加・削除時に §4 の「使用箇所」を更新する

---

## 関連ドキュメント

- マスタテーブル定義: [../database/tables-master.md](../database/tables-master.md)
- JV-Data コード表: `references/csv/JVData_Specifications_code.csv`
- 用語集: [glossary.md](glossary.md)
