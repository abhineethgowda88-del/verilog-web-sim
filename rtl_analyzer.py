import re
import shutil
import subprocess
from typing import Dict, List


def _strip_comments(code: str) -> str:
    """Remove // single-line and /* */ multi-line Verilog comments."""
    no_block = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
    return re.sub(r"//.*", "", no_block)


def lint_rtl(verilog_code: str) -> List[Dict[str, str]]:
    """Run lightweight static VLSI RTL lint checks on design code."""
    findings: List[Dict[str, str]] = []
    clean = _strip_comments(verilog_code or "")

    # 1. Missing timescale
    if "`timescale" not in clean:
        findings.append({
            "severity": "Warning",
            "rule": "MISSING_TIMESCALE",
            "message": "No `timescale directive found. Add `` `timescale 1ns/1ps `` to avoid mixed-precision simulation.",
        })

    # 2. Extract always blocks (simple brace/begin-end scan by header)
    always_blocks = re.finditer(
        r"\b(always_ff|always_comb|always)\b\s*(@\s*\([^)]*\))?(.*?)(?=\b(?:always_ff|always_comb|always|endmodule|assign|function|task)\b|$)",
        clean,
        flags=re.DOTALL,
    )

    for blk in always_blocks:
        kw = blk.group(1)
        sens = blk.group(2) or ""
        body = blk.group(3) or ""

        is_seq = kw == "always_ff" or bool(re.search(r"\b(posedge|negedge)\b", sens))
        is_comb = kw == "always_comb" or ("*" in sens)

        # Remove for(...) headers so loop counters don't trigger blocking warnings
        body_no_for = re.sub(r"\bfor\s*\([^)]*\)", "", body)

        if is_seq:
            # Look for blocking '=' that is not <=, ==, !=, >=, ===, !==
            if re.search(r"(?<![<>=!])=(?!=)", body_no_for):
                findings.append({
                    "severity": "Warning",
                    "rule": "BLOCKING_IN_SEQ",
                    "message": "Blocking assignment (=) detected inside a sequential (clocked) always block. Use non-blocking (<=) to avoid race conditions.",
                })

        if is_comb:
            if "<=" in body_no_for:
                findings.append({
                    "severity": "Warning",
                    "rule": "NONBLOCKING_IN_COMB",
                    "message": "Non-blocking assignment (<=) detected inside a combinational always block. Use blocking (=).",
                })

    # 3. Case statements missing a default branch (latch risk)
    case_blocks = re.finditer(r"\bcase[xz]?\b(.*?)\bendcase\b", clean, flags=re.DOTALL)
    for cblk in case_blocks:
        if not re.search(r"\bdefault\s*:", cblk.group(1)):
            findings.append({
                "severity": "Error",
                "rule": "LATCH_RISK_CASE",
                "message": "Found a `case` statement without a `default:` branch. This commonly infers unintended latches during synthesis.",
            })

    return findings


def run_yosys_synth(verilog_files: List[str], timeout: int = 10) -> Dict:
    """Run Yosys generic synthesis and cell/latch statistics if yosys is in PATH."""
    yosys_bin = shutil.which("yosys")
    if not yosys_bin:
        return {
            "available": False,
            "message": "Yosys is not installed in PATH (optional). Static RTL lint results are shown above.",
        }

    quoted_files = " ".join(f'"{f}"' for f in verilog_files)
    yosys_script = f"read_verilog -sv {quoted_files}; hierarchy -auto-top; proc; opt; stat"

    try:
        proc = subprocess.run(
            [yosys_bin, "-q", "-p", yosys_script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (proc.stdout + "\n" + proc.stderr).strip()
        latches = len(re.findall(r"\$dlatch|\$_DLATCH", output, flags=re.IGNORECASE))
        return {
            "available": True,
            "ok": proc.returncode == 0,
            "latches_inferred": latches,
            "output": output,
        }
    except subprocess.TimeoutExpired:
        return {
            "available": True,
            "ok": False,
            "latches_inferred": 0,
            "output": f"Yosys synthesis timed out after {timeout}s.",
        }