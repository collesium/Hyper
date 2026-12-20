# GEMINI.md — Proje Talimatları

Bu depo **HyperFrames + Edge-TTS + GitHub Actions** tabanlı bulut video stüdyosudur.

1. Yerel cihazda kesinlikle ağır render veya tarayıcı tabanlı önizleme çalıştırma.
2. Sahne metinlerini `audio/scripts.json`, animasyon ve SVG sahnelerini `index.html` içinde tut.
3. Değişiklik sonrası doğrulama için yalnızca `npx hyperframes lint` kullan.
4. Render her zaman `.github/workflows/render.yml` üzerinden `main` push tetikleyicisiyle çalışır ve `final_video.mp4` artifact üretir.
