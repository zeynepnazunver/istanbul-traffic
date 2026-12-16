# Cleaning Report

Data set: Istanbul Traffic Management Center announcements, 2013-2026 (data.ibb.gov.tr, `Ulaşım Yönetim Merkezi Trafik Duyuruları Verisi`).

Raw: **267,183 rows**, 11 columns, everything read as text first so pandas guesses nothing. Clean: **266,432 rows**.

Rows are removed only when they are copies or not road traffic. Bad values inside a good row become NaN, so the row still counts where it is valid.

| # | Step | Rows affected |
|---|------|---------------|
| 1 | Extra spaces in titles | 40,346 |
| 2 | Turkish İ and I in lower-case | 32,340 |
| 3 | Placeholder text instead of missing values | 200 |
| 4 | Two date formats | 189,913 |
| 5 | Duplicate announcements | 517 |
| 6 | Rows that are not road traffic | 234 |
| 7 | Turkish category names and rare categories | 17 |
| 8 | Severity hidden inside a sentence | 127,798 |
| 9 | Title and severity disagree | 1,539 |
| 10 | Closed lanes: -1 is a code, not a number | 16,541 |
| 11 | Closed lanes: empty is not zero | 92,128 |
| 12 | Closed lanes: 5 means 'all lanes' | 4,248 |
| 13 | Negative durations | 515 |
| 14 | Impossible long durations | 293 |
| 15 | Automatic 30-minute closing | 135,102 |
| 16 | Intervention before the event | 537 |
| 17 | One road, many spellings | 213,869 |
| 18 | A bridge that changed its name | 1,203 |
| 19 | Direction and lane hidden in the text | 246,535 |
| 20 | Coordinates with low precision | 23 |
| 21 | Points outside Istanbul | 18 |
| 22 | Default map pins | 17,138 |
| 23 | Incomplete years | 31,988 |

## 1. Extra spaces in titles

- **Problem:** Titles have spaces at the start or end, and double spaces inside.
- **What it caused:** The same text looks different to the computer, so grouping and searching fail.
- **Fix:** str.strip() and replace every run of spaces with one space.
- **Rows affected:** 40,346
- **Examples:** ` FSM  Köp. Anadolu -Avrupa  Yönü Yol Bakım Çalışması` → `FSM Köp. Anadolu -Avrupa Yönü Yol Bakım Çalışması`; `Bayrampaşa Yıldırım-Otagar  Trafik kazası (hasarlı)` → `Bayrampaşa Yıldırım-Otagar Trafik kazası (hasarlı)`

## 2. Turkish İ and I in lower-case

- **Problem:** Plain Python lower() turns 'İSTİKAMETİ' into 'i̇sti̇kameti̇' (each i gets a separate dot) and 'Ispartakule' into 'ispartakule' (Turkish needs 'ı'). pandas' new string type does it differently.
- **What it caused:** The same word gives different text depending on the tool, so searches like 'istikameti' miss rows.
- **Fix:** A small tr_lower() helper replaces İ -> i and I -> ı before lower(). All text matching uses it.
- **Rows affected:** 32,340
- **Examples:** `d100 şirinevler-i̇ncirli istikameti araç arızası` → `d100 şirinevler-incirli istikameti araç arızası`; `d100 i̇ncirli-şirinevler yönü trafik kazası (zincirleme)` → `d100 incirli-şirinevler yönü trafik kazası (zincirleme)`

## 3. Placeholder text instead of missing values

- **Problem:** Form defaults like 'Seçiniz' (Please select) and 'Bilgi yok' (No info) are stored as real categories.
- **What it caused:** They would appear as extra accident types in every chart.
- **Fix:** Replace them with NaN, so they count as missing.
- **Rows affected:** 200
- **Examples:** `Bilgi yok` → `nan`; `Bilgi yok` → `nan`

## 4. Two date formats

- **Problem:** Some times have milliseconds (12:30:00.610), some do not (12:30:00).
- **What it caused:** A strict parser fails on one of the formats.
- **Fix:** pd.to_datetime(format='mixed') reads both.
- **Rows affected:** 189,913
- **Examples:** `2017-09-06 22:34:00` → `parsed`; `2013-02-12 15:12:43.000` → `parsed`

## 5. Duplicate announcements

