import glob
import os
import re
import subprocess
import tempfile
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from presets import PRESETS
from rtl_analyzer import lint_rtl, run_yosys_synth
from vcd_parser import format_bus_value, parse_vcd

try:
    from streamlit_ace import st_ace
    HAS_ACE = True
except ImportError:
    HAS_ACE = False

st.set_page_config(page_title="Verilog Web Simulator", layout="wide")
st.title("Browser-Based Verilog RTL Simulator")

TB_HELPER_SIGS = {"pass_count", "fail_count", "i", "j", "k", "idx"}


def parse_verification_status(console_text: str) -> dict:
    """Detect PASS/FAIL counts and markers from self-checking testbench output."""
    match = re.search(r"PASS_COUNT\s*=\s*(\d+)\s+FAIL_COUNT\s*=\s*(\d+)", console_text)
    if match:
        passed = int(match.group(1))
        failed = int(match.group(2))
        return {
            "detected": True,
            "passed": passed,
            "failed": failed,
            "status": "PASS" if failed == 0 and passed > 0 else "FAIL",
        }

    has_fail = bool(re.search(r"\[FAIL\]|\bERROR\b|\$error", console_text, re.IGNORECASE))
    has_pass = bool(re.search(r"\[PASS\]|\bALL\s+.*PASSED\b", console_text, re.IGNORECASE))
    if has_fail:
        return {"detected": True, "passed": None, "failed": None, "status": "FAIL"}
    if has_pass:
        return {"detected": True, "passed": None, "failed": None, "status": "PASS"}
    return {"detected": False}


def build_waveform_figure(vcd_data: dict, selected_signals: list, radix: str) -> go.Figure:
    """Render an interactive GTKWave-style Plotly figure."""
    end_time = vcd_data["end_time"]
    timescale = vcd_data["timescale"]
    n_sigs = len(selected_signals)

    fig = make_subplots(
        rows=n_sigs,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=min(0.06, 0.35 / max(n_sigs, 1)),
    )

    for row_idx, sig_name in enumerate(selected_signals, start=1):
        sig = vcd_data["signals"][sig_name]
        width = sig["width"]
        changes = sig["changes"]

        if not changes:
            continue

        if width == 1:
            xs, ys, hovers = [], [], []
            xz_x, xz_y, xz_text = [], [], []

            for ts, val in changes:
                xs.append(ts)
                if val == "0":
                    ys.append(0.0)
                    hovers.append(f"{sig_name} = 0 @ {ts}{timescale}")
                elif val == "1":
                    ys.append(1.0)
                    hovers.append(f"{sig_name} = 1 @ {ts}{timescale}")
                else:
                    ys.append(0.5)
                    hovers.append(f"{sig_name} = {val.upper()} @ {ts}{timescale}")
                    xz_x.append(ts)
                    xz_y.append(0.5)
                    xz_text.append(val.upper())

            xs.append(end_time)
            ys.append(ys[-1])
            hovers.append(hovers[-1])

            fig.add_trace(
                go.Scatter(
                    x=xs,
                    y=ys,
                    mode="lines",
                    line=dict(shape="hv", width=2, color="#00D26A"),
                    fill="tozeroy",
                    fillcolor="rgba(0, 210, 106, 0.12)",
                    text=hovers,
                    hoverinfo="text",
                    showlegend=False,
                ),
                row=row_idx,
                col=1,
            )

            if xz_x:
                fig.add_trace(
                    go.Scatter(
                        x=xz_x,
                        y=xz_y,
                        mode="markers+text",
                        marker=dict(color="#FF4B4B", size=8),
                        text=xz_text,
                        textposition="top center",
                        textfont=dict(color="#FF4B4B", size=10),
                        hoverinfo="skip",
                        showlegend=False,
                    ),
                    row=row_idx,
                    col=1,
                )

            fig.update_yaxes(
                title_text=sig_name,
                title_font=dict(size=12),
                tickvals=[0, 1],
                ticktext=["0", "1"],
                range=[-0.2, 1.3],
                fixedrange=True,
                row=row_idx,
                col=1,
            )
        else:
            label_x, label_y, label_txt, hover_txt = [], [], [], []
            for i, (t_start, raw_val) in enumerate(changes):
                t_end = changes[i + 1][0] if i + 1 < len(changes) else end_time
                if t_end <= t_start:
                    continue
                fmt_val = format_bus_value(raw_val, width, radix)
                is_unknown = "x" in raw_val.lower() or "z" in raw_val.lower()
                border_col = "#FF4B4B" if is_unknown else "#38BDF8"
                fill_col = "rgba(255, 75, 75, 0.18)" if is_unknown else "rgba(56, 189, 248, 0.16)"

                fig.add_trace(
                    go.Scatter(
                        x=[t_start, t_end, t_end, t_start, t_start],
                        y=[0.1, 0.1, 0.9, 0.9, 0.1],
                        mode="lines",
                        fill="toself",
                        fillcolor=fill_col,
                        line=dict(color=border_col, width=1.5),
                        hoverinfo="skip",
                        showlegend=False,
                    ),
                    row=row_idx,
                    col=1,
                )

                mid_t = (t_start + t_end) / 2.0
                label_x.append(mid_t)
                label_y.append(0.5)
                label_txt.append(fmt_val)
                hover_txt.append(f"{sig_name}[{width-1}:0] = {fmt_val} ({t_start}–{t_end}{timescale})")

            show_text = len(label_x) <= 32
            fig.add_trace(
                go.Scatter(
                    x=label_x,
                    y=label_y,
                    mode="text" if show_text else "markers",
                    text=label_txt if show_text else None,
                    marker=dict(opacity=0) if not show_text else None,
                    textfont=dict(size=11, color="#E2E8F0"),
                    hovertext=hover_txt,
                    hoverinfo="text",
                    showlegend=False,
                ),
                row=row_idx,
                col=1,
            )

            fig.update_yaxes(
                title_text=f"{sig_name}[{width-1}:0]",
                title_font=dict(size=12),
                showticklabels=False,
                range=[-0.1, 1.1],
                fixedrange=True,
                row=row_idx,
                col=1,
            )

    fig.update_xaxes(title_text=f"Time ({timescale})", row=n_sigs, col=1)
    fig.update_layout(
        height=max(240, 105 * n_sigs + 70),
        margin=dict(l=160, r=20, t=20, b=45),
        template="plotly_dark",
        hovermode="closest",
    )
    return fig


