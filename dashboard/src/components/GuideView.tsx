"use client";

import { LangToggle, useLang, type Lang } from "./lang";
import { Panel } from "./ui";

type T = Record<Lang, string>;
type Section = { id: string; title: T; what: T; steps: Record<Lang, string[]>; tip?: T };

const UI = {
  title: { en: "How to use IDX Agent", id: "Cara memakai IDX Agent" },
  intro: {
    en: "A paper-trading assistant for a long-term Shariah DCA plan on the Indonesia Stock Exchange. No real money moves: every buy and sell is simulated. Pick a topic on the left, or read top to bottom the first time.",
    id: "Asisten paper trading untuk rencana DCA syariah jangka panjang di Bursa Efek Indonesia. Tidak ada uang sungguhan yang bergerak: semua beli dan jual hanya simulasi. Pilih topik di kiri, atau baca dari atas ke bawah saat pertama kali.",
  },
  what: { en: "What it is", id: "Apa ini" },
  how: { en: "How to use it", id: "Cara memakai" },
  tip: { en: "Tip", id: "Tips" },
  topics: { en: "Topics", id: "Topik" },
  disclaimer: {
    en: "This app is for learning and simulation. It is not financial advice, and its valuations and AI reports can be wrong.",
    id: "Aplikasi ini untuk belajar dan simulasi. Ini bukan nasihat keuangan, dan valuasi serta laporan AI di dalamnya bisa salah.",
  },
};

