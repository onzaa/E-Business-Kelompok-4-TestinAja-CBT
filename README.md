# TestinAja CBT - E-Bisnis

## Cara Menjalankan di Windows
1. Extract file ZIP ke folder baru dan buka folder di VS Code.
2. Buka Terminal, lalu jalankan: `python -m venv venv`
3. Aktifkan virtual environment: `venv\Scripts\activate`
4. Install dependensi: `pip install flask openpyxl`
5. Jalankan aplikasi: `python app.py`
6. Buka browser di: http://127.0.0.1:5000

Akun demo:
- Admin TestinAja: `admin` / `admin123`
- Peserta Demo: `peserta` / `peserta123`

## Fitur 
1. **Etalase Produk & Katalog Paket di Beranda (`/`):**
   - Menjelaskan jasa penyelenggaraan ujian CBT "Terima Beres".
   - Perbandingan harga Paket Basic, Standard, dan Premium dengan pilihan *Soal dari Sekolah* vs *Soal dari TestinAja*.
   - Tombol WhatsApp melayang khusus CS & Paket Custom (`0877-9808-0602`).
2. **Pemesanan Paket & Invoice QRIS 24 Jam (`/order`, `/invoice/<kode>`, `/admin/orders`):**
   - Sekolah bisa langsung memesan paket katalog di web.
   - Menampilkan QRIS pembayaran dan hitung mundur 24 jam. Jika melewati 24 jam tanpa pembayaran, sistem otomatis mengubah status menjadi **Dibatalkan Otomatis**.
3. **Generate Akun Siswa Massal + Cetak PDF (`/admin/accounts`):**
   - Admin cukup tempel daftar nama siswa sekaligus, tentukan password default, dan hubungkan ke ujian.
   - Tersedia tombol **Cetak / Simpan PDF Akun** yang rapi untuk dikirim ke guru.
4. **Dashboard Siswa Lengkap (`/participant`):**
   - Menampilkan Ujian Tersedia/Terdaftar (dari Admin), Input Kode Ujian (jalur mandiri Paket Basic), Ujian Selesai, Rata-rata Nilai, Tata Tertib Anti-Cheat, dan Ganti Password.
5. **Rekap Nilai Excel, CSV, & PDF dengan Penanda Pindah Tab (`/admin/grades`):**
   - Siswa yang terdeteksi pindah tab ditandai otomatis dengan label merah dan sorotan baris di tabel web, file Excel (`.xlsx`), CSV, dan laporan PDF rapi.
