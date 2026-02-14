-- code_masters 初期データ
-- 正本: docs/database/90-code-reference.md
-- 設計: docs/database/10-tables-master.md §8
-- 投入: init.sql 実行後に psql -f schemas/seeds/code_masters.sql で実行可能（ON CONFLICT で冪等）

-- グレードコード（JV 2003）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('grade_cd', 'A', 'G1（平地競走）', 'Grade 1 (Flat)', 1),
('grade_cd', 'B', 'G2（平地競走）', 'Grade 2 (Flat)', 2),
('grade_cd', 'C', 'G3（平地競走）', 'Grade 3 (Flat)', 3),
('grade_cd', 'D', 'グレードのない重賞', 'Graded Stakes (Non-Graded)', 4),
('grade_cd', 'E', '重賞以外の特別競走', 'Listed (Non-Graded Stakes)', 5),
('grade_cd', 'F', 'J･G1（障害競走）', 'J-G1 (Steeple)', 6),
('grade_cd', 'G', 'J･G2（障害競走）', 'J-G2 (Steeple)', 7),
('grade_cd', 'H', 'J･G3（障害競走）', 'J-G3 (Steeple)', 8),
('grade_cd', 'L', 'L（リステッド）', 'Listed (L)', 9),
('grade_cd', ' ', '一般競走 または未設定', 'Maiden/Allowance or Not Set', 99)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 天候コード（JV 2011）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weather_cd', '0', '未設定・未整備時の初期値', 'Not Set', 99),
('weather_cd', '1', '晴', 'Fine', 1),
('weather_cd', '2', '曇', 'Cloudy', 2),
('weather_cd', '3', '雨', 'Rainy', 3),
('weather_cd', '4', '小雨', 'Drizzle', 4),
('weather_cd', '5', '雪', 'Snow', 5),
('weather_cd', '6', '小雪', 'Light Snow', 6)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 馬場状態コード（JV 2010）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('track_condition_cd', '0', '未設定・未整備時の初期値', 'Not Set', 99),
('track_condition_cd', '1', '良', 'Good to Firm', 1),
('track_condition_cd', '2', '稍重', 'Good', 2),
('track_condition_cd', '3', '重', 'Yielding', 3),
('track_condition_cd', '4', '不良', 'Soft', 4)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- ダート馬場状態コード（JV 2010 — track_moisture）
-- 芝馬場状態（track_condition_cd）と同じコード値（0–4）だが英語名はダート用の呼称を使用
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('track_moisture', '0', '未設定・未整備時の初期値', 'Not Set', 99),
('track_moisture', '1', '良', 'Standard', 1),
('track_moisture', '2', '稍重', 'Good', 2),
('track_moisture', '3', '重', 'Muddy', 3),
('track_moisture', '4', '不良', 'Sloppy', 4)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 異常区分コード（JV 2101）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('exception_cd', '0', '異常なし', 'No Exception', 1),
('exception_cd', '1', '出走取消', 'Scratched', 2),
('exception_cd', '2', '発走除外', 'Excluded at Start', 3),
('exception_cd', '3', '競走除外', 'Excluded from Race', 4),
('exception_cd', '4', '競走中止', 'Did Not Finish', 5),
('exception_cd', '5', '失格', 'Disqualified', 6),
('exception_cd', '6', '落馬再騎乗', 'Fell and Remounted', 7),
('exception_cd', '7', '降着', 'Disqualified and Placed', 8)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 重量種別コード（JV 2008）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weight_class_cd', '0', '未設定・未整備時の初期値', 'Not Set', 99),
('weight_class_cd', '1', 'ハンデ', 'Handicap', 1),
('weight_class_cd', '2', '別定', 'Special Weight', 2),
('weight_class_cd', '3', '馬齢', 'Weight for Age', 3),
('weight_class_cd', '4', '定量', 'Special Weight', 4)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 脚質コード（running_style_type）（4.28）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('running_style_type', '0', '初期値（未判定）', 'Not Set', 99),
('running_style_type', '1', '逃げ', 'Front Runner', 1),
('running_style_type', '2', '先行', 'Stalker', 2),
('running_style_type', '3', '差し', 'Closer', 3),
('running_style_type', '4', '追込', 'Finisher', 4)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 競馬場コード・中央（JV 2001）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('course_cd', '00', '未設定・未整備時の初期値', 'Not Set', 0),
('course_cd', '01', '札幌競馬場', 'SAPPORO', 1),
('course_cd', '02', '函館競馬場', 'HAKODATE', 2),
('course_cd', '03', '福島競馬場', 'FUKUSHIMA', 3),
('course_cd', '04', '新潟競馬場', 'NIIGATA', 4),
('course_cd', '05', '東京競馬場', 'TOKYO', 5),
('course_cd', '06', '中山競馬場', 'NAKAYAMA', 6),
('course_cd', '07', '中京競馬場', 'CHUKYO', 7),
('course_cd', '08', '京都競馬場', 'KYOTO', 8),
('course_cd', '09', '阪神競馬場', 'HANSHIN', 9),
('course_cd', '10', '小倉競馬場', 'KOKURA', 10),
('course_cd', '30', '門別競馬場', 'MONBETSU', 30),
('course_cd', '31', '北見競馬場', 'KITAMI', 31),
('course_cd', '32', '岩見沢競馬場', 'IWAMIZAWA', 32),
('course_cd', '33', '帯広競馬場', 'OBIHIRO', 33),
('course_cd', '34', '旭川競馬場', 'ASAHIKAWA', 34),
('course_cd', '35', '盛岡競馬場', 'MORIOKA', 35),
('course_cd', '36', '水沢競馬場', 'MIZUSAWA', 36),
('course_cd', '37', '上山競馬場', 'KAMINOYAMA', 37),
('course_cd', '38', '三条競馬場', 'SANJYO', 38),
('course_cd', '39', '足利競馬場', 'ASHIKAGA', 39),
('course_cd', '40', '宇都宮競馬場', 'UTSUNOMIYA', 40),
('course_cd', '41', '高崎競馬場', 'TAKASAKI', 41),
('course_cd', '42', '浦和競馬場', 'URAWA', 42),
('course_cd', '43', '船橋競馬場', 'FUNABASHI', 43),
('course_cd', '44', '大井競馬場', 'OHI', 44),
('course_cd', '45', '川崎競馬場', 'KAWASAKI', 45),
('course_cd', '46', '金沢競馬場', 'KANAZAWA', 46),
('course_cd', '47', '笠松競馬場', 'KASAMATSU', 47),
('course_cd', '48', '名古屋競馬場', 'NAGOYA', 48),
('course_cd', '49', '紀三井寺競馬場', 'KIMIIDERA', 49),
('course_cd', '50', '園田競馬場', 'SONODA', 50),
('course_cd', '51', '姫路競馬場', 'HIMEJI', 51),
('course_cd', '52', '益田競馬場', 'MASUDA', 52),
('course_cd', '53', '福山競馬場', 'FUKUYAMA', 53),
('course_cd', '54', '高知競馬場', 'KOCHI', 54),
('course_cd', '55', '佐賀競馬場', 'SAGA', 55),
('course_cd', '56', '荒尾競馬場', 'ARAO', 56),
('course_cd', '57', '中津競馬場', 'NAKATSU', 57),
('course_cd', '58', '札幌競馬場（地方競馬）', 'SAPPORO(NAR)', 58),
('course_cd', '59', '函館競馬場（地方競馬）', 'HAKODATE(NAR)', 59),
('course_cd', '60', '新潟競馬場（地方競馬）', 'NIIGATA(NAR)', 60),
('course_cd', '61', '中京競馬場（地方競馬）', 'CHUKYO(NAR)', 61),
('course_cd', 'A0', 'その他の外国', 'Other', 160),
('course_cd', 'A2', '日本', 'Japan / JPN', 162),
('course_cd', 'A4', 'アメリカ', 'United States of America / USA', 164),
('course_cd', 'A6', 'イギリス', 'Great Britain / GB', 166),
('course_cd', 'A8', 'フランス', 'France / FR', 168),
('course_cd', 'B0', 'インド', 'India / IND', 170),
('course_cd', 'B2', 'アイルランド', 'Ireland / IRE', 172),
('course_cd', 'B4', 'ニュージーランド', 'New Zealand / NZ', 174),
('course_cd', 'B6', 'オーストラリア', 'Australia / AUS', 176),
('course_cd', 'B8', 'カナダ', 'Canada / CAN', 178),
('course_cd', 'C0', 'イタリア', 'Italy / ITY', 180),
('course_cd', 'C2', 'ドイツ', 'Germany / GER', 182),
('course_cd', 'C5', 'オマーン', 'Oman / OMN', 185),
('course_cd', 'C6', 'イラク', 'Iraq / IRQ', 186),
('course_cd', 'C7', 'アラブ首長国連邦', 'United Arab Emirates / UAE', 187),
('course_cd', 'C8', 'シリア', 'Syrian / SYR', 188),
('course_cd', 'D0', 'スウェーデン', 'Sweden / SWE', 190),
('course_cd', 'D2', 'ハンガリー', 'Hungary / HUN', 192),
('course_cd', 'D4', 'ポルトガル', 'Portugal / POR', 194),
('course_cd', 'D6', 'ロシア', 'Russia / RUS', 196),
('course_cd', 'D8', 'ウルグアイ', 'Uruguay / URU', 198),
('course_cd', 'E0', 'ペルー', 'Peru / PER', 200),
('course_cd', 'E2', 'アルゼンチン', 'Argentina / ARG', 202),
('course_cd', 'E4', 'ブラジル', 'Brazil / BRZ', 204),
('course_cd', 'E6', 'ベルギー', 'Belgium / BEL', 206),
('course_cd', 'E8', 'トルコ', 'Turkey / TUR', 208),
('course_cd', 'F0', '韓国', 'Korea / KOR', 210),
('course_cd', 'F1', '中国', 'China / CHN', 211),
('course_cd', 'F2', 'チリ', 'Chile / CHI', 212),
('course_cd', 'F8', 'パナマ', 'Panama / PAN', 218),
('course_cd', 'G0', '香港', 'Hong Kong / HK', 220),
('course_cd', 'G2', 'スペイン', 'Spain / SPA', 222),
('course_cd', 'H0', '西ドイツ', 'West Germany / GER', 230),
('course_cd', 'H2', '南アフリカ', 'South Africa / SAF', 232),
('course_cd', 'H4', 'スイス', 'Switzerland / SWI', 234),
('course_cd', 'H6', 'モナコ', 'Monaco / MCO', 236),
('course_cd', 'H8', 'フィリピン', 'Philippines / PHI', 238),
('course_cd', 'I0', 'プエルトリコ', 'Puerto Rico / PUE', 240),
('course_cd', 'I2', 'コロンビア', 'Colombia / COL', 242),
('course_cd', 'I4', 'チェコスロバキア', 'Czechoslovakia / CZE', 244),
('course_cd', 'I6', 'チェコ', 'Czech Republic / CZE', 246),
('course_cd', 'I8', 'スロバキア', 'Slovakia / SLO', 248),
('course_cd', 'J0', 'エクアドル', 'Ecuador / ECU', 250),
('course_cd', 'J2', 'ギリシャ', 'Greece / GR', 252),
('course_cd', 'J4', 'マレーシア', 'Malaysia / MAL', 254),
('course_cd', 'J6', 'メキシコ', 'Mexico / MEX', 256),
('course_cd', 'J8', 'モロッコ', 'Morocco / MOR', 258),
('course_cd', 'K0', 'パキスタン', 'Pakistan / PAK', 260),
('course_cd', 'K2', 'ポーランド', 'Poland / POL', 262),
('course_cd', 'K4', 'パラグアイ', 'Paraguay / PRY', 264),
('course_cd', 'K6', 'サウジアラビア', 'Saudi Arabia / SDA', 266),
('course_cd', 'K8', 'キプロス', 'Cyprus / CYP', 268),
('course_cd', 'L0', 'タイ', 'Thailand / THA', 270),
('course_cd', 'L2', 'ウクライナ', 'Ukraine / UKR', 272),
('course_cd', 'L4', 'ベネズエラ', 'Venezuela / VEN', 274),
('course_cd', 'L6', 'ユーゴスラビア', 'Yugoslavia / YUG', 276),
('course_cd', 'L8', 'デンマーク', 'Denmark / DEN', 278),
('course_cd', 'M0', 'シンガポール', 'Singapore / SIN', 280),
('course_cd', 'M2', 'マカオ', 'Macau / MAC', 282),
('course_cd', 'M4', 'オーストリア', 'Austria / AUT', 284),
('course_cd', 'M6', 'ヨルダン', 'Jordan / JOR', 286),
('course_cd', 'M8', 'カタール', 'Qatar / QAT', 288),
('course_cd', 'N0', '東ドイツ', 'East Germany / GER', 290),
('course_cd', 'N2', 'バーレーン', 'Bahrain / BHR', 292),
('course_cd', 'N4', 'カザフスタン', 'Kazakhstan / KAZ', 294),
('course_cd', 'N6', 'モーリシャス', 'Mauritius / MUS', 296)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 曜日コード（JV 2002）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('weekday_cd', '0', '未設定・未整備時の初期値', 'Not Set', 99),
('weekday_cd', '1', '土曜日', 'Saturday', 1),
('weekday_cd', '2', '日曜日', 'Sunday', 2),
('weekday_cd', '3', '祝日', 'National Holiday', 3),
('weekday_cd', '4', '月曜日', 'Monday', 4),
('weekday_cd', '5', '火曜日', 'Tuesday', 5),
('weekday_cd', '6', '水曜日', 'Wednesday', 6),
('weekday_cd', '7', '木曜日', 'Thursday', 7),
('weekday_cd', '8', '金曜日', 'Friday', 8)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- トラックコード（JV 2009）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('track_cd', '00', '未設定・未整備時の初期値', 'Not Set', 0),
('track_cd', '10', '平地　芝　直線', 'Turf Str.', 1),
('track_cd', '11', '平地　芝　左回り', 'Turf', 2),
('track_cd', '12', '平地　芝　左回り　外回り', 'Turf', 3),
('track_cd', '13', '平地　芝　左回り　内－外回り', 'Turf', 4),
('track_cd', '14', '平地　芝　左回り　外－内回り', 'Turf', 5),
('track_cd', '15', '平地　芝　左回り　内２周', 'Turf', 6),
('track_cd', '16', '平地　芝　左回り　外２周', 'Turf', 7),
('track_cd', '17', '平地　芝　右回り', 'Turf', 8),
('track_cd', '18', '平地　芝　右回り　外回り', 'Turf', 9),
('track_cd', '19', '平地　芝　右回り　内－外回り', 'Turf', 10),
('track_cd', '20', '平地　芝　右回り　外－内回り', 'Turf', 11),
('track_cd', '21', '平地　芝　右回り　内２周', 'Turf', 12),
('track_cd', '22', '平地　芝　右回り　外２周', 'Turf', 13),
('track_cd', '23', '平地　ダート　左回り', 'Dirt', 20),
('track_cd', '24', '平地　ダート　右回り', 'Dirt', 21),
('track_cd', '25', '平地　ダート　左回り　内回り', 'Dirt', 22),
('track_cd', '26', '平地　ダート　右回り　外回り', 'Dirt', 23),
('track_cd', '27', '平地　サンド　左回り', 'Sand', 24),
('track_cd', '28', '平地　サンド　右回り', 'Sand', 25),
('track_cd', '29', '平地　ダート　直線', 'Dirt Str.', 26),
('track_cd', '51', '障害　芝　襷', 'Turf', 51),
('track_cd', '52', '障害　芝　ダート', 'Turf→Dirt', 52),
('track_cd', '53', '障害　芝・左', 'Turf', 53),
('track_cd', '54', '障害　芝', 'Turf', 54),
('track_cd', '55', '障害　芝　外回り', 'Turf', 55),
('track_cd', '56', '障害　芝　外－内回り', 'Turf', 56),
('track_cd', '57', '障害　芝　内－外回り', 'Turf', 57),
('track_cd', '58', '障害　芝　内２周以上', 'Turf', 58),
('track_cd', '59', '障害　芝　外２周以上', 'Turf', 59)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 競走記号コード（JV 2006）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('qualification_cd', '000', '記号なし または未設定', 'No Mark', 1),
('qualification_cd', '001', '(指定)', 'DSN', 2),
('qualification_cd', '002', '見習騎手／若手騎手', '', 3),
('qualification_cd', '003', '[指定]', 'DES', 4),
('qualification_cd', '004', '(特指)', 'SD', 5),
('qualification_cd', '020', '牝', 'F&M', 20),
('qualification_cd', '021', '牝 (指定)', 'F&M DSN', 21),
('qualification_cd', '023', '牝 [指定]', 'F&M DES', 23),
('qualification_cd', '024', '牝 (特指)', 'F&M SD', 24),
('qualification_cd', '030', '牡・セン', 'C･G', 30),
('qualification_cd', '031', '牡・セン (指定)', 'C･G DSN', 31),
('qualification_cd', '033', '牡・セン [指定]', 'C･G DES', 33),
('qualification_cd', '034', '牡・セン (特指)', 'C･G SD', 34),
('qualification_cd', '040', '牡・牝', 'C･F', 40),
('qualification_cd', '041', '牡・牝 (指定)', 'C･F DSN', 41),
('qualification_cd', '043', '牡・牝 [指定]', 'C･F DES', 43),
('qualification_cd', '044', '牡・牝 (特指)', 'C･F SD', 44),
('qualification_cd', 'A00', '(混合)', 'MIX', 100),
('qualification_cd', 'A01', '(混合)(指定)', 'MIX DSN', 101),
('qualification_cd', 'A02', '(混合) 見習騎手／若手騎手', 'MIX', 102),
('qualification_cd', 'A03', '[混合](指定)', 'MIX DES', 103),
('qualification_cd', 'A04', '(混合)(特指)', 'MIX SD', 104),
('qualification_cd', 'A10', '(混合) 牡', 'MIX C', 110),
('qualification_cd', 'A11', '(混合) 牡 (指定)', 'MIX C', 111),
('qualification_cd', 'A13', '(混合) 牡 [指定]', 'MIX C DES', 113),
('qualification_cd', 'A14', '(混合) 牡 (特指)', 'MIX C SD', 114),
('qualification_cd', 'A20', '(混合) 牝', 'MIX F&M', 120),
('qualification_cd', 'A21', '(混合) 牝 (指定)', 'MIX F&M DSN', 121),
('qualification_cd', 'A23', '(混合) 牝 [指定]', 'MIX F&M DES', 123),
('qualification_cd', 'A24', '(混合) 牝 (特指)', 'MIX F&M SD', 124),
('qualification_cd', 'A30', '(混合) 牡・セン', 'MIX C･G', 130),
('qualification_cd', 'A31', '(混合) 牡・セン (指定)', 'MIX C･G DSN', 131),
('qualification_cd', 'A33', '(混合) 牡・セン [指定]', 'MIX C･G DES', 133),
('qualification_cd', 'A34', '(混合) 牡・セン (特指)', 'MIX C･G SD', 134),
('qualification_cd', 'A40', '(混合) 牡・牝', 'MIX C･F', 140),
('qualification_cd', 'A41', '(混合) 牡・牝 (指定)', 'MIX C･F DSN', 141),
('qualification_cd', 'B00', '(父)', '(D)', 200),
('qualification_cd', 'B01', '(父)(指定)', '(D) DSN', 201),
('qualification_cd', 'B03', '[父](指定)', '(D) DES', 203),
('qualification_cd', 'B04', '(父)(特指)', '(D) SD', 204),
('qualification_cd', 'C00', '(市)', '(A)', 300),
('qualification_cd', 'C01', '(市)(指定)', '(A) DSN', 301),
('qualification_cd', 'C03', '[市](指定)', '(A) DES', 303),
('qualification_cd', 'C04', '(市)(特指)', '(A) SD', 304),
('qualification_cd', 'D00', '(抽)', '(S)', 400),
('qualification_cd', 'D01', '(抽)(指定)', '(S) DSN', 401),
('qualification_cd', 'D03', '[抽](指定)', '(S) DES', 403),
('qualification_cd', 'E00', '[抽]', '', 500),
('qualification_cd', 'E01', '[抽](指定)', 'DSN', 501),
('qualification_cd', 'E03', '[抽][指定]', 'DES', 503),
('qualification_cd', 'F00', '(市)(抽)', '(A)(S)', 600),
('qualification_cd', 'F01', '(市)(抽)(指定)', '(A)(S) DSN', 601),
('qualification_cd', 'F03', '(市)[抽](指定)', '(A)(S) DES', 603),
('qualification_cd', 'F04', '(市)(抽)(特指)', '(A)(S) SD', 604),
('qualification_cd', 'G00', '(抽) 関西配布馬', '', 700),
('qualification_cd', 'G01', '(抽) 関西配布馬 (指定)', 'DSN', 701),
('qualification_cd', 'G03', '(抽) 関西配布馬 [指定]', 'DES', 703),
('qualification_cd', 'H00', '(抽) 関東配布馬', '', 710),
('qualification_cd', 'H01', '(抽) 関東配布馬 (指定)', 'DSN', 711),
('qualification_cd', 'I00', '[抽] 関西配布馬', '', 800),
('qualification_cd', 'I01', '[抽] 関西配布馬 (指定)', 'DSN', 801),
('qualification_cd', 'I03', '[抽] 関西配布馬 [指定]', 'DES', 803),
('qualification_cd', 'J00', '[抽] 関東配布馬', '', 810),
('qualification_cd', 'J01', '[抽] 関東配布馬 (指定)', 'DSN', 811),
('qualification_cd', 'K00', '(市)(抽) 関西配布馬', '', 900),
('qualification_cd', 'K01', '(市)(抽) 関西配布馬 (指定)', 'DSN', 901),
('qualification_cd', 'K03', '(市)(抽) 関西配布馬 [指定]', 'DES', 903),
('qualification_cd', 'L00', '(市)(抽) 関東配布馬', '', 910),
('qualification_cd', 'L01', '(市)(抽) 関東配布馬 (指定)', 'DSN', 911),
('qualification_cd', 'L03', '(市)(抽) 関東配布馬 [指定]', 'DES', 913),
('qualification_cd', 'M00', '九州産馬', '', 1000),
('qualification_cd', 'M01', '九州産馬 (指定)', 'DSN', 1001),
('qualification_cd', 'M03', '九州産馬 [指定]', 'DES', 1003),
('qualification_cd', 'M04', '九州産馬 (特指)', 'SD', 1004),
('qualification_cd', 'N00', '(国際)', 'INT', 1100),
('qualification_cd', 'N01', '(国際)(指定)', 'INT DSN', 1101),
('qualification_cd', 'N03', '[国際](指定)', 'INT DES', 1103),
('qualification_cd', 'N04', '(国際)(特指)', 'INT SD', 1104),
('qualification_cd', 'N20', '(国際) 牝', 'INT F&M', 1120),
('qualification_cd', 'N21', '(国際) 牝 (指定)', 'INT F&M DSN', 1121),
('qualification_cd', 'N23', '(国際) 牝 [指定]', 'INT F&M DES', 1123),
('qualification_cd', 'N24', '(国際) 牝 (特指)', 'INT F&M SD', 1124),
('qualification_cd', 'N30', '(国際) 牡・セン', 'INT C･G', 1130),
('qualification_cd', 'N31', '(国際) 牡・セン (指定)', 'INT C･G DSN', 1131),
('qualification_cd', 'N40', '(国際) 牡・牝', 'INT C･F', 1140),
('qualification_cd', 'N41', '(国際) 牡・牝 (指定)', 'INT C･F DSN', 1141),
('qualification_cd', 'N44', '(国際) 牡・牝 (特指)', 'INT C･F SD', 1144)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 競走種別コード（JV 2005）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('race_type_cd', '00', '未設定・未整備時', 'Not Set', 99),
('race_type_cd', '11', 'サラブレッド系2歳', 'Two-Year-Olds', 11),
('race_type_cd', '12', 'サラブレッド系3歳', 'Three-Year-Olds', 12),
('race_type_cd', '13', 'サラブレッド系3歳以上', 'Three-Year-Olds & Up', 13),
('race_type_cd', '14', 'サラブレッド系4歳以上', 'Four-Year-Olds & Up', 14),
('race_type_cd', '18', 'サラブレッド系障害3歳以上', 'Steeple 3yo & Up', 18),
('race_type_cd', '19', 'サラブレッド系障害4歳以上', 'Steeple 4yo & Up', 19),
('race_type_cd', '21', 'アラブ系2歳', 'Two-Year-Olds Anglo-Arabs', 21),
('race_type_cd', '22', 'アラブ系3歳', 'Three-Year-Olds Anglo-Arabs', 22),
('race_type_cd', '23', 'アラブ系3歳以上', 'Three-Year-Olds & Up Anglo-Arabs', 23),
('race_type_cd', '24', 'アラブ系4歳以上', 'Four-Year-Olds & Up Anglo-Arabs', 24)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 競走条件コード（JV 2007）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('eligibility_cd', '000', '未設定・未整備時', 'Not Set', 99),
('eligibility_cd', '001', '１００万円以下', '1,000,000 & Less', 1),
('eligibility_cd', '002', '２００万円以下', '2,000,000 & Less', 2),
('eligibility_cd', '003', '３００万円以下', '3,000,000 & Less', 3),
('eligibility_cd', '005', '５００万円以下　１勝クラス', '5,000,000 & Less 1 Win Class', 5),
('eligibility_cd', '010', '１０００万円以下　２勝クラス', '10,000,000 & Less 2 Wins Class', 10),
('eligibility_cd', '016', '１６００万円以下　３勝クラス', '16,000,000 & Less 3 Wins Class', 16),
('eligibility_cd', '099', '９９００万円以下', '99,000,000 & Less', 99),
('eligibility_cd', '100', '１億円以下', '100,000,000 & Less', 100),
('eligibility_cd', '701', '新馬', 'Newcomer', 701),
('eligibility_cd', '702', '未出走', 'Unraced', 702),
('eligibility_cd', '703', '未勝利', 'Maiden', 703),
('eligibility_cd', '999', 'オープン', 'Open', 999)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 着差コード（JV 2102）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('post_margin_cd', '___', '未設定', 'Not Set', 99),
('post_margin_cd', '_14', '1/4馬身', '1/4', 1),
('post_margin_cd', '_12', '1/2馬身', '1/2', 2),
('post_margin_cd', '_34', '3/4馬身', '3/4', 3),
('post_margin_cd', '1__', '１馬身', '１', 10),
('post_margin_cd', '112', '１1/2馬身', '１1/2', 11),
('post_margin_cd', '114', '１1/4馬身', '１1/4', 12),
('post_margin_cd', '134', '１3/4馬身', '１3/4', 13),
('post_margin_cd', '2__', '２馬身', '２', 20),
('post_margin_cd', '212', '２1/2馬身', '２1/2', 21),
('post_margin_cd', '214', '２1/4馬身', '２1/4', 22),
('post_margin_cd', '3__', '３馬身', '３', 30),
('post_margin_cd', '312', '３1/2馬身', '３1/2', 31),
('post_margin_cd', '4__', '４馬身', '４', 40),
('post_margin_cd', '5__', '５馬身', '５', 50),
('post_margin_cd', '6__', '６馬身', '６', 60),
('post_margin_cd', '7__', '７馬身', '７', 70),
('post_margin_cd', '734', '７3/4馬身', '７3/4', 73),
('post_margin_cd', '8__', '８馬身', '８', 80),
('post_margin_cd', '9__', '９馬身', '９', 90),
('post_margin_cd', 'A__', 'アタマ', 'HD', 100),
('post_margin_cd', 'D__', '同着', 'DH', 101),
('post_margin_cd', 'H__', 'ハナ', 'NS', 102),
('post_margin_cd', 'K__', 'クビ', 'NK', 103),
('post_margin_cd', 'T__', '大差', 'DS', 104),
('post_margin_cd', 'Z__', '１０馬身', '１０', 110)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 品種コード（JV 2201）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('breed_cd', '0', '未設定', 'Not Set', 99),
('breed_cd', '1', 'サラブレッド', 'Thoroughbred', 1),
('breed_cd', '2', 'サラブレッド系種', 'Thoroughbred Type', 2),
('breed_cd', '3', '準サラブレッド（廃止）', '', 3),
('breed_cd', '4', '軽半血種', 'Light Half-Blood', 4),
('breed_cd', '5', 'アングロアラブ', 'Anglo-Arabian', 5),
('breed_cd', '6', 'アラブ系種', 'Arabian Type', 6),
('breed_cd', '7', 'アラブ', 'Arabian', 7),
('breed_cd', '8', '中半血種', 'Middle Half-Blood', 8)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 性別コード・馬（JV 2202）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('horse_sex_cd', '0', '未設定', 'Not Set', 99),
('horse_sex_cd', '1', '牡馬', 'Colt/Stallion', 1),
('horse_sex_cd', '2', '牝馬', 'Filly/Mare', 2),
('horse_sex_cd', '3', 'セン馬', 'Gelding', 3)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 毛色コード（JV 2203）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('coat_color_cd', '00', '未設定', 'Not Set', 99),
('coat_color_cd', '01', '栗毛', 'Chestnut', 1),
('coat_color_cd', '02', '栃栗毛', 'Dark Chestnut', 2),
('coat_color_cd', '03', '鹿毛', 'Bay', 3),
('coat_color_cd', '04', '黒鹿毛', 'Dark Bay', 4),
('coat_color_cd', '05', '青鹿毛', 'Brown', 5),
('coat_color_cd', '06', '青毛', 'Black', 6),
('coat_color_cd', '07', '芦毛', 'Grey', 7),
('coat_color_cd', '08', '栗粕毛', '', 8),
('coat_color_cd', '09', '鹿粕毛', '', 9),
('coat_color_cd', '10', '青粕毛', '', 10),
('coat_color_cd', '11', '白毛', 'White', 11)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 馬記号コード（JV 2204）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('horse_symbol_cd', '00', '下記以外', 'Other', 99),
('horse_symbol_cd', '01', '(抽)', '(S)', 1),
('horse_symbol_cd', '02', '[抽]', '', 2),
('horse_symbol_cd', '03', '(父)', '(D)', 3),
('horse_symbol_cd', '04', '(市)', '(A)', 4),
('horse_symbol_cd', '05', '(地)', '(R)', 5),
('horse_symbol_cd', '06', '(外)', '(F)', 6),
('horse_symbol_cd', '07', '(父)(抽)', '(D)(S)', 7),
('horse_symbol_cd', '08', '(父)(市)', '(D)(A)', 8),
('horse_symbol_cd', '09', '(父)(地)', '(D)(R)', 9),
('horse_symbol_cd', '10', '(市)(地)', '(A)(R)', 10),
('horse_symbol_cd', '11', '(外)(地)', '(F)(R)', 11),
('horse_symbol_cd', '12', '(父)(市)(地)', '(D)(A)(R)', 12),
('horse_symbol_cd', '15', '(招)', '(I)', 15),
('horse_symbol_cd', '16', '(招)(外)', '(I)(F)', 16),
('horse_symbol_cd', '17', '(招)(父)', '(I)(D)', 17),
('horse_symbol_cd', '18', '(招)(市)', '(I)(A)', 18),
('horse_symbol_cd', '19', '(招)(父)(市)', '(I)(D)(A)', 19),
('horse_symbol_cd', '20', '(父)(外)', '(D)(F)', 20),
('horse_symbol_cd', '21', '[地]', '[R]', 21),
('horse_symbol_cd', '22', '[外](地)', '[F](R)', 22),
('horse_symbol_cd', '23', '[父](地)', '[D](R)', 23),
('horse_symbol_cd', '24', '[市](地)', '[A](R)', 24),
('horse_symbol_cd', '25', '(父)[市](地)', '(D)[A](R)', 25),
('horse_symbol_cd', '26', '[外]', '[F]', 26),
('horse_symbol_cd', '27', '[父](外)', '[D](F)', 27),
('horse_symbol_cd', '31', '(持)（廃止）', '', 31),
('horse_symbol_cd', '40', '(父)(外)(地)', '(D)(F)(R)', 40),
('horse_symbol_cd', '41', '(父)[外](地)', '(D)[F](R)', 41)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 騎乗資格コード（JV 2302）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('license_cd', '0', '資格なし', 'None', 99),
('license_cd', '1', '平・障', 'Flat & Steeple', 1),
('license_cd', '2', '平地', 'Flat', 2),
('license_cd', '3', '障害', 'Steeple', 3)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 騎手見習コード（JV 2303）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('apprentice_cd', '0', '下記以外', 'Other', 99),
('apprentice_cd', '1', '☆', '☆ (1Kg減)', 1),
('apprentice_cd', '2', '△', '△ (2Kg減)', 2),
('apprentice_cd', '3', '▲', '▲ (3Kg減)', 3),
('apprentice_cd', '4', '★', '★ (4Kg減・女性)', 4),
('apprentice_cd', '9', '◇', '◇ (2Kg減・女性)', 9)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 性別区分コード（騎手・調教師）（4.21）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('gender_cd', '0', '未設定', 'Not Set', 99),
('gender_cd', '1', '男性', 'Male', 1),
('gender_cd', '2', '女性', 'Female', 2)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 東西所属コード・騎手・調教師（4.22 region_cd）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('region_cd', '0', '下記以外', 'Other', 99),
('region_cd', '1', '関東（美浦）', 'JRA East', 1),
('region_cd', '2', '関西（栗東）', 'JRA West', 2),
('region_cd', '3', '地方招待', 'NAR Invitation', 3),
('region_cd', '4', '外国招待', 'Overseas Invitation', 4)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 抹消区分コード（4.23）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('deletion_type', '0', '現役', 'Active', 1),
('deletion_type', '1', '抹消', 'Deleted', 2)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- 同着区分（4.24）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('post_dead_heat_type', '0', '同着馬なし', 'No Dead Heat', 1),
('post_dead_heat_type', '1', '同着馬あり', 'Dead Heat', 2)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- レコード更新区分（4.25）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('post_record_update_type', '0', '初期値', 'Initial', 1),
('post_record_update_type', '1', '基準タイム', 'Standard Time', 2),
('post_record_update_type', '2', 'コースレコード', 'Course Record', 3)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- レコード区分（4.26）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('post_record_type', '0', '初期値・未設定', 'Initial / Not Set', 99),
('post_record_type', '1', '基準タイム', 'Standard Time', 1),
('post_record_type', '2', 'コースレコード', 'Course Record', 2)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- コース区分コード（4.18）。JV に独立したコード表はなく構造体で定義。表示用に A–E を登録。
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('course_type_cd', 'A ', 'コースA', 'Course A', 1),
('course_type_cd', 'B ', 'コースB', 'Course B', 2),
('course_type_cd', 'C ', 'コースC', 'Course C', 3),
('course_type_cd', 'D ', 'コースD', 'Course D', 4),
('course_type_cd', 'E ', 'コースE', 'Course E', 5)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- トレセン区分コード（4.27）。JV に独立したコード表はなく構造体（HC/WC）で定義。
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('training_center_type', '0', '美浦', 'Miho', 1),
('training_center_type', '1', '栗東', 'Ritto', 2)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;

-- ブリンカー使用区分（4.29）
INSERT INTO code_masters (code_type, code_value, code_name, code_name_eng, display_order) VALUES
('blinker', '0', '未使用', 'Not Used', 1),
('blinker', '1', '使用', 'Used', 2)
ON CONFLICT (code_type, code_value) DO UPDATE SET
    code_name = EXCLUDED.code_name,
    code_name_eng = EXCLUDED.code_name_eng,
    display_order = EXCLUDED.display_order,
    updated_at = CURRENT_TIMESTAMP;