const SECTIONS: Section[] = [
  {
    id: "home",
    title: { en: "0. Home and the getting-started wizard", id: "0. Home dan panduan awal" },
    what: {
      en: "Home is the page to open first. The top lists what needs doing now; below it, five cards follow the process from screener to simulation.",
      id: "Home adalah halaman yang dibuka pertama. Bagian atas berisi apa yang perlu dilakukan sekarang; di bawahnya, lima kartu mengikuti prosesnya dari screener sampai simulasi.",
    },
    steps: {
      en: ["Do the items under \"To do now\". If there are none, you are done.", "Click a card to see the details behind it.", "Press \"Replay the introduction\" on Home to run the wizard again."],
      id: ["Kerjakan yang ada di \"Lakukan sekarang\". Kalau kosong, berarti sudah beres.", "Klik kartu untuk melihat detail di baliknya.", "Tekan \"Ulangi panduan awal\" di Home untuk menjalankan panduan lagi."],
    },
  },
  {
    id: "start",
    title: { en: "1. First-time setup", id: "1. Pengaturan pertama" },
    what: {
      en: "The app has two parts: the backend (does the work: prices, plan, scheduler, Telegram) and this dashboard. Both must be running.",
      id: "Aplikasi ini punya dua bagian: backend (yang bekerja: harga, rencana, penjadwal, Telegram) dan dashboard ini. Keduanya harus berjalan.",
    },
    steps: {
      en: [
        "In a terminal: cd backend, then run uv run idx-agent serve. Keep it open.",
        "In a second terminal: cd dashboard, then npm run dev, and open http://localhost:3000.",
        "Open Settings (left menu) and add an AI key (Anthropic or OpenRouter), then press \"Test AI\".",
        "In the introduction, fill in \"About you\": it sets the money and leaves out stocks that don't fit you. Your answers don't change the scores.",
        "In Settings, set the simulation's starting balance and monthly amount under \"Simulation money\".",
        "In Settings, add your Telegram bot token, press \"Connect my Telegram\" and tap Start in the Telegram chat that opens.",
        "Look at the bottom-left of the sidebar: \"Telegram on\" and the AI name mean both are connected.",
        "Optional: run deploy/macos/install.sh once so both start by themselves when you log in.",
      ],
      id: [
        "Di terminal: cd backend, lalu jalankan uv run idx-agent serve. Biarkan tetap terbuka.",
        "Di terminal kedua: cd dashboard, lalu npm run dev, dan buka http://localhost:3000.",
        "Buka Settings (menu kiri), masukkan kunci AI (Anthropic atau OpenRouter), lalu tekan \"Test AI\".",
        "Di panduan awal, isi \"Data Anda\": ini mengatur uang simulasi dan melewati saham yang tidak cocok untuk Anda. Skornya tidak berubah.",
        "Di Settings, atur saldo awal dan setoran bulanan simulasi di \"Simulation money\".",
        "Di Settings, masukkan token bot Telegram, tekan \"Connect my Telegram\", lalu tekan Start di chat Telegram yang terbuka.",
        "Lihat pojok kiri bawah sidebar: \"Telegram on\" dan nama AI berarti keduanya sudah tersambung.",
        "Opsional: jalankan deploy/macos/install.sh sekali agar keduanya otomatis jalan saat Anda login.",
      ],
    },
    tip: {
      en: "Keys are stored only in backend/.env on your computer. Never paste them into a chat.",
      id: "Kunci hanya disimpan di backend/.env di komputer Anda. Jangan pernah menempelkannya di chat.",
    },
  },
  {
    id: "plan",
    title: { en: "2. Plan", id: "2. Plan (Rencana)" },
    what: {
      en: "Your long-term plan at a glance: the groups (Core, Defensive, Cyclical, Reserve), each holding against its target, sector limits, the reserve ladder, and data health.",
      id: "Ringkasan rencana jangka panjang: kelompoknya (Core, Defensive, Cyclical, Reserve), tiap saham dibanding targetnya, batas sektor, tangga dana cadangan, dan kesehatan data.",
    },
    steps: {
      en: [
        "Check the health panel first: green means prices, the Shariah list and the jobs are up to date.",
        "Read \"Holdings vs target\": Drift shows how far each stock is from its target; negative means underweight.",
        "The Value column shows the valuation zone: buy (cheap vs fair value), fair, or above fair. Hover to see the fair value.",
        "The monthly DCA runs by itself in the first 5 business days. \"Run DCA\" runs it now if it hasn't run this month.",
        "\"Sync DES now\" checks OJK for a new Shariah list (it also runs every Monday).",
        "\"Reserve check\" and \"Rule checks\" (top bar) run the daily checks immediately.",
      ],
      id: [
        "Lihat panel kesehatan dulu: hijau berarti harga, daftar syariah, dan job sudah terbaru.",
        "Baca \"Holdings vs target\": Drift menunjukkan seberapa jauh saham dari targetnya; negatif berarti masih kurang (underweight).",
        "Kolom Value menunjukkan zona valuasi: buy (murah dibanding nilai wajar), fair, atau above fair. Arahkan kursor untuk melihat nilai wajar.",
        "DCA bulanan berjalan sendiri di 5 hari kerja pertama. \"Run DCA\" menjalankannya sekarang bila bulan ini belum.",
        "\"Sync DES now\" mengecek daftar syariah terbaru dari OJK (otomatis juga setiap Senin).",
        "\"Reserve check\" dan \"Rule checks\" (bar atas) menjalankan pengecekan harian saat itu juga.",
      ],
    },
    tip: {
      en: "Drift is fixed with new money, not by selling. Over-target stocks simply get no new buys.",
      id: "Drift diperbaiki dengan uang baru, bukan dengan menjual. Saham yang melebihi target hanya tidak dibeli lagi.",
    },
  },
  {
    id: "proposals",
    title: { en: "3. Proposals (approving orders)", id: "3. Proposals (menyetujui order)" },
    what: {
      en: "Nothing is bought or sold without you. The DCA, reserve, exit checks, rights issues and the AI create proposals (P-0001, …) that wait here for your approval.",
      id: "Tidak ada yang dibeli atau dijual tanpa Anda. DCA, dana cadangan, pengecekan exit, rights issue, dan AI membuat usulan (P-0001, …) yang menunggu persetujuan Anda di sini.",
    },
    steps: {
      en: [
        "Open Proposals. Each card shows the ticker, lots, estimated price and the reason.",
        "Press ✓ to approve one, ✗ to reject it, or \"Approve batch\" to approve a whole group (e.g. DCA-2027-01).",
        "On approval every rule is checked again; a proposal can still fail if prices or limits changed.",
        "Pending proposals expire after 7 days (Shariah-list exits don't expire).",
        "Rights issue (HMETD): fill in ticker, ratio (per … shares held : … new shares) and exercise price, then \"Create exercise proposal\". Approve to exercise, or let it expire to let the rights lapse.",
      ],
      id: [
        "Buka Proposals. Setiap kartu berisi ticker, jumlah lot, perkiraan harga, dan alasannya.",
        "Tekan ✓ untuk menyetujui, ✗ untuk menolak, atau \"Approve batch\" untuk menyetujui satu kelompok (mis. DCA-2027-01).",
        "Saat disetujui semua aturan dicek ulang; usulan bisa tetap gagal bila harga atau batas sudah berubah.",
        "Usulan yang tertunda kedaluwarsa setelah 7 hari (kecuali exit karena keluar dari daftar syariah).",
        "Rights issue (HMETD): isi ticker, rasio (setiap … saham lama : … saham baru) dan harga pelaksanaan, lalu \"Create exercise proposal\". Setujui untuk menebus, atau biarkan kedaluwarsa agar haknya hangus.",
      ],
    },
    tip: {
      en: "Telegram does the same: /proposals shows them with Approve / Reject buttons.",
      id: "Di Telegram juga bisa: /proposals menampilkannya dengan tombol Approve / Reject.",
    },
  },
  {
    id: "journal",
    title: { en: "4. Journal and selling rules", id: "4. Journal dan aturan menjual" },
    what: {
      en: "Your investment diary: why you bought (thesis), why you want to sell (sell intent), reviews and notes. Selling a long-term holding needs a sell intent written at least 7 days earlier.",
      id: "Catatan investasi Anda: alasan membeli (thesis), alasan ingin menjual (sell intent), review, dan catatan. Menjual saham jangka panjang butuh sell intent yang ditulis minimal 7 hari sebelumnya.",
    },
    steps: {
      en: [
        "Open Journal, choose the type: Thesis, Sell intent, Review or Note.",
        "For a sell intent, enter the ticker and your reason, then \"Save entry\". The 7-day cooling-off starts now.",
        "After 7 days, open the stock page and sell. Pick the reason in \"Why are you selling?\".",
        "With no exit trigger it's an \"urge\" sell: at most 5% of the position (at least 1 lot), never all of it.",
        "With a real trigger (THESIS_BROKEN, OVERVALUATION, GOVERNANCE, DEBT, STRUCTURAL, ROTATION) you may sell any amount. ROTATION: max one stock per quarter.",
      ],
      id: [
        "Buka Journal, pilih jenisnya: Thesis, Sell intent, Review, atau Note.",
        "Untuk sell intent, isi ticker dan alasan, lalu \"Save entry\". Masa tenang 7 hari dimulai saat itu.",
        "Setelah 7 hari, buka halaman saham lalu jual. Pilih alasannya di \"Why are you selling?\".",
        "Tanpa pemicu exit, itu penjualan \"dorongan sesaat\": maksimal 5% posisi (minimal 1 lot), tidak boleh semuanya.",
        "Dengan pemicu nyata (THESIS_BROKEN, OVERVALUATION, GOVERNANCE, DEBT, STRUCTURAL, ROTATION) boleh menjual berapa pun. ROTATION: maksimal satu saham per kuartal.",
      ],
    },
    tip: {
      en: "The wait is on purpose: most panic sells look different a week later.",
      id: "Masa tunggu ini disengaja: kebanyakan penjualan karena panik terlihat berbeda seminggu kemudian.",
    },
  },
  {
    id: "stock",
    title: { en: "5. Stock page", id: "5. Halaman saham" },
    what: {
      en: "Everything about one stock: chart, Shariah status, valuation (fair value and buy zone), technicals, fundamentals, news, AI research and its history, plus paper buy / sell.",
      id: "Semua tentang satu saham: grafik, status syariah, valuasi (nilai wajar dan zona beli), teknikal, fundamental, berita, riset AI dan riwayatnya, serta paper buy / sell.",
    },
    steps: {
      en: [
        "Type a ticker in the search box at the top (e.g. TLKM) and press Enter.",
        "Valuation panel: fair value is the lower of a DCF and the stock's median PER × EPS. \"Buy below\" is 85% of it for core/defensive, 70% for cyclical/value.",
        "\"Research vs plan\" asks the AI to judge the stock against your plan; \"Neutral analysis\" judges it on its merits (works for non-Shariah stocks too, but no trades).",
        "Research history (bottom) lists past reports: verdict, fair-value range and how the price moved since.",
        "To buy: set lots and press \"Paper buy\". To sell: set lots, pick the reason, press \"Sell\". \"Watch\" adds it to your watchlist.",
      ],
      id: [
        "Ketik ticker di kotak pencarian atas (mis. TLKM) lalu tekan Enter.",
        "Panel Valuation: nilai wajar adalah yang lebih rendah antara DCF dan median PER historis × EPS. \"Buy below\" adalah 85% dari nilai wajar untuk core/defensive, 70% untuk cyclical/value.",
        "\"Research vs plan\" meminta AI menilai saham terhadap rencana Anda; \"Neutral analysis\" menilai apa adanya (bisa untuk saham non-syariah, tapi tanpa transaksi).",
        "Research history (bawah) berisi laporan sebelumnya: keputusan, kisaran nilai wajar, dan pergerakan harga sejak itu.",
        "Membeli: isi lot lalu \"Paper buy\". Menjual: isi lot, pilih alasan, tekan \"Sell\". \"Watch\" menambahkannya ke watchlist.",
      ],
    },
    tip: {
      en: "A stock outside the plan must sit on the watchlist for 90 days before the first buy.",
      id: "Saham di luar rencana harus ada di watchlist selama 90 hari sebelum pembelian pertama.",
    },
  },
  {
    id: "screener",
    title: { en: "6. Screener (building the plan)", id: "6. Screener (membentuk rencana)" },
    what: {
      en: "Scans every stock on the official Shariah list (DES) for liquidity, size, profitability (ROE), cash flow, debt and valuation, then scores the passing ones. The best 12 become your plan. It runs by itself on the first Monday of June and December.",
      id: "Memindai semua saham di Daftar Efek Syariah (DES) berdasarkan likuiditas, ukuran, profitabilitas (ROE), arus kas, utang, dan valuasi, lalu memberi skor yang lolos. 12 terbaik menjadi rencana Anda. Berjalan otomatis setiap Senin pertama bulan Juni dan Desember.",
    },
    steps: {
      en: [
        "Open Screener and press \"Run screen\" (takes a few minutes; you can leave the page).",
        "Read the table: passing stocks only. Tick \"show stocks that failed\" to see why others failed.",
        "Click a ticker to study it on its stock page, and run AI research if you're interested.",
        "Final = the company score plus points if you own the stock. Hover Moat, Health or Value to see the points per criterion. Change the weights under \"Scoring weights\", separately for Shariah stocks and for all stocks; the ? there explains them.",
        "A plan stock stays until it fails a check, scores under 45, or another scores at least 15 points more. For a stock outside the plan, press \"Watch\": you can buy it yourself after 90 days.",
      ],
      id: [
        "Buka Screener lalu tekan \"Run screen\" (butuh beberapa menit; halaman boleh ditinggal).",
        "Baca tabelnya: hanya saham yang lolos. Centang \"show stocks that failed\" untuk melihat alasan yang lain gagal.",
        "Klik ticker untuk mempelajarinya di halaman saham, dan jalankan riset AI bila tertarik.",
        "Final = skor perusahaan ditambah poin bila Anda memiliki sahamnya. Arahkan kursor ke Moat, Health, atau Value untuk melihat nilai per kriteria. Bobotnya bisa diubah di \"Scoring weights\", terpisah untuk saham syariah dan untuk semua saham; tanda ? di sana menjelaskan alasannya.",
        "Saham rencana bertahan sampai gagal cek, skornya di bawah 45, atau ada yang skornya minimal 15 poin lebih tinggi. Untuk saham di luar rencana, tekan \"Watch\": Anda bisa membelinya sendiri setelah 90 hari.",
      ],
    },
  },
  {
    id: "research",
    title: { en: "7. Research and scorecard", id: "7. Research dan scorecard" },
    what: {
      en: "All AI reports in one place, plus a scorecard of how past verdicts did against IHSG after 3, 6 and 12 months. Every Saturday the app also refreshes up to 3 stale reports on your holdings.",
      id: "Semua laporan AI di satu tempat, plus scorecard yang menunjukkan hasil keputusan sebelumnya dibanding IHSG setelah 3, 6, dan 12 bulan. Setiap Sabtu aplikasi juga memperbarui maksimal 3 laporan lama untuk saham yang Anda pegang.",
    },
    steps: {
      en: [
        "Open Research, type a ticker, choose plan or neutral, and run a report (about 1–2 minutes).",
        "Click any report in the list to read it.",
        "Scroll down to the scorecard: green = the verdict was right (BUY beat IHSG, SELL/AVOID lagged it).",
        "Use it to decide how much to trust the AI; new reports show \"pending\" until they are 3 months old.",
      ],
      id: [
        "Buka Research, ketik ticker, pilih plan atau neutral, lalu jalankan laporan (sekitar 1–2 menit).",
        "Klik laporan mana pun di daftar untuk membacanya.",
        "Gulir ke bawah ke scorecard: hijau = keputusannya tepat (BUY mengalahkan IHSG, SELL/AVOID tertinggal).",
        "Gunakan ini untuk menilai seberapa bisa AI dipercaya; laporan baru tertulis \"pending\" sampai berumur 3 bulan.",
      ],
    },
    tip: {
      en: "Each report costs a little AI credit. The weekly refresh is capped at 3 reports.",
      id: "Setiap laporan memakai sedikit kredit AI. Pembaruan mingguan dibatasi 3 laporan.",
    },
  },
  {
    id: "simulator",
    title: { en: "8. Simulator and backtests", id: "8. Simulator dan backtest" },
    what: {
      en: "Three ways to see what could happen: a Monte Carlo of your DCA over 1–40 years, a replay of your plan on real prices (3/5/10 years), and the intraday practice strategy's recent results.",
      id: "Tiga cara melihat kemungkinan hasil: simulasi Monte Carlo DCA Anda untuk 1–40 tahun, pengulangan rencana Anda pada harga nyata (3/5/10 tahun), dan hasil terbaru strategi latihan intraday.",
    },
    steps: {
      en: [
        "Open Simulator. Change years, monthly amount, starting value, dividend yield or inflation, then \"Run 2,000 simulations\".",
        "Read P10 (bad case), P50 (middle) and P90 (good case) against the money put in; switch to \"after inflation\" for today's rupiah.",
        "\"Backtest on real prices\": pick 3y, 5y or 10y to compare your plan with putting the same money in IHSG.",
        "The intraday panel shows how the opening-range breakout did over the last ~60 days.",
      ],
      id: [
        "Buka Simulator. Ubah tahun, setoran bulanan, nilai awal, dividend yield, atau inflasi, lalu \"Run 2,000 simulations\".",
        "Baca P10 (skenario buruk), P50 (tengah), dan P90 (skenario baik) dibanding uang yang disetor; pilih \"after inflation\" untuk nilai rupiah hari ini.",
        "\"Backtest on real prices\": pilih 3y, 5y, atau 10y untuk membandingkan rencana Anda dengan menaruh uang yang sama di IHSG.",
        "Panel intraday menunjukkan hasil strategi opening-range breakout selama ~60 hari terakhir.",
      ],
    },
    tip: {
      en: "These are illustrations, not forecasts. The backtest uses today's stock picks for the whole period, so it flatters the plan.",
      id: "Ini ilustrasi, bukan ramalan. Backtest memakai pilihan saham hari ini untuk seluruh periode, jadi hasilnya cenderung terlalu bagus.",
    },
  },
  {
    id: "performance",
    title: { en: "8b. Performance (how well is it doing?)", id: "8b. Performance (seberapa bagus hasilnya?)" },
    what: {
      en: "Your real results. Top: your DCA against the same money put into IHSG on the same days. Bottom: whether stocks bought while in the valuation \"buy\" zone did better than ones bought at fair or above fair.",
      id: "Hasil nyata Anda. Atas: DCA Anda dibanding uang yang sama dimasukkan ke IHSG di hari yang sama. Bawah: apakah saham yang dibeli saat di zona \"buy\" hasilnya lebih baik daripada yang dibeli saat fair atau above fair.",
    },
    steps: {
      en: [
        "Open Performance (left menu, under Portfolio).",
        "Compare \"Your plan now\" with \"Same money in IHSG\". \"Plan minus IHSG\" shows who is ahead, in percentage points.",
        "The chart fills in day by day from the 16:20 close; yearly returns (/yr) appear after 12 months.",
        "In the buy-zone table, the \"buy\" row should beat \"fair\" and \"above fair\" over time if the valuation model works.",
      ],
      id: [
        "Buka Performance (menu kiri, di bawah Portfolio).",
        "Bandingkan \"Your plan now\" dengan \"Same money in IHSG\". \"Plan minus IHSG\" menunjukkan siapa yang unggul, dalam poin persen.",
        "Grafik terisi setiap hari dari penutupan jam 16:20; return tahunan (/yr) muncul setelah 12 bulan.",
        "Di tabel zona beli, baris \"buy\" seharusnya mengalahkan \"fair\" dan \"above fair\" seiring waktu kalau model valuasinya bekerja.",
      ],
    },
    tip: {
      en: "Judge it after a year or more. A few weeks or months mostly show luck. IHSG here has no dividends, so it is slightly understated.",
      id: "Nilai setelah setahun atau lebih. Beberapa minggu atau bulan kebanyakan hanya keberuntungan. IHSG di sini tanpa dividen, jadi sedikit lebih rendah dari seharusnya.",
    },
  },
  {
    id: "bibit",
    title: { en: "8c. Bibit (your real portfolio)", id: "8c. Bibit (portofolio asli Anda)" },
    what: {
      en: "Imports the stock part of your Bibit transaction-history PDFs and shows your real holdings, profit and dividends, against IHSG and against the plan's rules. Read-only: the app never trades your Bibit account.",
      id: "Mengimpor bagian saham dari PDF riwayat transaksi Bibit dan menampilkan kepemilikan, untung/rugi, dan dividen asli Anda, dibanding IHSG dan dibanding aturan rencana. Hanya baca: aplikasi tidak pernah bertransaksi di akun Bibit Anda.",
    },
    steps: {
      en: [
        "Open Bibit (left menu, under Portfolio) and choose your PDF files, one per year. Import every year you traded, or the numbers are incomplete.",
        "Check that each section says \"matches Total\", and read the \"Check these\" list.",
        "Read the Status column. \"Pause buys\" means hold but don't add. \"Exit\" appears only after two failed half-yearly screens.",
      ],
      id: [
        "Buka Bibit (menu kiri, di bawah Portfolio) dan pilih file PDF, satu per tahun. Impor semua tahun Anda bertransaksi, kalau tidak angkanya belum lengkap.",
        "Pastikan tiap bagian tertulis \"matches Total\", dan baca daftar \"Check these\".",
        "Baca kolom Status. \"Pause buys\" artinya tahan, jangan tambah. \"Exit\" baru muncul setelah dua kali gagal di screener setengah tahunan.",
      ],
    },
    tip: {
      en: "Your name, SID and the PDF are not stored, but anyone who can open this dashboard can see your holdings.",
      id: "Nama, SID, dan PDF tidak disimpan, tapi siapa pun yang bisa membuka dashboard ini bisa melihat kepemilikan Anda.",
    },
  },
  {
    id: "exit",
    title: { en: "8d. When buying pauses, and how a stock leaves", id: "8d. Kapan beli ditahan, dan cara saham keluar" },
    what: {
      en: "The screener decides what belongs in the plan; fair value decides when to buy or sell it.",
      id: "Screener menentukan saham apa yang layak ada di rencana; nilai wajar menentukan kapan dibeli atau dijual.",
    },
    steps: {
      en: [
        "Above fair value: the monthly DCA skips it and the money goes to other stocks (or stays as cash). After 6 skipped months in a row it is bought again.",
        "Fails the screener, or is replaced in the plan by a stock scoring at least 15 points more: no new buys. Nothing is sold yet.",
        "The next half-yearly screen agrees: when the price is at or above fair value, a 7-day cooling-off starts, then a third is proposed for sale, at most once a month and one stock per quarter. You still approve each sale.",
        "Still held after a year of failing: you get an alert to review the thesis by hand.",
        "Off the Shariah list (DES): sold within 30 days whatever the price.",
      ],
      id: [
        "Di atas nilai wajar: DCA bulanan melewatinya, uangnya ke saham lain (atau tetap jadi kas). Setelah 6 bulan berturut-turut dilewati, saham itu dibeli lagi.",
        "Gagal screener, atau diganti di rencana oleh saham yang skornya minimal 15 poin lebih tinggi: tidak ada pembelian baru. Belum ada yang dijual.",
        "Screener setengah tahun berikutnya hasilnya masih sama: saat harga di atau di atas nilai wajar, masa tenang 7 hari dimulai, lalu sepertiga posisi diusulkan untuk dijual, maksimal sebulan sekali dan satu saham per kuartal. Setiap penjualan tetap menunggu persetujuan Anda.",
        "Masih dipegang setelah setahun gagal: Anda mendapat peringatan untuk meninjau tesisnya sendiri.",
        "Keluar dari daftar syariah (DES): dijual dalam 30 hari, berapa pun harganya.",
      ],
    },
  },
  {
    id: "other",
    title: { en: "9. Paper account, Market, Orders", id: "9. Paper account, Market, Orders" },
    what: {
      en: "Paper account: positions, equity vs IHSG and recent activity. Market: IHSG, sector moves and a heatmap. Orders: every simulated fill.",
      id: "Paper account: posisi, ekuitas dibanding IHSG, dan aktivitas terbaru. Market: IHSG, pergerakan sektor, dan heatmap. Orders: semua transaksi simulasi.",
    },
    steps: {
      en: [
        "Paper account → check P/L and the Activity feed (alerts, fills, dividends).",
        "Market → \"Market brief\" writes a short summary; click a tile in the heatmap to open that stock.",
        "Orders → full history. \"Reset account\" deletes all paper positions and orders (cannot be undone).",
      ],
      id: [
        "Paper account → cek untung/rugi dan feed Activity (peringatan, transaksi, dividen).",
        "Market → \"Market brief\" membuat ringkasan singkat; klik kotak di heatmap untuk membuka saham itu.",
        "Orders → riwayat lengkap. \"Reset account\" menghapus semua posisi dan order simulasi (tidak bisa dibatalkan).",
      ],
    },
  },
  {
    id: "short",
    title: { en: "10. Short-term trading (optional)", id: "10. Trading jangka pendek (opsional)" },
    what: {
      en: "Two optional books beside the long-term plan, each with its own budget and stop-losses: swing trades (days to weeks, daily charts) and intraday practice (same day, 15-minute bars).",
      id: "Dua buku opsional di samping rencana jangka panjang, masing-masing dengan anggaran dan stop-loss sendiri: swing (hari sampai minggu, grafik harian) dan latihan intraday (hari yang sama, bar 15 menit).",
    },
    steps: {
      en: [
        "Swing: set SWING_ALLOCATION_PCT in backend/.env (e.g. 10) and restart. Long-term targets shrink by that share so swing has its own cash.",
        "Swing buys are blocked while IHSG is below its 200-day average. Setups appear in Signals and Telegram; with Auto-approve off you decide.",
        "Intraday: set INTRADAY_ALLOCATION_PCT (e.g. 5) and restart. Every 15 minutes it looks for breakouts and closes everything by 15:45.",
        "Set either back to 0 to turn it off.",
      ],
      id: [
        "Swing: isi SWING_ALLOCATION_PCT di backend/.env (mis. 10) lalu restart. Target jangka panjang mengecil sebesar porsi itu agar swing punya kas sendiri.",
        "Pembelian swing diblokir saat IHSG di bawah rata-rata 200 hari. Peluang muncul di Signals dan Telegram; bila Auto-approve mati, Anda yang memutuskan.",
        "Intraday: isi INTRADAY_ALLOCATION_PCT (mis. 5) lalu restart. Setiap 15 menit ia mencari breakout dan menutup semua posisi sebelum 15:45.",
        "Kembalikan ke 0 untuk mematikannya.",
      ],
    },
    tip: {
      en: "Prices are ~15 minutes late, so intraday is practice only. Its recent backtest lost money after fees.",
      id: "Harga terlambat ~15 menit, jadi intraday hanya untuk latihan. Backtest terbarunya rugi setelah biaya.",
    },
  },
  {
    id: "auto",
    title: { en: "11. What runs by itself", id: "11. Yang berjalan otomatis" },
    what: {
      en: "While the backend is running (and the computer is awake), these jobs run on Jakarta time and report to Telegram.",
      id: "Selama backend berjalan (dan komputer tidak tidur), job berikut berjalan dengan waktu Jakarta dan melapor ke Telegram.",
    },
    steps: {
      en: [
        "Mon–Fri 08:30: daily brief.",
        "Mon–Fri 16:20: exit checks, reserve check, monthly DCA (first 5 business days), dividends and splits, buy-zone alerts.",
        "Mon–Fri 17:00: news brief on the world, Indonesia, sectors and your stocks, plus the steps for the next trading day. Short on Telegram; the full version is under /newsfull and in AI research.",
        "Monday 07:00: Shariah list (DES) sync from OJK · Monday 07:30: weekly 5-minute review.",
        "Saturday 10:00: research refresh (up to 3 holdings).",
        "First Monday of June and December: screener.",
        "Quarterly and semi-annual review reminders.",
      ],
      id: [
        "Senin–Jumat 08:30: ringkasan harian.",
        "Senin–Jumat 16:20: cek exit, cek dana cadangan, DCA bulanan (5 hari kerja pertama), dividen dan stock split, peringatan zona beli.",
        "Senin–Jumat 17:00: kabar sore tentang dunia, Indonesia, sektor, dan saham Anda, plus langkah hari bursa berikutnya. Ringkas di Telegram; versi lengkap lewat /newsfull dan di AI research.",
        "Senin 07:00: sinkronisasi Daftar Efek Syariah (DES) dari OJK · Senin 07:30: review mingguan 5 menit.",
        "Sabtu 10:00: pembaruan riset (maksimal 3 saham).",
        "Senin pertama bulan Juni dan Desember: screener.",
        "Pengingat review kuartalan dan semesteran.",
      ],
    },
  },
  {
    id: "telegram",
    title: { en: "12. Telegram commands", id: "12. Perintah Telegram" },
    what: {
      en: "Most things can be done from your phone. Send /help to the bot for the full list.",
      id: "Sebagian besar hal bisa dilakukan dari ponsel. Kirim /help ke bot untuk daftar lengkap.",
    },
    steps: {
      en: [
        "/plan: buckets and drift · /pf: portfolio · /brief: daily brief · /news: news brief · /newsfull: last one in full",
        "/proposals: pending orders with buttons · /approveall DCA-2027-01: approve a batch",
        "/sellintent TLKM reason: start the 7-day cooling-off · /sell TLKM 1 THESIS_BROKEN",
        "/research TLKM: AI research vs plan · /analyze BBCA: neutral analysis of any stock",
        "/watch TLKM · /watchlist · /review · /dessync",
      ],
      id: [
        "/plan: kelompok dan drift · /pf: portofolio · /brief: ringkasan harian · /news: kabar sore · /newsfull: versi lengkap",
        "/proposals: order tertunda dengan tombol · /approveall DCA-2027-01: setujui satu batch",
        "/sellintent TLKM alasan: mulai masa tenang 7 hari · /sell TLKM 1 THESIS_BROKEN",
        "/research TLKM: riset AI terhadap rencana · /analyze BBCA: analisis netral saham apa pun",
        "/watch TLKM · /watchlist · /review · /dessync",
      ],
    },
  },
];