- **Problem:** The same announcement was entered twice: same title, started less than 60 seconds apart.
- **What it caused:** One accident would be counted two times.
- **Fix:** Sort by title and time, use diff() inside each title, drop rows within 60 seconds of the previous one.
- **Rows affected:** 517
- **Examples:** `10.Yıl Cad-Topkapı Yönü sağ şerit Bakım-Onarım Çalışması` → `removed (second copy)`; `10.Yıl Yedikule Yönü, sağ şerit araç arızası nedeni ile bölgedeki trafik yoğunlaşmaktadır.` → `removed (second copy)`

## 6. Rows that are not road traffic

- **Problem:** Ferry timetable notices (İDO, Şehir Hatları) are mixed into the traffic data.
- **What it caused:** They are about the sea, not roads, and would add noise to road statistics.
- **Fix:** Remove these two announcement types.
- **Rows affected:** 234
- **Examples:** `Hızlı Feribot ve Dış Hat Deniz Otobüsleri İptal Seferler!` → `removed`; `Arabalı Vapur Seferleri Sis nedeniyle iptal edilmiştir` → `removed`

## 7. Turkish category names and rare categories

- **Problem:** Categories are in Turkish, and some appear only once ('Yeni Kamera': new camera).
- **What it caused:** English charts would be hard to read, and tiny categories make charts noisy.
- **Fix:** map() to English names; categories with fewer than 50 rows become 'Other'.
- **Rows affected:** 17
- **Examples:** `Kontrollü Kapama (Protokol)` → `Other`; `Kontrollü Kapama (Protokol)` → `Other`

## 8. Severity hidden inside a sentence

- **Problem:** accident_type is a sentence: 'trafik kazası (yaralanmalı)'. The useful part is in brackets.
- **What it caused:** We cannot count injuries or deaths directly.
- **Fix:** str.extract() takes the word in brackets, then map() to English: Damage only, Chain collision, Injury, Fatal.
- **Rows affected:** 127,798
- **Examples:** `trafik kazası (hasarlı)` → `Damage only`; `trafik kazası (hasarlı)` → `Damage only`

## 9. Title and severity disagree

- **Problem:** In many accidents the dropdown says one severity and the title says another (mostly dropdown 'damage only', title 'injury').
- **What it caused:** Injuries would be under-counted.
- **Fix:** Titles are updated when new information arrives, the dropdown is not. Keep the more severe of the two (rank: damage < chain < injury < fatal).
- **Rows affected:** 1,539
- **Examples:** `nan` → `Chain collision`; `nan` → `Damage only`

## 10. Closed lanes: -1 is a code, not a number

- **Problem:** closed_lane = -1 appears 16,000+ times, almost only for breakdowns and news.
- **What it caused:** As a number, -1 would pull every average below zero.
- **Fix:** -1 means 'not recorded', so it becomes NaN.
- **Rows affected:** 16,541
- **Examples:** `-1` → `nan`; `-1` → `nan`

## 11. Closed lanes: empty is not zero

- **Problem:** closed_lane is empty in 90,000+ rows, mostly breakdowns, closures and news.
- **What it caused:** The easy fix fillna(0) would say 'no lane was closed' for all of them, and the average lanes closed would drop a lot.
- **Fix:** Empty stays NaN (we do not know). A written 0 stays 0: those are accidents and road works where the operator really chose 'no lane closed'.
- **Rows affected:** 92,128
- **Examples:** `(empty)` → `NaN, not 0`; `0 (accident)` → `0, a real zero`

## 12. Closed lanes: 5 means 'all lanes'

- **Problem:** closed_lane = 5 goes with titles like 'Tüm şeritler trafiğe kapalı' (all lanes closed).
- **What it caused:** Roads have different widths, so '5 lanes' is not a real count.
- **Fix:** Make a True/False column all_lanes_closed, and set the count to NaN.
- **Rows affected:** 4,248
- **Examples:** `D100 Merter(yanyol)-İncirli Yönü Trafik kazası (hasarlı)` → `True`; `D100 Çobançeşme-Sefaköy Yönü Trafik kazası (yaralanmalı)` → `True`

## 13. Negative durations

- **Problem:** Some events end before they start.
- **What it caused:** Average clearance time would be wrong (one row is -364 days).
- **Fix:** Duration = end - start. If it is negative, end time and duration become NaN. The row stays: the event did happen, we only do not know how long it took.
- **Rows affected:** 515

## 14. Impossible long durations

- **Problem:** Some accidents 'last' for months (the longest: 943 days). The announcement was never closed.
- **What it caused:** One forgotten row can move the average clearance time by hours.
- **Fix:** Limit depends on the type: accidents, breakdowns, fires and heavy traffic over 24 hours become NaN; planned works may last long, so their limit is 90 days.
- **Rows affected:** 293
- **Examples:** `603.4 days` → `nan`; `190.9 days` → `nan`

