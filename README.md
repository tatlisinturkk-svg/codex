# Caine-01 (Tkinter, Offline)

Bu proje, **API kullanmadan** çalışan yerel bir sohbet uygulamasıdır.
Kullanıcı arayüzü Tkinter ile yapılmıştır ve sohbetler kalıcı olarak SQLite veritabanında saklanır.

## Özellikler

- Yapay zekanın adı: **Caine**
- Sürüm adı: **caine-01**
- Tamamen yerel çalışma (API yok)
- Sohbetleri kalıcı kaydetme
- Eski sohbetleri tekrar açma ve geçmişi okuma
- Sohbet silme özelliği yok (kalıcılık odaklı)
- Basit yerel “zeka” katmanı:
  - Geçmiş mesaj benzerliği
  - Yerel bilgi dosyalarından içerik çekme
  - Güvenli matematik hesaplama komutu

---

## Hangi dosyaları oluşturmalısın?

Bu sürüm için temel dosyalar:

1. `caine_01_tkinter.py` → Ana uygulama dosyası
2. `caine_01_memory.db` → Otomatik oluşan veritabanı dosyası (ilk çalıştırmada)
3. `caine_01_config.json` → Son açılan sohbet bilgisi (otomatik oluşur)
4. `knowledge/` klasörü → Yerel bilgi dosyaları
5. `knowledge/caine_world.txt` → Örnek bilgi dosyası (otomatik oluşturulur)

> `db`, `config` ve `knowledge` içeriği uygulamayı ilk açtığında otomatik oluşur.

---

## Kurulum ve çalıştırma

Python 3.10+ önerilir.

```bash
python caine_01_tkinter.py
```

---

## Kullanım

- Sol panelden `+ Yeni Sohbet` ile yeni konuşma aç.
- Sağ alana mesajını yazıp **Enter** ile gönder.
- **Shift+Enter** ile alt satıra geç.
- Eski konuşmaları soldaki listeden seçip kaldığın yerden devam et.
- Hiçbir sohbet otomatik silinmez.

### Hesaplama örneği

Mesaj kutusuna şunu yaz:

```text
hesapla 12*(4+3)
```

---

## Not

Bu proje büyük dil modeli (LLM) değildir. API olmadan çalıştığı için,
“çok akıllı” davranışı kural tabanlı hafıza ve yerel bilgi arama kombinasyonuyla sağlanır.
Daha da geliştirmek için `knowledge/` klasörüne yeni `.txt` dosyaları ekleyebilirsin.