export function GuideView() {
  const [lang, choose] = useLang();

  return (
    <div className="grid gap-4 lg:grid-cols-[14rem_1fr]">
      <div className="space-y-3 lg:sticky lg:top-4 lg:self-start">
        <LangToggle lang={lang} choose={choose} />
        <nav className="rounded-md border border-border bg-panel p-2 text-sm">
          <div className="px-2 pb-1 text-xs uppercase tracking-wider text-muted">{UI.topics[lang]}</div>
          {SECTIONS.map((s) => (
            <a key={s.id} href={`#guide-${s.id}`} className="block rounded px-2 py-1 text-muted hover:bg-panel-2 hover:text-text">{s.title[lang]}</a>
          ))}
        </nav>
      </div>
      <div className="space-y-4">
        <Panel title={UI.title[lang]}>
          <p className="text-sm">{UI.intro[lang]}</p>
          <p className="mt-2 text-xs text-muted">{UI.disclaimer[lang]}</p>
        </Panel>
        {SECTIONS.map((s) => (
          <section key={s.id} id={`guide-${s.id}`} className="scroll-mt-4">
            <Panel title={s.title[lang]}>
              <div className="text-xs uppercase tracking-wider text-muted">{UI.what[lang]}</div>
              <p className="mt-1 text-sm">{s.what[lang]}</p>
              <div className="mt-3 text-xs uppercase tracking-wider text-muted">{UI.how[lang]}</div>
              <ol className="mt-1 list-decimal space-y-1 pl-5 text-sm">
                {s.steps[lang].map((x, i) => <li key={i}>{x}</li>)}
              </ol>
              {s.tip && <p className="mt-3 rounded-md bg-panel-2 px-3 py-2 text-xs"><b>{UI.tip[lang]}:</b> {s.tip[lang]}</p>}
            </Panel>
          </section>
        ))}
      </div>
    </div>
  );
}
