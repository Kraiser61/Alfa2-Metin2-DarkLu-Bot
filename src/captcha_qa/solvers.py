"""Test tipi algılama ve çözümleyiciler (BOT TEST ile birebir uyumlu).

Test tipleri:
  sayi      -> "Rakamlara küçükten büyüğe tıkla" (dağınık rakamlar; harfler dikkat dağıtıcı)
  sekil     -> "YEŞİL ÜÇGENE tıkla"              (renk + şekil seçimi)
  sayma     -> "Bu eşyadan kaç tane var?"        (nesne sayma + sayı tuş takımı)
  farkli    -> "Farklı olan eşyaya tıkla"
  kaydir    -> "Parçayı boşluğa kaydır"          (sürükle-bırak)
  cevir     -> "Oku yukarı çevir"                (döndürme butonları + Tamam)
  rakam_yaz -> "Resimdeki rakamları yaz"         (rakam dizisi + tuş takımı)
  islem     -> "İşlemin sonucunu yaz"            (math_expr çözücüsü kullanılır)
  soru_yok / test_degil / bilinmiyor
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .recognize import _extract


@dataclass
class Detection:
    """Tespit edilen bir öğe."""

    label: str
    center: tuple[int, int]
    box: tuple[int, int, int, int]
    confidence: float = 1.0
    kind: str = "number"  # number | letter | shape | object
    matched: bool | None = None  # sayma: referansla eşleşiyor mu
    extra: dict = field(default_factory=dict)


@dataclass
class SolveResult:
    """Tek bir testin çözüm sonucu."""

    test_type: str  # sayi | sekil | sayma | farkli | kaydir | cevir | rakam_yaz | soru_yok | test_degil
    instruction: str = ""
    detections: list[Detection] = field(default_factory=list)
    click_order: list[Detection] = field(default_factory=list)
    answer: int | None = None  # sayma / rakam_yaz testi için
    notes: list[str] = field(default_factory=list)
    elapsed_ms: int = 0
    drag_from: tuple[int, int] | None = None  # kaydir: parça merkezi
    drag_to: tuple[int, int] | None = None    # kaydir: boşluk merkezi

    @property
    def numbers(self) -> list[int]:
        return [int(d.label) for d in self.detections if d.kind == "number"]

    @property
    def letters(self) -> list[str]:
        return [d.label for d in self.detections if d.kind == "letter"]

    def actual_answer(self) -> list[int] | None:
        """Beklenen değerlerle karşılaştırılabilir gerçek sonuç."""
        if self.test_type == "sayi":
            return [int(d.label) for d in self.click_order]
        if self.test_type == "sekil":
            return [len(self.click_order)]
        if self.test_type in ("sayma", "farkli", "cevir", "rakam_yaz"):
            return [self.answer] if self.answer is not None else None
        if self.test_type == "kaydir" and self.drag_from and self.drag_to:
            return [self.drag_from[0], self.drag_from[1], self.drag_to[0], self.drag_to[1]]
        return None


# ---------- başlık okuma ve test tipi sınıflandırma ----------

import unicodedata

_TURKISH_FOLD = str.maketrans(
    "çÇğĞıİöÖşŞüÜ", "cCgGiIoOsSuU"
)


def fold(text: str) -> str:
    """Türkçe karakterleri ve aksanları (Í, É...) ASCII'ye katlar."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    return t.translate(_TURKISH_FOLD).lower()


def extract_title(pil_img, engine) -> str:
    """Görselin üst bandındaki talimat metnini bellek içi OCR ile okur.

    Küçük/düşük kontrastlı başlıklarda OCR bozulabildiği için iki ön
    işleme varyantı denenir (gri + otomatik kontrast); ilk anlamlı sonuç
    bilinen bir test tipine sınıflanıyorsa hemen döner.
    """
    from PIL import Image

    from PIL import ImageOps

    w, h = pil_img.size
    band = pil_img.crop((0, 0, w, max(20, int(h * 0.16))))
    gray = ImageOps.grayscale(band)

    def _read(variant) -> str:
        rgb = variant.convert("RGB")
        rgb = rgb.resize(
            (rgb.width * 4, rgb.height * 4), Image.Resampling.BICUBIC
        )
        if hasattr(engine, "read_title"):
            title = str(engine.read_title(rgb)).strip()
            if title:
                return title
        result = engine(rgb, use_cls=False)
        texts = [
            text
            for _box, text, score in _extract(result)
            if score >= 0.4 and text.strip()
        ]
        return " ".join(texts).strip()

    best = ""
    for variant in (gray, ImageOps.autocontrast(gray)):
        try:
            title = _read(variant)
        except Exception:
            title = ""
        if not title:
            continue
        if not best:
            best = title
        if classify_test_type(title) != "bilinmiyor":
            return title
    return best


def classify_test_type(instruction: str) -> str:
    """Talimat metninden test tipini tahmin eder.

    Sıralama önemli: "Resimdeki rakamları yaz" içinde de "rakam" geçer,
    bu yüzden önce o kontrol edilir. "Rakamlara küçükten büyüğe tıkla"
    ise sayi tipine düşer.
    """
    t = fold(instruction)
    # mağaza / çevrimdışı ekranları, oyun içi paneller ve DarkLu arayüzü bot kontrol testi değildir
    if any(k in t for k in ("magaza", "cevrimdisi", "cevrim disi", "kalan sure",
                            "bakiye", "deposu", "isinlan", "oyun penceresi",
                            "metin tasi modu", "tarifler", "uretim", "simya",
                            "lonca", "beceri", "karakter", "envanter",
                            "arkadas", "secenekler")):
        return "test_degil"
    if "fark" in t and ("esya" in t or "olan" in t):
        return "farkli"
    if "kaydir" in t or ("parca" in t and "bosluk" in t):
        return "kaydir"
    if ("oku" in t and "yukari" in t) or "yukari cevir" in t:
        return "cevir"
    if ("resimdeki" in t and "rakam" in t) or ("rakam" in t and "yaz" in t) or (("resimdeki" in t or "pesimdeki" in t) and "yaz" in t):
        return "rakam_yaz"
    if any(k in t for k in ("islemin sonucunu", "islem sonucunu", "sonucunu yaz", "islemin sonucu")) or ("islem" in t and "sonuc" in t) or ("sonuc" in t and ("yaz" in t or "yat" in t or "yal" in t)):
        return "islem"
    if any(k in t for k in ("kucukten", "buyuge", "buyukten", "kucuge", "rakam", "sayi")):
        return "sayi"
    if any(k in t for k in ("kac tane", "kac adet", "kactane", "tane")) or ("esyadan" in t and ("kac" in t or "tine" in t or "var" in t)):
        return "sayma"
    if any(k in t for k in ("ucgen", "kare", "daire", "cember", "yuvarlak", "yildiz",
                            "besgen", "altigen", "dikdortgen")):
        return "sekil"
    return "bilinmiyor"


# ---------- yardımcılar ----------

def dialog_field(pil_img, seed=None):
    """Soru penceresinin iç bölgesini (maske + kutu) bulur.

    1) Tohum noktasından toleranslı dolgu ile iç arka planı bulur
       (çerçeve sınır oluşturur, dış sahne girmez).
    2) İçerideki parlak "delikler" (şekiller, eşyalar) alana dahil edilir;
       dış sahnedeki parlak öğeler (hasar yazıları vb.) elenir.

    Sonuç saçmasa (None, None) döner — çağıran kısıtlamayı atlar.
    """
    import cv2
    import numpy as np

    arr = np.array(pil_img.convert("RGB"))
    h, w = arr.shape[:2]
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    # aday tohumlar: verilen + dikey/yatay tarama (tohum şekle denk
    # gelirse bir sonrakini dene)
    seeds = []
    if seed is not None:
        seeds.append((int(seed[0]), int(seed[1])))
    seeds += [(w // 2, int(h * f)) for f in (0.30, 0.38, 0.45, 0.55, 0.65)]
    seeds += [(int(w * 0.30), int(h * 0.50)), (int(w * 0.70), int(h * 0.50))]

    interior = None
    for sx, sy in seeds:
        sx = max(0, min(sx, w - 1))
        sy = max(0, min(sy, h - 1))
        flood = np.zeros((h + 2, w + 2), np.uint8)
        try:
            cv2.floodFill(gray, flood, (sx, sy), 255,
                          loDiff=40, upDiff=40,
                          flags=4 | cv2.FLOODFILL_MASK_ONLY)
        except cv2.error:
            continue
        cand = flood[1:-1, 1:-1] > 0
        frac = float(cand.mean())
        if 0.15 <= frac <= 0.90:
            interior = cand
            break
    if interior is None:
        return None, None

    # 2) dış bölge: tersin köşesinden dolgu (sahne + çerçeve parlak halkası)
    inv = (~interior).astype(np.uint8)
    ff = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(inv, ff, (0, 0), 255, flags=4 | cv2.FLOODFILL_MASK_ONLY)
    ext = ff[1:-1, 1:-1] > 0

    # alan = iç arka plan + içeride kalan parlak delikler
    field = np.where(ext & (~interior), 0, 255).astype(np.uint8)
    frac = float(field.mean()) / 255.0
    if not (0.15 <= frac <= 0.98):
        return None, None
    ys, xs = np.where(field > 0)
    box = (int(xs.min()), int(ys.min()),
           int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))
    return field, box

def _is_order_badge(rgb, hsv, box, glyph_mask, dialog_w: int = 316) -> bool:
    """Detect Alfa2's circular pale-yellow clicked-order badge (1..9) on 'sayi' captchas."""
    import cv2
    import numpy as np

    bx, by, bw, bh = box
    scale = max(0.5, float(dialog_w) / 316.0)
    min_sz = 12.0 * scale
    max_sz = 34.0 * scale
    if not (min_sz <= bw <= max_sz and min_sz <= bh <= max_sz):
        return False
    aspect = float(bw) / max(1.0, float(bh))
    if not (0.82 <= aspect <= 1.22):
        return False
    mask_fill = float((glyph_mask > 0).mean())
    if mask_fill < 0.55:
        return False
    cnts, _ = cv2.findContours(glyph_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return False
    c = max(cnts, key=cv2.contourArea)
    area = cv2.contourArea(c)
    peri = cv2.arcLength(c, True)
    if peri <= 0:
        return False
    circ = (4.0 * np.pi * area) / (peri * peri)
    if circ < 0.78:
        return False
    p_hsv = hsv[by:by + bh, bx:bx + bw]
    if p_hsv.size == 0:
        return False
    yellow = (
        (p_hsv[..., 0] >= 15) & (p_hsv[..., 0] <= 34)
        & (p_hsv[..., 1] >= 75) & (p_hsv[..., 1] <= 198)
        & (p_hsv[..., 2] >= 190)
    )
    return float(yellow.mean()) >= 0.42


def find_order_badges(pil_img) -> list[tuple[int, int, int, int]]:
    """Return bounding boxes (x, y, w, h) of circular yellow clicked-order badges in the dialog."""
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    yellow = (
        (hsv[..., 0] >= 15) & (hsv[..., 0] <= 34)
        & (hsv[..., 1] >= 75) & (hsv[..., 1] <= 198)
        & (hsv[..., 2] >= 190)
    ).astype(np.uint8) * 255
    yellow[:int(h * 0.17), :] = 0
    yellow[int(h * 0.80):, :] = 0
    closed = cv2.morphologyEx(
        yellow, cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)),
    )
    scale = max(0.5, float(w) / 316.0)
    min_sz = 12.0 * scale
    max_sz = 34.0 * scale
    badges: list[tuple[int, int, int, int]] = []
    for c in cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        bx, by, bw, bh = cv2.boundingRect(c)
        if not (min_sz <= bw <= max_sz and min_sz <= bh <= max_sz):
            continue
        aspect = float(bw) / max(1.0, float(bh))
        if not (0.82 <= aspect <= 1.22):
            continue
        area = cv2.contourArea(c)
        peri = cv2.arcLength(c, True)
        if peri <= 0:
            continue
        circ = (4.0 * np.pi * area) / (peri * peri)
        if circ < 0.78:
            continue
        fill = float((yellow[by:by + bh, bx:bx + bw] > 0).mean())
        if fill >= 0.42:
            badges.append((bx, by, bw, bh))
    return badges


