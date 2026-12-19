# Toshkent avtobus Telegram boti

Bot GTFS ma’lumotlaridan bekatlarni, yo‘nalishlarni va rejalashtirilgan kelish
vaqtlarini ko‘rsatadi. Telegram’dagi `Open` tugmasi mini app’ni ochadi: unda
Yandex Maps xaritasi ilova ichida ko‘rinadi, foydalanuvchi tugmani bosib
joylashuvga ruxsat bergach eng yaqin bekatlarni topishi, yo‘nalish tanlashi va
kelishdan 1–180 daqiqa oldin Telegram eslatmasini sozlashi mumkin. Joylashuv
koordinatalari eng yaqin bekatni hisoblash uchun bot serveriga yuboriladi va
ilova bazasida saqlanmaydi. Hosting yoki reverse-proxy loglari va tashqi xarita
xizmatlarining ma’lumot yig‘ishi bundan mustasno bo‘lishi mumkin.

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
   ham zarur. Loyiha haqiqiy Toshkent GTFS’ini o‘z ichiga olmaydi; sinov uchun
   sun’iy feed quyida bayon qilingan. `GTFS_FILE`
   nisbiy ko‘rsatilsa, loyiha papkasiga nisbatan topiladi; boshqa joydagi ZIP
   uchun to‘liq Windows yo‘lini kiriting.
3. Bot va mini app’ni internetdan ochiladigan, doimiy **HTTPS** domenli serverga
   joylang. Mini app Telegram WebView’da ochilishi uchun `MINI_APP_URL` HTTPS
   manzil bo‘lishi shart. Serverning `8080` portini domeningizdagi HTTPS reverse
   proxy’ga yo‘naltiring.
4. Lokal kompyuterda loyiha papkasidagi `.env.example` faylidan `.env` nusxa
   oling va uni tahrirlang:

   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   notepad .env
   ```

   `TELEGRAM_BOT_TOKEN` qiymatiga BotFather’dan olingan **yangi** tokenni,
   `GTFS_FILE`ga mavjud GTFS ZIP faylining yo‘lini, `MINI_APP_URL`ga o‘zingizga
   tegishli ommaviy HTTPS domenini yozing. Domen reverse proxy orqali mini app
   serverining `8080` portiga yo‘naltirilgan va BotFather’da `/setdomain` bilan
   biriktirilgan bo‘lishi kerak. So‘ng PyCharm Run yoki terminaldan `BusBot.py`ni
   ishga tushiring; dastur `.env` faylini avtomatik o‘qiydi. `.env` Git’da
   e’tiborga olinmaydi, lekin tokenni baribir boshqalarga yubormang.

## Sinov uchun sun’iy GTFS

Haqiqiy Toshkent GTFS ma’lumoti o‘rniga interfeysni sinash kerak bo‘lsa,
PowerShell’da loyiha papkasidan `python .\CreateTestGtfs.py` buyrug‘ini bering.
Bu `TestTashkentGtfs.zip` arxivini yaratadi. Botni shu ma’lumot bilan ishga
tushirish uchun `.env` faylida `GTFS_FILE=TestTashkentGtfs.zip` deb belgilang.

Bu feed ichidagi 150 va 67 yo‘nalishlar, barcha `SINOV` bekatlari, koordinatalar
va 30 daqiqalik jadvallar sun’iy; koordinatalar faqat xarita va yaqin bekat
funksiyasini tekshirish uchun tanlangan. Ular real bekat yoki avtobus qatnovini
ifodalamaydi va safar rejalash/eslatmalar uchun ishlatilmasligi kerak.

Serverda bot avtomatik ishga tushishi va qayta ishga tushganda ham ishlashi uchun
`.env` faylini serverda xavfsiz saqlang yoki hosting provayderining
environment/secrets sozlamasidan foydalaning. `.env.example` faqat namuna;
undagi placeholder tokenni almashtirmasdan bot ishlamaydi. Tashqariga
joylashtirilgan serverda token uchun hosting secrets sozlamasi afzal.

`MINI_APP_HOST` (standart `0.0.0.0`) va `REMINDERS_DB` (standart
`BusReminders.sqlite3`) orqali server manzili va eslatmalar bazasi yo‘lini
sozlash mumkin. Telegram’dagi `Open` menyu tugmasi ishga tushishda avtomatik
sozlanadi. Python 3.9 yoki yangiroq versiya kerak; tashqi Python paketlari
talab qilinmaydi. Eslatmalar bot vaqti-vaqti bilan ishlayotgan bo‘lsagina
yuboriladi.

## Bot buyruqlari

- `/routes` — yo‘nalishlar ro‘yxatining birinchi sahifasi
- `/routes 2` — keyingi sahifa
- `/route 67` — yo‘nalish bekatlari
- `/arrival 67 Mustaqillik maydoni` — bekatdagi keyingi jadval qatnovlari

Eslatma sozlash uchun `Open` tugmasidan mini app’ni oching. Joylashuvga ruxsat
berilmasa, bekatni nomi bo‘yicha qidirish mumkin. GTFS fayli eskirgan yoki
koordinatalari yo‘q bo‘lsa, natijalar ham noto‘g‘ri/to‘liq bo‘lmasligi mumkin.
