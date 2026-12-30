from typing import Dict, List, Tuple


def parse_vcd(vcd_text: str) -> Dict:
    """Parse an Icarus Verilog VCD file into a structured dictionary."""
    timescale = "1ns"
    scope_stack: List[str] = []
    # Map VCD symbol ID -> list of (full_signal_name, bit_width)
    sym_to_signals: Dict[str, List[Tuple[str, int]]] = {}
    # Map VCD symbol ID -> list of (timestamp, raw_value_str)
    sym_changes: Dict[str, List[Tuple[int, str]]] = {}

    lines = vcd_text.splitlines()
    idx = 0
    in_header = True
    current_time = 0
    max_time = 0

    # --- 1. Parse VCD Header ---
    header_tokens: List[str] = []
    while idx < len(lines) and in_header:
        line = lines[idx].strip()
        idx += 1
        if not line:
            continue
        tokens = line.split()
        header_tokens.extend(tokens)
        if "$enddefinitions" in tokens:
            # Consume until the matching $end
            while "$end" not in tokens and idx < len(lines):
                line = lines[idx].strip()
                idx += 1
                tokens = line.split()
                header_tokens.extend(tokens)
            in_header = False

    t = 0
    while t < len(header_tokens):
        tok = header_tokens[t]
        if tok == "$timescale":
            t += 1
            ts_parts = []
            while t < len(header_tokens) and header_tokens[t] != "$end":
                ts_parts.append(header_tokens[t])
                t += 1
            if ts_parts:
                timescale = "".join(ts_parts)
        elif tok == "$scope":
            # Format: $scope <type> <name> $end
            if t + 2 < len(header_tokens):
                scope_stack.append(header_tokens[t + 2])
            while t < len(header_tokens) and header_tokens[t] != "$end":
                t += 1
        elif tok == "$upscope":
            if scope_stack:
                scope_stack.pop()
            while t < len(header_tokens) and header_tokens[t] != "$end":
                t += 1
        elif tok == "$var":
            # Format: $var <type> <size> <id> <reference> [bit_select] $end
            if t + 4 < len(header_tokens):
                width = int(header_tokens[t + 2])
                sym_id = header_tokens[t + 3]
                ref_name = header_tokens[t + 4]
                full_name = ".".join(scope_stack + [ref_name]) if scope_stack else ref_name
                sym_to_signals.setdefault(sym_id, []).append((full_name, width))
                sym_changes.setdefault(sym_id, [])
            while t < len(header_tokens) and header_tokens[t] != "$end":
                t += 1
        t += 1

    # --- 2. Parse Value-Change Section ---
    while idx < len(lines):
        line = lines[idx].strip()
        idx += 1
        if not line or line.startswith("$"):
            continue

        if line.startswith("#"):
            try:
                current_time = int(line[1:])
                if current_time > max_time:
                    max_time = current_time
            except ValueError:
                pass
            continue

        # Multi-bit binary vector: b1010 !
        if line[0] in ("b", "B"):
            parts = line[1:].split()
            if len(parts) == 2:
                val, sym_id = parts[0].lower(), parts[1]
                if sym_id in sym_changes:
                    sym_changes[sym_id].append((current_time, val))
        # Scalar 1-bit value: 0!, 1!, x!, z!
        elif line[0] in ("0", "1", "x", "X", "z", "Z"):
            val = line[0].lower()
            sym_id = line[1:].strip()
            if sym_id in sym_changes:
                sym_changes[sym_id].append((current_time, val))

    # --- 3. Assemble Signal Dictionary ---
    signals: Dict[str, Dict] = {}
    for sym_id, sig_list in sym_to_signals.items():
        changes = sym_changes.get(sym_id, [])
        # Deduplicate multiple transitions at the same timestamp (keep last)
        deduped: List[Tuple[int, str]] = []
        for ts, val in changes:
            if deduped and deduped[-1][0] == ts:
                deduped[-1] = (ts, val)
            else:
                deduped.append((ts, val))
        for full_name, width in sig_list:
            signals[full_name] = {
                "width": width,
                "changes": deduped,
            }

    return {
        "timescale": timescale,
        "end_time": max_time if max_time > 0 else 10,
        "signals": signals,
    }


def format_bus_value(raw_val: str, width: int, radix: str = "Hex") -> str:
    """Format a binary VCD string into Hex, Binary, or Decimal (preserving X/Z)."""
    val = raw_val.lower()
    if "x" in val or "z" in val:
        return val.upper()
    num = int(val, 2)
    if radix == "Hex":
        hex_digits = max(1, (width + 3) // 4)
        return f"0x{num:0{hex_digits}X}"
    if radix == "Decimal":
        return str(num)
    return val.zfill(width)