def _glyph_crops(pil_img) -> list[tuple[tuple[int, int, int, int],
                                         "np.ndarray"]]:
    """Renkli, parlak tekil glifleri bulur (dağınık rakamlar/harfler).

    İki aşamalı:
      1) Tohum: 5x5 elips açma işlemi ince dalgalı çizgileri siler,
         geriye glif çekirdekleri kalır (çizgiyle birleşen glifler
         buradan bulunur).
      2) Çıkarma: her tohumun çevresi genişletilir, ham maske içinde
         tohum rengine uzak pikseller (dalgalı çizgi) ayıklanır,
         en yakın büyük bileşen saf glif olarak alınır.

    Döndürür: [(sıkı_kutu, kutu_içi_glif_maskesi), ...]
    """
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    V, S = hsv[..., 2], hsv[..., 1]
    mask = ((V > 90) & (S > 60)).astype(np.uint8) * 255

    mask[: int(h * 0.17), :] = 0  # başlık bandı
    mask[int(h * 0.80):, :] = 0  # alt buton bandı

    opened = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))

    def glyph_like(contours):
        out = []
        for c in contours:
            area = cv2.contourArea(c)
            if not (50 <= area <= 9000):
                continue
            x, y, cw, ch = cv2.boundingRect(c)
            if not (8 <= cw <= 90 and 8 <= ch <= 90):
                continue
            # uzun/ince = dalgalı çizgi parçası
            if max(cw, ch) / max(1, min(cw, ch)) > 3.2:
                continue
            # seyrek dolgu = çizgi artığı (glifler daha dolu)
            if area / max(1, cw * ch) < 0.25:
                continue
            out.append((area, c, (x, y, cw, ch)))
        return out

    seeds = glyph_like(cv2.findContours(opened, cv2.RETR_EXTERNAL,
                                        cv2.CHAIN_APPROX_SIMPLE)[0])
    seeds += glyph_like(cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                         cv2.CHAIN_APPROX_SIMPLE)[0])
    seeds.sort(key=lambda t: t[0], reverse=True)

    margin = 14
    kept = []
    centers: list[tuple[int, int]] = []
    for _area, _c, (x, y, cw, ch) in seeds:
        cx, cy = x + cw // 2, y + ch // 2
        if any(abs(cx - sx) < 14 and abs(cy - sy) < 14
               for sx, sy in centers):
            continue

        # genişletilmiş bölge
        rx0, ry0 = max(0, x - margin), max(0, y - margin)
        rx1, ry1 = min(w, x + cw + margin), min(h, y + ch + margin)
        roi = img[ry0:ry1, rx0:rx1].astype(np.float32)
        roi_mask = mask[ry0:ry1, rx0:rx1]

        # referans renk: tohum kutusundaki ham maske pikselleri
        seed_px = img[y:y + ch, x:x + cw].astype(np.float32)[
            mask[y:y + ch, x:x + cw] > 0]
        if len(seed_px) < 10:
            continue
        ref = np.median(seed_px, axis=0)
        dist = np.linalg.norm(roi - ref, axis=2)
        cleaned = ((roi_mask > 0) & (dist < 70)).astype(np.uint8)

        # büyük bileşenleri bul, tohum merkezine en yakınıni al
        n, labels, stats, cents = cv2.connectedComponentsWithStats(
            cleaned, connectivity=8)
        best = None
        best_key = None
        for i in range(1, n):
            area_i = stats[i, cv2.CC_STAT_AREA]
            bw_i = stats[i, cv2.CC_STAT_WIDTH]
            bh_i = stats[i, cv2.CC_STAT_HEIGHT]
            if area_i < 60:
                continue
            if area_i / max(1, bw_i * bh_i) < 0.22:
                continue  # seyrek = çizgi artığı
            d = float(np.hypot(cents[i][0] - (cx - rx0),
                               cents[i][1] - (cy - ry0)))
            key = (d, -area_i)  # önce yakınlık, sonra büyük alan
            if best_key is None or key < best_key:
                best_key = key
                best = i
        if best is None:
            continue

        comp = ((labels == best) * 255).astype(np.uint8)
        xs = np.where(comp.any(axis=0))[0]
        ys = np.where(comp.any(axis=1))[0]
        bx0, bx1 = int(xs.min()), int(xs.max()) + 1
        by0, by1 = int(ys.min()), int(ys.max()) + 1
        tight = (rx0 + bx0, ry0 + by0, bx1 - bx0, by1 - by0)
        glyph_mask = comp[by0:by1, bx0:bx1]

        kept.append((tight, glyph_mask))
        centers.append((cx, cy))

    # sonuçlar aynı glife ait olabilir (tohum merkezleri ayrık kaldıysa):
    # kutuları kesişenleri alanca büyüğüyle tekilleştir
    kept.sort(key=lambda t: int((t[1] > 0).sum()), reverse=True)
    final = []
    for box, gmask in kept:
        x0, y0, bw, bh = box
        dup = False
        for fbox, _ in final:
            fx0, fy0, fw, fh = fbox
            ow = max(0, min(x0 + bw, fx0 + fw) - max(x0, fx0))
            oh = max(0, min(y0 + bh, fy0 + fh) - max(y0, fy0))
            inter = ow * oh
            if inter > 0.45 * min(bw * bh, fw * fh):
                dup = True
                break
        if not dup:
            # Skip Alfa2's circular pale-yellow clicked-order badges (e.g. (1), (2)),
            # which OCR otherwise misreads as digit '0' with 0.99 confidence.
            if _is_order_badge(img, hsv, box, gmask, dialog_w=w):
                continue
            final.append((box, gmask))
    return final


_CONFUSABLE = {  # OCR'un sık karıştırdığı rakam -> harf çiftleri
    "2": ["Z", "z"], "5": ["S"], "8": ["B"], "6": ["G", "b"],
    "0": ["O"], "1": ["I", "l"], "4": ["A"], "9": ["g"], "3": ["8"],
    "7": ["T"],
}

_FONT_FILES = [
    r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\ariali.ttf",
    r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\times.ttf",
    r"C:\Windows\Fonts\timesi.ttf", r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\segoeuii.ttf", r"C:\Windows\Fonts\verdana.ttf",
    r"C:\Windows\Fonts\comic.ttf", r"C:\Windows\Fonts\georgia.ttf",
    r"C:\Windows\Fonts\georgiai.ttf", r"C:\Windows\Fonts\trebuc.ttf",
    r"C:\Windows\Fonts\trebucit.ttf", r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\calibrii.ttf",
    r"C:\Windows\Fonts\tahoma.ttf", r"C:\Windows\Fonts\impact.ttf",
    r"C:\Windows\Fonts\cour.ttf", r"C:\Windows\Fonts\bookos.ttf",
]
_TPL_CACHE: dict = {}