# --- Sidebar: Presets, Multi-File Upload & Compiler Settings ---
with st.sidebar:
    st.header("RTL Presets")
    preset_name = st.selectbox("Load Example Design", list(PRESETS.keys()))
    st.caption(PRESETS[preset_name]["description"])

    st.divider()
    st.header("Multi-File Modules")
    extra_files = st.file_uploader(
        "Upload extra .v / .sv modules",
        type=["v", "sv"],
        accept_multiple_files=True,
        help="Compiled alongside design.v and testbench.v.",
    )
    if extra_files:
        st.caption(f"Loaded {len(extra_files)} extra module(s): " + ", ".join(f.name for f in extra_files))

    st.divider()
    st.header("Compiler & Sim Settings")
    use_sv2012 = st.checkbox("Enable SystemVerilog (-g2012)", value=True)
    enable_wall = st.checkbox("Enable All Warnings (-Wall)", value=True)
    sim_timeout = st.slider("Timeout (seconds)", min_value=2, max_value=15, value=5)

# --- Code Editors ---
col1, col2 = st.columns(2)
with col1:
    st.subheader("design.v")
    if HAS_ACE:
        design_code = st_ace(
            value=PRESETS[preset_name]["design"],
            language="verilog",
            theme="monokai",
            font_size=14,
            tab_size=2,
            height=340,
            auto_update=True,
            key=f"design_ace_{preset_name}",
        )
    else:
        design_code = st.text_area(
            "design.v",
            value=PRESETS[preset_name]["design"],
            height=340,
            label_visibility="collapsed",
            key=f"design_txt_{preset_name}",
        )

