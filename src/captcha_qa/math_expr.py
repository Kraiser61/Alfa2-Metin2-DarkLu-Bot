"""İşlem sonucu yazma (aritmetik ifade) testi çözücüsü.

Alfa2 bot kontrol modalı "İşlemin sonucunu yaz" başlığıyla, dalgalı bir
arka plan üzerinde dağınık halde duran rakam ve operatörler (+, -, x, ÷, =, ?)
gösterir. Kullanıcıdan alt taraftaki sayı tuş takımıyla sonucu yazıp
"Tamam"a basması beklenir.

Bu modül:
  1. Modal kutusunu çerçeveden bulur (guard ile aynı geometri),
  2. İfade bandındaki renkli glifleri (rakam ve operatörler) maskeler,
  3. Her glifi OCR + şablon eşleşmesiyle tanır,
  4. Soldan sağa operatör/rakam dizisini (RPN) kurar,
  5. Sonucu güvenli aritmetik ile hesaplar,
  6. Tuş takımı koordinatlarını bulur ve tıklama sırasını üretir.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .solvers import Detection, SolveResult, fold


@dataclass
class MathSolveResult(SolveResult):
    """Aritmetik test için ek alanlarla çözüm sonucu."""

    expression: str = ""
    key_sequence: list[str] = field(default_factory=list)
    expression_debug: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Modal geometrisi
# --------------------------------------------------------------------------

def find_modal_box(frame_bgr):
    """Çerçevede ortadaki koyu doğrulama modalının (x0, y0, x1, y1) kutusunu bulur.

    Modalın parlak çerçeve çizgilerini Sobel kenarlarıyla tarar: en dıştaki
    sürekli dikey kenar sütunları sol/sağ, sürekli yatay kenar satırları
    üst/alt sınırı verir. Bulamazsa None döner.
    """
    import cv2
    import numpy as np

    h, w = frame_bgr.shape[:2]
    if w < 640 or h < 400:
        return None
    u = max(0.5, min(w / 1920.0, h / 1032.0))
    cx, cy = w // 2, h // 2

    gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    gx = np.abs(cv2.Sobel(gray, cv2.CV_16S, 1, 0, ksize=3))
    gy = np.abs(cv2.Sobel(gray, cv2.CV_16S, 0, 1, ksize=3))

    # Dikey çerçeve çizgileri: "kesintisiz en uzun koşu" yöntemi.
    # Eski sütun-toplamı yöntemi ağaç yaprakları gibi yoğun dokulu
    # arka planlarda modalin üst sınırını çok yukarı taşırıyordu.
    y_a, y_b = max(0, int(cy - 380 * u)), min(h, int(cy + 160 * u))
    x_a, x_b = max(0, int(cx - 240 * u)), min(w, int(cx + 240 * u))
    if y_b - y_a < 60 or x_b - x_a < 200:
        return None

    def _longest_run(mask):
        """Satır bazlı 0/1 matrisinin her sütunundaki en uzun kesintisiz 1 koşusu."""
        acc = np.zeros(mask.shape[1], dtype=np.int32)
        best = np.zeros(mask.shape[1], dtype=np.int32)
        for i in range(mask.shape[0]):
            acc = (acc + mask[i]) * mask[i]
            np.maximum(best, acc, out=best)
        return best

    vmask = (gx[y_a:y_b, x_a:x_b] > 45).astype(np.int32)
    v_run = _longest_run(vmask)
    v_thr = max(1, int(110 * u))
    v_cols = [x_a + i for i, v in enumerate(v_run) if v >= v_thr]
    if len(v_cols) < 2:
        return None
    left_cols = [x for x in v_cols if x < cx]
    right_cols = [x for x in v_cols if x >= cx]
    if not left_cols or not right_cols:
        return None
    x0 = min(left_cols)
    x1 = max(right_cols) + 1
    bw = x1 - x0
    if not (200 * u <= bw <= 420 * u):
        return None

    # Dikey sınır: modalin içi koyudur. Koyu satırların en uzun kesintisiz
    # bloğu modalin gövdesini verir; ağaç/doku gibi koyu olmayan bölgeler
    # kendiliğinden elenir.
    dark = (gray[:, x0 + 4:x1 - 4] < 60).mean(axis=1)
    dark_ok = dark > 0.45
    blocks = []
    cur = None
    for y in range(y_a, y_b):
        if dark_ok[y]:
            if cur is None:
                cur = [y, y]
            elif y - cur[1] <= 12:
                cur[1] = y
            else:
                blocks.append(cur)
                cur = [y, y]
    if cur is not None:
        blocks.append(cur)
    blocks = [b for b in blocks if (b[1] - b[0] + 1) >= 120 * u
              and (b[1] - b[0] + 1) <= 560 * u]
    if not blocks:
        return None
    blocks.sort(key=lambda b: (float(dark[b[0]:b[1] + 1].mean()) * (b[1] - b[0] + 1)),
                reverse=True)
    y0, y1 = blocks[0][0], blocks[0][1] + 1

    # Çerçeve çizgileri varsa sınırı en yakın yatay kenar satırına oturt
    hwm = (gy[max(y_a, y0 - 8):min(y_b, y1 + 8), x0:x1] > 45).astype(np.int32)
    try:
        h_run = _longest_run(hwm.T)
        h_thr = int(0.80 * bw)
        off = max(y_a, y0 - 8)
        hr = [off + i for i, v in enumerate(h_run) if v >= h_thr]
        top_c = [y for y in hr if abs(y - y0) <= 8]
        bot_c = [y for y in hr if abs(y - y1) <= 8]
        if top_c:
            y0 = min(top_c)
        if bot_c:
            y1 = max(bot_c) + 1
    except Exception:
        pass
    bh = y1 - y0
    if not (150 * u <= bh <= 560 * u):
        return None
    return (int(x0), int(y0), int(x1), int(y1))


# --------------------------------------------------------------------------
# İfade ifadesi ayrıştırma
# --------------------------------------------------------------------------

@dataclass
class _Token:
    label: str          # rakam: "0".."9" | operatör: "+" "-" "*" "/" | "=" | "?"
    kind: str           # number | op | eq | question
    x: int              # merkez x (modal göreli)
    y: int              # merkez y (modal göreli)
    box: tuple[int, int, int, int]  # x0,y0,x1,y1 (modal göreli)
    confidence: float = 1.0


def _label_to_op(text: str, mask_shape) -> str:
    """Glif metnini operatöre çevirir (RapidOCR Çince/İngilizce çıktıları dahil)."""
    t = (text or "").strip()
    if t in ("+", "＋", "十", "大", "土", "木", "千", "干", "t", "T", "f", "F", "†", "‡"):
        return "+"
    if t in ("-", "−", "–", "—", "一", "ー"):
        return "-"
    if t in ("x", "X", "×", "✕", "*", "Y", "Х", "х"):
        return "*"
    if t in ("÷", "/", ":"):
        return "/"
    if t in ("=", "==", "≡", "な", "二", "ニ", "＝"):
        return "="
    if t in ("?", "？"):
        return "?"
    if t in ("~", "≈", "n", "rn", "m"):
        return "-"
    return t


def _tokens_before_eq(tokens: list[_Token]) -> list[_Token]:
    ordered = sorted(tokens, key=lambda t: t.x)
    out: list[_Token] = []
    for tok in ordered:
        if tok.kind in ("eq", "question"):
            break
        out.append(tok)
    return out


def _merge_adjacent_numbers(seq: list[_Token]) -> list[_Token]:
    """Yan yana bitişik rakam gliflerini tek çok haneli sayıya birleştirir."""
    out: list[_Token] = []
    for tok in seq:
        if (out and tok.kind == "number" and out[-1].kind == "number"):
            prev = out[-1]
            gap = tok.box[0] - prev.box[2]
            avg_w = max(1, ((prev.box[2] - prev.box[0]) + (tok.box[2] - tok.box[0])) / 2.0)
            if gap <= 0.45 * avg_w:
                merged = _Token(
                    label=prev.label + tok.label, kind="number",
                    x=(prev.box[0] + tok.box[2]) // 2, y=(prev.y + tok.y) // 2,
                    box=(prev.box[0], min(prev.box[1], tok.box[1]),
                         tok.box[2], max(prev.box[3], tok.box[3])),
                    confidence=min(prev.confidence, tok.confidence),
                )
                out[-1] = merged
                continue
        out.append(tok)
    return out


def evaluate_tokens(tokens: list[_Token]) -> tuple[str, int | float | None, list[str]]:
    """Token dizisini güvenli biçimde değerlendirir (öncelikli hesap).

    Dalga parçası / gürültüden gelen fazladan operatör veya rakamlar dilbilgisi
    temizliğiyle atılır: geçerli kalıp `sayı (op sayı)+` biçimindedir.
    """
    expr_tokens = _merge_adjacent_numbers(_tokens_before_eq(tokens))

    # 1) Dilbilgisi temizliği: sırayla sayı, operatör, sayı ... bekle
    clean: list[_Token] = []
    expect = "number"
    for tok in expr_tokens:
        if expect == "number":
            if tok.kind == "number":
                clean.append(tok)
                expect = "op"
            # operatör beklenirken sayı gelmezse (bir önceki op'tan sonra sayı)
            elif tok.kind == "op" and not clean and tok.label in ("-", "+"):
                clean.append(tok)  # baştaki tekli işaret
            # beklenmeyen op'lar atlanır
        else:
            if tok.kind == "op":
                clean.append(tok)
                expect = "number"
            # rakam beklenirken gelen başka sayı/bozuk token atlanır

    # sondaki operatör (örn '=' öncesi sarkan dalga parçası) atılır
    while clean and clean[-1].kind == "op":
        clean.pop()

    if not clean:
        return "", None, ["ifadede sayı bulunamadı"]

    # baştaki operatör varsa unary işaret olarak ilk sayıya uygula
    unary = None
    if clean[0].kind == "op":
        unary = clean[0].label
        clean = clean[1:]
        if not clean:
            return "", None, ["ifadede sayı bulunamadı"]

    if clean[-1].kind != "number":
        return "", None, [f"ifade biçimi geçersiz: {[(t.label, t.kind) for t in clean]}"]

    nums: list[int] = []
    ops: list[str] = []
    for i, tok in enumerate(clean):
        if i % 2 == 0:
            if tok.kind != "number":
                return "", None, [f"ifade biçimi geçersiz: {[(t.label, t.kind) for t in clean]}"]
            try:
                nums.append(int(tok.label))
            except ValueError:
                return "", None, [f"sayı okunamadı: {tok.label}"]
        else:
            if tok.kind != "op":
                return "", None, [f"ifade biçimi geçersiz: {[(t.label, t.kind) for t in clean]}"]
            ops.append(tok.label)
    if unary == "-":
        nums[0] = -nums[0]

    # * ve / önce
    reduced_nums: list[object] = [nums[0]]
    reduced_ops: list[str] = []
    for op, n in zip(ops, nums[1:]):
        if op in ("*", "/"):
            a = reduced_nums.pop()
            if op == "*":
                reduced_nums.append(a * n)  # type: ignore[operator]
            else:
                if n == 0:
                    return "", None, ["sıfıra bölme"]
                if isinstance(a, int) and a % n == 0:
                    reduced_nums.append(a // n)
                else:
                    reduced_nums.append(a / n)
        else:
            reduced_nums.append(n)
            reduced_ops.append(op)
    res: object = reduced_nums[0]
    for op, n in zip(reduced_ops, reduced_nums[1:]):
        if op == "+":
            res = res + n  # type: ignore[operator]
        elif op == "-":
            res = res - n  # type: ignore[operator]

    if isinstance(res, float) and res.is_integer():
        res = int(res)

    expr = str(nums[0])
    for op, n in zip(ops, nums[1:]):
        expr += f" {op} {n}"
    return expr, res, []


def format_answer(value: int | float) -> str:
    """Sonucu tuş takımında yazılabilecek biçime çevirir."""
    if isinstance(value, float):
        if value.is_integer():
            value = int(value)
        else:
            # ondalık sonuç: virgül/nokta yok, tam kısmı yaz
            value = int(round(value))
    return str(int(value))


# --------------------------------------------------------------------------
# Glif tespiti ve sınıflandırma
# --------------------------------------------------------------------------

def _color_mask(bgr) -> "np.ndarray":
    """İfade bandındaki parlak, doygun renkli glif maskesi."""
    import cv2
    import numpy as np

    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    S, V = hsv[..., 1].astype(int), hsv[..., 2].astype(int)
    # Rakamlar/operatörler doygun ve parlak renklerde; arka plan koyu ve
    # dalga çizgileri daha soluk/ince.
    mask = (((S > 95) & (V > 140)) | ((V > 200) & (S > 50))).astype(np.uint8) * 255
    return mask


def _glyph_boxes_outlined(expr_bgr) -> list[tuple[int, int, int, int, "np.ndarray"]]:
    """Koyu dış kontur (V < dark_thr) tabanlı glif çıkarıcı (Alfa2'nin 5 yuvalı ifade bandı).

    Dalga çizgilerinin koyu konturu yoktur; rakam ve operatörlerin tamamında
    (+ , - , x , ÷ , = , ?) vardır. Arka plan parlaklığına göre uyarlamalı
    eşik kullanılır (zeytin, yeşil, mor temalar).
    """
    import cv2
    import numpy as np

    h, w = expr_bgr.shape[:2]
    scale = max(0.5, float(w) / 316.0)
    hsv = cv2.cvtColor(expr_bgr, cv2.COLOR_BGR2HSV)
    H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    bg_v = float(np.median(V))
    dark_thr = max(25.0, min(42.0, bg_v - 12.0))

    dark = (V < dark_thr).astype(np.uint8) * 255
    color = ((S > 85) & (V > 105)).astype(np.uint8) * 255

    dark_near_col = (dark > 0) & (cv2.dilate(color, np.ones((5, 5), np.uint8)) > 0)
    col_near_dark = (color > 0) & (
        cv2.dilate(dark_near_col.astype(np.uint8) * 255, np.ones((9, 9), np.uint8)) > 0
    )

    col_sum = dark_near_col.sum(axis=0)
    runs: list[tuple[int, int]] = []
    start = None
    for x, c in enumerate(col_sum):
        if c >= 2:
            if start is None:
                start = x
        elif start is not None:
            runs.append((start, x))
            start = None
    if start is not None:
        runs.append((start, w))

    merge_gap = max(6, int(round(8 * scale)))
    merged_x: list[tuple[int, int]] = []
    for a, b in runs:
        if merged_x and a - merged_x[-1][1] <= merge_gap:
            merged_x[-1] = (merged_x[-1][0], b)
        else:
            merged_x.append((a, b))

    min_w = max(6, int(round(8 * scale)))
    max_w = max(50, int(round(68 * scale)))
    min_h = max(9, int(round(12 * scale)))
    out: list[tuple[int, int, int, int, "np.ndarray"]] = []
    for rx0, rx1 in merged_x:
        if (rx1 - rx0) < min_w or (rx1 - rx0) > max_w:
            continue
        sub_dark = dark_near_col[:, rx0:rx1]
        sub_col = col_near_dark[:, rx0:rx1]
        if int(sub_dark.sum()) < 20:
            continue
        ys, xs = np.where(sub_dark | sub_col)
        if len(xs) < 20:
            continue
        cy0, cy1 = int(ys.min()), int(ys.max()) + 1
        cx0, cx1 = max(0, rx0 + int(xs.min())), min(w, rx0 + int(xs.max()) + 1)
        patch_col = sub_col[cy0:cy1, (cx0 - rx0):(cx1 - rx0)]
        patch_h = H[cy0:cy1, cx0:cx1]
        patch_s = S[cy0:cy1, cx0:cx1]
        patch_v = V[cy0:cy1, cx0:cx1]
        pure = patch_col & (
            cv2.dilate(sub_dark[cy0:cy1, (cx0 - rx0):(cx1 - rx0)].astype(np.uint8) * 255,
                       np.ones((5, 5), np.uint8)) > 0
        )
        h_vals = patch_h[pure] if pure.any() else patch_h[patch_col]
        if h_vals.size < 10:
            continue
        hist, _ = np.histogram(h_vals, bins=36, range=(0, 180))
        peak_h = float(np.argmax(hist) * 5 + 2.5)
        dh = np.minimum(
            np.abs(patch_h.astype(np.float32) - peak_h),
            180.0 - np.abs(patch_h.astype(np.float32) - peak_h),
        )
        gm = ((dh <= 16.0) & (patch_s > 75) & (patch_v > 95)).astype(np.uint8) * 255
        gys, gxs = np.where(gm > 0)
        if len(gxs) < 18:
            continue
        tx0, ty0 = int(gxs.min()), int(gys.min())
        tx1, ty1 = int(gxs.max()) + 1, int(gys.max()) + 1
        bw_g, bh_g = tx1 - tx0, ty1 - ty0
        # Minik nokta/dalga artıklarını ele (düz '-' çubuğunu koru)
        if bh_g < min_h and not (bw_g >= min_w and bw_g / max(1, bh_g) >= 1.4):
            continue
        out.append((cx0 + tx0, cy0 + ty0, bw_g, bh_g, gm[ty0:ty1, tx0:tx1]))
    out.sort(key=lambda t: t[0])
    return out


def _glyph_boxes(bgr) -> list[tuple[int, int, int, int, "np.ndarray"]]:
    """İfade bandındaki tekil glif kutularını (x,y,w,h, mask_crop) döndürür.

    Dalga çizgileri ince ve seyrek bileşenlerdir (doluluk ~0.1-0.25); glifler
    kalın ve dolgundur (doluluk >= ~0.33). Küçük nokta parçaları ('?' noktası)
    aynı x hizasındaki gövdeyle birleştirilir; '=' gibi iki çubuklu gliflerin
    çubukları da birleştirilir. Dalga parçaları asla glife yapıştırılmaz.
    """
    import cv2
    import numpy as np

    mask = _color_mask(bgr)
    h, w = mask.shape[:2]
    opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    n, labels, stats, cents = cv2.connectedComponentsWithStats(opened, connectivity=8)
    comps = []
    for i in range(1, n):
        x, y, cw, ch, area = stats[i]
        if area < 14:
            continue
        if cw > w * 0.40 or ch > h * 0.95:
            continue
        fill = area / max(1, cw * ch)
        aspect = max(cw, ch) / max(1, min(cw, ch))
        # bant kenarından kesilen dalga çizgisi parçaları (ince, kenara yapışık)
        if (y <= 3 or y + ch >= h - 3) and min(cw, ch) <= 12:
            continue
        if (y <= 6 or y + ch >= h - 6) and area < 45:
            continue
        if y <= 2:
            continue
        # dalga çizgisi parçası: seyrek ince bileşen
        if fill < 0.30 and aspect > 1.8:
            continue
        if fill < 0.30 and area < 60:
            continue
        # çok uzun ince çizgi
        if aspect > 4.5:
            continue
        comps.append([int(x), int(y), int(cw), int(ch), i, float(area), fill])

    # yalnızca yüksek dolgulu bileşenler glif adayıdır
    glyph_comps = [c for c in comps if c[6] >= 0.33]
    # hiç yoksa düşük eşikle tekrar dene (küçük glifler için)
    if not glyph_comps:
        glyph_comps = comps

    merged: list[list] = []
    for c in sorted(glyph_comps, key=lambda t: (t[1], t[0])):
        x, y, cw, ch, idx, area, fill = c
        placed = False
        for m in merged:
            mx, my, mw, mh = m[0], m[1], m[2], m[3]
            # yatay örtüşme ve yakın dikey mesafe (nokta/gövde, '=' çubukları)
            x_overlap = min(x + cw, mx + mw) - max(x, mx)
            y_gap = max(0, max(y, my) - min(y + ch, my + mh))
            close_x = abs((x + cw / 2) - (mx + mw / 2)) <= max(cw, mw) * 0.6
            if (x_overlap > 0.4 * min(cw, mw) or close_x) and y_gap <= max(8, int(0.45 * max(ch, mh))):
                # iki küçük çubuk ('=') ya da nokta + gövde birleşir
                if len(m[4]) >= 2 and y_gap > 4:
                    continue
                nx0, ny0 = min(x, mx), min(y, my)
                nx1, ny1 = max(x + cw, mx + mw), max(y + ch, my + mh)
                new_area = m[5] + area
                new_fill = new_area / max(1, (nx1 - nx0) * (ny1 - ny0))
                # Küçük bir parça (nokta, '=' çubuğu) büyük gövdeye ekleniyorsa
                # doluluk düşüşü doğaldır; iki büyük parça birleşiyorsa doluluk korunmalı.
                small_part = min(area, m[5]) < 70
                if new_fill < 0.22 and not small_part:
                    continue
                m[0], m[1], m[2], m[3] = nx0, ny0, nx1 - nx0, ny1 - ny0
                m[5] = new_area
                m[6] = new_fill
                m[4] = list(m[4]) + [idx]
                placed = True
                break
        if not placed:
            merged.append([x, y, cw, ch, [idx], area, fill])

    out = []
    for mx, my, mw, mh, idxs, _area, _fill in merged:
        sub = np.isin(labels[my:my + mh, mx:mx + mw], idxs).astype(np.uint8) * 255
        if (sub > 0).sum() < 14:
            continue
        out.append((int(mx), int(my), int(mw), int(mh), sub))
    out.sort(key=lambda t: t[0])
    return out


def _classify_math_glyph(bgr, box, mask_crop, engine) -> tuple[str, str, float]:
    """Tek glifi rakam (0-9) ya da operatör (+, -, *, /) olarak sınıflandırır.

    Dönüş: (etiket, tür, güven); tür: number | op | none
    """
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    x, y, w, h = box
    pad = 6
    H, W = bgr.shape[:2]
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    crop = bgr[y0:y1, x0:x1]

    fm = np.zeros(crop.shape[:2], dtype=np.uint8)
    ph, pw = min(h, crop.shape[0]), min(w, crop.shape[1])
    fm[pad:min(pad + ph, fm.shape[0]), pad:min(pad + pw, fm.shape[1])] = mask_crop[:ph, :pw]

    aspect = w / max(1, h)

    # yatay dolu bant sayısı: '-' 1 bant, '=' 2 bant
    row_has = (mask_crop > 0).any(axis=1)
    runs = 0
    prev = False
    for v in row_has:
        if v and not prev:
            runs += 1
        prev = bool(v)

    # Uzun yatay ve ince: '-' veya '='
    if aspect >= 1.8 and h <= max(14, int(w * 0.65)):
        if runs >= 2:
            return "=", "eq", 0.9
        return "-", "op", 0.9

    # küçük yatay çubuk ('-' işareti bu testte 9x6 gibi küçük olabilir)
    if aspect >= 1.2 and h <= 10 and runs == 1:
        return "-", "op", 0.85

    # '=' ayırma: iki ayrı yatay bant
    if aspect >= 1.5 and runs >= 2:
        return "=", "eq", 0.85

    # OCR varyantları: maske tabanlı siyah-beyaz görüntü (arka plan gürültüsü temiz)
    variants = []
    # 1) saf maske: beyaz zemin siyah glif
    safe = np.where(fm > 0, 0, 255).astype(np.uint8)
    variants.append(("mask", safe))
    # 2) orijinal crop, parlak
    variants.append(("orig", crop))
    # 3) maske sınırıyla orijinal
    soft = np.where(fm[..., None] > 0, crop, 255).astype(np.uint8)
    variants.append(("soft", soft))

    def ocr_variant(img, scale):
        if img.ndim == 2:
            pil = Image.fromarray(img).convert("RGB")
        else:
            pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        pil = pil.resize((pil.width * scale, pil.height * scale), Image.Resampling.LANCZOS)
        pil = ImageOps.expand(pil, border=20, fill=(255, 255, 255))
        # Tek glif kırpımında det aşaması gereksiz ve yavaş; yalnızca rec çalıştır
        try:
            res = engine(pil, use_det=False, use_cls=False)
        except TypeError:
            res = engine(pil, use_cls=False)
        from .recognize import _extract
        items = [(t.strip(), float(s)) for _b, t, s in _extract(res) if t.strip()]
        items.sort(key=lambda t: (len(t[0]), -t[1]))
        return items

    best_text, best_score = "", 0.0
    for _name, img in variants:
        for scale in (4, 6):
            items = ocr_variant(img, scale)
            if items:
                if items[0][1] > best_score:
                    best_text, best_score = items[0][0], items[0][1]
            if best_score >= 0.9:
                break
        if best_score >= 0.9:
            break

    if best_text:
        mapped = _label_to_op(best_text, mask_crop.shape)
        if mapped in ("+", "-", "*", "/"):
            return mapped, "op", best_score
        if mapped == "=":
            return "=", "eq", best_score
        if mapped == "?":
            return "?", "question", best_score
        # tek veya birleşik çok haneli rakam (örn. '12')
        digits = [c for c in best_text if c.isdigit()]
        if len(digits) == 1:
            return digits[0], "number", best_score
        if 2 <= len(digits) <= 3:
            return "".join(digits), "number", best_score * 0.9

    # OCR tanımadı ama orta artı (+) geometrisi varsa (yatay + dikey merkez şeritleri dolu, köşeler boş)
    if h >= 14 and w >= 12 and 0.55 <= aspect <= 1.55:
        mh_c, mw_c = mask_crop.shape[:2]
        mid_row = float((mask_crop[mh_c // 3 : (2 * mh_c) // 3, :] > 0).any(axis=0).mean())
        mid_col = float((mask_crop[:, mw_c // 3 : (2 * mw_c) // 3] > 0).any(axis=1).mean())
        corners = float(
            (mask_crop[: max(2, mh_c // 4), : max(2, mw_c // 4)] > 0).mean()
            + (mask_crop[: max(2, mh_c // 4), -max(2, mw_c // 4) :] > 0).mean()
            + (mask_crop[-max(2, mh_c // 4) :, : max(2, mw_c // 4)] > 0).mean()
            + (mask_crop[-max(2, mh_c // 4) :, -max(2, mw_c // 4) :] > 0).mean()
        ) / 4.0
        if mid_row >= 0.72 and mid_col >= 0.72 and corners <= 0.18:
            return "+", "op", 0.78

    # OCR başarısız: şablon eşleşmesi (yalnızca gerçek rakam boyutundaysa — minik benekleri rakam sanma!)
    if w >= 10 and h >= 12:
        try:
            from .solvers import _template_scores
            scores = _template_scores(fm, "0123456789")
            if scores:
                ch = max(scores, key=scores.get)
                sc = scores[ch]
                if sc >= 0.40:
                    return ch, "number", float(sc)
        except Exception:
            pass
    return "", "none", 0.0


# --------------------------------------------------------------------------
# Tuş takımı
# --------------------------------------------------------------------------

def find_keypad_in_modal(modal_bgr, engine) -> dict[str, tuple[int, int]]:
    """Modal alt yarısındaki sayı tuş takımının (modal göreli) merkezlerini bulur."""
    import cv2
    from PIL import Image, ImageOps
    from .recognize import _extract
    from .solvers import _complete_keypad

    mh, mw = modal_bgr.shape[:2]
    y_start = int(mh * 0.56)
    band = modal_bgr[y_start:, :]
    pil = Image.fromarray(cv2.cvtColor(band, cv2.COLOR_BGR2RGB))
    pil = pil.resize((pil.width * 3, pil.height * 3), Image.Resampling.LANCZOS)
    pil = ImageOps.autocontrast(pil)
    res = engine(pil, use_cls=False)
    keys: dict[str, tuple[int, int]] = {}
    for box, text, score in _extract(res):
        label = text.strip()
        if not label or score < 0.35:
            continue
        x1, y1, x2, y2 = box
        cx = (x1 + x2) / 2.0 / 3.0
        cy = (y1 + y2) / 2.0 / 3.0 + y_start
        low = label.lower()
        if label.isdigit() and len(label) == 1:
            keys.setdefault(label, (int(cx), int(cy)))
        elif low in ("sil", "tamam", "ok", "enter", "onay", "gönder", "gonder"):
            target = "tamam" if low in ("tamam", "ok", "enter", "onay", "gönder", "gonder") else "sil"
            keys.setdefault(target, (int(cx), int(cy)))
    keys = _complete_keypad(keys, img_size=(mw, mh))
    # 'tamam' yoksa son satır sağ sütundan tahmin et
    if "tamam" not in keys:
        digs = {k: v for k, v in keys.items() if len(k) == 1 and k.isdigit()}
        if len(digs) >= 6:
            xs = sorted(v[0] for v in digs.values())
            ys = sorted(v[1] for v in digs.values())
            # kaba grid: sağ alt köşe
            keys["tamam"] = (max(xs), max(ys))
    return keys


# --------------------------------------------------------------------------
# Ana çözücü
# --------------------------------------------------------------------------

def solve_math_expression(
    frame_bgr, engine, modal_box: tuple[int, int, int, int] | None = None
) -> MathSolveResult:
    """'İşlemin sonucunu yaz' testini çözer (çerçeve BGR üzerinde çalışır).

    modal_box: isteğe bağlı (x, y, w, h) kutusu; verilirse find_modal_box tekrar çalışmaz.
    Sonuç tıklanacak tuşlar `click_order` (Detection listesi, çerçeve mutlak
    koordinatları) olarak döner; tıklanacak bir şey yoksa boş kalır.
    """
    import time

    started = time.perf_counter()
    result = MathSolveResult(test_type="islem")

    if modal_box is not None:
        bx, by, bw, bh = modal_box
        modal = (int(bx), int(by), int(bx + bw), int(by + bh))
    else:
        modal = find_modal_box(frame_bgr)
    if modal is None:
        result.notes.append("modal kutusu bulunamadı")
        return result
    x0, y0, x1, y1 = modal
    modal_bgr = frame_bgr[y0:y1, x0:x1]
    mh, mw = modal_bgr.shape[:2]

    # ifade bandı: başlığın altı, tuş takımının üstü
    ey0, ey1 = int(mh * 0.18), int(mh * 0.46)
    expr_bgr = modal_bgr[ey0:ey1, :]

    # glifleri bul: önce koyu kontur tabanlı çıkarıcı (dalga çizgilerine dayanıklı);
    # 3'ten az yuva bulunursa eski renk tabanlı yönteme düş.
    boxes = _glyph_boxes_outlined(expr_bgr)
    if len(boxes) < 3:
        boxes = _glyph_boxes(expr_bgr)
    tokens: list[_Token] = []
    for bx, by, bw, bh, mask_crop in boxes:
        label, kind, conf = _classify_math_glyph(expr_bgr, (bx, by, bw, bh), mask_crop, engine)
        result.expression_debug.append(
            f"box=({bx},{by},{bw},{bh}) -> {label!r} kind={kind} conf={conf:.2f}"
        )
        if kind == "none" or not label:
            continue
        tokens.append(_Token(
            label=label, kind=kind,
            x=bx + bw // 2, y=ey0 + by + bh // 2,
            box=(bx, ey0 + by, bx + bw, ey0 + by + bh),
            confidence=conf,
        ))

    if not tokens:
        result.notes.append("ifade glifi bulunamadı")
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result

    # operatör olarak sınıflanan tek rakamları düzelt (örn '7' -> '/')
    for tok in tokens:
        if tok.kind == "op" and tok.label not in ("+", "-", "*", "/"):
            tok.label, tok.kind = "?", "question"

    expr, value, notes = evaluate_tokens(tokens)
    # Alfa2 tuş takımında '-' tuşu yoktur; sonuç negatif çıktıysa ve tek operatör
    # düz '-' olamayacak kadar yüksekse (bh >= 13 px) dalga kaplı '+' yanlışlıkla '-' okunmuştur.
    if value is not None and value < 0:
        op_toks = [t for t in _tokens_before_eq(tokens) if t.kind == "op"]
        if len(op_toks) == 1 and op_toks[0].label == "-":
            op_h = op_toks[0].box[3] - op_toks[0].box[1]
            if op_h >= 13:
                op_toks[0].label = "+"
                expr, value, notes = evaluate_tokens(tokens)
                result.notes.append("negatif sonuç + yüksek operatör -> '+' düzeltmesi")
    result.expression = expr
    result.expression_debug.append(f"tokens: {[(t.label, t.kind, t.x) for t in sorted(tokens, key=lambda t: t.x)]}")
    if notes:
        result.notes.extend(notes)
    if value is None:
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result

    answer = format_answer(value)
    result.answer = int(answer) if answer.lstrip("-").isdigit() else None
    result.notes.append(f"ifade: {expr} = {answer}")

    # tuş takımını bul
    keys = find_keypad_in_modal(modal_bgr, engine)
    seq: list[str] = []
    missing = [ch for ch in answer if ch not in keys]
    if not missing:
        seq = list(answer)
        if "tamam" in keys:
            seq.append("tamam")
        else:
            result.notes.append("Tamam tuşu bulunamadı")
    else:
        result.notes.append(f"tuş takımında eksik tuşlar: {missing}; mevcut: {sorted(keys)}")

    result.key_sequence = seq
    dets: list[Detection] = []
    for key in seq:
        if key not in keys:
            continue
        kx, ky = keys[key]
        # modal göreli -> çerçeve mutlak koordinat
        dets.append(Detection(
            label=key,
            center=(x0 + kx, y0 + ky),
            box=(x0 + kx - 14, y0 + ky - 12, x0 + kx + 14, y0 + ky + 12),
            confidence=1.0,
            kind="key",
            matched=True,
        ))
    result.detections = dets
    result.click_order = dets
    result.notes.append(
        f"tuş takımı: {len(keys)} tuş, sıra: {seq or 'yok'}"
    )
    result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result
