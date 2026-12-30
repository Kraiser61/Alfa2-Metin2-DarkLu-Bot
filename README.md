# Alfa2 Metin2 - DarkLu Bot

Ekrandaki metin taşlarını kendi kendine bulup kesen, bot kontrolü (doğrulama) pencerelerini otomatik çözen kullanımı kolay Metin2 yardımcısı.

### Kurulum Dosyası
[Buraya Tıkla ve İndir (DarkLu_Setup.exe)](https://github.com/Kraiser61/Alfa2-Metin2-DarkLu-Bot/releases/download/runtime-v1/DarkLu_Setup.exe)

> İndirdikten sonra beğenmezsen kurulum klasöründeki **`DarkLu_Kaldir.exe`** ile kolayca kaldırabilirsin.

---

## Başlamadan Önce

- **Bilgisayar ekranı açık kalmalı:** Ekran kapanırsa veya bilgisayar uyku moduna geçerse bot çalışmaz.
- **Oyun penceresi açık ve görünür olmalı:** Alfa2 penceresini simge durumuna küçültme ve üstüne başka pencere getirme.
- **Çalışırken bilgisayarda başka iş yapma:** Bot fare ve klavyeyi kendisi kullanacağı için aynı anda başka bir şeye tıklamak botu durdurur veya şaşırtır.
- **`NumLock` tuşu açık olmalı:** Kısayol tuşlarının çalışması için gerekir.
- **Alfa2'yi masaüstüne uygulama olarak ekle *(önerilir)*:** Alfa2 sitesini açıp tarayıcıdaki adres çubuğunun sağındaki **yükle** simgesinden masaüstüne kısayol olarak eklersen oyun ayrı ve temiz bir pencerede açılır. Bot bu pencerede daha düzenli ve verimli çalışır.

---

## 1. Nasıl Kurulur?

1. Yukarıdaki linkten **`DarkLu_Setup.exe`** dosyasını indir ve aç.
   - Windows *"Bilgisayarınızı korudu"* uyarısı çıkarsa **`Ek bilgi → Yine de çalıştır`** seçeneğine tıkla.
2. Kurulum klasörünü seç *(varsayılan: Masaüstü\DarkLu)* ve **`Kurulumu Başlat`** butonuna bas.
   - Gerekli her şey (Python ortamı, modeller, uygulama) otomatik indirilir; masaüstüne **`DarkLu`** kısayolu gelir.
   - İlk kurulumda ekran kartı desteği indirildiği için birkaç dakika sürebilir.
3. Sonraki günlerde sadece masaüstündeki **`DarkLu`** kısayolunu açman yeterli.

Kurulumu sessiz (arayüzsüz) yapmak için:

```powershell
DarkLu_Setup.exe --silent "C:\Users\<kullanici>\Desktop\DarkLu"
```

---

## 2. Nasıl Kullanılır?

1. **Alfa2** oyununu aç.
2. **DarkLu**'yu aç ve listeden oyun penceresini seç.
3. Sağ panelden bulunduğun **Haritayı** (`Genel` / `Sohan` / `Kızıl Orman`) ve **Menzili** (`20m` / `25m` / `30m`) seç.
4. Klavyeden **`Num 7`**'ye bas - bot çalışmaya başlar.

| Tuş | Ne Yapar? |
|---|---|
| **`Num 7`** | Botu başlatır / devam ettirir |
| **`Num 8`** | Botu tamamen durdurur |
| **`Num 9`** | Sadece izler *(tıklama yapmaz, denemek için)* |
| **`Num 4`** | Çalan alarm sesini susturur |

---

## 3. Bot Metin Keserken Ne Yapar?

- **En yakındaki metine gider:** Seçtiğin menzil içindeki en yakın metin taşına tıklayıp kırılana kadar keser.
- **Başkasının kestiğini atlar:** Canı zaten **`%95`'in altında** olan metinlere bulaşmaz, başka taş arar.
- **Hasar veremediğini bırakır:** Taşa ulaşıp **12 saniyede** canını **`%97`'nin altına** düşüremezse o taşı bırakır, yön değiştirip uzaklaşır.
- **Etrafı tarar:** Ekranda taş yoksa etrafına `360°` bakıp başka bölgeye yürür.
- **Duvardan kurtulur:** Yürürken duvara veya köşeye takılırsa otomatik yön değiştirip kurtulur.
- **Harita seçimi:**
  - **`Sohan`**: Sohan Dağı'nda kullan *(kar ve buz yaratıklarını taş sanmaması için)*.
  - **`Kızıl Orman`**: Kızıl Orman'da kullan.
  - **`Genel`**: Diğer tüm haritalarda kullan.

---

## 4. Bot Kontrollerine Nasıl Yaklaşır?

- **Oyunun içine müdahale etmez:** Oyun dosyalarını değiştirmez. Sadece ekrana bakıp senin yerine normal fare tıklaması ve tuş basışı yapar.
- **Bot kontrolünü otomatik çözer (QA):** Doğrulama ekranı açıldığında bot tıklama/tuşları bırakır ve pencereyi kendisi çözmeye çalışır:
  - Desteklenen tipler: sayı tıklama, şekil tıklama, eşya sayma, farklı olan eşya, parçayı kaydırma, oku yukarı çevirme, rakamları yazma, işlem sonucu.
  - Yanlış cevap gelirse **Geri al**'a basıp yeni soruyu tekrar çözer; pencere kapanana kadar denemeye devam eder.
  - Çözüm doğrulanmadan alarm çalmaz, bot durmaz.
- **Çözemezse alarm çalar:** QA kapalıysa veya otomatik çözüm tamamen başarısız olursa eski güvenli davranış devreye girer:
  1. Anında tüm tıklama ve tuşları bırakıp durur.
  2. Alarm çalarak sana haber verir.
  3. Sen **`Num 4`** ile sesi susturup doğrulamayı **kendin elle çözersin**.
  4. Doğrulamayı kapatınca bot birkaç saniye içinde **kaldığı yerden otomatik devam eder** (`Num 8`'e basarsan beklemeyi iptal edip durur).

---

## 5. Ne Zaman Ne Yapmalısın?

| Durum | Yapman Gereken |
|---|---|
| Alarm çalıyor | **`Num 4`**'e bas (ses susar), doğrulamayı elle çöz. Bitince bot kendi devam eder. |
| Bilgisayarı kullanacaksın | **`Num 8`**'e basıp botu durdur. |
| Farklı haritaya geçtin | Sağ panelden harita profilini değiştir *(botu kapatman gerekmez)*. |
| Yeni sürüm geldi | `DarkLu_Setup.exe`'yi tekrar çalıştır; ayarların ve harita verilerin korunur. |

---

## 6. Beğenmezsen Nasıl Kaldırılır?

1. **DarkLu** klasörünü aç *(masaüstündeki kısayola sağ tıklayıp **Dosya konumunu aç** diyebilirsin)*.
2. İçindeki **`DarkLu_Kaldir.exe`** dosyasını aç ve **`Kaldır`** butonuna bas.
3. Uygulama ve kısayolu bilgisayarından güvenle kaldırılır.

---

## Geliştirici: Repoyu Hazırlama ve Yayınlama

### Klasör Yapısı

```
main.py                  Uygulama giriş noktası
src/                     Uygulama kaynağı (GUI, state machine, QA çözücüleri)
templates/               Simgeler ve bot kontrol şablonları
models/                  ONNX modelleri (genel.onnx, kizil_orman.onnx)
maps/                    Harita navigasyon verisi
config.json              Kullanıcı ayarları
src/config.json          QA (otomatik çözüm) ayarları
requirements-cpu.txt     CPU kurulum paketleri
requirements-cuda.txt    NVIDIA/CUDA kurulum paketleri
version.json             Güncel sürüm manifesti (setup ve güncellemeler bunu okur)
tools/setup_builder/     Kurulum (DarkLu_Setup.exe) ve kaldırıcı (DarkLu_Kaldir.exe) kaynakları
tools/build_runtime.ps1  Tek seferlik runtime paketini (Python + model + harita) üretir/yayınlar
tools/yayinla_guncelleme.ps1  Sürüm yamasını (patch zip + version.json) üretir/yayınlar
```

### Gereksinimler

- Windows + .NET Framework 4.x (`csc.exe`, kurulum derlemek için)
- PowerShell 5+
- [GitHub CLI](https://cli.github.com/) (`gh auth login` yapılmış olmalı)

### 1) Kurulum ve Kaldırıcıyı Derle

```powershell
powershell -ExecutionPolicy Bypass -File tools\setup_builder\build_setup.ps1
powershell -ExecutionPolicy Bypass -File tools\setup_builder\build_uninstaller.ps1
```

- `build_setup.ps1` → `DarkLu_Setup.exe` (repodaki `.venv` ve `.python311` dahil değildir; setup bunları indirir/kurar).
- `build_uninstaller.ps1` → `DarkLu_Kaldir.exe`.

### 2) Runtime Paketini Yayınla (tek seferlik)

`.python311`, `models`, `maps`, `templates`, `config.json`, `BASLAT.bat`, `DarkLu_Kaldir.exe` dosyalarını `darklu_runtime_v1.zip` olarak paketler ve `runtime-v1` release'ine `DarkLu_Setup.exe` ile birlikte yükler:

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_runtime.ps1 -Publish
```

### 3) Yeni Sürüm Yayınla

`version.json` içindeki sürümü ve yama paketini (`darklu_patch_vX.zip`) üretir, `version.json`'u güncelleyip GitHub Release olarak yayınlar (`--latest`):

```powershell
powershell -ExecutionPolicy Bypass -File tools\yayinla_guncelleme.ps1 -Version 4.0.8 -Notes "Yenilikler..." -Publish
```

`DarkLu_Setup.exe` her kurulumda `releases/latest/download/version.json` dosyasını okuyup en güncel yamayı indirir; bu yüzden yeni sürüm yayınlandıktan sonra setup'ı tekrar derlemeye gerek yoktur. Setup, kullanıcı ayarlarını (`config.json`) ve harita verilerini (`maps/`) güncelleme sırasında korur.

### Sessiz Kurulum (test / otomasyon)

```powershell
DarkLu_Setup.exe --silent "C:\temp\DarkLuTest"
```

İşlem sonucu `%TEMP%\darklu_setup_silent.log` dosyasına yazılır (`OK ...` veya `FAIL ...`).