with col2:
    st.subheader("testbench.v")
    if HAS_ACE:
        tb_code = st_ace(
            value=PRESETS[preset_name]["tb"],
            language="verilog",
            theme="monokai",
            font_size=14,
            tab_size=2,
            height=340,
            auto_update=True,
            key=f"tb_ace_{preset_name}",
        )
    else:
        tb_code = st.text_area(
            "testbench.v",
            value=PRESETS[preset_name]["tb"],
            height=340,
            label_visibility="collapsed",
            key=f"tb_txt_{preset_name}",
        )

# --- Action Buttons ---
btn_col1, btn_col2, _ = st.columns([1.2, 1.8, 4])
with btn_col1:
    run_sim = st.button("Run Simulation", type="primary", width="stretch")
with btn_col2:
    run_lint = st.button("Run RTL Lint & Synthesis Check", width="stretch")

# --- Run Simulation ---
if run_sim:
    with tempfile.TemporaryDirectory() as tmpdir:
        design_path = os.path.join(tmpdir, "design.v")
        tb_path = os.path.join(tmpdir, "tb.v")
        out_path = os.path.join(tmpdir, "sim.vvp")

        with open(design_path, "w", encoding="utf-8") as f:
            f.write(design_code or "")
        with open(tb_path, "w", encoding="utf-8") as f:
            f.write(tb_code or "")

        source_files = [design_path]
        for uf in extra_files or []:
            extra_path = os.path.join(tmpdir, uf.name)
            with open(extra_path, "wb") as ef:
                ef.write(uf.getvalue())
            source_files.append(extra_path)
        source_files.append(tb_path)

        cmd = ["iverilog"]
        if use_sv2012:
            cmd.append("-g2012")
        if enable_wall:
            cmd.append("-Wall")
        cmd.extend(["-o", out_path] + source_files)

        try:
            comp = subprocess.run(cmd, capture_output=True, text=True, timeout=sim_timeout)
            if comp.returncode != 0:
                st.session_state["last_sim"] = {
                    "ok": False,
                    "error": comp.stderr or "Unknown compilation error.",
                }
            else:
                sim = subprocess.run(
                    ["vvp", out_path],
                    cwd=tmpdir,
                    capture_output=True,
                    text=True,
                    timeout=sim_timeout,
                )
                console_text = (sim.stdout + sim.stderr).strip()
                vcd_files = glob.glob(os.path.join(tmpdir, "*.vcd"))
                vcd_bytes = None
                vcd_filename = None
                vcd_parsed = None

                if vcd_files:
                    vcd_path = vcd_files[0]
                    vcd_filename = os.path.basename(vcd_path)
                    with open(vcd_path, "r", encoding="utf-8", errors="replace") as vf:
                        vcd_text = vf.read()
                    vcd_bytes = vcd_text.encode("utf-8")
                    vcd_parsed = parse_vcd(vcd_text)

                st.session_state["last_sim"] = {
                    "ok": True,
                    "warnings": comp.stderr.strip(),
                    "console": console_text,
                    "verification": parse_verification_status(console_text),
                    "vcd_bytes": vcd_bytes,
                    "vcd_filename": vcd_filename,
                    "vcd_parsed": vcd_parsed,
                }
        except FileNotFoundError:
            st.session_state["last_sim"] = {
                "ok": False,
                "error": "Icarus Verilog (iverilog) is not installed or not in your system PATH.",
            }
        except subprocess.TimeoutExpired:
            st.session_state["last_sim"] = {
                "ok": False,
                "error": f"Simulation timed out after {sim_timeout}s (check for missing $finish or infinite loops).",
            }

