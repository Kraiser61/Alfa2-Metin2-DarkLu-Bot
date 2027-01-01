# Alfa2 Metin2 - DarkLu Bot

Ekrandaki metin taşlarını kendi kendine bulup kesen, bot kontrolü (doğrulama) pencerelerini otomatik çözen kullanımı kolay Metin2 yardımcısı.

### Kurulum Dosyası
[Buraya Tıkla ve İndir (DarkLu_Setup.exe)](https://github.com/Kraiser61/Alfa2-Metin2-DarkLu-Bot/releases/download/runtime-v1/DarkLu_Setup.exe)

> İndirdikten sonra beğenmezsen kurulum klasöründeki **`DarkLu_Kaldir.exe`** ile güvenle kaldırabilirsin.

---

## Başlamadan Önce

- **Bilgisayar ekranı açık kalmalı:** Ekran kapanırsa veya bilgisayar uyku moduna geçerse bot çalışmaz.
- **Oyun penceresi açık ve görünür olmalı:** Alfa2 penceresini simge durumuna küçültme.
- **Başka pencereye geçersen bot durmaz:** Oyunun dışındaki bir pencereye tıklarsan bot tuş/tıklamaları güvenle bırakıp bekler; Alfa2'ye geri dönünce kaldığı yerden otomatik devam eder. Tamamen durdurmak için **`Num 8`** veya **Durdur** butonunu kullan.
- **`NumLock` tuşu açık olmalı:** Kısayol tuşlarının çalışması için gerekir.
- **Farklı monitör / DPI desteği:** Uygulama Windows ölçeklendirmesine (`%100 – %175` DPI) otomatik uyum sağlar; elle DPI ayarı girmen gerekmez.
- **Alfa2'yi masaüstüne uygulama olarak ekle *(önerilir)*:** Alfa2 sitesini açıp tarayıcıdaki adres çubuğunun sağındaki **yükle** simgesinden masaüstüne kısayol olarak eklersen oyun ayrı ve temiz bir pencerede açılır. Bot bu pencerede daha düzenli ve verimli çalışır.

---

## 1. Nasıl Kurulur / Onarılır?

1. Yukarıdaki linkten **`DarkLu_Setup.exe`** dosyasını indir ve aç.
   - Windows *"Bilgisayarınızı korudu"* uyarısı çıkarsa **`Ek bilgi → Yine de çalıştır`** seçeneğine tıkla.
2. Kurulum klasörünü seç *(varsayılan: Masaüstü\DarkLu)* ve **`Kurulumu Başlat`** butonuna bas.
   - Gerekli her şey (Python ortamı, CUDA/GPU veya CPU paketleri, modeller, uygulama) otomatik kontrol edilip indirilir; kurulu ve sağlam bileşenler tekrar indirilmez.
   - NVIDIA ekran kartlı bilgisayarlarda PyTorch `cu124` ile uyumlu **`onnxruntime-gpu==1.24.4`** (CUDA 12) kurulup gerçek oturum testi yapılır.
   - Kurulum sırasında hem toplam ilerleme hem indirilen paketin ilerlemesi ve canlı özet günlüğü altta gösterilir.
3. Sonraki günlerde masaüstündeki **`DarkLu`** kısayolunu açman veya yeni sürüm geldiğinde uygulama içindeki **`Güncelle`** butonuna basman yeterli.
   - Güncelleme sırasında ayarların (`config.json`) ve harita verilerin (`maps/`) korunur.

Kurulumu sessiz (arayüzsüz) yapmak için:

```powershell
DarkLu_Setup.exe --silent "C:\Users\<kullanici>\Desktop\DarkLu"
```

---

## 2. Nasıl Kullanılır?

1. **Alfa2** oyununu aç.
2. **DarkLu**'yu aç ve listeden oyun penceresini seç.
3. Sağ panelden bulunduğun **Haritayı** (`Genel` / `Sohan` / `Kızıl Orman`), **Menzili** (`20m` / `25m` / `30m`), **Vazgeçme süresini** (sn), **Terk manevrasını** (açı / sn) ve **Metin Taraması** açısını (sabit `12` adım) ayarla.
4. Klavyeden **`Num 7`**'ye bas (veya **Başlat** butonuna tıkla) - bot çalışmaya başlar.

| Tuş / Buton | Ne Yapar? |
|---|---|
| **`Num 7` / Başlat** | Botu başlatır / durdurur *(aynı buton)* |
| **`Num 8`** | Botu tamamen durdurur |
| **`Num 9` / Önizleme** | Sadece canlı önizleme açar/kapatır *(tıklama yapmaz)* |
| **`Num 4` / Alarmı Sustur** | Çalan alarm sesini susturur *(elle çözünce devam eder)* |
| **Alarm Sesi** tiki | Alarm durumunda ses çıkıp çıkmayacağını açıp kapatır |
| **Hakkında** | Sağ üstte versiyon yanında; tüm buton ve ayarların kısa kullanım rehberini açar |
| **Güncelle** | GitHub'daki son sürümü kontrol eder, varsa indirip yeniden başlatır |
| **Debugger** | Sistem (`YOLO GPU/CPU`, `OCR`, `DPI`), durum, son 3 saat / 200 satır olay ve bot kontrol günlükleri |
| **Tanı Kaydet** | GPU/CUDA/ONNX/OCR, ayarlar ve son Debugger olaylarını seçtiğin yere `.txt` olarak kaydeder |

---

## 3. Bot Metin Keserken Ne Yapar?

- **En yakındaki metine gider:** Seçtiğin menzil içindeki en yakın metin taşına tıklayıp kırılana kadar keser.
- **Başkasının kestiğini atlar:** Canı zaten **`%95`'in altında** olan metinlere bulaşmaz, durur, üstteki `[X]` butonundan hedef panelini kapatıp başka taş arar.
- **Hasar veremediğini bırakır:** Taşa ulaşıp belirlediğin **Vazgeçme süresinde** (varsayılan `12 sn`) canını **`%97`'nin altına** düşüremezse karakteri durdurur, üstteki hedef panelini `[X]` ile kapatır *(dönüş/yürüme sonunda hâlâ açıksa tekrar kapatır)*, belirlediğin açı kadar dönüp yürüyerek uzaklaşır.
- **Gerçek panel doğrulaması:** OCR doğrulama açıkken yalnızca `[i][X]` simgeli gerçek üst hedef paneline kilitlenir; ekranda HP barı yokken sahte `%100` kilidi atmaz.
- **Etrafı tarar & duvardan kurtulur:** Ekranda taş yoksa sabit `12` adımda seçtiğin açı kadar dönerek tarar *(ör. `30°` ile `360°`)*, bulamazsa yürür; duvara/köşeye takılırsa otomatik yön değiştirip kurtulur.
- **Harita seçimi:**
  - **`Sohan`**: Sohan Dağı'nda kullan *(kar ve buz yaratıklarını taş sanmaması için)*.
  - **`Kızıl Orman`**: Kızıl Orman'da kullan *(`kizil_orman.onnx` modelini de devreye alır; 20–25m menzil önerilir)*.
  - **`Genel`**: Diğer tüm haritalarda kullan.

---

## 4. Bot Kontrollerine Nasıl Yaklaşır?

- **Oyunun içine müdahale etmez:** Oyun dosyalarını değiştirmez. Sadece ekrana bakıp senin yerine normal fare tıklaması ve tuş basışı yapar.
- **Bot kontrolünü otomatik çözer (QA):** Doğrulama ekranı açıldığında bot tıklama/tuşları bırakır ve pencereyi kendisi çözmeye çalışır:
  - Desteklenen tipler: sayı sıralama, şekil tıklama, eşya sayma, farklı olan eşya, parçayı kaydırma, oku yukarı çevirme, rakamları yazma, toplama/çıkarma işlemi.
  - Yanlış cevap gelirse **Geri al**'a basıp yeni soruyu tekrar çözer; pencere kapanana kadar denemeye devam eder.
  - Çözüm doğrulanmadan alarm çalmaz, bot durmaz.
- **Çözemezse alarm çalar:** QA kapalıysa veya otomatik çözüm tamamen başarısız olursa:
  1. Anında tüm tıklama ve tuşları bırakıp durur.
  2. Alarm sesi açıksa çalarak sana haber verir.
  3. Sen **`Num 4`** ile sesi susturup doğrulamayı **kendin elle çözersin**.
  4. Doğrulamayı kapatınca bot birkaç saniye içinde **kaldığı yerden otomatik devam eder** (`Num 8`'e basarsan beklemeyi iptal edip durur).

---

## 5. Ne Zaman Ne Yapmalısın?

| Durum | Yapman Gereken |
|---|---|
| Alarm çalıyor | **`Num 4`**'e bas (ses susar), doğrulamayı elle çöz. Bitince bot kendi devam eder. |
| Farklı haritaya geçtin | Sağ panelden harita profilini değiştir *(botu kapatman gerekmez)*. |
| Yeni sürüm geldi | Uygulamadaki **`Güncelle`** butonuna bas (veya `DarkLu_Setup.exe`'yi çalıştır); ayarların ve harita verilerin korunur. |
| GPU/CPU veya hata şüphesi | **Debugger → Tanı Kaydet** ile rapor alıp paylaş. |

---

## 6. Beğenmezsen Nasıl Kaldırılır?

1. **DarkLu** klasörünü aç *(masaüstündeki kısayola sağ tıklayıp **Dosya konumunu aç** diyebilirsin)*.
2. İçindeki **`DarkLu_Kaldir.exe`** dosyasını aç ve **`Kaldır`** butonuna bas.
3. Uygulama, kurulum dosyaları, geçici klasörler ve kısayolu bilgisayarından güvenle kaldırılır.

---

## Geliştirici: Repoyu Hazırlama ve Yayınlama

### Klasör Yapısı

```
main.py                  Uygulama giriş noktası
src/                     Uygulama kaynağı (GUI, state machine, detectors, diagnostics, updater, QA çözücüleri)
templates/               Simgeler ve hedef/bot kontrol şablonları
models/                  ONNX modelleri (genel.onnx, kizil_orman.onnx)
maps/                    Harita navigasyon verisi
config.json              Kullanıcı ayarları
src/config.json          QA (otomatik çözüm) ayarları
requirements-cpu.txt     CPU kurulum paketleri
requirements-cuda.txt    NVIDIA/CUDA kurulum paketleri (onnxruntime-gpu==1.24.4)
version.json             Güncel sürüm manifesti (setup ve güncellemeler bunu okur)
tools/setup_builder/     Kurulum (DarkLu_Setup.exe) ve kaldırıcı (DarkLu_Kaldir.exe) kaynakları
tools/build_runtime.ps1  Tek seferlik runtime paketini (Python + model + harita) üretir/yayınlar
tools/yayinla_guncelleme.ps1  Sürüm yamasını (patch zip + version.json) üretir/yayınlar
```

### Gereksinimler

- Windows + .NET Framework 4.x (`csc.exe`, kurulum/kaldırıcı derlemek için)
- PowerShell 5+
- [GitHub CLI](https://cli.github.com/) (`gh auth login` yapılmış olmalı)

### 1) Kurulum ve Kaldırıcıyı Derle

```powershell
powershell -ExecutionPolicy Bypass -File tools\setup_builder\build_setup.ps1
powershell -ExecutionPolicy Bypass -File tools\setup_builder\build_uninstaller.ps1
```

### 2) Runtime Paketini Güncelle

`.python311`, `models`, `maps`, `templates`, `config.json`, `BASLAT.bat`, `DarkLu_Kaldir.exe` dosyalarını `darklu_runtime_v1.zip` olarak paketler ve `runtime-v1` release'ine yükler (`--latest=false`).

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_runtime.ps1
gh release upload runtime-v1 dist\runtime\darklu_runtime_v1.zip DarkLu_Setup.exe --repo Kraiser61/Alfa2-Metin2-DarkLu-Bot --clobber
```

### 3) Yeni Sürüm Yayınla

```powershell
powershell -ExecutionPolicy Bypass -File tools\yayinla_guncelleme.ps1 -Version 4.1.8 -DepsChanged -Notes "Yenilikler..." -Publish
```

`DarkLu_Setup.exe` her kurulumda `releases/latest/download/version.json` dosyasını okuyup en güncel yamayı indirir; kullanıcı ayarları (`config.json`) ve harita verileri (`maps/`) güncelleme sırasında korunur.
