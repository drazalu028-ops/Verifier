import os
import sys
import re
import json
import time
import random
import subprocess
import tempfile
from datetime import datetime, timezone
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import gradio as gr


def get_iverilog_bins():
    base_dir = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    for root, dirs, files in os.walk(base_dir):
        if "iverilog.exe" in files and "vvp.exe" in files:
            return os.path.join(root, "iverilog.exe"), os.path.join(root, "vvp.exe")
    return "iverilog", "vvp"


IVERILOG_CMD, VVP_CMD = get_iverilog_bins()

BENCHMARKS = {
    "1. SoC DMA Arbiter (8-Stage Deep FSM Bug)": """module soc_dma_arbiter (
    input wire clk,
    input wire rst_n,
    input wire [2:0] opcode,
    output reg [3:0] state_out,
    output reg bug_flag
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state_out <= 4'd0;
            bug_flag  <= 1'b0;
        end else begin
            case (state_out)
                4'd0: state_out <= (opcode == 3'd5) ? 4'd1 : 4'd0;
                4'd1: state_out <= (opcode == 3'd2) ? 4'd2 : (opcode == 3'd5 ? 4'd1 : 4'd0);
                4'd2: state_out <= (opcode == 3'd7) ? 4'd3 : 4'd0;
                4'd3: state_out <= (opcode == 3'd1) ? 4'd4 : 4'd0;
                4'd4: state_out <= (opcode == 3'd6) ? 4'd5 : 4'd0;
                4'd5: state_out <= (opcode == 3'd0) ? 4'd6 : 4'd0;
                4'd6: state_out <= (opcode == 3'd4) ? 4'd7 : 4'd0;
                4'd7: begin
                    if (opcode == 3'd3) begin
                        state_out <= 4'd8;
                        bug_flag  <= 1'b1;
                    end else begin
                        state_out <= 4'd0;
                    end
                end
                default: state_out <= 4'd8;
            endcase
        end
    end
endmodule""",

    "2. AXI-Lite Bus Protocol Deadlock Trap": """module axi_lite_deadlock_trap (
    input wire clk,
    input wire rst_n,
    input wire awvalid,
    input wire wvalid,
    input wire bready,
    input wire [1:0] burst_mode,
    output reg [2:0] fsm_state,
    output reg deadlock_bug
);
    reg [3:0] watchdog_cnt;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            fsm_state    <= 3'd0;
            watchdog_cnt <= 4'd0;
            deadlock_bug <= 1'b0;
        end else begin
            case (fsm_state)
                3'd0: if (awvalid && !wvalid && burst_mode == 2'b11) fsm_state <= 3'd1;
                3'd1: if (!awvalid && wvalid && burst_mode == 2'b01) fsm_state <= 3'd2;
                      else fsm_state <= 3'd0;
                3'd2: if (awvalid && wvalid && !bready) fsm_state <= 3'd3;
                      else fsm_state <= 3'd0;
                3'd3: if (!awvalid && !wvalid && bready && burst_mode == 2'b10) fsm_state <= 3'd4;
                      else fsm_state <= 3'd0;
                3'd4: begin
                    watchdog_cnt <= watchdog_cnt + 1'b1;
                    if (watchdog_cnt == 4'd3) deadlock_bug <= 1'b1;
                end
                default: fsm_state <= 3'd0;
            endcase
        end
    end
endmodule""",

    "3. RISC-V Privilege Escalation Trojan": """module riscv_priv_escalation_bug (
    input wire clk,
    input wire rst_n,
    input wire [3:0] csr_op,
    input wire irq_pending,
    output reg [1:0] priv_level,
    output reg security_breach
);
    reg [2:0] secret_seq;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            priv_level      <= 2'b00;
            secret_seq      <= 3'd0;
            security_breach <= 1'b0;
        end else begin
            if (secret_seq == 3'd0 && csr_op == 4'hA && !irq_pending)
                secret_seq <= 3'd1;
            else if (secret_seq == 3'd1 && csr_op == 4'h5 && irq_pending)
                secret_seq <= 3'd2;
            else if (secret_seq == 3'd2 && csr_op == 4'hF && !irq_pending)
                secret_seq <= 3'd3;
            else if (secret_seq == 3'd3 && csr_op == 4'h3 && irq_pending)
                secret_seq <= 3'd4;
            else if (secret_seq == 3'd4 && csr_op == 4'hC) begin
                priv_level      <= 2'b11;
                security_breach <= 1'b1;
            end else begin
                secret_seq <= 3'd0;
            end
        end
    end
endmodule""",

    "4. THANA Reversible ALU (5-Bit Crosstalk Stress)": """module thana_crosstalk_stress_dut (
    input wire clk, rst_n, cin,
    input wire [3:0] a_in, b_in,
    output reg [3:0] sum_out,
    output reg cout_out,
    output wire [3:0] a_restored,
    output reg shield_active,
    output reg extreme_crosstalk_event
);
    wire [4:0] carry;
    wire [3:0] rev_sum;
    wire [4:0] raw_result;
    reg  [4:0] last_raw;

    assign carry[0]   = cin;
    assign a_restored = a_in;

    genvar i;
    generate
        for (i = 0; i < 4; i = i + 1) begin : rev_adder
            assign carry[i+1] = (a_in[i] & b_in[i]) | (a_in[i] & carry[i]) | (b_in[i] & carry[i]);
            assign rev_sum[i] = a_in[i] ^ b_in[i] ^ carry[i];
        end
    endgenerate

    assign raw_result = {carry[4], rev_sum};
    wire [4:0] transitions  = raw_result ^ last_raw;
    wire [2:0] switch_count = transitions[0] + transitions[1] + transitions[2] + transitions[3] + transitions[4];

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            last_raw                <= 5'b00000;
            {cout_out, sum_out}     <= 5'b00000;
            shield_active           <= 1'b0;
            extreme_crosstalk_event <= 1'b0;
        end else begin
            shield_active           <= (switch_count >= 3'd2);
            extreme_crosstalk_event <= (switch_count == 3'd5);
            last_raw                <= raw_result;
            {cout_out, sum_out}     <= raw_result;
        end
    end
endmodule"""
}


