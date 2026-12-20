#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bulut Video Stüdyosu — ses hattı betiği (AGENTS.md / GEMINI.md).

audio/scripts.json içindeki sahne metinlerini Edge-TTS ile MP3'e çevirir,
her MP3'ün süresini ölçer ve audio/sureler.json raporunu üretir.

scripts.json şeması (düz harita)::

    {
      "_voice": "tr-TR-AhmetNeural",
      "sahne1": "Birinci sahnenin seslendirme metni.",
      "sahne2": {"metin": "İkinci sahne.", "hiz": "+10%"}
    }

Anahtar adı üretilen dosyanın kimliği olur (`audio/sahne1.mp3`);
`_` ile başlayan anahtarlar metadatadır (örn. `_voice`).

Kullanım (proje kökünden)::

    python scripts/tts_hazirla.py

Gereksinim::

    pip install edge-tts

Kurallar:
  * Yerelde render, FFmpeg birleştirme ve Chromium önizleme çalıştırılmaz;
    bu betik yalnızca metin -> MP3 üretir ve süreleri raporlar.
  * Üretilen audio/*.mp3 ve audio/sureler.json git'e girmez; bulutta
    .github/workflows/render.yml her main push'ında yeniden üretir.
  * Betik ayrıca index.html içindeki <audio> klipleriyle süreleri karşılaştırır:
    konuşma süresi klip süresini aşarsa çıkış kodu 1 olur, çünkü ses kesilirdi.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

try:
    import edge_tts
except ImportError:  # pragma: no cover
    sys.exit("edge-tts kurulu değil: pip install edge-tts")

KOK = Path(__file__).resolve().parent.parent
AUDIO_DIZINI = KOK / "audio"
SCRIPTS_YOL = AUDIO_DIZINI / "scripts.json"
SURELER_YOL = AUDIO_DIZINI / "sureler.json"
INDEX_YOL = KOK / "index.html"

# --- MP3 süresi ölçümü (bağımlılık yok) -----------------------------------
# MPEG sürümü: 3 = MPEG-1, 2 = MPEG-2, 0 = MPEG-2.5
# Katman:      3 = Layer I, 2 = Layer II, 1 = Layer III
_BILGI_MPEG1 = {
    3: (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448, 0),
    2: (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384, 0),
    1: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0),
}
_BILGI_MPEG2 = {
    3: (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256, 0),
    2: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0),
    1: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0),
}
_ORNEKLEME = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def mp3_suresi(yol: Path) -> float:
    """MP3 dosyasının süresini saniye cinsinden ölçer (kare başlıklarını okuyarak)."""
    veri = yol.read_bytes()
    konum = 0
    if veri[:3] == b"ID3" and len(veri) > 10:
        etiket = ((veri[6] & 0x7F) << 21) | ((veri[7] & 0x7F) << 14)
        etiket |= ((veri[8] & 0x7F) << 7) | (veri[9] & 0x7F)
        konum = 10 + etiket

    toplam = 0.0
    kare_sayisi = 0
    while konum + 4 <= len(veri):
        if veri[konum] != 0xFF or (veri[konum + 1] & 0xE0) != 0xE0:
            konum += 1
            continue
        baslik = int.from_bytes(veri[konum : konum + 4], "big")
        surum = (baslik >> 19) & 0x03
        katman = (baslik >> 17) & 0x03
        bit_idx = (baslik >> 12) & 0x0F
        ornek_idx = (baslik >> 10) & 0x03
        dolgu = (baslik >> 9) & 0x01
        if surum == 1 or katman == 0 or bit_idx in (0, 15) or ornek_idx == 3:
            konum += 1
            continue
        ornekleme = _ORNEKLEME[surum][ornek_idx]
        tablo = _BILGI_MPEG1 if surum == 3 else _BILGI_MPEG2
        bit_hiz = tablo[katman][bit_idx] * 1000
        if bit_hiz <= 0:
            konum += 1
            continue
        if katman == 3:  # Layer I
            kare_boy = ((12 * bit_hiz) // ornekleme + dolgu) * 4
            ornek = 384
        elif katman == 2:  # Layer II
            kare_boy = (bit_hiz * 1152) // (8 * ornekleme) + dolgu
            ornek = 1152
        else:  # Layer III
            ornek = 1152 if surum == 3 else 576
            kare_boy = (bit_hiz * ornek) // (8 * ornekleme) + dolgu
        if kare_boy <= 0:
            konum += 1
            continue
        toplam += ornek / ornekleme
        kare_sayisi += 1
        konum += kare_boy

    if kare_sayisi == 0:
        raise ValueError(f"{yol.name}: MP3 kare başlığı bulunamadı")
    return round(toplam, 2)


def satirlari_oku() -> tuple[str, str, list[dict]]:
    """Düz scripts.json haritasını satır listesine çevirir."""
    veri = json.loads(SCRIPTS_YOL.read_text(encoding="utf-8"))
    ses = str(veri.get("_voice") or veri.get("varsayilan_ses") or "tr-TR-AhmetNeural")
    hiz = str(veri.get("_rate") or veri.get("varsayilan_hiz") or "+0%")
    satirlar: list[dict] = []
    for anahtar, deger in veri.items():
        if anahtar.startswith("_"):
            continue
        if isinstance(deger, str):
            icerik = {"metin": deger}
        elif isinstance(deger, dict):
            icerik = deger
        else:
            sys.exit(f"HATA: {anahtar!r} metin nesnesi değil")
        satirlar.append(
            {
                "id": str(anahtar),
                "metin": str(icerik.get("metin", "")),
                "ses": str(icerik.get("ses", ses)),
                "hiz": str(icerik.get("hiz", hiz)),
                "sahne": str(icerik.get("sahne", anahtar)),
            }
        )
    return ses, hiz, satirlar


def _nitelik(etiket: str, ad: str) -> str | None:
    eslesme = re.search(r"\b" + re.escape(ad) + r'\s*=\s*"([^"]*)"', etiket, flags=re.I)
    return eslesme.group(1) if eslesme else None


def _uret(satirlar: list[dict]) -> None:
    async def tek(satir: dict) -> None:
        yol = AUDIO_DIZINI / f'{satir["id"]}.mp3'
        iletisim = edge_tts.Communicate(satir["metin"], satir["ses"], rate=satir["hiz"])
        await iletisim.save(str(yol))

    async def hepsi() -> None:
        await asyncio.gather(*[tek(satir) for satir in satirlar])

    asyncio.run(hepsi())


def _index_kontrol(sureler: list[dict]) -> tuple[list[str], list[str], dict[str, float | None]]:
    """index.html içindeki <audio> klipleriyle üretilen süreleri karşılaştırır."""
    hatalar: list[str] = []
    uyarilar: list[str] = []
    baslangic: dict[str, float | None] = {}
    if not INDEX_YOL.exists():
        return (["index.html bulunamadı; ses videoya girmez"], uyarilar, baslangic)

    html = INDEX_YOL.read_text(encoding="utf-8")
    etiketler: dict[str, str] = {}
    for etiket in re.findall(r"<audio\b[^>]*>", html, flags=re.I):
        kimlik = _nitelik(etiket, "id") or ""
        kaynak = _nitelik(etiket, "src") or ""
        # Kimlik ya doğrudan satır id'si ya da src audio/<id>.mp3 ile eşleşir.
        eslesen = kimlik
        for satir in sureler:
            if kimlik == satir["id"] or kaynak.rstrip("/").endswith(f'{satir["id"]}.mp3'):
                eslesen = satir["id"]
                break
        if eslesen:
            etiketler[eslesen] = etiket

    for satir in sureler:
        etiket = etiketler.get(satir["id"])
        if etiket is None:
            hatalar.append(f'index.html içinde <audio> etiketi yok: {satir["id"]}.mp3 — ses videoya girmez')
            continue
        deger = _nitelik(etiket, "data-duration")
        try:
            klip_suresi = float(deger)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            hatalar.append(f'{satir["id"]}: data-duration okunamadı ({deger!r})')
            continue
        if satir["sure"] > klip_suresi + 0.05:
            hatalar.append(
                f'{satir["id"]}: konuşma {satir["sure"]} s, klip {klip_suresi} s — sesin kuyruğu kesilir'
            )
        basla = _nitelik(etiket, "data-start")
        baslangic[satir["id"]] = float(basla) if basla else None

    return hatalar, uyarilar, baslangic


def main() -> int:
    if not SCRIPTS_YOL.exists():
        print(f"HATA: {SCRIPTS_YOL.relative_to(KOK)} bulunamadı", file=sys.stderr)
        return 1

    _, _, satirlar = satirlari_oku()
    if not satirlar:
        print("HATA: scripts.json içinde hiç metin yok", file=sys.stderr)
        return 1

    gorulen: set[str] = set()
    for satir in satirlar:
        kimlik = satir["id"]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", kimlik):
            print(f"HATA: geçersiz id {kimlik!r} (harf ile başlamalı)", file=sys.stderr)
            return 1
        if kimlik in gorulen:
            print(f"HATA: yinelenen id {kimlik!r}", file=sys.stderr)
            return 1
        if not satir["metin"].strip():
            print(f"HATA: {kimlik} için metin boş", file=sys.stderr)
            return 1
        gorulen.add(kimlik)

    AUDIO_DIZINI.mkdir(parents=True, exist_ok=True)
    try:
        _uret(satirlar)
    except Exception as hata:  # ağ/endpoint hatalarını düzgün göster
        print(f"HATA: Edge-TTS sentezi başarısız: {hata}", file=sys.stderr)
        return 1

    sureler: list[dict] = []
    for satir in satirlar:
        yol = AUDIO_DIZINI / f'{satir["id"]}.mp3'
        try:
            sure = mp3_suresi(yol)
        except (OSError, ValueError) as hata:
            print(f"HATA: {hata}", file=sys.stderr)
            return 1
        sureler.append({**satir, "sure": sure})

    hatalar, uyarilar, baslangic = _index_kontrol(sureler)

    rapor = {
        "toplam_sure": round(sum(s["sure"] for s in sureler), 2),
        "satirlar": [
            {
                "id": s["id"],
                "sahne": s["sahne"],
                "mp3": f'audio/{s["id"]}.mp3',
                "sure": s["sure"],
                "baslangic": baslangic.get(s["id"]),
                "ses": s["ses"],
                "hiz": s["hiz"],
            }
            for s in sureler
        ],
    }
    SURELER_YOL.write_text(
        json.dumps(rapor, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print("Ses hattı hazır:")
    for s in sureler:
        print(f'  {s["id"]:<8} {str(s["sahne"]):<8} {s["sure"]:>6.2f} s  audio/{s["id"]}.mp3')
    print(f'  {"toplam":<8} {"":<8} {rapor["toplam_sure"]:>6.2f} s')
    print(f"Rapor: {SURELER_YOL.relative_to(KOK)}")

    for uyari in uyarilar:
        print(f"UYARI: {uyari}")
    for hata in hatalar:
        print(f"HATA: {hata}", file=sys.stderr)
    return 1 if hatalar else 0


if __name__ == "__main__":
    raise SystemExit(main())
