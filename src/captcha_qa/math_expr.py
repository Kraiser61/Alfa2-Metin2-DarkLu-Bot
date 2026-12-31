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
    """Çerçevede koyu doğrulama modalının (x0, y0, x1, y1) kutusunu bulur.

    Hem Sohan (parlak kar) hem Kızıl Orman (çok koyu arka plan) haritalarında,
    hem de farklı monitör/çözünürlük/DPI ölçeklerinde (768p..4K, %100..%175 DPI)
    tüm bot kontrol boyutlarını (kısa 230px..uzun 408px+) konum toleransıyla bulur:
      1. Yatay ve dikey geniş ROI üzerinde Sobel kenarları (C++ cv2.erode ile hızlı),
      2. Dikey çerçeve kümelerini ölçekten bağımsız geçerli genişlikte eşleştirme,
      3. Birincil: üst/alt yatay çerçeve çizgileri + en-boy oranı + koyu iç gövde
         (koyu Kızıl Orman arka planında bile bozulmaz),
      4. Yedek: koyu iç gövde bloğu + yatay çerçeve oturtma.
    Bulamazsa None döner.
    """
    import cv2
    import numpy as np

    if frame_bgr is None or getattr(frame_bgr, "size", 0) == 0 or frame_bgr.ndim != 3:
        return None
    h, w = frame_bgr.shape[:2]
    if w < 640 or h < 400:
        return None
    u = max(0.5, min(w / 1920.0, h / 1032.0))
    cx = w // 2

    # Geniş arama penceresi: CSS-sabit (%100..%175 DPI) + pencere ölçekli + kaymış tüm modallar
    y_a, y_b = max(0, int(h * 0.03)), min(h, int(h * 0.92))
    half_x = max(420, int(440 * u))
    x_a, x_b = max(0, cx - half_x), min(w, cx + half_x)
    if y_b - y_a < 130 or x_b - x_a < 180:
        return None

    # ROI'yi önce kırp (hızlı Sobel; gy yalnızca yeterli dikey kenar bulunduğunda tembel hesaplanır)
    sub_gray = cv2.cvtColor(frame_bgr[y_a:y_b, x_a:x_b], cv2.COLOR_BGR2GRAY)
    gx = np.abs(cv2.Sobel(sub_gray, cv2.CV_16S, 1, 0, ksize=3))
    gy_cache: dict[str, "np.ndarray"] = {}

    def _get_gy():
        g = gy_cache.get("gy")
        if g is None:
            g = np.abs(cv2.Sobel(sub_gray, cv2.CV_16S, 0, 1, ksize=3))
            gy_cache["gy"] = g
        return g

    def _longest_run_cols(mask_u8, min_len: int):
        """OpenCV C++ 1D erode ile en uzun kesintisiz dikey 1 koşusu >= min_len olan sütunları bulur."""
        if min_len <= 1:
            return [int(c) for c in np.flatnonzero(mask_u8.any(axis=0))]
        if mask_u8.shape[0] < min_len:
            return []
        cand_cols = np.flatnonzero(mask_u8.sum(axis=0) >= min_len)
        if cand_cols.size == 0:
            return []
        eroded = cv2.erode(
            mask_u8[:, cand_cols],
            np.ones((min_len, 1), dtype=np.uint8),
            borderType=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        return [int(cand_cols[c]) for c in np.flatnonzero(eroded.any(axis=0))]

    def _longest_run_rows(mask_u8, min_len: int):
        """OpenCV C++ 1D erode + kesin uzunluk hesabıyla satır koşularını bulur."""
        if mask_u8.shape[1] < min_len or min_len < 1:
            return 0, []
        cand_rows = np.flatnonzero(mask_u8.sum(axis=1) >= min_len)
        if cand_rows.size == 0:
            return 0, []
        eroded = cv2.erode(
            mask_u8[cand_rows, :],
            np.ones((1, min_len), dtype=np.uint8),
            borderType=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
        hits = [int(cand_rows[r]) for r in np.flatnonzero(eroded.any(axis=1))]
        if not hits:
            return 0, []
        max_len = min_len
        for r in hits:
            arr = mask_u8[r, :]
            zeros = np.flatnonzero(arr == 0)
            n = arr.size
            if zeros.size == 0:
                rl = n
            else:
                rl = max(int(zeros[0]), int(n - 1 - zeros[-1]))
                if zeros.size > 1:
                    d = int((zeros[1:] - zeros[:-1]).max()) - 1
                    if d > rl:
                        rl = d
            if rl > max_len:
                max_len = rl
        return max_len, hits

    def _cluster_indices(indices, max_gap: int):
        clusters = []
        for idx in indices:
            if clusters and idx - clusters[-1][-1] <= max_gap:
                clusters[-1].append(idx)
            else:
                clusters.append([idx])
        return clusters

    # Ölçek + DPI bağımsız sınırlar (720p..4K, %100..%175 DPI CSS-sabit modalları kapsar)
    v_thr = max(92, min(115, int(105 * u)))
    min_bw = max(175, min(220, int(200 * u)))
    max_bw = min(int(w * 0.72), max(560, int(480 * u)))
    min_bh = max(120, min(150, int(145 * u)))
    max_bh = min(int(h * 0.84), max(740, int(580 * u)))
    cluster_gap = max(5, int(7 * u))
    gap_bridge = max(10, int(14 * u))
    roi_h = y_b - y_a

    def _search_with_thresh(gx_thr: int, gy_thr: int):
        vmask = (gx > gx_thr).astype(np.uint8)
        v_cols = _longest_run_cols(vmask, v_thr)
        if len(v_cols) < 2:
            return None
        clusters = _cluster_indices(v_cols, cluster_gap)
        if len(clusters) < 2:
            return None
        # Çok sayıda dikey kenar içeren arayüz ekranlarında hızı korumak için en güçlü 10 kümeyi al
        if len(clusters) > 10:
            clusters.sort(key=lambda cl: int(vmask[:, cl[0] : cl[-1] + 1].sum()), reverse=True)
            clusters = sorted(clusters[:10], key=lambda cl: cl[0])

        gy_bin = (_get_gy() > gy_thr).astype(np.uint8)
        best_cand = None  # (score, x0, y0, x1, y1)
        for ci in range(len(clusters)):
            lx = clusters[ci][0]
            lx_end = min(vmask.shape[1], clusters[ci][-1] + 2)
            for cj in range(ci + 1, len(clusters)):
                rx = clusters[cj][-1] + 1
                rx_start = max(0, clusters[cj][0] - 1)
                bw = rx - lx
                if bw < min_bw or bw > max_bw or bw < 16:
                    continue

                # --- Birincil: Yatay çerçeve çizgilerinden doğrudan üst/alt tespit (Kızıl Orman koyu zemin bağışık!) ---
                hmask = gy_bin[:, lx:rx]
                min_h_line = max(20, int(0.66 * bw))
                _, h_rows = _longest_run_rows(hmask, min_h_line)

                pair_found = False
                if len(h_rows) >= 2:
                    h_clusters = _cluster_indices(h_rows, max(6, int(8 * u)))
                    if len(h_clusters) > 14:
                        h_clusters = h_clusters[:7] + h_clusters[-7:]
                    if len(h_clusters) >= 2:
                        # Her yatay kümenin kapsama oranını bir kez hesapla (iç içe döngüde tekrar yok)
                        h_covs = [
                            float(hmask[hc[0] : hc[-1] + 1, :].any(axis=0).mean())
                            for hc in h_clusters
                        ]
                        lv_rows = vmask[:, lx:lx_end].any(axis=1)
                        rv_rows = vmask[:, rx_start:rx].any(axis=1)
                        row_means = sub_gray[:, lx + 4 : rx - 4].mean(axis=1)
                        for hi in range(len(h_clusters)):
                            ry0 = h_clusters[hi][0]
                            top_peak = float(row_means[max(0, ry0 - 1) : min(roi_h, ry0 + 5)].max())
                            if top_peak < 48.0:
                                continue
                            for hj in range(len(h_clusters) - 1, hi, -1):
                                ry1 = h_clusters[hj][-1] + 1
                                bh = ry1 - ry0
                                if bh < min_bh or bh > max_bh:
                                    continue
                                ar = bh / float(bw)
                                if ar < 0.55 or ar > 1.44:
                                    continue
                                bot_peak = float(row_means[max(0, ry1 - 5) : min(roi_h, ry1 + 2)].max())
                                if bot_peak < 48.0:
                                    continue
                                # Dikey kenarlar gerçekten [ry0..ry1] boyunca uzanmalı
                                lv_cov = float(lv_rows[ry0:ry1].mean())
                                rv_cov = float(rv_rows[ry0:ry1].mean())
                                if min(lv_cov, rv_cov) < 0.62:
                                    continue
                                # İç bölge koyu olmalı (modal gövdesi)
                                pad_i = max(4, int(bw * 0.02))
                                inner = sub_gray[ry0 + pad_i : ry1 - pad_i, lx + pad_i : rx - pad_i]
                                if inner.size == 0:
                                    continue
                                dark_mean = float((inner < 72).mean())
                                if dark_mean < 0.42:
                                    continue

                                top_cov = h_covs[hi]
                                bot_cov = h_covs[hj]
                                abs_x0 = x_a + lx
                                abs_x1 = x_a + rx
                                abs_y0 = y_a + ry0
                                abs_y1 = y_a + ry1
                                cx_dist = abs(((abs_x0 + abs_x1) * 0.5) - cx) / max(1.0, 260.0 * u)
                                outer_bonus = 0.65 * min(1.35, ar)
                                score = (
                                    (top_cov + bot_cov) * 1.5
                                    + (lv_cov + rv_cov) * 1.1
                                    + dark_mean * 1.1
                                    + outer_bonus
                                    - 0.30 * cx_dist
                                )
                                pair_found = True
                                if best_cand is None or score > best_cand[0]:
                                    best_cand = (score, abs_x0, abs_y0, abs_x1, abs_y1)

                if pair_found:
                    continue

                # --- Yedek: Koyu iç gövde bloğu + yatay kenar oturtma (bir yatay kenar kısmen kesilmişse) ---
                dark = (sub_gray[:, lx + 4 : rx - 4] < 65).mean(axis=1)
                dark_ok = dark > 0.42
                blocks = []
                cur = None
                for ry in range(roi_h):
                    if dark_ok[ry]:
                        if cur is None:
                            cur = [ry, ry]
                        elif ry - cur[1] <= gap_bridge:
                            cur[1] = ry
                        else:
                            blocks.append(cur)
                            cur = [ry, ry]
                if cur is not None:
                    blocks.append(cur)
                blocks = [b for b in blocks if min_bh - 20 <= (b[1] - b[0] + 1) <= max_bh]
                if not blocks:
                    continue
                blocks.sort(
                    key=lambda b: float(dark[b[0] : b[1] + 1].mean()) * (b[1] - b[0] + 1),
                    reverse=True,
                )
                ry0, ry1 = blocks[0][0], blocks[0][1] + 1

                pad = max(8, int(10 * u))
                top_lo, top_hi = max(0, ry0 - pad), min(roi_h, ry0 + pad + 1)
                bot_lo, bot_hi = max(0, ry1 - pad), min(roi_h, ry1 + pad + 1)
                min_h_soft = max(1, int(0.45 * bw))
                min_h_strong = max(1, int(0.72 * bw))

                top_max, _ = _longest_run_rows(hmask[top_lo:top_hi, :], min_h_soft) if top_hi > top_lo else (0, [])
                bot_max, _ = _longest_run_rows(hmask[bot_lo:bot_hi, :], min_h_soft) if bot_hi > bot_lo else (0, [])
                top_cov = top_max / float(max(1, bw))
                bot_cov = bot_max / float(max(1, bw))
                if max(top_cov, bot_cov) < 0.72 or min(top_cov, bot_cov) < 0.45:
                    continue
                if top_cov >= 0.72:
                    _, top_hits = _longest_run_rows(hmask[top_lo:top_hi, :], min_h_strong)
                    if top_hits:
                        ry0 = top_lo + min(top_hits)
                if bot_cov >= 0.72:
                    _, bot_hits = _longest_run_rows(hmask[bot_lo:bot_hi, :], min_h_strong)
                    if bot_hits:
                        ry1 = bot_lo + max(bot_hits) + 1

                bh = ry1 - ry0
                if bh < min_bh or bh > max_bh:
                    continue
                ar = bh / float(bw)
                if ar < 0.55 or ar > 1.44:
                    continue
                abs_x0 = x_a + lx
                abs_x1 = x_a + rx
                abs_y0 = y_a + ry0
                abs_y1 = y_a + ry1
                dark_mean = float(dark[ry0:ry1].mean())
                cx_dist = abs(((abs_x0 + abs_x1) * 0.5) - cx) / max(1.0, 260.0 * u)
                score = (top_cov + bot_cov) * 1.4 + dark_mean * 1.2 - 0.30 * cx_dist
                if best_cand is None or score > best_cand[0]:
                    best_cand = (score, abs_x0, abs_y0, abs_x1, abs_y1)
        return best_cand

    found = _search_with_thresh(42, 38)
    if found is None:
        # Koyu arka planlar (örn. Kızıl Orman) için yumuşak kenar eşiği yedeği
        found = _search_with_thresh(26, 26)
    if found is None:
        return None
    _, x0, y0, x1, y1 = found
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

    # Tek sayılık veya operatörsüz eksik ifade geçersizdir (örn. '6 - 2' içindeki '-'
    # ve '2' kaçarsa asla '6' diye tıklayıp testi yakma; taze kareyle yeniden dene!).
    if len(nums) < 2 or len(ops) < 1:
        return "", None, ["eksik ifade: işlem işareti ve ikinci sayı bulunamadı"]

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

    min_w = max(5, int(round(6 * scale)))
    max_w = max(50, int(round(68 * scale)))
    min_h = max(9, int(round(12 * scale)))
    out: list[tuple[int, int, int, int, "np.ndarray"]] = []
    for rx0, rx1 in merged_x:
        if (rx1 - rx0) < min_w or (rx1 - rx0) > max_w:
            continue
        sub_dark = dark_near_col[:, rx0:rx1]
        sub_col = col_near_dark[:, rx0:rx1]
        if int(sub_dark.sum()) < 8:
            continue
        ys, xs = np.where(sub_dark | sub_col)
        if len(xs) < 8:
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
        if h_vals.size < 6:
            continue
        hist, _ = np.histogram(h_vals, bins=36, range=(0, 180))
        peak_h = float(np.argmax(hist) * 5 + 2.5)
        dh = np.minimum(
            np.abs(patch_h.astype(np.float32) - peak_h),
            180.0 - np.abs(patch_h.astype(np.float32) - peak_h),
        )
        gm = ((dh <= 16.0) & (patch_s > 75) & (patch_v > 95)).astype(np.uint8) * 255
        gys, gxs = np.where(gm > 0)
        if len(gxs) < 8:
            continue
        tx0, ty0 = int(gxs.min()), int(gys.min())
        tx1, ty1 = int(gxs.max()) + 1, int(gys.max()) + 1
        bw_g, bh_g = tx1 - tx0, ty1 - ty0
        is_dash = bw_g >= min_w and bh_g <= max(12, int(round(14 * scale))) and (bw_g / max(1, bh_g)) >= 1.30
        if not is_dash and (int(sub_dark.sum()) < 20 or len(xs) < 20 or len(gxs) < 18 or bh_g < min_h):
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
    if aspect >= 1.6 and h <= max(15, int(w * 0.70)):
        if runs >= 2:
            return "=", "eq", 0.9
        return "-", "op", 0.9

    # küçük/orta yatay çubuk ('-' işareti dalgalı zeminde 9x6..14x11 px olabilir)
    if aspect >= 1.18 and h <= 12 and runs == 1:
        return "-", "op", 0.86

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

def _recover_minus_between_numbers(expr_bgr, ey0: int, tokens: list[_Token]) -> list[_Token]:
    """İki sayı arasında operatör kaçtıysa yalnızca aradaki dar boşlukta ince '-' çubuğu arar."""
    import cv2
    import numpy as np

    before_eq = _tokens_before_eq(tokens)
    if any(t.kind == "op" for t in before_eq):
        return tokens
    nums = [t for t in before_eq if t.kind == "number"]
    if len(nums) < 2:
        return tokens

    h, w = expr_bgr.shape[:2]
    scale = max(0.5, float(w) / 316.0)
    min_gap = max(10, int(round(12 * scale)))
    hsv = cv2.cvtColor(expr_bgr, cv2.COLOR_BGR2HSV)
    H, S, V = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    bg_v = float(np.median(V))
    dark_thr = max(25.0, min(42.0, bg_v - 12.0))
    dark = (V < dark_thr)

    recovered: list[_Token] = []
    for left, right in zip(nums, nums[1:]):
        gx0 = left.box[2] + 2
        gx1 = right.box[0] - 2
        if (gx1 - gx0) < min_gap:
            continue
        gy0 = max(0, min(left.box[1], right.box[1]) - ey0)
        gy1 = min(h, max(left.box[3], right.box[3]) - ey0)
        if (gy1 - gy0) < 8:
            continue
        p_s = S[gy0:gy1, gx0:gx1]
        p_v = V[gy0:gy1, gx0:gx1]
        p_d = dark[gy0:gy1, gx0:gx1]
        col = ((p_s > 80) & (p_v > 100)).astype(np.uint8) * 255
        if int((col > 0).sum()) < 8:
            continue
        near_d = cv2.dilate((p_d.astype(np.uint8) * 255), np.ones((5, 5), np.uint8)) > 0
        cand = ((col > 0) & near_d).astype(np.uint8) * 255
        n_cc, _lbl, stats, _c = cv2.connectedComponentsWithStats(cand, connectivity=8)
        best = None
        for idx in range(1, n_cc):
            cx, cy, cw, ch, area = stats[idx]
            if area < 8 or cw < max(5, int(round(6 * scale))) or ch > max(12, int(round(13 * scale))):
                continue
            if (cw / max(1.0, float(ch))) < 1.30:
                continue
            if best is None or area > best[4]:
                best = (int(cx), int(cy), int(cw), int(ch), int(area))
        if best is not None:
            bx, by, bw, bh, _ = best
            ax0, ay0 = gx0 + bx, ey0 + gy0 + by
            recovered.append(_Token(
                label="-",
                kind="op",
                x=ax0 + bw // 2,
                y=ay0 + bh // 2,
                box=(ax0, ay0, ax0 + bw, ay0 + bh),
                confidence=0.72,
            ))
    if not recovered:
        return tokens
    return sorted(tokens + recovered, key=lambda t: t.x)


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

    # İki sayı yakalandıysa ama aradaki ince '-' kaçtıysa dar boşlukta geri kazan
    tokens = _recover_minus_between_numbers(expr_bgr, ey0, tokens)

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