## 15. Automatic 30-minute closing

- **Problem:** About half of all durations fall in a narrow window around 28-30 minutes, and a second peak sits near 89 minutes. The peak starts in 2015. Real accidents do not end on a timer: the system closes old announcements by itself.
- **What it caused:** The median duration would be '30 minutes', but that is the timer, not the clearance time.
- **Fix:** Durations in the timer windows (27-30.5 and 87.5-90 minutes) get duration_auto_closed = True and their duration becomes NaN, so clearance-time charts use only real closings.
- **Rows affected:** 135,102
- **Examples:** `29.4` → `nan`; `89.7` → `nan`

## 16. Intervention before the event

- **Problem:** intervention_time is earlier than start_time in some rows. Also, in 91% of rows it equals end_time.
- **What it caused:** It looks like a response time, but it is not one.
- **Fix:** Times before the start become NaN, and the column is not used as 'response time'.
- **Rows affected:** 537

## 17. One road, many spellings

- **Problem:** The same road is written as TEM / Tem, D100 / D-100 / D 100 / E5, FSM / Fsm / Fatih Sultan.
- **What it caused:** One road would be split into several groups.
- **Fix:** Regular expressions on the Turkish-lower-case text, and np.select() picks the first match.
- **Rows affected:** 213,869
- **Examples:** `Tem Hasdal-Seyrantepe Yönü Trafik kazası (hasarlı)` → `TEM`; `Tem Tekstilkent-Metris Yönü Trafik kazası (hasarlı)` → `TEM`

## 18. A bridge that changed its name

- **Problem:** The Bosphorus Bridge ('Boğaziçi Köprüsü') was renamed '15 Temmuz Şehitler Köprüsü' in 2016. The old name stops in 2016 and the new one starts.
- **What it caused:** By name only, it looks like two bridges, each with half the history.
- **Fix:** Both names map to one road: '15 Temmuz Bridge'.
- **Rows affected:** 1,203
- **Examples:** `D-100 Boğaziçi Köpr. Avrupa-Asya geçişinde araç arızası` → `15 Temmuz Bridge`; `Barbaros Bul.Balmumcu-Boğaziçi Köprüsü katılımı trafiğe kapatılmıştır!` → `15 Temmuz Bridge`

## 19. Direction and lane hidden in the text

- **Problem:** 'D100 İncirli-Şirinevler Yönü, sağ şerit trafik kazası' holds a from-place, a to-place and a lane.
- **What it caused:** We cannot filter by direction or lane.
- **Fix:** str.extract() with regex: 'A - B Yönü / İstikameti' gives from/to, '(sağ|sol|orta) şerit' gives the lane.
- **Rows affected:** 246,535
- **Examples:** `FSM Köp. Anadolu -Avrupa Yönü Yol Bakım Çalışması` → `Avrupa`; `D100 Şirinevler-İncirli istikameti araç arızası` → `İncirli`

## 20. Coordinates with low precision

- **Problem:** A few coordinates have only 1 or 2 decimals (41.0, 29.05).
- **What it caused:** 2 decimals is about 1 km of error: the point can land in the sea.
- **Fix:** Count decimals with str.split('.'); fewer than 3 decimals become NaN.
- **Rows affected:** 23
- **Examples:** `40.99` → `nan`; `40.99` → `nan`

## 21. Points outside Istanbul

- **Problem:** Some points are in the sea or in other cities.
- **What it caused:** They would stretch the map and create fake hot spots.
- **Fix:** Keep only points inside the Istanbul box (lat 40.80-41.60, lon 27.95-29.95); others become NaN. The row stays for time statistics.
- **Rows affected:** 18
- **Examples:** `40.777483, 29.540022` → `nan`; `40.768667, 29.848174` → `nan`

## 22. Default map pins

- **Problem:** 35 exact points repeat 300+ times. The operator picked the road's default pin, not the real place.
- **What it caused:** A hexbin map shows a fake hot spot at each default pin.
- **Fix:** groupby on lat+lon with transform('size'); points used 300+ times get location_quality = 'default pin'. They still count for roads and times, but not on the map.
- **Rows affected:** 17,138

## 23. Incomplete years

- **Problem:** The data starts in February 2013 and stops in December 2026.
- **What it caused:** A yearly chart would show fake drops in 2013 and 2026.
- **Fix:** Add full_year = True only for 2014-2025, and yearly charts use only those years.
- **Rows affected:** 31,988