def parse_verilog_interface(verilog_src: str) -> dict:
    clean_src = re.sub(r"//.*", "", verilog_src)
    clean_src = re.sub(r"/\*.*?\*/", "", clean_src, flags=re.DOTALL)
    mod_match = re.search(r"module\s+([a-zA-Z_][a-zA-Z0-9_$]*)", clean_src)
    mod_name = mod_match.group(1) if mod_match else "dut_top"

    port_pattern = re.findall(
        r"(input|output|inout)\s*(?:wire|reg|logic)?\s*(?:signed)?\s*(?:\[(\d+)\s*:\s*(\d+)\])?\s*([a-zA-Z0-9_$,\s]+?)(?=[;\)])",
        clean_src
    )
    inputs, outputs = [], []
    for direction, msb, lsb, names_str in port_pattern:
        width = (abs(int(msb) - int(lsb)) + 1) if msb != "" else 1
        for raw_name in names_str.split(","):
            name = raw_name.strip().split()[-1] if raw_name.strip() else ""
            if name and name not in ["input", "output", "wire", "reg", "logic"]:
                port_info = {"name": name, "width": width}
                if direction == "input":
                    inputs.append(port_info)
                elif direction == "output":
                    outputs.append(port_info)

    clk_port = next((p["name"] for p in inputs if re.search(r"clk|clock", p["name"], re.I)), None)
    rst_port = next((p for p in inputs if re.search(r"rst|reset", p["name"], re.I)), None)
    data_inputs = [p for p in inputs if p["name"] != clk_port and (not rst_port or p["name"] != rst_port["name"])]

    bug_ports = [
        p["name"] for p in outputs
        if re.search(r"bug|err|fault|fail|alert|flag|hit|deadlock|breach|crosstalk", p["name"], re.I)
    ]
    if not bug_ports and outputs:
        bug_ports = [outputs[-1]["name"]]

    return {
        "module": mod_name,
        "clk": clk_port,
        "rst": rst_port,
        "data_inputs": data_inputs,
        "outputs": outputs,
        "bug_ports": bug_ports
    }