# --- Run RTL Lint & Optional Yosys Synthesis ---
if run_lint:
    with tempfile.TemporaryDirectory() as tmpdir:
        design_path = os.path.join(tmpdir, "design.v")
        with open(design_path, "w", encoding="utf-8") as f:
            f.write(design_code or "")

        rtl_files = [design_path]
        all_rtl_text = design_code or ""
        for uf in extra_files or []:
            extra_path = os.path.join(tmpdir, uf.name)
            raw_bytes = uf.getvalue()
            with open(extra_path, "wb") as ef:
                ef.write(raw_bytes)
            rtl_files.append(extra_path)
            all_rtl_text += "\n" + raw_bytes.decode("utf-8", errors="replace")

        st.session_state["last_lint"] = {
            "findings": lint_rtl(all_rtl_text),
            "yosys": run_yosys_synth(rtl_files, timeout=max(sim_timeout, 10)),
        }

# --- Render Lint & Synthesis Report ---
lint_res = st.session_state.get("last_lint")
if lint_res:
    st.subheader("RTL Lint & Synthesis Report")
    findings = lint_res["findings"]
    if not findings:
        st.success("Static RTL Lint: 0 issues found (no blocking/non-blocking mix-ups or case latch risks).")
    else:
        for item in findings:
            if item["severity"] == "Error":
                st.error(f"[{item['rule']}] {item['message']}")
            else:
                st.warning(f"[{item['rule']}] {item['message']}")

    yosys = lint_res["yosys"]
    if not yosys["available"]:
        st.info(yosys["message"])
    elif yosys["ok"]:
        if yosys["latches_inferred"] > 0:
            st.error(f"Yosys Synthesis: {yosys['latches_inferred']} unintended latch(es) inferred!")
        else:
            st.success("Yosys Synthesis Passed — 0 unintended latches inferred.")
        with st.expander("View Yosys Cell & Area Statistics"):
            st.code(yosys["output"], language="text")
    else:
        st.error("Yosys Synthesis Failed")
        st.code(yosys["output"], language="text")

# --- Render Simulation Results ---
result = st.session_state.get("last_sim")
if result:
    if not result["ok"]:
        st.error("Compilation / Simulation Failed")
        st.code(result["error"], language="text")
    else:
        verif = result.get("verification", {})
        if verif.get("detected"):
            if verif["status"] == "PASS":
                if verif["passed"] is not None:
                    total = verif["passed"] + verif["failed"]
                    st.success(f"VERIFICATION PASSED — {verif['passed']}/{total} checks passed (0 failed)")
                else:
                    st.success("VERIFICATION PASSED")
            else:
                if verif["failed"] is not None:
                    total = verif["passed"] + verif["failed"]
                    st.error(f"VERIFICATION FAILED — {verif['failed']}/{total} checks failed")
                else:
                    st.error("VERIFICATION FAILED — Check console output for details")
        else:
            st.success("Simulation Complete")

        if result.get("warnings"):
            st.warning("Compiler Warnings (-Wall)")
            st.code(result["warnings"], language="text")

        st.subheader("Console Output")
        st.code(result["console"] or "(No console output)", language="text")

        vcd_parsed = result.get("vcd_parsed")
        if vcd_parsed and vcd_parsed["signals"]:
            st.subheader("Waveform Viewer")

            all_signals = list(vcd_parsed["signals"].keys())
            default_sigs = [
                s for s in all_signals
                if s.count(".") == 1 and s.split(".")[-1] not in TB_HELPER_SIGS
            ] or all_signals[:6]

            ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([3, 1, 1])
            with ctrl_col1:
                selected_sigs = st.multiselect(
                    "Signals to display",
                    options=all_signals,
                    default=default_sigs,
                )
            with ctrl_col2:
                radix = st.selectbox("Bus Radix", ["Hex", "Binary", "Decimal"], index=0)
            with ctrl_col3:
                st.write("")
                st.write("")
                st.download_button(
                    label=f"Download {result['vcd_filename']}",
                    data=result["vcd_bytes"],
                    file_name=result["vcd_filename"],
                    mime="text/plain",
                )

            if selected_sigs:
                fig = build_waveform_figure(vcd_parsed, selected_sigs, radix)
                st.plotly_chart(fig, width="stretch")
            else:
                st.info("Select at least one signal to render the waveform.")
        else:
            st.info("No VCD file detected. Add `$dumpfile(\"wave.vcd\"); $dumpvars(0, tb);` in your testbench to view waveforms.")