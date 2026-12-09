# JEJAK — Jurnal Elektronik Kerja & Aktivitas

Aplikasi pencatatan logbook kegiatan engineer (tugas, timer shift, logbook, proyek, jadwal)
dibangun dengan **Python Flask + SQLite** untuk kebutuhan skripsi.
Seluruh fitur alert/notifikasi tidak disertakan sesuai permintaan.
Database dimulai **kosong** (tanpa task/logbook/project contoh) — hanya master data.

## Menjalankan

Cara paling mudah: **double-click `start.bat`** di akar repo ini — server jalan dan browser
terbuka otomatis. Tutup jendela console untuk berhenti.

Atau manual:

```
py -m pip install flask openpyxl
py app\app.py
```

Buka http://127.0.0.1:5000

| Akun | Login |
|---|---|
| Engineer | `rio.septiadi@jejak.id` / `skripsi123` |
| Admin | `admin@jejak.id` / `admin123` |

Database SQLite berada di `app/sentra.db` dan dibuat otomatis saat pertama kali server jalan.
Untuk mengosongkan isi DB kembali (hanya master data):

```
py app\db.py
```

## Halaman

| Route | Isi |
|---|---|
| `/` | Dashboard: statistik, quick action, daftar open tasks, kartu task aktif dengan timer berjalan |
| `/tasks` | Open Tasks: filter status/activity/tanggal, urut oldest-newest, baris dapat diperluas |
| `/tasks/<id>` | Detail task: timer, working notes (autosave), Delegate, Stop (wajib resolution), tab Attachments/Project/Hostnames, riwayat activity |
| `/logbook` | My Logbook: tabel lengkap (Logbook ID s.d. Shift), filter, sort tanggal, export CSV & Excel |
| `/projects` | Projects: view Timeline/List/Board/Statistics, grup + progress, panel tim, new group/project |
| `/schedule` | Schedule: kalender shift bulanan (Morning/Afternoon/Night), next shift, coming up, mode Team |
| `/preferences` | Preferences: tab Profile, Appearance, Security (ganti password) |
| `/admin` | **Admin Console** (khusus akun admin): kelola users & hak admin, activity types, groups & projects, assign shift manual atau **upload jadwal CSV/Excel** (ada unduh template), dan hapus entri logbook |
| `/search?q=...` | Pencarian task, project, dan user (kotak search di topbar, shortcut Ctrl+K) |

## Fitur interaktif

- Search topbar (Ctrl+K) mencari task/project/user beserta link langsung ke halamannya
- Toggle theme gelap/terang (tombol 🌙/☀️ di topbar, tersimpan per user)
- Upload foto profil (Preferences › Profile), tampil di topbar seluruh halaman
- Upload & download lampiran bukti pada task (tab Attachments)
- Export CSV logbook (mengikuti filter) dan export CSV schedule per bulan
- Rename / urut (↑↓) / archive group langsung dari halaman Projects
- Working notes autosave, timer berjalan per detik, delegate & stop task menulis logbook

## Admin Console

Menu "Admin Console" muncul di sidebar hanya untuk user dengan flag `is_admin`.
Admin dapat menambah/mengedit/menghapus user (termasuk mengangkat admin baru),
mengganti nama activity type, mengubah status/kuantitas/tanggal project,
meng-archive group/project, mengisi jadwal shift per user per tanggal,
serta menghapus entri logbook yang keliru. User/activity yang masih dipakai
oleh task atau logbook tidak bisa dihapus agar data tetap konsisten.

## Skema database (SQLite)

`users`, `activity_types`, `groups`, `projects`, `project_members`, `tasks`,
`task_assignments`, `hostnames`, `attachments`, `logbook`, `schedules`, `preferences`.

Entri logbook dibuat otomatis ketika sebuah task di-Stop (duration dihitung dari
`started_at` → `stopped_at`, shift dari jam mulai: 1 = 06–14, 2 = 14–22, 3 = 22–06).

## Referensi desain

Folder akar menyimpan `Screenshot_1.png` s.d. `Screenshot_19.png` — tangkapan layar aplikasi
referensi yang menjadi spesifikasi tampilan aplikasi ini.