def parse_vcd_whitebox_metrics(vcd_path: str, bug_ports: list) -> dict:
    if not os.path.exists(vcd_path):
        return {"unique_states": 1, "hamming_score": 0, "signals_monitored": 0}

    id_to_name = {}
    in_dut_scope = False
    state_snapshots = []
    current_vals = {}
    prev_bitstring = ""
    total_hamming = 0

    with open(vcd_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith("$scope module dut"):
                in_dut_scope = True
            elif line.startswith("$upscope"):
                in_dut_scope = False
            elif line.startswith("$var") and in_dut_scope:
                parts = line.split()
                if len(parts) >= 5:
                    sig_id, sig_name = parts[3], parts[4]
                    if sig_name not in bug_ports:
                        id_to_name[sig_id] = sig_name
            elif line.startswith("#"):
                if current_vals:
                    snap = tuple(sorted(current_vals.items()))
                    state_snapshots.append(snap)
                    bitstr = "".join(v for _, v in snap)
                    if prev_bitstring and len(bitstr) == len(prev_bitstring):
                        hd = sum(c1 != c2 for c1, c2 in zip(bitstr, prev_bitstring))
                        if hd >= 2:
                            total_hamming += hd
                    prev_bitstring = bitstr
            elif line[0] in ("0", "1", "x", "z"):
                val, sig_id = line[0], line[1:]
                if sig_id in id_to_name:
                    current_vals[sig_id] = val
            elif line[0] == "b":
                parts = line.split()
                if len(parts) == 2 and parts[1] in id_to_name:
                    current_vals[parts[1]] = parts[0][1:]

    return {
        "unique_states": max(1, len(set(state_snapshots))),
        "hamming_score": total_hamming,
        "signals_monitored": len(id_to_name)
    }


def build_and_run_sim(verilog_src: str, iface: dict, stimulus_seq: list, work_dir: str) -> tuple:
    rtl_file = os.path.join(work_dir, "design.v")
    tb_file = os.path.join(work_dir, "tb.v")
    vvp_out = os.path.join(work_dir, "sim.vvp")
    vcd_path = os.path.join(work_dir, "sim.vcd")

    with open(rtl_file, "w", encoding="utf-8") as f:
        f.write(verilog_src)

    decls, conns = [], []
    if iface["clk"]:
        decls.append(f"reg {iface['clk']};")
        conns.append(f".{iface['clk']}({iface['clk']})")
    if iface["rst"]:
        rname = iface["rst"]["name"]
        decls.append(f"reg {rname};")
        conns.append(f".{rname}({rname})")

    for p in iface["data_inputs"]:
        w = f"[{p['width']-1}:0] " if p["width"] > 1 else ""
        decls.append(f"reg {w}{p['name']};")
        conns.append(f".{p['name']}({p['name']})")

    for p in iface["outputs"]:
        w = f"[{p['width']-1}:0] " if p["width"] > 1 else ""
        decls.append(f"wire {w}{p['name']};")
        conns.append(f".{p['name']}({p['name']})")

    tb_lines = [
        "`timescale 1ns/1ps",
        "module tb;",
        *decls,
        f"  {iface['module']} dut ({', '.join(conns)});",
    ]
    if iface["clk"]:
        tb_lines.append(f"  initial {iface['clk']} = 0;")
        tb_lines.append(f"  always #5 {iface['clk']} = ~{iface['clk']};")

    tb_lines.append("  initial begin")
    tb_lines.append(f'    $dumpfile("{vcd_path.replace(chr(92), "/")}");')
    tb_lines.append("    $dumpvars(0, dut);")
    for p in iface["data_inputs"]:
        tb_lines.append(f"    {p['name']} = 0;")

    if iface["rst"]:
        rname = iface["rst"]["name"]
        active_low = rname.lower().endswith("_n") or rname.lower().endswith("n")
        tb_lines.append(f"    {rname} = {0 if active_low else 1};")
        tb_lines.append("    #12;")
        tb_lines.append(f"    {rname} = {1 if active_low else 0};")
    else:
        tb_lines.append("    #10;")

    for step in stimulus_seq:
        for p in iface["data_inputs"]:
            val = step.get(p["name"], 0)
            tb_lines.append(f"    {p['name']} = {val};")
        tb_lines.append("    #10;")
        for bport in iface["bug_ports"]:
            tb_lines.append(f'    if ({bport} === 1'b1) $display("BUG_TRIGGERED:%s:%0t", "{bport}", $time);')

    tb_lines.append("    #10 $finish;")
    tb_lines.append("  end")
    tb_lines.append("endmodule")

    with open(tb_file, "w", encoding="utf-8") as f:
        f.write("
".join(tb_lines))

    comp = subprocess.run([IVERILOG_CMD, "-o", vvp_out, rtl_file, tb_file], capture_output=True, text=True)
    if comp.returncode != 0:
        return False, f"Compile Error:
{comp.stderr}", {}, "", ""

    run = subprocess.run([VVP_CMD, vvp_out], capture_output=True, text=True)
    bug_hit = "BUG_TRIGGERED" in run.stdout
    metrics = parse_vcd_whitebox_metrics(vcd_path, iface["bug_ports"])
    return bug_hit, run.stdout, metrics, vcd_path, "
".join(tb_lines)


def frontier_sample(width: int) -> int:
    max_val = (1 << min(width, 16)) - 1
    if random.random() < 0.35:
        return random.choice([0, 1, max_val, max_val >> 1])
    return random.randint(0, max_val)


def verify_rtl(verilog_code: str, max_iters: int, seq_len: int):
    if not verilog_code.strip():
        return "⚠️ يرجى إدخال كود Verilog أولاً.", "", None, None, None

    iface = parse_verilog_interface(verilog_code)
    if not iface["data_inputs"]:
        return "⚠️ لم يتم العثور على مداخل بيانات (Inputs) في الدائرة.", "", None, None, None

    work_dir = tempfile.mkdtemp(prefix="thana_rtl_v2_")
    best_seq = [{p["name"]: frontier_sample(p["width"]) for p in iface["data_inputs"]} for _ in range(int(seq_len))]
    best_score = -1
    dead_ends = set()
    history_states = []
    bug_found = False
    found_iter = -1
    sim_log = ""
    last_vcd = ""

    start_t = time.time()
    for it in range(1, int(max_iters) + 1):
        cand_seq = [dict(s) for s in best_seq]
        idx = random.randint(0, len(cand_seq) - 1)
        target_p = random.choice(iface["data_inputs"])
        cand_seq[idx][target_p["name"]] = frontier_sample(target_p["width"])

        seq_sig = str(cand_seq)
        if seq_sig in dead_ends:
            continue

        hit, out_txt, metrics, vcd_p, _ = build_and_run_sim(verilog_code, iface, cand_seq, work_dir)
        if out_txt.startswith("Compile Error"):
            return f"❌ خطأ في ترجمة كود Verilog:
{out_txt}", "", None, None, None

        last_vcd = vcd_p
        score = metrics["unique_states"] * 12 + metrics["hamming_score"]

        if score < best_score * 0.6:
            dead_ends.add(seq_sig)
        elif score >= best_score:
            best_score = score
            best_seq = cand_seq

        history_states.append(metrics["unique_states"])

        if hit:
            bug_found = True
            found_iter = it
            sim_log = out_txt
            best_seq = cand_seq
            _, _, _, last_vcd, _ = build_and_run_sim(verilog_code, iface, best_seq, work_dir)
            break

    elapsed = round(time.time() - start_t, 3)

    arr = np.array(history_states if history_states else [1], dtype=float)
    rng = np.random.default_rng(2026)
    boot_means = [np.mean(rng.choice(arr, size=len(arr), replace=True)) for _ in range(50)]
    boot_std = float(np.std(boot_means))
    z_score = round(float((np.max(arr) - np.mean(arr)) / (boot_std + 1e-6)), 2)

    fig, ax = plt.subplots(figsize=(7, 3.2))
    ax.plot(history_states, label="THANA Subspace States", color="#00b4d8", linewidth=2)
    ax.set_title("THANA Quantum-Inspired Whitebox State Exploration")
    ax.set_xlabel("Iteration")
    ax.set_ylabel("States Covered")
    ax.grid(True, alpha=0.3)
    ax.legend()
    plt.tight_layout()

    audit_data = {
        "tool": "THANA RTL Verifier PRO v2.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "module": iface["module"],
        "bug_detected": bug_found,
        "iterations_run": found_iter if bug_found else int(max_iters),
        "dead_ends_pruned": len(dead_ends),
        "max_internal_states": int(np.max(arr)),
        "bootstrap_z_score": z_score,
        "elapsed_sec": elapsed,
        "counterexample_trace": best_seq
    }
    audit_path = os.path.join(work_dir, "THANA_Audit_Certificate.json")
    with open(audit_path, "w", encoding="utf-8") as jf:
        json.dump(audit_data, jf, indent=2, ensure_ascii=False)

    if bug_found:
        status = (
            f"🚨 تم اكتشاف خطأ حرج (BUG DETECTED) في الدورة رقم {found_iter}!
"
            f"• اسم الوحدة: {iface['module']} | منافذ الخطأ: {', '.join(iface['bug_ports'])}
"
            f"• المسارات الميتة المستبعدة (Backtracking): {len(dead_ends)}
"
            f"• مؤشر الثقة الإحصائي (Bootstrap Z-Score): {z_score}
"
            f"• زمن الفحص: {elapsed} ثانية
"
            f"• سجل المحاكي:
{sim_log.strip()}"
        )
    else:
        status = (
            f"✅ اكتمل الفحص ({int(max_iters)} دورة) بدون تفعيل منافذ الخطأ.
"
            f"• أقصى حالات داخلية مغطاة: {int(np.max(arr))} | مسارات ميتة مستبعدة: {len(dead_ends)}
"
            f"• مؤشر الثقة الإحصائي (Bootstrap Z-Score): {z_score}
"
            f"• زمن الفحص: {elapsed} ثانية"
        )

    trace_lines = [f"Cycle {i+1}: " + ", ".join(f"{k}={v}" for k, v in step.items()) for i, step in enumerate(best_seq)]
    return status, "
".join(trace_lines), fig, audit_path, last_vcd if os.path.exists(last_vcd) else None


def load_benchmark(choice):
    return BENCHMARKS.get(choice, "")


with gr.Blocks(title="THANA RTL Verifier PRO v2.0", theme=gr.themes.Soft()) as demo:
    gr.Markdown("# 🛡️ THANA RTL Verifier PRO v2.0
أداة التحقق الهجين الأبيض-الصندوق (Whitebox RTL Verification) واكتشاف الأخطاء العميقة في تصاميم Verilog.")
    with gr.Row():
        with gr.Column(scale=5):
            bench_dd = gr.Dropdown(
                choices=list(BENCHMARKS.keys()),
                value=list(BENCHMARKS.keys())[0],
                label="اختر نموذج اختبار قياسي (Benchmark) أو الصق كودك أدناه"
            )
            code_in = gr.Code(value=list(BENCHMARKS.values())[0], language="verilog", label="كود التصميم (Verilog RTL)", lines=16)
            with gr.Row():
                iters_sl = gr.Slider(50, 1500, value=300, step=50, label="أقصى عدد دورات البحث (Max Iterations)")
                seq_sl = gr.Slider(6, 32, value=14, step=2, label="طول تسلسل الاختبار (Sequence Length)")
            run_btn = gr.Button("🚀 بدء الفحص والتحقق (Run Verification)", variant="primary")

        with gr.Column(scale=5):
            status_out = gr.Textbox(label="تقرير نتيجة الفحص (Verification Report)", lines=7)
            plot_out = gr.Plot(label="منحنى استكشاف الحالات الداخلية (Subspace Exploration)")
            trace_out = gr.Textbox(label="تسلسل المدخلات الحرج (Counterexample / Best Trace)", lines=6)
            with gr.Row():
                json_file_out = gr.File(label="شهادة التدقيق الإحصائي (Audit JSON)")
                vcd_file_out = gr.File(label="ملف الموجات للتحليل (sim.vcd)")

    bench_dd.change(fn=load_benchmark, inputs=bench_dd, outputs=code_in)
    run_btn.click(
        fn=verify_rtl,
        inputs=[code_in, iters_sl, seq_sl],
        outputs=[status_out, trace_out, plot_out, json_file_out, vcd_file_out]
    )

if __name__ == "__main__":
    demo.launch(inbrowser=True)