def _normalize_mask(mask, size: int = 64):
    """Glif maskesini kareye ortalanmış64x64 ikili diziye çevirir."""
    import numpy as np
    from PIL import Image

    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        return np.zeros((size, size), np.uint8)
    sub = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    hh, ww = sub.shape
    scale = size / max(hh, ww)
    nh = max(1, int(round(hh * scale)))
    nw = max(1, int(round(ww * scale)))
    im = Image.fromarray((sub > 0).astype(np.uint8) * 255).resize(
        (nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("L", (size, size), 0)
    canvas.paste(im, ((size - nw) // 2, (size - nh) // 2))
    return (np.array(canvas) > 90).astype(np.uint8)


def _template_bank(chars: str) -> dict:
    """İstenen karakterler için şablon bankası (yavaş, önbellekli)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    out = {}
    for ch in chars:
        if ch in _TPL_CACHE:
            out[ch] = _TPL_CACHE[ch]
            continue
        tpls = []
        for fp in _FONT_FILES:
            for size in (90, 140):
                try:
                    font = ImageFont.truetype(fp, size)
                except OSError:
                    continue
                im = Image.new("L", (size * 3, size * 3), 255)
                ImageDraw.Draw(im).text((size, size // 2), ch,
                                        font=font, fill=0)
                m = (np.array(im) < 128).astype(np.uint8)
                tpls.append(_normalize_mask(m))
        _TPL_CACHE[ch] = tpls
        out[ch] = tpls
    return out


def _template_scores(glyph_mask, chars) -> dict:
    """Glifin her karaktere en yüksek IoU puanı."""
    import numpy as np

    q = _normalize_mask(glyph_mask)
    if not q.any():
        return {c: 0.0 for c in chars}
    bank = _template_bank(chars)
    scores = {}
    for ch in chars:
        best = 0.0
        for t in bank[ch]:
            u = np.logical_or(q, t).sum()
            if not u:
                continue
            best = max(best, float(np.logical_and(q, t).sum()) / float(u))
        scores[ch] = best
    return scores


def _template_best(glyph_mask) -> tuple[str, float]:
    """OCR hiç okuyamazsa şablonla en iyi karakter."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    scores = _template_scores(glyph_mask, chars)
    best = max(scores, key=scores.get)
    return best, scores[best]


def _classify_glyph(pil_img, box, glyph_mask, engine, return_alts: bool = False):
    """Tek glifi büyütüp OCR ile rakam/harf olarak sınıflandırır.

    glyph_mask: kutu içindeki saf glif pikselleri (255 = glif).

    Strateji:
      1) "yumuşak" varyant (anti-alias korunur) iki ölçekte denenir.
      2) Emin olunmayan sonuçlar için "konturlu" ve "sert siyah"
         varyantları denenir.
      3) Hâlâ emin olunamayan rakamlar şablon eşleştirmesiyle
         bilinen karıştırma çiftine (ör. 2/Z) karşı sınanır.
      4) Hiç okunamazsa şablonun en iyi tahmini alınır.

    Döndürür: (etiket, tür, güven) — veya return_alts=True ise
    (etiket, tür, güven, alternatif_rakam_adayları).
    """
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    x, y, w, h = box
    pad = 6
    W, H = pil_img.size
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    crop = np.array(pil_img.crop((x0, y0, x1, y1)))

    # maskeyi pad ile taşı
    full_mask = np.zeros(crop.shape[:2], dtype=np.uint8)
    ph, pw = min(h, crop.shape[0]), min(w, crop.shape[1])
    full_mask[pad:pad + ph, pad:pad + pw] = glyph_mask[:ph, :pw]

    # --- varyantlar ---
    arr = crop.astype(np.float32)
    if full_mask.any():
        ref = np.median(arr[full_mask > 0], axis=0)
        dist = np.linalg.norm(arr - ref, axis=2)
        soft = np.where((dist < 110)[..., None], crop,
                        np.array([255, 255, 255], np.uint8))
    else:
        soft = crop

    dil = cv2.dilate(full_mask, np.ones((3, 3), np.uint8))
    outline = ((dil > 0) & (full_mask == 0)).astype(np.uint8) * 255
    konturlu = np.where((full_mask > 0) | (outline > 0), 0,
                        255).astype(np.uint8)
    sert = np.where(full_mask > 0, 0, 255).astype(np.uint8)

    variants = {
        "yumuşak": (soft, (5, 8)),
        "konturlu": (konturlu, (5,)),
        "sert": (sert, (5,)),
    }

    def ocr_once(src, scale):
        im = Image.fromarray(src.astype("uint8"))
        im = im.resize((im.width * scale, im.height * scale),
                       Image.Resampling.LANCZOS)
        if im.mode != "RGB":
            im = im.convert("RGB")
        im = ImageOps.expand(im, border=24, fill=(255, 255, 255))
        # Tek glif kırpımında tespit (det) aşaması gereksiz ve yavaş;
        # yalnızca tanıma (rec) çalıştır (~0.02s/kırpım).
        try:
            result = engine(im, use_det=False, use_cls=False)
        except TypeError:
            result = engine(im, use_cls=False)
        items = [
            (text.strip(), score)
            for _box, text, score in _extract(result)
            if text.strip()
        ]
        if not items:
            return ("", "none", 0.0)
        items.sort(key=lambda t: (len(t[0]), -t[1]))
        text, score = items[0]
        if len(text) == 1 and text.isdigit():
            return (text, "number", float(score))
        if len(text) == 1 and text.isalpha() and text.isascii():
            return (text.upper() if text.islower() else text,
                    "letter", float(score))
        if text.isdigit() and len(text) <= 2:
            return (text, "number", float(score))
        return ("", "none", float(score))

    all_cands: list[tuple[str, str, float]] = []

    def run(names):
        best = ("", "none", 0.0)
        for name in names:
            src, scales = variants[name]
            for s in scales:
                cand = ocr_once(src, s)
                if cand[0]:
                    all_cands.append(cand)
                if cand[2] > best[2]:
                    best = cand
        return best

    def _pack(lbl: str, knd: str, cnf: float):
        if not return_alts:
            return (lbl, knd, cnf)
        alt_map: dict[str, float] = {}
        for c_lbl, c_knd, c_cnf in all_cands:
            if c_knd == "number" and c_lbl.isdigit() and len(c_lbl) == 1 and c_lbl != lbl:
                if c_cnf > alt_map.get(c_lbl, -1.0):
                    alt_map[c_lbl] = float(c_cnf)
        alts = sorted(alt_map.items(), key=lambda t: t[1], reverse=True)
        return (lbl, knd, cnf, alts)

    best = run(["yumuşak"])
    if best[2] < 0.96:
        better = run(["konturlu", "sert"])
        # Farklı bir etiket yalnızca belirgin farkla (>=0.08) kazanabilir:
        # aksi halde temiz renkli "yumuşak" okuma korunur. Örn. '3'
        # yumuşakta '3' (0.95), sertte 'J' (0.97) -> '3' kalır.
        if (better[2] > best[2] + 0.08
                or (better[0] == best[0] and better[2] > best[2])
                or best[1] == "none"):
            best = better

    # Düşük güvenli karışabilir harf (9->S, 2->Z, 5->S, 3->J...) yerine aynı
    # glif için OCR'ın rakam adayı varsa rakamı tercih et.
    if best[1] == "letter" and best[0] in _DIGIT_FROM_LETTER and best[2] < 0.92:
        digit_cands = [c for c in all_cands
                       if c[1] == "number" and c[0].isdigit() and len(c[0]) == 1
                       and c[2] >= best[2] - 0.15]
        if digit_cands:
            best = max(digit_cands, key=lambda c: c[2])

    # --- emin olunamayan rakam: şablonla bilinen karıştırma çiftini sına ---
    if best[1] == "number" and best[2] < 0.85:
        for rival in _CONFUSABLE.get(best[0], []):
            scores = _template_scores(glyph_mask, (best[0], rival))
            if scores.get(rival, 0.0) > scores.get(best[0], 0.0) + 0.12:
                kind = "letter" if rival.isalpha() else "number"
                return _pack(rival, kind, best[2])

    # --- hiç okunamadı: şablonun en iyi tahmini ---
    if best[1] == "none":
        ch, sc = _template_best(glyph_mask)
        if ch.isdigit():
            return _pack(ch, "number", sc)
        return _pack(ch, "letter", sc)
    return _pack(best[0], best[1], best[2])


# ---------- test tipi 1: sayı sıralama ----------

def _digit_vs_letter_margin(glyph_mask, predicted_digit: str) -> float:
    """Measure how much better glyph_mask matches predicted_digit than the best letter (A-Z)."""
    if not predicted_digit or len(predicted_digit) != 1 or not predicted_digit.isdigit():
        return -1.0
    try:
        d_sc = _template_scores(glyph_mask, predicted_digit).get(predicted_digit, 0.0)
        l_scores = _template_scores(glyph_mask, "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        max_l = max(l_scores.values()) if l_scores else 0.0
        return float(d_sc - max_l)
    except Exception:
        return 0.0


def solve_numbers(pil_img, engine) -> SolveResult:
    """Dağınık rakamları bulur, küçükten büyüğe tıklama sırası üretir.

    Alfa2 kuralları:
      - 'Rakamlara küçükten büyüğe tıkla' testinde her zaman 4 rakam + 3 harf vardır.
      - Bu 4 rakamın tamamı birbirinden FARKLI olmak zorundadır.
      - 4'ten fazla rakam adayı okunursa veya tekrar eden rakam varsa, güven +
        şablon ayırt etme skoru en güçlü benzersiz adaylar tutulur; zayıf tekrar
        eden aday güçlü bir farklı alternatif rakamla çözülemiyorsa elenir.
    """
    import time

    started = time.perf_counter()
    result = SolveResult(test_type="sayi")

    raw_items: list[tuple[Detection, object, list[tuple[str, float]]]] = []
    for box, glyph_mask in _glyph_crops(pil_img):
        label, kind, conf, alts = _classify_glyph(pil_img, box, glyph_mask, engine, return_alts=True)
        if kind == "none":
            continue
        x, y, w, h = box
        det = Detection(
            label=label,
            center=(x + w // 2, y + h // 2),
            box=(x, y, x + w, y + h),
            confidence=conf,
            kind=kind,
        )
        raw_items.append((det, glyph_mask, alts))

    digits_triple = [(d, gm, alts) for d, gm, alts in raw_items if d.kind == "number"]
    letters = [d for d, _gm, _alts in raw_items if d.kind == "letter"]

    # Kesin kural: 4 rakamın hepsi birbirinden FARKLI olmalıdır
    pruned: list[Detection] = []
    dedup_fixes: list[str] = []
    has_dup = len({d.label for d, _gm, _alts in digits_triple}) < len(digits_triple)
    if len(digits_triple) > 4 or has_dup:
        scored = []
        for d, gm, alts in digits_triple:
            margin = _digit_vs_letter_margin(gm, d.label)
            rank = float(d.confidence) + 0.35 * margin
            scored.append((rank, d, gm, alts))
        scored.sort(key=lambda t: t[0], reverse=True)

        kept: list[Detection] = []
        used_labels: set[str] = set()
        deferred_dups: list[tuple[float, Detection, object, list[tuple[str, float]]]] = []
        for rank, d, gm, alts in scored:
            if d.label not in used_labels and len(kept) < 4:
                kept.append(d)
                used_labels.add(d.label)
            elif d.label in used_labels:
                deferred_dups.append((rank, d, gm, alts))
            else:
                d.kind = "letter"
                pruned.append(d)
                letters.append(d)

        # Tekrar eden zayıf aday(lar) için güçlü farklı alternatif rakam varsa kurtar
        for _rank, d, _gm, alts in deferred_dups:
            if len(kept) >= 4:
                d.kind = "letter"
                pruned.append(d)
                letters.append(d)
                continue
            alt_hit = next(
                ((al, ac) for al, ac in alts if al not in used_labels and ac >= 0.55),
                None,
            )
            if alt_hit is not None:
                old_lbl = d.label
                d.label = alt_hit[0]
                d.confidence = alt_hit[1]
                kept.append(d)
                used_labels.add(d.label)
                dedup_fixes.append(f"{old_lbl}->{d.label}({d.confidence:.2f})")
            else:
                d.kind = "letter"
                pruned.append(d)
                letters.append(d)
        digits = kept
    else:
        digits = [d for d, _gm, _alts in digits_triple]

    # rakamlar küçükten büyüğe; eşit değerlerde soldan sağa
    digits.sort(key=lambda d: (int(d.label), d.center[0]))
    letters.sort(key=lambda d: d.center[0])

    result.detections = digits + letters
    result.click_order = digits
    if dedup_fixes:
        result.notes.append("tekrar eden rakam düzeltildi: " + ", ".join(dedup_fixes))
    if pruned:
        result.notes.append(
            "4 farklı rakam kuralı gereği elendi: "
            + ", ".join(f"{d.label}({d.confidence:.2f})" for d in pruned)
        )
    if letters:
        result.notes.append(
            "harf olarak okunanlar (tıklanmayacak): "
            + ", ".join(d.label for d in letters)
        )
    if len(digits) != 4:
        result.notes.append(f"eksik/uyumsuz rakam sayısı: {len(digits)}/4")
    elif len({d.label for d in digits}) != 4:
        result.notes.append("tekrar eden rakam algılandı; 4 farklı rakam bekleniyor")
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


def find_confirm_button(pil_img, engine) -> tuple[int, int] | None:
    """Alt-sağ bölgede 'Onay' / 'Tamam' / 'OK' butonu varsa merkezini döndürür.

    'Geri al' butonunu ASLA seçmez.
    """
    from PIL import Image, ImageOps

    w, h = pil_img.size
    x0, y0 = int(w * 0.48), int(h * 0.78)
    crop = pil_img.crop((x0, y0, w, h))
    if crop.size[0] < 20 or crop.size[1] < 12:
        return None
    up = ImageOps.autocontrast(crop).resize(
        (crop.width * 3, crop.height * 3), Image.Resampling.LANCZOS
    )
    try:
        res = engine(up, use_cls=False)
    except Exception:
        return None
    for box, text, score in _extract(res):
        if score < 0.45:
            continue
        t = fold(text).strip()
        if "geri" in t:
            continue
        if any(k in t for k in ("onay", "tamam", "gonder")) or t == "ok":
            bx1, by1, bx2, by2 = box
            cx = int(round(x0 + (bx1 + bx2) / 6.0))
            cy = int(round(y0 + (by1 + by2) / 6.0))
            return (cx, cy)
    return None


# ---------- test tipi 2: renk + şekil seçimi ----------

_COLOR_RANGES = {  # OpenCV HSV H aralığı (0-179)
    "yesil": [(40, 80)],
    "turkuaz": [(80, 98)],
    "kirmizi": [(0, 10), (170, 179)],
    "mavi": [(92, 128)],
    "sari": [(20, 35)],
    "mor": [(125, 155)],
    "turuncu": [(10, 20)],
    "pembe": [(155, 170)],
}

_COLOR_WORDS = {
    "yesil": "yesil", "turkuaz": "turkuaz", "kirmizi": "kirmizi", "kırmızı": "kirmizi",
    "mavi": "mavi", "sari": "sari", "sarı": "sari",
    "mor": "mor", "turuncu": "turuncu", "pembe": "pembe",
}

_SHAPE_WORDS = {
    "ucgen": "triangle", "üçgen": "triangle",
    "kare": "square", "daire": "circle", "cember": "circle", "yuvarlak": "circle",
    "yildiz": "star", "yıldız": "star",
    "besgen": "pentagon", "beşgen": "pentagon",
    "altigen": "hexagon", "altıgen": "hexagon",
    "dikdortgen": "rectangle", "dikdörtgen": "rectangle",
}


def parse_shape_instruction(instruction: str) -> tuple[str, str]:
    """Talimattan (renk, şekil) çiftini çıkarır; bulunamazsa varsayılan."""
    t = fold(instruction)
    color = "yesil"
    shape = "triangle"
    for word, key in _COLOR_WORDS.items():
        if fold(word) in t:
            color = key
            break
    for word, key in _SHAPE_WORDS.items():
        if fold(word) in t:
            shape = key
            break
    return color, shape


def _shape_fill_score(contour, shape: str, img_shape=None) -> float:
    """Konturu hedef şekle benzerlik puanı (0-1) ile değerlendirir.

    img_shape verilirse (h, w), görselin büyük kısmını kaplayan uzun
    şeritler vb. sahte adaylar boyut kontrolüyle elenir.
    """
    import cv2

    area = cv2.contourArea(contour)
    if area < 50:
        return 0.0
    x, y, cw, ch = cv2.boundingRect(contour)
    if img_shape is not None:
        ih, iw = img_shape[:2]
        if cw > 0.7 * iw or ch > 0.7 * ih:
            return 0.0  # görselin neredeyse tamamını kaplayan öğe
        if area > 0.20 * iw * ih:
            return 0.0
    if shape == "triangle":
        if max(cw, ch) > 2.5 * max(1, min(cw, ch)):
            return 0.0  # uzun şerit üçgen değil
        peri = cv2.arcLength(contour, True)
        for eps in (0.02, 0.03, 0.04, 0.06):
            approx = cv2.approxPolyDP(contour, eps * peri, True)
            if len(approx) == 3:
                # alan / çevreleyen dikdörtgen alanı ~0.5 üçgen için
                return min(1.0, area / max(1.0, 0.45 * cw * ch))
        return 0.0
    peri = cv2.arcLength(contour, True)
    if shape in ("square", "rectangle"):
        # minAreaRect dönmeye duyarlı değildir: gerçek kenar oranı ve doluluk
        try:
            (_rcx, _rcy), (rw, rh), _ang = cv2.minAreaRect(contour)
        except cv2.error:
            return 0.0
        if rw <= 0 or rh <= 0:
            return 0.0
        rect_fill = area / (rw * rh)
        raspect = min(rw, rh) / max(rw, rh)
        if rect_fill < 0.82:
            return 0.0
        if shape == "square":
            if raspect < 0.80:
                return 0.0
        else:
            if raspect > 0.80 or raspect < 0.15:
                return 0.0
        # küçük/anti-aliasing'li şekillerde tek eps yetmez; birkaç eps dene
        for eps in (0.02, 0.03, 0.04, 0.05, 0.06, 0.07):
            approx = cv2.approxPolyDP(contour, eps * peri, True)
            if len(approx) == 4:
                return float(max(0.6, min(1.0, 0.55 + 0.45 * rect_fill)))
        return 0.0
    if shape in ("pentagon", "hexagon"):
        n = 5 if shape == "pentagon" else 6
        hull_area = cv2.contourArea(cv2.convexHull(contour))
        if hull_area <= 0:
            return 0.0
        solidity = area / hull_area
        if solidity < 0.80:
            return 0.0
        for eps in (0.012, 0.015, 0.02, 0.025, 0.03, 0.04, 0.05):
            approx = cv2.approxPolyDP(contour, eps * peri, True)
            if len(approx) == n:
                return float(max(0.6, min(1.0, 0.55 + 0.45 * solidity)))
        return 0.0
    if shape == "circle":
        if peri <= 0:
            return 0.0
        circularity = 4 * 3.14159 * area / (peri * peri)
        if circularity < 0.6:
            return 0.0
        # kare/üçgen/beşgen/altıgen de yuvarlak sayılabilir; köşe sayısı
        # 7+ olmayan (belirgin köşeli) konturlar daire değildir
        approx = cv2.approxPolyDP(contour, 0.025 * peri, True)
        if 3 <= len(approx) <= 6:
            return 0.0
        return float(max(0.0, min(1.0, circularity)))
    if shape == "star":
        # Beş köşeli yıldız: gövde dışbükey örtüye göre oyuk (solidity
        # ~0.45-0.70) ve 5 derin çentik (convexity defect) verir.
        hull = cv2.convexHull(contour)
        hull_area = cv2.contourArea(hull)
        if hull_area <= 0:
            return 0.0
        solidity = area / hull_area
        if not (0.25 <= solidity <= 0.80):
            return 0.0
        peri = cv2.arcLength(contour, True)
        try:
            hull_idx = cv2.convexHull(contour, returnPoints=False)
            defects = cv2.convexityDefects(contour, hull_idx)
        except cv2.error:
            defects = None
        deep = 0
        if defects is not None:
            for i in range(defects.shape[0]):
                _s, _e, _f, d = defects[i, 0]
                depth = d / 256.0
                if depth > max(2.0, 0.025 * peri):
                    deep += 1
        if not (4 <= deep <= 8):
            return 0.0
        base = 1.0 - abs(solidity - 0.52) * 1.2
        if deep == 5:
            return float(max(0.6, min(1.0, base)))
        return float(max(0.6, min(1.0, base * 0.85)))
    return 0.0


def solve_shape(pil_img, instruction: str) -> SolveResult:
    """Talimattaki renk+şekle uyan nesneleri bulur (ör. yeşil üçgen)."""
    import time

    import cv2
    import numpy as np

    started = time.perf_counter()
    color, shape = parse_shape_instruction(instruction)
    result = SolveResult(test_type="sekil", instruction=instruction)
    result.notes.append(f"aranan: {color} {shape}")

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)

    mask = np.zeros((h, w), np.uint8)
    for lo, hi in _COLOR_RANGES.get(color, [(40, 80)]):
        mask |= cv2.inRange(hsv, np.array([lo, 60, 60]),
                            np.array([hi, 255, 255]))

    # başlık bandı (başlık üstte ~%8; oyun alanının üst kısmını kesmemek için %10)
    mask[: int(h * 0.10), :] = 0
    # dış sahneyi ele (hasar yazıları, canavarlar)
    field, _fbox = dialog_field(pil_img, seed=(w // 2, int(h * 0.45)))
    if field is not None:
        mask[field == 0] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    # Dalga çizgisi/çizgi parçaları şekle yapışabiliyor; erozyonla
    # ayır, her ölçekten aday topla, en yüksek puanlıları tut.
    cands = []
    for k in (0, 2, 4):
        m = mask if k == 0 else cv2.erode(
            mask, np.ones((2 * k + 1, 2 * k + 1), np.uint8))
        contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        for c in contours:
            score = _shape_fill_score(c, shape, img.shape)
            if score < 0.6:
                continue
            x, y, cw, ch = cv2.boundingRect(c)
            x, y = max(0, x - k), max(0, y - k)
            cw, ch = cw + 2 * k, ch + 2 * k
            M = cv2.moments(c)
            if M["m00"] == 0:
                continue
            cx = int(M["m10"] / M["m00"])
            cy = int(M["m01"] / M["m00"])
            cands.append((score, cx, cy, x, y, cw, ch))

    # aynı nesneyi farklı erozyon ölçeklerinde birden fazla yakalama ->
    # merkezleri yakın olanlardan en yüksek puanlıyı tut
    cands.sort(key=lambda t: -t[0])
    found = []
    for score, cx, cy, x, y, cw, ch in cands:
        if any(abs(cx - f.center[0]) < 14 and abs(cy - f.center[1]) < 14
               for f in found):
            continue
        found.append(
            Detection(
                label=f"{color}-{shape}",
                center=(cx, cy),
                box=(x, y, x + cw, y + ch),
                confidence=score,
                kind="shape",
            )
        )

    # soldan sağa tıkla
    found.sort(key=lambda d: d.center[0])
    result.detections = found
    result.click_order = found
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


# ---------- test tipi 3: nesne sayma ----------

def _merge_boxes(boxes, radius: float = 16.0):
    """Merkezleri birbirine yakın kutuları birleştirir (parça bütünleşmesi)."""
    boxes = [tuple(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        out = []
        while boxes:
            x, y, w, h = boxes.pop(0)
            i = 0
            while i < len(boxes):
                bx, by, bw, bh = boxes[i]
                if (abs((x + w / 2) - (bx + bw / 2)) < radius
                        and abs((y + h / 2) - (by + bh / 2)) < radius):
                    nx0, ny0 = min(x, bx), min(y, by)
                    nx1 = ny1 = None
                    nx1 = max(x + w, bx + bw)
                    ny1 = max(y + h, by + bh)
                    x, y, w, h = nx0, ny0, nx1 - nx0, ny1 - ny0
                    boxes.pop(i)
                    changed = True
                else:
                    i += 1
            out.append((x, y, w, h))
        boxes = out
    return boxes


def _object_mask(pil_img, top_frac: float, bottom_frac: float):
    """Nesne adayları maskesi: parlak/renkli öğeler (başlık ve tuş takımı
    bandı hariç). Gri/metal eşyalar da V eşiğiyle dahil olur."""
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    V, S = hsv[..., 2], hsv[..., 1]

    # renkli (S>45) ya da parlak-orta gri (110<V<205: metin hariç)
    mask = (((V > 70) & (S > 45)) | ((V > 110) & (V < 205))).astype(np.uint8)
    mask[: int(h * top_frac), :] = 0
    mask[int(h * bottom_frac):, :] = 0
    mask = cv2.morphologyEx(mask * 255, cv2.MORPH_CLOSE,
                            np.ones((5, 5), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return img, mask


def _item_mask(pil_img, keep_cyan: bool = False) -> "np.ndarray":
    """Eşya maskesi: koyu arka planda parlak eşyalar; keep_cyan=False ise camgöbeği dalga elenir."""
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    V = hsv[..., 2].astype(int)
    if keep_cyan:
        return (V > 82).astype(np.uint8) * 255
    R = img[..., 0].astype(int)
    G = img[..., 1].astype(int)
    B = img[..., 2].astype(int)
    cyan = (G > R + 25) & (B > R + 25)
    return ((V > 90) & ~cyan).astype(np.uint8) * 255


def _object_patches(pil_img, keep_cyan: bool = False) -> list[tuple[int, int, int, int]]:
    """Nesne alanında (tuş takımı hariç) nesne kutuları.

    Eşyalar koyu arka planda V>90 ile ayrılır; camgöbeği dalga çizgisi renk
    farkıyla elenir (referans eşya camgöbeği/mavi ise keep_cyan=True kullanılır).
    3x3 açma ince paraziti, 5x5 kapama eşyayı birleştirir.
    Dalga eşyayı bölerse yakın parçalar birleştirilir.
    """
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    m = _item_mask(pil_img, keep_cyan=keep_cyan)
    y0, y1 = int(h * 0.10), int(h * 0.53)
    out = np.zeros((h, w), np.uint8)
    out[y0:y1, :] = m[y0:y1, :]
    out[:, :3] = 0
    out[:, -3:] = 0
    out = cv2.morphologyEx(out, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    out = cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(out, 8)
    boxes = []
    k5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    for i in range(1, n):
        x, y, cw, ch, area = [int(v) for v in st[i]]
        if area < 140 or cw < 12 or ch < 12:
            continue
        if cw > 80 or ch > 80 or area / float(cw * ch) < 0.25:
            # Mor/yeşil/mavi dalga çizgisi birden fazla eşyayı tek dev bileşende
            # birleştirdiyse, yalnızca bu bileşene 5x5 açma uygulayıp eşyaları kurtar.
            sub = (lab[y:y + ch, x:x + cw] == i).astype(np.uint8) * 255
            sub = cv2.morphologyEx(sub, cv2.MORPH_OPEN, k5)
            sn, _sl, sst, _ = cv2.connectedComponentsWithStats(sub, 8)
            for j in range(1, sn):
                sx, sy, sw, sh, sarea = [int(v) for v in sst[j]]
                if sarea < 120 or sw < 12 or sh < 12 or sw > 80 or sh > 80:
                    continue
                if sarea / float(sw * sh) < 0.25:
                    continue
                boxes.append((x + sx, y + sy, sw, sh))
            continue
        boxes.append((x, y, cw, ch))
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                gx = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]), 0)
                gy = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]), 0)
                if gx > 6 or gy > 6:
                    continue
                nx0, ny0 = min(a[0], b[0]), min(a[1], b[1])
                nx1 = max(a[0] + a[2], b[0] + b[2])
                ny1 = max(a[1] + a[3], b[1] + b[3])
                if max(nx1 - nx0, ny1 - ny0) > 70:
                    continue
                boxes[i] = (nx0, ny0, nx1 - nx0, ny1 - ny0)
                boxes.pop(j)
                changed = True
                break
            if changed:
                break
    return boxes


def _patch_signature(pil_img, box, rgb_arr=None, keep_cyan: bool = False) -> "np.ndarray":
    """Eşya imzası: H/V/S histogramları + ortalama S, ortalama V, doluluk.

    Renk tonu + parlaklık eşyayı ayırır (ör. soluk kahve yelpaze ile parlak
    sarı kitap aynı tonda olsa bile V farkıyla ayrılır).
    """
    import cv2
    import numpy as np

    x, y, w, h = box
    img = rgb_arr if rgb_arr is not None else np.array(pil_img.convert("RGB"))
    H_, W_ = img.shape[:2]
    x = max(0, min(W_ - 1, int(x)))
    y = max(0, min(H_ - 1, int(y)))
    w = max(1, min(W_ - x, int(w)))
    h = max(1, min(H_ - y, int(h)))
    crop = img[y:y + h, x:x + w]
    if crop.size == 0:
        return np.zeros(53, dtype=np.float32)
    hsv = cv2.cvtColor(crop, cv2.COLOR_RGB2HSV)
    V, S = hsv[..., 2].astype(int), hsv[..., 1].astype(int)
    if keep_cyan:
        sel = V > 80
    else:
        R = crop[..., 0].astype(int)
        G = crop[..., 1].astype(int)
        B = crop[..., 2].astype(int)
        sel = ((V > 90) & ~((G > R + 25) & (B > R + 25)))
    if sel.sum() < 10:
        sel = V > 60
    if sel.sum() < 10:
        sel = np.ones(V.shape, dtype=bool)
    sat, val, hue = S[sel], V[sel], hsv[..., 0][sel].astype(int)
    hs, _ = np.histogram(hue[sat > 40], bins=18, range=(0, 180))
    vs, _ = np.histogram(val, bins=16, range=(0, 256))
    ss, _ = np.histogram(sat, bins=16, range=(0, 256))
    parts = []
    for p in (hs, vs, ss):
        p = p.astype(np.float32)
        parts.append(p / p.sum() if p.sum() > 0 else p)
    return np.concatenate(parts + [np.array(
        [float(sat.mean()), float(val.mean()), float(sel.mean())], dtype=np.float32)])


def _rot_lab_ncc_scores(rgb_arr, ref_box, cand_boxes, size: int = 24) -> list[float]:
    """Döndürme duyarsız Lab yapı korelasyonu (referans sprite'ı 12 açıda önbellekler)."""
    import cv2
    import numpy as np

    if not cand_boxes:
        return []
    H, W = rgb_arr.shape[:2]

    def _norm_patch(box):
        x, y, w, h = box
        x0 = max(0, min(W - 1, int(x)))
        y0 = max(0, min(H - 1, int(y)))
        x1 = max(x0 + 1, min(W, x0 + max(1, int(w))))
        y1 = max(y0 + 1, min(H, y0 + max(1, int(h))))
        crop = rgb_arr[y0:y1, x0:x1]
        side = max(1, max(crop.shape[0], crop.shape[1]))
        sq = np.zeros((side, side, 3), dtype=np.uint8)
        dy = (side - crop.shape[0]) // 2
        dx = (side - crop.shape[1]) // 2
        sq[dy:dy + crop.shape[0], dx:dx + crop.shape[1]] = crop
        return cv2.resize(sq, (size, size), interpolation=cv2.INTER_AREA)

    pa = _norm_patch(ref_box)
    center = (size / 2.0, size / 2.0)
    ref_vecs = []
    for ang in range(0, 360, 30):
        ra = pa if ang == 0 else cv2.warpAffine(
            pa, cv2.getRotationMatrix2D(center, ang, 1.0), (size, size), borderValue=(0, 0, 0)
        )
        la = cv2.cvtColor(ra, cv2.COLOR_RGB2LAB).astype(np.float32)
        la -= la.mean(axis=(0, 1), keepdims=True)
        nrm = float(np.linalg.norm(la)) + 1e-6
        ref_vecs.append((la / nrm).reshape(-1))
    ref_mat = np.stack(ref_vecs, axis=0)  # (12, D)

    out: list[float] = []
    for b in cand_boxes:
        pb = _norm_patch(b)
        lb = cv2.cvtColor(pb, cv2.COLOR_RGB2LAB).astype(np.float32)
        lb -= lb.mean(axis=(0, 1), keepdims=True)
        nrm = float(np.linalg.norm(lb)) + 1e-6
        vec = (lb / nrm).reshape(-1)
        out.append(max(0.0, float((ref_mat @ vec).max())))
    return out


def _similarity(sig_a, sig_b) -> float:
    """İki eşya imzası arasındaki benzerlik (0-1)."""
    import numpy as np

    a = np.asarray(sig_a, dtype=np.float32)
    b = np.asarray(sig_b, dtype=np.float32)
    if a.shape != b.shape or a.size != 53 or not a.any() or not b.any():
        return 0.0
    # histogram kısımları (18+16+16=50) ortalama kesişim
    hist_sim = float(np.minimum(a[:50], b[:50]).sum()) / 3.0
    sat_sim = 1.0 - min(1.0, abs(float(a[50]) - float(b[50])) / 90.0)
    val_sim = 1.0 - min(1.0, abs(float(a[51]) - float(b[51])) / 120.0)
    fill_sim = 1.0 - min(1.0, abs(float(a[52]) - float(b[52])) / 0.5)
    return float(0.45 * hist_sim + 0.2 * sat_sim + 0.2 * val_sim + 0.15 * fill_sim)


def _match_threshold(sims: list[float]) -> float:
    """Benzerlik listesinden eşik seçer.

    Sıralı benzerliklerde üst kümedeki (order[i] >= 0.50) en büyük boşluktan
    kesilir; belirgin boşluk yoksa göreceli taban kullanılır.
    """
    if not sims:
        return 1.0
    order = sorted(sims, reverse=True)
    best_gap, gap_idx = 0.0, None
    for i in range(len(order) - 1):
        if order[i] < 0.50:
            break
        gap = order[i] - order[i + 1]
        if gap > best_gap:
            best_gap, gap_idx = gap, i
    if best_gap >= 0.085 and gap_idx is not None:
        thr = (order[gap_idx] + order[gap_idx + 1]) / 2.0
    else:
        thr = max(0.35, 0.65 * order[0])
    return max(0.20, thr)


def solve_count(pil_img, ref_box: tuple[int, int, int, int],
                engine=None) -> SolveResult:
    """Referans kutuyla (eşya örneği) eşleşen nesneleri sayar.

    ref_box: (x, y, w, h) - kullanıcı referansı seçtiğinde veya
    otomatik bulunan başlık yanındaki örnek eşya.

    engine verilirse cevabı tuş takımı tuşlarıyla girme sırası da
    üretilir (click_order: rakam tuşları + Tamam).
    """
    import time

    import numpy as np

    started = time.perf_counter()
    result = SolveResult(test_type="sayma")
    result.notes.append(f"referans kutu: {ref_box}")

    rgb_arr = np.array(pil_img.convert("RGB"))
    rx, ry, rw, rh = ref_box
    rcrop = rgb_arr[max(0, ry):max(1, ry + rh), max(0, rx):max(1, rx + rw)]
    keep_cyan = False
    if rcrop.size > 0:
        rR, rG, rB = rcrop[..., 0].astype(int), rcrop[..., 1].astype(int), rcrop[..., 2].astype(int)
        cyan_frac = float(((rG > rR + 25) & (rB > rR + 25)).mean())
        if cyan_frac >= 0.22:
            keep_cyan = True
            result.notes.append(f"camgöbeği/mavi referans ({cyan_frac:.2f}): renk filtresi açıldı")

    ref_sig = _patch_signature(pil_img, ref_box, rgb_arr=rgb_arr, keep_cyan=keep_cyan)
    boxes = _object_patches(pil_img, keep_cyan=keep_cyan)
    ncc_scores = _rot_lab_ncc_scores(rgb_arr, ref_box, boxes)

    scored = []
    for box, ncc in zip(boxes, ncc_scores):
        sig = _patch_signature(pil_img, box, rgb_arr=rgb_arr, keep_cyan=keep_cyan)
        col_sim = _similarity(ref_sig, sig)
        # Renk imzası + döndürme duyarsız yapısal Lab korelasyonu (geometrik ortalama)
        comb = (max(1e-4, col_sim) ** 0.65) * (max(1e-4, ncc) ** 0.35)
        scored.append((box, float(comb)))

    sims = [s for _b, s in scored]
    threshold = _match_threshold(sims)
    result.notes.append(
        "benzerlikler: " + ", ".join(f"{s:.2f}" for s in
                                     sorted(sims, reverse=True))
        + f" | eşik={threshold:.2f}"
    )

    matches, others = [], []
    for box, sim in scored:
        x, y, w, h = box
        det = Detection(
            label="nesne",
            center=(x + w // 2, y + h // 2),
            box=(x, y, x + w, y + h),
            confidence=sim,
            kind="object",
            matched=sim >= threshold,
        )
        (matches if det.matched else others).append(det)

    matches.sort(key=lambda d: (d.center[1], d.center[0]))
    result.detections = matches + others
    result.answer = len(matches)
    result.click_order = matches
    if not boxes:
        result.notes.append("nesne alanı boş görünüyor; referansı kontrol edin")

    # cevabı tuş takımıyla gir (varsa): rakamlar + Tamam
    if engine is not None and matches:
        keys = find_keypad(pil_img, engine)
        digits = str(result.answer)
        seq = [k for k in digits if k in keys]
        if "tamam" in keys and seq:
            seq.append("tamam")
        if len(seq) == len(digits) + (1 if "tamam" in keys else 0) and seq:
            key_dets = []
            for k in seq:
                cx, cy = keys[k]
                key_dets.append(Detection(
                    label=k, center=(cx, cy),
                    box=(cx - 14, cy - 14, cx + 14, cy + 14),
                    confidence=1.0, kind="key", matched=True,
                ))
            result.detections = key_dets + result.detections
            result.click_order = key_dets
            result.notes.append("tuş takımı: " + " -> ".join(seq))
        else:
            result.notes.append(
                f"tuş takımı eksik: {len(seq)}/{len(digits)} rakam bulundu")
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


def find_keypad(pil_img, engine) -> dict:
    """Alt bölgedeki sayı tuşu takımı konumlarını OCR ile bulur.

    Döndürür: {etiket: (x, y)} merkez koordinatları; örn. "3", "Tamam".
    Bulunamazsa boş sözlük.
    """
    from PIL import Image, ImageOps

    w, h = pil_img.size
    band = pil_img.crop((0, int(h * 0.55), w, h))
    # OCR şansını artır: büyüt + kontrast
    band = band.resize((band.width * 3, band.height * 3),
                       Image.Resampling.LANCZOS)
    band = ImageOps.autocontrast(band)

    result = engine(band, use_cls=False)

    keys: dict[str, tuple[int, int]] = {}
    for box, text, score in _extract(result):
        label = text.strip()
        if not label or score < 0.35:
            continue
        x1, y1, x2, y2 = box
        cx = (x1 + x2) / 2.0 / 3.0  # banda 3x büyütme uygulandı
        cy = (y1 + y2) / 2.0 / 3.0 + h * 0.55
        low = label.lower()
        if label.isdigit() or low in ("sil", "tamam", "ok", "enter",
                                      "onay", "gönder", "gonder"):
            target = label if label.isdigit() else low
            if target not in keys:
                keys[target] = (int(cx), int(cy))
    return _complete_keypad(keys, img_size=(w, h))


def _complete_keypad(keys: dict, img_size: tuple[int, int] | None = None) -> dict:
    """3x4 tuş takımı ızgarasındaki eksik tuşları tamamlar.

    OCR bazı rakamları/atlamaları (ör. '4', 'Tamam') kaçırabilir; en az 6
    rakam bulunduysa sütun/satır merkezlerinden eksik hücreler doldurulur.
    6'dan az rakam okunursa ve görsel tuş takımlı modal boyutundaysa (h/w >= 1.15)
    Alfa2'nin sabit 3x4 ızgara oranları güvenli yedek olarak kullanılır.
    """
    layout = (("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"),
              ("sil", "0", "tamam"))
    digs = {k: v for k, v in keys.items() if len(k) == 1 and k.isdigit()}
    cols = None
    rows = None
    if len(digs) >= 6:
        def cluster(vals, gap: float):
            vals = sorted(vals)
            groups = [[vals[0]]]
            for v in vals[1:]:
                if v - groups[-1][-1] > gap:
                    groups.append([v])
                else:
                    groups[-1].append(v)
            return [sum(g) / len(g) for g in groups]

        c_cand = cluster([v[0] for v in digs.values()], 30)
        r_cand = cluster([v[1] for v in digs.values()], 30)
        if len(c_cand) == 3 and (3 <= len(r_cand) <= 4):
            cols = c_cand
            rows = r_cand if len(r_cand) == 4 else (r_cand + [r_cand[-1] + (r_cand[-1] - r_cand[-2])])

    if (cols is None or rows is None) and img_size is not None:
        iw, ih = img_size
        if iw >= 180 and ih >= 220 and (ih / float(iw)) >= 1.15:
            cols = [iw * 0.180, iw * 0.500, iw * 0.816]
            rows = [ih * 0.686, ih * 0.770, ih * 0.853, ih * 0.936]

    if cols is None or rows is None:
        return keys

    out = dict(keys)
    for r in range(4):
        for c in range(3):
            label = layout[r][c]
            if label not in out:
                out[label] = (int(round(cols[c])), int(round(rows[r])))
    return out


def find_reference_automatically(pil_img) -> tuple[int, int, int, int] | None:
    """Başlık şeridindeki renkli eşya örneğini bulur (varsa).

    Metin (parlak) bileşenleri ve uzun dalgalı çizgiler elenir; referans
    genelde soru metninin sağında, üst şeritte durur.
    """
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    V = hsv[..., 2]

    # 1) Asıl yer: başlık şeridinin SAĞ tarafındaki örnek eşya. Başlık metni
    # solda/ortada kalır; parlak (altın/gümüş) örnekler eski parlaklık
    # filtresine takılabildiği ve yanlışlıkla başlık harfi seçilebildiği için
    # önce bu bölge aranır.
    band_h = max(18, int(h * 0.145))
    band = img[:band_h]
    hb = hsv[:band_h]
    Vb = hb[..., 2].astype(int)
    Rb, Gb, Bb = (band[..., i].astype(int) for i in range(3))
    cyan_b = (Gb > Rb + 25) & (Bb > Rb + 25)

    def _pick_top_right(mask_u8, x_min_frac: float, min_area: int, min_fill: float, max_ar: float):
        n, _lab, st, _cen = cv2.connectedComponentsWithStats(mask_u8, 8)
        rcands = []
        for i in range(1, n):
            x, y, cw, ch, area = [int(v) for v in st[i]]
            if area < min_area or cw < 8 or ch < 7:
                continue
            if cw > 0.35 * w or ch > band_h * 0.94:
                continue
            if x < w * x_min_frac:
                continue
            if cw * ch == 0 or area / float(cw * ch) < min_fill:
                continue
            if max(cw, ch) / float(max(1, min(cw, ch))) > max_ar:
                continue
            rcands.append((area, x, y, cw, ch))
        if not rcands:
            return None
        rcands.sort(key=lambda t: -t[0])
        _a, x, y, cw, ch = rcands[0]
        pad = 3
        return (max(0, x - pad), max(0, y - pad), cw + 2 * pad, ch + 2 * pad)

    # 1a) Standart sağ-üst eşya (camgöbeği dalga elenmiş)
    for vthr in (80, 60):
        m = ((Vb > vthr) & ~cyan_b).astype(np.uint8) * 255
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        hit = _pick_top_right(m, 0.68, 70, 0.35, 2.2)
        if hit is not None:
            return hit

    # 1b) Camgöbeği/mavi/ince sağ-üst eşyalar (renk elemesi OLMADAN)
    m_all = (Vb > 62).astype(np.uint8) * 255
    m_all = cv2.morphologyEx(m_all, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    m_all = cv2.morphologyEx(m_all, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    hit = _pick_top_right(m_all, 0.72, 42, 0.22, 2.8)
    if hit is not None:
        return hit

    # 1c) Koyu/düşük parlaklıklı eşyalar: başlık bandı arka planına göre renk kontrastı
    rx0 = int(w * 0.72)
    r_patch = band[:, rx0:].astype(np.float32)
    if r_patch.size > 0:
        bg_med = np.median(r_patch.reshape(-1, 3), axis=0)
        dist = np.linalg.norm(r_patch - bg_med, axis=2)
        m_loc = (dist > 28.0).astype(np.uint8) * 255
        m_loc = cv2.morphologyEx(m_loc, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
        m_loc = cv2.morphologyEx(m_loc, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        full_loc = np.zeros((band_h, w), dtype=np.uint8)
        full_loc[:, rx0:] = m_loc
        hit = _pick_top_right(full_loc, 0.72, 45, 0.22, 2.8)
        if hit is not None:
            return hit

    # 2) Geriye dönük yöntem: tüm başlık şeridinde metin olmayan en büyük öğe
    _, mask = _object_mask(pil_img, top_frac=0.0, bottom_frac=0.13)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        area = cv2.contourArea(c)
        if not (60 <= area <= 3000):
            continue
        x, y, cw, ch = cv2.boundingRect(c)
        if cw > 90 or ch > 60 or min(cw, ch) < 10:
            continue
        if cw * ch == 0 or area / (cw * ch) < 0.35:
            continue
        if max(cw, ch) / min(cw, ch) > 2.2:
            continue  # dalgalı çizgi parçası
        # metin: kutunun önemli kısmı çok parlak
        bright = float((V[y:y + ch, x:x + cw] >= 205).mean())
        if bright >= 0.25:
            continue
        boxes.append((x, y, cw, ch))
    if not boxes:
        return None

    merged = _merge_boxes(boxes, radius=18.0)
    # sağdaki (başlık metninden uzak) adaylar varsa önce onlar, sonra en büyük
    right = [b for b in merged if b[0] >= w * 0.62]
    pool = right if right else merged
    pool.sort(key=lambda b: b[2] * b[3], reverse=True)
    x, y, cw, ch = pool[0]
    pad = 2
    return (max(0, x - pad), max(0, y - pad), cw + 2 * pad, ch + 2 * pad)


# ---------- yeni test tipleri (alerts kümesi) ----------

from .config import load_qa_config

# döndürme butonunun her basışta çevirdiği açı (QA config: rotate_step_deg)
ROTATE_STEP_DEG = float(getattr(load_qa_config(), "rotate_step_deg", 15.0))


def _odd_mask(pil_img, v_thresh: int = 66):
    """'Farklı olan eşya' için tema-bağımsız nesne maskesi.

    Koyu temada eşyalar arka planla aynı parlaklıkta olabilir; bu yüzden
    maske parlak piksellerden (V>v_thresh) kurulur. Küçük konfeti noktaları
    morfolojik açma ile gider.
    """
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    V = hsv[..., 2].astype(int)
    mask = (V > v_thresh)
    return img, mask.astype(np.uint8) * 255, hsv


def _odd_objects(pil_img, top_frac: float = 0.16,
                 bottom_frac: float = 0.86,
                 precomputed=None) -> list[tuple[int, int, int, int]]:
    """'Farklı olan eşya' için nesne kutuları (başlık, yan kenar ve alt taş şerit hariç).

    İnce dalga çizgileri 5x5 morfolojik açma ile silinir; eşyalar kalın
    gövdelidir ve hayatta kalır. Böylece dalga renginden bağımsız çalışır.
    """
    import cv2
    import numpy as np

    img, mask, hsv = precomputed if precomputed is not None else _odd_mask(pil_img)
    h, w = mask.shape[:2]
    side_margin = max(6, int(round(w * 0.03)))

    def _extract_boxes(src_mask):
        m = src_mask.copy()
        m[: int(h * top_frac), :] = 0
        m[int(h * bottom_frac):, :] = 0
        m[:, :side_margin] = 0
        m[:, -side_margin:] = 0
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        n, _labels, stats, _ = cv2.connectedComponentsWithStats(m, 8)
        out = []
        for i in range(1, n):
            x, y, cw, ch, area = [int(v) for v in stats[i]]
            if area < 120 or cw < 12 or ch < 12:
                continue
            if cw > 100 or ch > 110:
                continue
            if cw / float(ch) > 3.5 or ch / float(cw) > 3.5:
                continue
            if area / float(cw * ch) < 0.20:
                continue
            out.append((x, y, cw, ch))
        return out

    boxes = _extract_boxes(mask)
    if len(boxes) < 3:
        # Koyu eşyalar için daha düşük parlaklık eşiği yedeği
        fallback_mask = (hsv[..., 2] > 56).astype(np.uint8) * 255
        fb_boxes = _extract_boxes(fallback_mask)
        if len(fb_boxes) > len(boxes):
            boxes = fb_boxes
    return boxes


def _odd_color_feature(pil_img, box, precomputed=None, use_mask: bool = False) -> "np.ndarray":
    """Nesne için renk/parlaklık imzası (H, S, V histogramı)."""
    import cv2
    import numpy as np

    x, y, w, h = box
    img, mask, hsv = precomputed if precomputed is not None else _odd_mask(pil_img)
    x = max(0, min(img.shape[1] - 1, int(x)))
    y = max(0, min(img.shape[0] - 1, int(y)))
    w = max(1, min(img.shape[1] - x, int(w)))
    h = max(1, min(img.shape[0] - y, int(h)))
    crop = hsv[y:y + h, x:x + w]
    cm = None
    if use_mask and mask is not None:
        sub_m = mask[y:y + h, x:x + w]
        if int((sub_m > 0).sum()) >= 30:
            cm = sub_m
    hist = cv2.calcHist([crop], [0, 1, 2], cm, [8, 8, 8],
                        [0, 180, 0, 256, 0, 256]).flatten().astype(np.float32)
    s = float(hist.sum())
    return hist / s if s > 0 else hist


def _odd_lab_fallback_objects(img_rgb, hsv) -> tuple[list[tuple[int, int, int, int]], "np.ndarray | None"]:
    """Koyu temada arka planla aynı parlaklıktaki eşyaları CIE Lab farkıyla ayırır."""
    import cv2
    import numpy as np

    h_img, w_img = img_rgb.shape[:2]
    side_margin = max(6, int(round(w_img * 0.03)))
    lab = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    bg = cv2.medianBlur(lab.astype(np.uint8), 31).astype(np.float32)
    dL = np.abs(lab[..., 0] - bg[..., 0])
    dA = lab[..., 1] - bg[..., 1]
    dB = lab[..., 2] - bg[..., 2]
    dist = np.sqrt((0.8 * dL) ** 2 + (1.8 * dA) ** 2 + (1.8 * dB) ** 2)

    # İnce neon dalga çizgilerini bastır (kalın parlak eşyalara dokunma)
    neon_wave = ((hsv[..., 1] >= 175) & (hsv[..., 2] >= 150)).astype(np.uint8) * 255
    thick_neon = cv2.morphologyEx(neon_wave, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    thin_wave = cv2.bitwise_and(neon_wave, cv2.bitwise_not(thick_neon))

    best_boxes: list[tuple[int, int, int, int]] = []
    best_mask = None
    for thr, open_k, min_area, min_side in (
        (18, 3, 140, 14),
        (16, 3, 140, 14),
        (22, 3, 140, 14),
        (14, 3, 130, 13),
        (16, 5, 130, 13),
        (20, 5, 130, 13),
    ):
        m = (dist > thr).astype(np.uint8) * 255
        m[thin_wave > 0] = 0
        m[: int(h_img * 0.16), :] = 0
        m[int(h_img * 0.86):, :] = 0
        m[:, :side_margin] = 0
        m[:, -side_margin:] = 0
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((open_k, open_k), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        n_cc, _lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
        cand_b = []
        for i in range(1, n_cc):
            x, y, cw, ch, area = [int(v) for v in stats[i]]
            if area < min_area or cw < min_side or ch < min_side or cw > 95 or ch > 105:
                continue
            if cw / float(ch) > 3.5 or ch / float(cw) > 3.5:
                continue
            if area / float(cw * ch) < 0.22:
                continue
            cand_b.append((x, y, cw, ch))
        if len(cand_b) == 9:
            return cand_b, m
        if len(cand_b) >= 3 and abs(len(cand_b) - 9) < abs(len(best_boxes) - 9):
            best_boxes = cand_b
            best_mask = m
    return best_boxes, best_mask


def _odd_mask_centroid(mask, box: tuple[int, int, int, int]) -> tuple[int, int]:
    """Kutu içindeki en büyük maske gövdesinin ağırlık merkezi."""
    import cv2

    x, y, w, h = box
    crop = mask[y:y + h, x:x + w]
    n_cc, _lab, stats, cents = cv2.connectedComponentsWithStats(crop, 8)
    if n_cc < 2:
        return (x + w // 2, y + h // 2)
    big = max(range(1, n_cc), key=lambda i: stats[i][4])
    return (x + int(round(cents[big][0])), y + int(round(cents[big][1])))


def _canon_masks(pil_img, box, size: int = 56, precomputed=None):
    """Nesne maskesini PCA çerçevesine hizalar (ölçek + döndürme duyarsız).

    Benzerlik dönüşümüne duyarsız 4 varyant (ayna x, ayna y, 180°) döner.
    """
    import cv2
    import numpy as np

    x, y, w, h = box
    _img, mask, _hsv = precomputed if precomputed is not None else _odd_mask(pil_img)
    crop = mask[y:y + h, x:x + w]
    crop = cv2.morphologyEx(crop, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    crop = cv2.morphologyEx(crop, cv2.MORPH_CLOSE,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(crop, 8)
    if n < 2:
        return [np.zeros((size, size), np.float32)] * 4
    # kutudaki en büyük bileşen
    big = max(range(1, n), key=lambda i: stats[i][4])
    ys, xs = np.nonzero(labels == big)
    pts = np.vstack([xs, ys]).astype(np.float64)
    c = pts.mean(axis=1)
    q = pts - c[:, None]
    ev, evec = np.linalg.eigh(np.cov(q))
    major, minor = evec[:, 1], evec[:, 0]
    s = np.sqrt(max(ev[1], 1e-9))
    C, H = 56, 40
    out = []
    for fx in (1, -1):
        for fy in (1, -1):
            u = (q.T @ major) * fx
            v = (q.T @ minor) * fy
            scale = 12.0 / s
            ux = u * scale + C / 2.0
            vy = v * scale + H / 2.0
            canvas = np.zeros((H, C), np.float32)
            inside = (ux >= 0) & (ux < C - 1) & (vy >= 0) & (vy < H - 1)
            canvas[vy[inside].astype(int), ux[inside].astype(int)] = 1.0
            canvas = cv2.GaussianBlur(canvas, (0, 0), 1.0)
            out.append(canvas)
    return out


def solve_odd(pil_img) -> SolveResult:
    """'Farklı olan eşyaya tıkla': benzerlik-duyarsız maske eşleşmesi.

    Alfa2 kuralı: her zaman 9 eşya vardır (8'i aynı, 1'i farklı).
    İlk tarama tam 9 eşya vermezse parlaklık/açma eşikleri taranarak
    9'a en yakın (tercihen tam 9) küme seçilir; medyan+ortalama peer
    benzerliği en düşük olan öğe işaretlenir.
    """
    import time

    import cv2
    import numpy as np

    started = time.perf_counter()
    result = SolveResult(test_type="farkli")
    pre = _odd_mask(pil_img)
    boxes = _odd_objects(pil_img, precomputed=pre)
    source_tag = "parlaklik"
    active_mask = pre[1]
    use_masked_color = False

    if len(boxes) != 9:
        best_boxes = boxes
        best_mask = active_mask
        _img_rgb, _m0, hsv = pre
        side_margin = max(6, int(round(hsv.shape[1] * 0.03)))
        h_img = hsv.shape[0]
        for v_thr, open_k, min_area, min_side in (
            (66, 5, 220, 16),
            (56, 5, 200, 15),
            (76, 5, 180, 14),
            (56, 5, 120, 12),
            (66, 3, 200, 15),
            (52, 5, 180, 14),
            (80, 5, 120, 12),
        ):
            m = (hsv[..., 2] > v_thr).astype(np.uint8) * 255
            m[: int(h_img * 0.16), :] = 0
            m[int(h_img * 0.86):, :] = 0
            m[:, :side_margin] = 0
            m[:, -side_margin:] = 0
            k_mat = np.ones((open_k, open_k), np.uint8)
            m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k_mat)
            m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
            n_cc, _lab, stats, _ = cv2.connectedComponentsWithStats(m, 8)
            cand_b = []
            for i in range(1, n_cc):
                x, y, cw, ch, area = [int(v) for v in stats[i]]
                if area < min_area or cw < min_side or ch < min_side or cw > 100 or ch > 110:
                    continue
                if cw / float(ch) > 3.5 or ch / float(cw) > 3.5:
                    continue
                if area / float(cw * ch) < 0.20:
                    continue
                cand_b.append((x, y, cw, ch))
            if len(cand_b) == 9:
                best_boxes = cand_b
                best_mask = m
                break
            if len(cand_b) >= 3 and abs(len(cand_b) - 9) < abs(len(best_boxes) - 9):
                best_boxes = cand_b
                best_mask = m

        # Koyu eşya / düşük kontrastlı arka plan yedeği (CIE Lab yerel arka plan farkı)
        if len(best_boxes) != 9:
            lab_boxes, lab_mask = _odd_lab_fallback_objects(_img_rgb, hsv)
            if lab_mask is not None and (
                len(lab_boxes) == 9
                or (
                    len(lab_boxes) >= 3
                    and (len(best_boxes) < 3 or abs(len(lab_boxes) - 9) < abs(len(best_boxes) - 9))
                )
            ):
                best_boxes = lab_boxes
                best_mask = lab_mask
                source_tag = "lab_arka_plan"
                use_masked_color = True

        # Hâlâ 9'dan fazla aday varsa en büyük 9 kompakt eşyayı tut (küçük dalga parçalarını ele)
        if len(best_boxes) > 9:
            best_boxes = sorted(best_boxes, key=lambda b: b[2] * b[3], reverse=True)[:9]
        boxes = best_boxes
        active_mask = best_mask
        pre = (pre[0], active_mask, pre[2])

    if len(boxes) < 3:
        result.notes.append(f"nesne sayısı yetersiz: {len(boxes)}/9")
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result

    variants = [_canon_masks(pil_img, b, precomputed=pre) for b in boxes]
    colors = [_odd_color_feature(pil_img, b, precomputed=pre, use_mask=use_masked_color) for b in boxes]
    n = len(boxes)
    score = []
    for a in range(n):
        sims = []
        for b in range(n):
            if a == b:
                continue
            best = 0.0
            for va in variants[a]:
                for vb in variants[b]:
                    inter = float(np.minimum(va, vb).sum())
                    union = float(np.maximum(va, vb).sum())
                    if union > 0:
                        best = max(best, inter / union)
            col = float(np.minimum(colors[a], colors[b]).sum())
            sims.append(0.55 * best + 0.45 * col)
        score.append(float(0.5 * np.mean(sims) + 0.5 * np.median(sims)) if sims else 1.0)

    order = sorted(range(n), key=lambda i: score[i])
    odd = order[0]
    margin = score[order[1]] - score[odd] if n > 1 else 0.0
    dets = []
    for i, b in enumerate(boxes):
        x, y, w, h = b
        center = (
            _odd_mask_centroid(active_mask, b)
            if use_masked_color and active_mask is not None
            else (x + w // 2, y + h // 2)
        )
        dets.append(Detection(
            label="farkli" if i == odd else f"benzer{i}",
            center=center,
            box=(x, y, x + w, y + h),
            confidence=1.0 - score[i] if i == odd else score[i],
            kind="object",
            matched=(i == odd),
        ))
    result.detections = dets
    result.click_order = [dets[odd]]
    result.answer = odd
    result.notes.append(
        f"adet={n}/9 ({source_tag}) | aykırılık skorları: " + ", ".join(
            f"[{i}]={score[i]:.3f}" for i in range(n))
        + f" | seçilen=[{odd}] ({boxes[odd]}) marj={margin:.3f}")
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


def _drag_boxes(pil_img):
    """'Parçayı boşluğa kaydır': krem çerçeveli kutu adayları.

    Döndürür: [(x, y, w, h, iç_parlaklık), ...]
    """
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB")).astype(np.int16)
    h, w = img.shape[:2]
    R, G, B = img[..., 0], img[..., 1], img[..., 2]
    cream = ((R > 165) & (G > 155) & (B > 100) & (B < 235)
             & (np.abs(R - G) < 30) & (R - B > 25)).astype(np.uint8) * 255
    cream[: int(h * 0.14), :] = 0
    cream[int(h * 0.72):, :] = 0
    cream = cv2.morphologyEx(cream, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    n, labels, stats, _ = cv2.connectedComponentsWithStats(cream, 8)
    boxes = []
    for i in range(1, n):
        x, y, cw, ch, area = stats[i]
        if cw < 30 or ch < 25 or area < 50:
            continue
        if cw > 150 or ch > 150 or max(cw, ch) / max(1, min(cw, ch)) > 2.5:
            continue
        inner = img[y + ch // 4:y + 3 * ch // 4,
                    x + cw // 4:x + 3 * cw // 4]
        boxes.append((int(x), int(y), int(cw), int(ch), float(inner.mean())))
    return boxes


def solve_drag(pil_img) -> SolveResult:
    """'Parçayı boşluğa kaydır': parlak (dolu) kutudan koyu (boş) kutuya sürükle."""
    import time

    started = time.perf_counter()
    result = SolveResult(test_type="kaydir")
    boxes = _drag_boxes(pil_img)
    if len(boxes) < 2:
        result.notes.append(f"kutu bulunamadı: {len(boxes)}")
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result
    # parça = içi parlak olan kutu, boşluk = içi koyu olan kutu
    boxes.sort(key=lambda b: b[4], reverse=True)
    src, dst = boxes[0], boxes[-1]
    for b in boxes:
        x, y, w, h, lum = b
        result.detections.append(Detection(
            label=("parca" if b is src else "bosluk" if b is dst else "kutu"),
            center=(x + w // 2, y + h // 2),
            box=(x, y, x + w, y + h),
            confidence=min(1.0, lum / 255.0),
            kind="object",
        ))
    sx, sy = src[0] + src[2] // 2, src[1] + src[3] // 2
    dx, dy = dst[0] + dst[2] // 2, dst[1] + dst[3] // 2
    result.drag_from = (sx, sy)
    result.drag_to = (dx, dy)
    result.notes.append(
        f"parça=({sx},{sy}) iç={src[4]:.0f} -> boşluk=({dx},{dy}) iç={dst[4]:.0f}")
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


def _arrow_angle(pil_img) -> float | None:
    """Döndürülecek okun yön açısı (derece; yukarı = 90, saat yönü tersi +)."""
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    S, V = hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    n = 0
    for s_thr, v_thr in ((110, 150), (60, 140)):
        m = ((S > s_thr) & (V > v_thr)).astype(np.uint8)
        m[: int(h * 0.16), :] = 0
        m[int(h * 0.76):, :] = 0
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        n, labels, stats, _ = cv2.connectedComponentsWithStats(m, 8)
        if n >= 2:
            break
    if n < 2:
        return None
    big = max(range(1, n), key=lambda i: stats[i][4])
    ys, xs = np.nonzero(labels == big)
    cx, cy = xs.mean(), ys.mean()
    pts = np.vstack([xs - cx, ys - cy]).astype(float)
    ev, evec = np.linalg.eigh(np.cov(pts))
    v = evec[:, np.argmax(ev)]
    proj = pts.T @ v
    perp = pts.T @ np.array([-v[1], v[0]])
    lo, hi = proj.min(), proj.max()
    edges = np.linspace(lo, hi, 11)
    widths = []
    for i in range(10):
        sel = (proj >= edges[i]) & (proj < edges[i + 1])
        widths.append(float(perp[sel].std()) if sel.sum() > 3 else 0.0)
    # ok başı (geniş taraf) uca bakar: genişlik büyük olan tarafın tersi uçtur
    if sum(widths[:5]) > sum(widths[5:]):
        d = -v
    else:
        d = v
    return float(np.degrees(np.arctan2(-d[1], d[0])) % 360.0)


def _rotate_buttons(pil_img):
    """Alt bardaki döndürme butonları (sol=CCW, orta=CW) ve Tamam konumu.

    Her buton sabit sütun aralığında aranır; modalın alt kenarı/dış sahne
    gürültüsü dışarıda tutulur. Bir sütunda parlak ikon bulunamazsa o
    butonun geometrik merkezi kullanılır (sol alt kenara taşma imkânsızdır).
    """
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB")).astype(int)
    h, w = img.shape[:2]
    y0 = int(h * 0.855)
    y1 = max(y0 + 10, h - 7)
    band = img[y0:y1, :]

    col_specs = {
        "ccw": (int(w * 0.04), int(w * 0.30), (int(round(w * 0.174)), int(round(h * 0.911)))),
        "cw": (int(w * 0.36), int(w * 0.64), (int(round(w * 0.500)), int(round(h * 0.911)))),
        "tamam": (int(w * 0.70), int(w * 0.96), (int(round(w * 0.826)), int(round(h * 0.911)))),
    }

    def _find_in_col(x_lo: int, x_hi: int, fallback: tuple[int, int]):
        sub = band[:, x_lo:x_hi]
        if sub.size == 0:
            return fallback
        for thr, min_area in ((140, 18), (110, 10)):
            bright = (sub.min(axis=2) > thr).astype(np.uint8)
            n, labels, stats, _ = cv2.connectedComponentsWithStats(bright, 8)
            ids = []
            for i in range(1, n):
                _x, _y, cw, ch, area = [int(v) for v in stats[i]]
                if area < min_area or cw > 90 or ch > 32:
                    continue
                if ch < 5 or cw < 3:
                    continue
                ids.append(i)
            if ids:
                sel = np.isin(labels, ids)
                ys, xs = np.nonzero(sel)
                if xs.size > 0:
                    cx = int(round(x_lo + xs.mean()))
                    cy = int(round(y0 + ys.mean()))
                    # Güvenli dikey sınır: buton ortasının dışına taşma
                    cy = max(int(round(h * 0.865)), min(int(round(h * 0.955)), cy))
                    return (cx, cy)
        return fallback

    return {
        name: _find_in_col(x_lo, x_hi, fb)
        for name, (x_lo, x_hi, fb) in col_specs.items()
    }


def solve_rotate(pil_img) -> SolveResult:
    """'Oku yukarı çevir': ok açısını ölç, gereken dönüş adedini ve butonu seç."""
    import time

    started = time.perf_counter()
    result = SolveResult(test_type="cevir")
    angle = _arrow_angle(pil_img)
    if angle is None:
        result.notes.append("ok bulunamadı")
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result
    buttons = _rotate_buttons(pil_img)
    if buttons is None:
        result.notes.append("döndürme butonları bulunamadı")
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result

    # yukarı = 90°. Açı yukarıdan saat yönü tersi ölçüldüğü için saat
    # yönünde döndürmek açıyı azaltır: cw = (açı - 90) mod 360.
    cw_deg = (angle - 90.0) % 360.0
    if cw_deg <= 180.0:
        direction, need_deg = "cw", cw_deg
    else:
        direction, need_deg = "ccw", 360.0 - cw_deg
    steps = max(1, int(round(need_deg / ROTATE_STEP_DEG)))
    btn = buttons[direction]

    seq = []
    for _ in range(steps):
        seq.append(Detection(
            label=("sag-cevir" if direction == "cw" else "sol-cevir"),
            center=btn, box=(btn[0] - 12, btn[1] - 12, btn[0] + 12, btn[1] + 12),
            confidence=1.0, kind="key", matched=True))
    tx, ty = buttons["tamam"]
    seq.append(Detection(
        label="tamam", center=(tx, ty),
        box=(tx - 22, ty - 10, tx + 22, ty + 10),
        confidence=1.0, kind="key", matched=True))
    result.click_order = seq
    result.detections = list(seq)
    result.answer = steps
    alt = max(1, int(round(need_deg / 30.0)))
    result.notes.append(
        f"ok açısı={angle:.1f}° (hedef 90°) -> {'saat yönü ↻' if direction == 'cw' else 'saat yönü tersi ↺'} "
        f"{need_deg:.0f}°; adım={ROTATE_STEP_DEG:.0f}° varsayımıyla {steps} basış "
        f"(adım 30° ise {alt} basış); buton=({btn[0]},{btn[1]}), tamam=({tx},{ty})")
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


def _read_digit_sequence_pass(band_pil, engine, scale: int = 4) -> str:
    """Single OCR pass over a digit-sequence band image."""
    from PIL import Image

    up = band_pil.resize((band_pil.width * scale, band_pil.height * scale),
                         Image.Resampling.LANCZOS)
    res = engine(up, use_cls=False)

    cands: list[tuple[int, int, int, str]] = []
    for box, text, score in _extract(res):
        if score < 0.30:
            continue
        t = "".join(ch for ch in text.strip() if ch.isdigit())
        if not t:
            continue
        x0, y0, x1, _y1 = [int(round(v / float(scale))) for v in box]
        cands.append((x0, x1, y0, t))

    # aynı yerdeki çakışan okumalarda en uzun metni tut (uzun olan tam
    # dizidir; kısa olan çizgiyle kesilen parça olabilir)
    cands.sort(key=lambda c: (-len(c[3]), c[0]))
    kept: list[tuple[int, int, int, str]] = []
    for c in cands:
        dup = False
        for k in kept:
            ov = min(c[1], k[1]) - max(c[0], k[0])
            if ov > 0.5 * min(c[1] - c[0], k[1] - k[0]) and abs(c[2] - k[2]) < 30:
                dup = True
                break
        if not dup:
            kept.append(c)
    kept.sort(key=lambda c: c[0])
    return "".join(c[3] for c in kept)


def _pick_best_digit_read(candidates: list[str], preferred_len: int = 5) -> str:
    """Prefer exact preferred_len (5 in Alfa2 rakam_yaz); otherwise prefer the longest read."""
    valid = [c for c in candidates if c]
    if not valid:
        return ""
    for c in valid:
        if len(c) == preferred_len:
            return c
    return max(valid, key=len)


def _read_digit_sequence(pil_img, engine) -> str:
    """Görselin üst-orta bandındaki rakam dizisini OCR ile okur (çok geçişli)."""
    from PIL import ImageOps

    w, h = pil_img.size
    band = pil_img.crop((0, int(h * 0.16), w, int(h * 0.56)))
    reads: list[str] = []
    # 1) Hızlı geçiş: autocontrast @ 4x
    first = _read_digit_sequence_pass(ImageOps.autocontrast(band), engine, scale=4)
    reads.append(first)
    if len(first) == 5:
        return first
    # 2) Eksik/boşsa ham renkli bant @ 4x ve autocontrast @ 3x dene
    raw4 = _read_digit_sequence_pass(band, engine, scale=4)
    reads.append(raw4)
    if len(raw4) == 5:
        return raw4
    auto3 = _read_digit_sequence_pass(ImageOps.autocontrast(band), engine, scale=3)
    reads.append(auto3)
    return _pick_best_digit_read(reads, preferred_len=5)


def _glyphs_by_color(pil_img) -> list[tuple[tuple[int, int, int, int], "np.ndarray", float]]:
    """Renk kümeli glif bulucu (rakam_yaz: dalga çizgileri gliflerin üstünden geçer).

    Ayristirma:
      1) Doygun parlak maskeyi 5x5 açma ile temizle: ince dalga çizgileri
         silinir, glif çekirdekleri (kalın bölgeler) kalır.
      2) Siyah dış kontur (V < 24) kontrolüyle dalga tepelerini ele.
      3) Aynı renk tonundaki (hue) yakın parçaları dalga boşluğu üzerinden
         (12 px'e kadar) tek glifte birleştir.
      4) Birleştirilen TÜM çekirdeklerin yakın çevresinde glifi yeniden kur
         (tek parçayı değil tamamını korur; taşan dalga uçlarını almaz).
    """
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    S, V = hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    y_top, y_bot = int(h * 0.17), int(h * 0.62)
    bg_v = float(np.median(hsv[y_top:y_bot, :, 2])) if y_bot > y_top else 40.0
    # Arka plan temasına uyarlamalı eşikler (mor tema bg_V~66 olduğunda arka planı maskeye sokma!)
    dark_thr = max(24.0, min(44.0, bg_v - 14.0))
    v_fg_thr = max(60, int(round(bg_v + 28.0)))

    band = np.zeros((h, w), bool)
    band[y_top:y_bot, :] = True
    mask = (((S > 60) & (V > v_fg_thr)) & band).astype(np.uint8) * 255

    def _run_pass(open_k: int, min_dark_ring: float, allow_unfiltered_fb: bool):
        opened = cv2.morphologyEx(
            mask, cv2.MORPH_OPEN,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (open_k, open_k)),
        )
        n, labels, stats, _c = cv2.connectedComponentsWithStats(opened, 8)
        raw_comps = []
        outlined_comps = []
        for i in range(1, n):
            x, y, cw, ch, area = [int(v) for v in stats[i]]
            if area < 40 or cw > 70 or ch > 70 or min(cw, ch) < 5:
                continue
            if max(cw, ch) / max(1, min(cw, ch)) > 3.2:
                continue
            rows, cols = np.where(labels == i)
            hue = float(np.median(hsv[rows, cols, 0]))
            sub_m = (labels[y:y + ch, x:x + cw] == i).astype(np.uint8) * 255
            comp = {
                "x": x, "y": y, "w": cw, "h": ch, "area": area, "hue": hue,
                "parts": [(x, y, cw, ch, sub_m)],
            }
            raw_comps.append(comp)
            pad = 3
            xa, ya = max(0, x - pad), max(0, y - pad)
            xb, yb = min(w, x + cw + pad), min(h, y + ch + pad)
            fm = np.zeros((yb - ya, xb - xa), dtype=np.uint8)
            fm[(y - ya):(y - ya + ch), (x - xa):(x - xa + cw)] = sub_m
            ring = (cv2.dilate(fm, np.ones((5, 5), np.uint8)) > 0) & (fm == 0)
            dark_ring = float((hsv[ya:yb, xa:xb, 2][ring] < dark_thr).mean()) if ring.any() else 0.0
            if dark_ring >= min_dark_ring:
                outlined_comps.append(comp)

        comps = outlined_comps if (outlined_comps or not allow_unfiltered_fb) else raw_comps
        changed = True
        while changed:
            changed = False
            for i in range(len(comps)):
                for j in range(i + 1, len(comps)):
                    a, b = comps[i], comps[j]
                    dh = abs(a["hue"] - b["hue"])
                    dh = min(dh, 180 - dh)
                    if dh > 16:
                        continue
                    gx = max(b["x"] - (a["x"] + a["w"]), a["x"] - (b["x"] + b["w"]), 0)
                    gy = max(b["y"] - (a["y"] + a["h"]), a["y"] - (b["y"] + b["h"]), 0)
                    if gx > 12 or gy > 12:
                        continue
                    x0 = min(a["x"], b["x"])
                    y0 = min(a["y"], b["y"])
                    x1 = max(a["x"] + a["w"], b["x"] + b["w"])
                    y1 = max(a["y"] + a["h"], b["y"] + b["h"])
                    if max(x1 - x0, y1 - y0) > 65:
                        continue
                    area = a["area"] + b["area"]
                    comps[i] = {
                        "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0,
                        "area": area,
                        "hue": (a["hue"] * a["area"] + b["hue"] * b["area"]) / area,
                        "parts": a["parts"] + b["parts"],
                    }
                    comps.pop(j)
                    changed = True
                    break
                if changed:
                    break

        res_out = []
        for g in comps:
            if g["w"] < 12 or g["h"] < 12 or g["area"] < 80:
                continue
            x, y, cw, ch = g["x"], g["y"], g["w"], g["h"]
            pad = 3
            xa, ya = max(0, x - pad), max(0, y - pad)
            xb, yb = min(w, x + cw + pad), min(h, y + ch + pad)
            core_union = np.zeros((yb - ya, xb - xa), dtype=np.uint8)
            for px, py, pw, ph, pm in g["parts"]:
                core_union[(py - ya):(py - ya + ph), (px - xa):(px - xa + pw)] = np.maximum(
                    core_union[(py - ya):(py - ya + ph), (px - xa):(px - xa + pw)], pm
                )
            near_core = cv2.dilate(core_union, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
            roi = hsv[ya:yb, xa:xb]
            hue = roi[..., 0].astype(int)
            dh = np.minimum(np.abs(hue - g["hue"]), 180 - np.abs(hue - g["hue"]))
            gm = ((dh <= 14) & (roi[..., 1] > 60) & (roi[..., 2] > v_fg_thr) & (near_core > 0)).astype(np.uint8) * 255
            ys, xs = np.where(gm > 0)
            if len(xs) < 60:
                continue
            bx, by = int(xs.min()), int(ys.min())
            bw, bh = int(xs.max()) - bx + 1, int(ys.max()) - by + 1
            if bw < 12 or bh < 12:
                continue
            res_out.append(((xa + bx, ya + by, bw, bh), gm[by:by + bh, bx:bx + bw], g["hue"]))
        return res_out

    out = _run_pass(open_k=5, min_dark_ring=0.08, allow_unfiltered_fb=True)
    if len(out) < 5:
        # İnce bir rakam (ör. '1' veya '7') 5x5 açmada eridiyse 3x3 açma + sıkı kontur eşiğiyle kurtar
        rescue = _run_pass(open_k=3, min_dark_ring=0.12, allow_unfiltered_fb=False)
        for item in rescue:
            rx, ry, rw, rh = item[0]
            rcx = rx + rw / 2.0
            if any(abs(rcx - (ox + ow / 2.0)) < max(16.0, 0.5 * min(rw, ow)) for (ox, _oy, ow, _oh), _, _ in out):
                continue
            out.append(item)
    out.sort(key=lambda t: t[0][0])
    return out


_DIGIT_FROM_LETTER = {"S": "5", "B": "8", "Z": "2", "G": "6", "O": "0",
                      "I": "1", "L": "1", "A": "4", "T": "7", "J": "3"}


def _digits_via_glyphs(pil_img, engine) -> str:
    """OCR rakam okuyamazsa/eksik okursa glif tabanlı rakam dizisi okur.

    rakam_yaz testinde tüm glifler rakamdır (harf dikkat dağıtıcı yoktur),
    bu yüzden eğik gliflerde OCR'ın harf sandığı çıktılar _DIGIT_FROM_LETTER
    ile rakama çevrilir.
    """
    out = []
    for box, glyph, _hue in _glyphs_by_color(pil_img):
        label, kind, _conf = _classify_glyph(pil_img, box, glyph, engine)
        dig = ""
        if kind == "number" and label.isdigit() and len(label) == 1:
            dig = label
        elif kind == "letter" and label.upper() in _DIGIT_FROM_LETTER:
            dig = _DIGIT_FROM_LETTER[label.upper()]
        if dig:
            out.append((box[0] + box[2] / 2.0, dig))
    out.sort(key=lambda t: t[0])
    return "".join(t[1] for t in out)


def _read_input_box_digits(pil_img, engine) -> str:
    """Tuş takımlı modalın koyu giriş kutusundaki yazılmış rakamları okur."""
    from PIL import Image, ImageOps

    w, h = pil_img.size
    box = pil_img.crop((int(w * 0.28), int(h * 0.55), int(w * 0.72), int(h * 0.65)))
    if box.size[0] < 20 or box.size[1] < 10:
        return ""
    up = ImageOps.autocontrast(box).resize(
        (box.width * 3, box.height * 3), Image.Resampling.LANCZOS
    )
    try:
        res = engine(up, use_det=False, use_cls=False)
    except TypeError:
        try:
            res = engine(up, use_cls=False)
        except Exception:
            return ""
    except Exception:
        return ""
    txts = [t.strip() for _b, t, sc in _extract(res) if t.strip() and sc >= 0.45]
    raw = "".join(txts)
    return "".join(ch for ch in raw if ch.isdigit())


def solve_digits_write(pil_img, engine) -> SolveResult:
    """'Resimdeki rakamları yaz': görseldeki 5 haneli rakamı oku, tuş takımıyla yaz."""
    import time

    started = time.perf_counter()
    result = SolveResult(test_type="rakam_yaz")
    ocr_digits = _read_digit_sequence(pil_img, engine)
    glyph_digits = ""
    if len(ocr_digits) != 5:
        # OCR boş veya eksik (<5 hane, örn. '252') okuduysa glif yedeğini de çalıştır
        glyph_digits = _digits_via_glyphs(pil_img, engine)
        result.notes.append(f"glif yedeği: okunan rakamlar {glyph_digits!r}")
    digits = _pick_best_digit_read([ocr_digits, glyph_digits], preferred_len=5)
    source = "OCR" if digits and digits == ocr_digits else "glif"
    result.notes.append(f"okunan rakamlar: {digits!r} ({len(digits)} hane, kaynak={source})")
    if not digits:
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result
    if len(digits) != 5:
        # Kesin kural: 'Resimdeki rakamları yaz' her zaman 5 hanelidir.
        result.notes.append(f"eksik/fazla okuma ({len(digits)}/5 hane); taze kareyle yeniden denenecek")
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result
    result.answer = int(digits)
    keys = find_keypad(pil_img, engine)
    seq = [k for k in digits if k in keys]
    if "tamam" in keys and len(seq) == len(digits):
        seq.append("tamam")
    if len(seq) == len(digits) + (1 if "tamam" in keys else 0):
        dets = []
        for k in seq:
            cx, cy = keys[k]
            dets.append(Detection(
                label=k, center=(cx, cy),
                box=(cx - 14, cy - 14, cx + 14, cy + 14),
                confidence=1.0, kind="key", matched=True))
        result.click_order = dets
        result.detections = dets
        result.notes.append("tuş takımı: " + " -> ".join(seq))
    else:
        result.notes.append(
            f"tuş takımı eksik: {len(seq)}/{len(digits)} bulundu, "
            f"mevcut={sorted(keys)}")
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


# geriye uyumlu ad (DarkLu'nun eski API'si bu adı kullanıyordu)
solve_rakam_yaz = solve_digits_write


def detect_undo_state(pil_img, engine):
    """'Yanlış cevap, yeni soru.' / 'Geri al' durumunu algılar.

    Döndürür: (durum_var: bool, geri_al_merkez: (x, y) | None) — kutu
    koordinatları pil_img kırpımına göredir.
    """
    import cv2
    import numpy as np

    w, h = pil_img.size
    y0, y1 = int(h * 0.72), h
    crop = np.array(pil_img.convert("RGB"))[y0:y1, :]
    if crop.size == 0:
        return False, None
    gray = cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)
    up = cv2.resize(gray, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
    try:
        res = engine(up, use_cls=False)
    except Exception:
        return False, None
    has_wrong = False
    undo_center = None
    all_texts: list[str] = []
    for box, text, score in _extract(res):
        if score < 0.40:
            continue
        t = fold(text)
        all_texts.append(t)
        if "geri al" in t:
            x1, yy1, x2, yy2 = box[0] / 3.0, box[1] / 3.0, box[2] / 3.0, box[3] / 3.0
            undo_center = (int((x1 + x2) / 2), int(y0 + (yy1 + yy2) / 2))
    joined = " ".join(all_texts)
    # Require the actual error text — NEVER trigger solely on the permanent 'Geri al' button!
    if "yanlis cevap" in joined or ("yanlis" in joined and ("cevap" in joined or "yeni" in joined)):
        has_wrong = True
    return has_wrong, undo_center


def _is_blank(pil_img) -> bool:
    """Soru penceresi boş mu (içerik alanında parlak/renkli öğe yok)?"""
    import cv2
    import numpy as np

    img = np.array(pil_img.convert("RGB"))
    h, w = img.shape[:2]
    band = img[int(h * 0.15):int(h * 0.80), :]
    if band.size == 0:
        return True
    hsv = cv2.cvtColor(band, cv2.COLOR_RGB2HSV)
    V, S = hsv[..., 2], hsv[..., 1]
    bright = float(((V > 110) & (S > 40)).mean())
    return bright < 0.004


# ---------- tek çağrıda çözüm ----------

_CANON_DIALOG_W = 316.0


def _scale_solve_result(result: SolveResult, factor: float) -> None:
    """Çözüm koordinatlarını (merkez/kutu/sürükleme) ölçekler."""
    if abs(factor - 1.0) < 1e-4:
        return
    seen = set()

    def _scale_det(d):
        if id(d) in seen:
            return
        seen.add(id(d))
        d.center = (int(round(d.center[0] * factor)),
                    int(round(d.center[1] * factor)))
        x0, y0, x1, y1 = d.box
        d.box = (int(round(x0 * factor)), int(round(y0 * factor)),
                 int(round(x1 * factor)), int(round(y1 * factor)))

    for d in list(result.detections) + list(result.click_order):
        _scale_det(d)
    if result.drag_from is not None:
        result.drag_from = (int(round(result.drag_from[0] * factor)),
                            int(round(result.drag_from[1] * factor)))
    if result.drag_to is not None:
        result.drag_to = (int(round(result.drag_to[0] * factor)),
                          int(round(result.drag_to[1] * factor)))
    ref = getattr(result, "extra_ref", None)
    if isinstance(ref, (tuple, list)) and len(ref) == 4:
        try:
            result.extra_ref = tuple(int(round(float(v) * factor)) for v in ref)  # type: ignore[attr-defined]
        except Exception:
            pass


def solve_auto(pil_img, engine) -> SolveResult:
    """Pencereyi standart genişliğe getirir, çözer ve koordinatları geri ölçekler.

    Bot kontrol penceresi oyun penceresiyle birlikte küçülüp büyüyebilir;
    çözücüler 316 px genişlikteki görünüme göre ayarlıdır.
    """
    scale = 1.0
    work = pil_img
    try:
        from PIL import Image

        w, h = pil_img.size
        if w > 0 and abs(w - _CANON_DIALOG_W) > 20:
            scale = _CANON_DIALOG_W / float(w)
            new_size = (int(round(_CANON_DIALOG_W)),
                        max(1, int(round(h * scale))))
            work = pil_img.resize(new_size, Image.Resampling.LANCZOS)
    except Exception:
        work, scale = pil_img, 1.0

    result = _solve_auto_core(work, engine)
    if abs(scale - 1.0) > 1e-4:
        _scale_solve_result(result, 1.0 / scale)
    return result


def _solve_auto_core(pil_img, engine) -> SolveResult:
    """Başlığı okur, test tipini sınıflandırır ve doğru çözümleyiciyi çalıştırır."""
    instruction = extract_title(pil_img, engine)
    kind = classify_test_type(instruction)

    if kind == "sayi":
        result = solve_numbers(pil_img, engine)
    elif kind == "sekil":
        result = solve_shape(pil_img, instruction)
    elif kind == "sayma":
        ref = find_reference_automatically(pil_img)
        if ref is None:
            result = SolveResult(test_type="sayma", instruction=instruction)
            result.notes.append("referans eşya bulunamadı")
        else:
            result = solve_count(pil_img, ref, engine)
            result.extra_ref = ref  # type: ignore[attr-defined]
    elif kind == "farkli":
        result = solve_odd(pil_img)
    elif kind == "kaydir":
        result = solve_drag(pil_img)
    elif kind == "cevir":
        result = solve_rotate(pil_img)
    elif kind == "rakam_yaz":
        result = solve_digits_write(pil_img, engine)
    elif kind == "islem":
        # aritmetik ifade çözümü math_expr.solve_math_expression ile (tam kare üzerinde) yapılır
        result = SolveResult(test_type="islem", instruction=instruction)
        result.notes.append("aritmetik ifade: math_expr.solve_math_expression kullanılır")
        return result
    elif kind == "test_degil":
        result = SolveResult(test_type="test_degil", instruction=instruction)
        result.notes.append("bot kontrol testi değil (mağaza/çevrimdışı ekran)")
        return result
    else:
        if _is_blank(pil_img):
            result = SolveResult(test_type="soru_yok", instruction=instruction)
            result.notes.append("pencere boş: soru yüklenmemiş")
            return result
        # Bazı temalarda başlık düşük kontrastlı (pembe) olur ve OCR
        # bozulur ("Resimdeki rakamları yaz" -> "Re ei rea"). Yapısal
        # ipucu: içerikte rakam dizisi + sayı tuş takımı varsa bu tiptir.
        keys = find_keypad(pil_img, engine)
        ndig = sum(1 for k in keys if len(k) == 1 and k.isdigit())
        if ndig >= 6 and _read_digit_sequence(pil_img, engine):
            result = solve_digits_write(pil_img, engine)
            result.notes.append("başlık OCR'ı bozuk; rakam dizisi + tuş takımıyla tanındı")
            result.instruction = instruction
            return result
        result = SolveResult(test_type="bilinmiyor", instruction=instruction)
        result.notes.append("test tipi belirlenemedi")

    result.instruction = instruction
    if not result.test_type or result.test_type == "bilinmiyor":
        result.test_type = kind
    return result


