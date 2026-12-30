# Verilog Web Simulator (`verilog-web-sim`)

A browser-based Verilog / SystemVerilog RTL simulator, interactive VCD waveform viewer, and static RTL linter built in Python with **Streamlit**, **Icarus Verilog (`iverilog`)**, and **Plotly**.

## Features

- **In-Browser RTL Simulation:** Compiles and executes Verilog & SystemVerilog (`-g2012`) designs with `-Wall` diagnostics and configurable execution timeouts inside isolated temporary workspaces.
- **Custom Pure-Python VCD Parser & Waveform Viewer:** Parses hierarchical `.vcd` dumps into interactive GTKWave-style Plotly waveforms supporting 1-bit signals, multi-bit bus bands (`Hex`, `Binary`, `Decimal`), 4-state `X`/`Z` highlighting, and `.vcd` export.
- **Automated DV Verification Banner:** Parses self-checking testbench output (`PASS_COUNT` / `FAIL_COUNT`, `[PASS]` / `[FAIL]`) into pass/fail regression status banners.
- **Built-In Synthesizable VLSI Presets:**
  - 4-Bit Synchronous Counter (async active-high reset)
  - 4-Bit Magnitude Comparator (exhaustive 256-vector self-checking testbench using `===`)
  - `1011` Overlapping Sequence Detector (Mealy FSM)
  - Parameterized Synchronous FIFO (`4x8-bit` with wrap-around `full`/`empty` flags)
- **Multi-File `.v` / `.sv` Support:** Upload and compile auxiliary Verilog/SystemVerilog modules alongside the main editor.
- **Static RTL Lint & Optional Yosys Synthesis:** Flags missing `` `timescale `` directives, blocking assignments (`=`) in clocked blocks, non-blocking assignments (`<=`) in combinational blocks, and `case` statements missing a `default:` branch (latch risk). Automatically runs `yosys` cell/latch statistics when available in `PATH`.

## Project Structure

```text
verilog-web-sim/
├── app.py            # Streamlit UI, iverilog/vvp runner, Plotly waveform renderer
├── vcd_parser.py     # Pure-Python VCD parser and bus radix formatter
├── presets.py        # Synthesizable RTL designs and self-checking testbenches
├── rtl_analyzer.py   # Static RTL linter and optional Yosys synthesis wrapper
├── requirements.txt  # Python dependencies
└── .gitignore