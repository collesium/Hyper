# AGENTS.md — Bulut Video Stüdyosu Kuralları

- **Yerelde render yasak:** `hyperframes render`, FFmpeg birleştirme veya Chromium önizleme yerel cihazda çalıştırılmaz.
- **Doğrulama:** Değişikliklerden sonra yalnızca `npx hyperframes lint` çalıştırılır.
- **Ses hattı:** Metinler `audio/scripts.json` içinde tutulur; bulutta `scripts/tts_hazirla.py` ile MP3 ve `audio/sureler.json` üretilir.
- **Görsel hattı:** `index.html` içinde inline SVG karakterler ve GSAP animasyonları kullanılır.
- **Yayın:** Hata yoksa `git add . && git commit -m "..." && git push` ile `main` dalına gönderilir; çıktı GitHub Actions Artifacts (`final_video.mp4`) üzerinden indirilir.
