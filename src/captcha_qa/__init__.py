"""QA Tester modülü - DarkLu içinde bot kontrol CAPTCH'lerini çözmek için."""
__version__ = "1.1.0"

from .config import QAConfig, load_qa_config
from .recognize import NumberRecognizer, DetectedNumber, _box_to_xyxy, _extract, _dedupe, order_for_clicking
from .solvers import (
    SolveResult, Detection, classify_test_type, extract_title,
    solve_numbers, solve_shape, solve_count, solve_odd, solve_drag,
    solve_rotate, solve_rakam_yaz, solve_digits_write, solve_auto, _is_blank,
)
from .math_expr import MathSolveResult, solve_math_expression, find_modal_box
from .dialog import find_dialog_box
from .ocr import recognize_from_path
from .mouse import HumanMouse, ClickRecord
from .report import TestResult, print_summary, annotate
