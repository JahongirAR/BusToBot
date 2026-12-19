# Toshkent avtobus Telegram boti

Bot GTFS ma’lumotlaridan bekatlarni, yo‘nalishlarni va rejalashtirilgan kelish
vaqtlarini ko‘rsatadi. Telegram’dagi `Open` tugmasi mini app’ni ochadi: unda
Yandex Maps xaritasi ilova ichida ko‘rinadi, foydalanuvchi bir marta
joylashuvni so‘rab eng yaqin bekatlarni topishi, yo‘nalish tanlashi va kelishdan
1–180 daqiqa oldin Telegram eslatmasini sozlashi mumkin. Joylashuv mini app’da
faqat tugma bosilganda so‘raladi; server uni saqlamaydi.

> Berilgan Yandex avtobus sahifasi iframe ichida ochilishni bloklaydi, shuning
> uchun mini app rasmiy, iframe’ga mos Yandex xarita widgetidan foydalanadi.
> Kelish va eslatmalar `GTFS` jadvaliga asoslangan; widget jonli avtobus GPS
> belgilarini taqdim qilmaydi.
> Haqiqiy vaqt prognozi uchun Toshkent transport operatorining ishonchli
> `GTFS-RT` yoki boshqa jonli API manbasi kerak.

## Ishga tushirish

1. Telegram’da `@BotFather` orqali bot yarating, token oling va `/setdomain`
   buyrug‘i bilan mini app domenini botga biriktiring.
2. Toshkent avtobuslari uchun `GTFS` ZIP faylini toping. Unda kamida
   `routes.txt`, `stops.txt` (bekat koordinatalari `stop_lat`/`stop_lon` bilan),
   `trips.txt` va `stop_times.txt` bo‘lishi kerak. Jadval va eslatmalar uchun
   xizmat kunlarini ko‘rsatuvchi `calendar.txt` va/yoki `calendar_dates.txt`
   ham zarur. Loyiha GTFS ma’lumotlarini o‘z ichiga olmaydi.
3. Bot va mini app’ni internetdan ochiladigan, doimiy **HTTPS** domenli serverga
   joylang. Mini app Telegram WebView’da ochilishi uchun `MINI_APP_URL` HTTPS
   manzil bo‘lishi shart. Serverning `8080` portini domeningizdagi HTTPS reverse
   proxy’ga yo‘naltiring.
4. Lokal kompyuterda PowerShell terminalini ochib, loyiha papkasiga o‘ting va
   botni ishga tushiring. Token so‘ralganda terminalga kiriting; kiritish
   paytida belgilar ko‘rinmaydi:

   ```powershell
   $env:GTFS_FILE = "C:\data\tashkent_gtfs.zip"
   $env:MINI_APP_URL = "https://sizning-domeningiz.uz/"
   $env:MINI_APP_PORT = "8080"
   python .\BusBot.py
   ```

   `GTFS_FILE` va `MINI_APP_URL` qiymatlarini o‘zingiznikiga almashtiring. Token
   manba kodiga, buyruq qatoriga yoki Git’ga yuklanadigan faylga yozilmaydi.
   PyCharm’ning Run oynasi interaktiv terminal bo‘lmasa, botni PyCharm Terminal
   oynasidan ishga tushiring.

Serverda bot avtomatik ishga tushishi va qayta ishga tushganda ham ishlashi uchun
`TELEGRAM_BOT_TOKEN`ni hosting provayderining environment/secrets sozlamasida
saqlang. Uni GitHub repozitoriyga, kodga yoki `.env` kabi kuzatiladigan faylga
commit qilmang. TTY bo‘lmagan server jarayonida token so‘ralmaydi; u yerda
`TELEGRAM_BOT_TOKEN` oldindan secrets sozlamasidan berilishi kerak.

`MINI_APP_HOST` (standart `0.0.0.0`) va `REMINDERS_DB` (standart
`BusReminders.sqlite3`) orqali server manzili va eslatmalar bazasi yo‘lini
sozlash mumkin. Telegram’dagi `Open` menyu tugmasi ishga tushishda avtomatik
sozlanadi. Python 3.9 yoki yangiroq versiya kerak; tashqi Python paketlari
talab qilinmaydi. Eslatmalar bot vaqti-vaqti bilan ishlayotgan bo‘lsagina
yuboriladi.

## Bot buyruqlari

- `/routes` — mavjud yo‘nalishlar
- `/route 67` — yo‘nalish bekatlari
- `/arrival 67 Mustaqillik maydoni` — bekatdagi keyingi jadval qatnovlari

Eslatma sozlash uchun `Open` tugmasidan mini app’ni oching. Joylashuvga ruxsat
berilmasa, bekatni nomi bo‘yicha qidirish mumkin. GTFS fayli eskirgan yoki
koordinatalari yo‘q bo‘lsa, natijalar ham noto‘g‘ri/to‘liq bo‘lmasligi mumkin.
