import os
import sys
import re
import json
import time
import random
import hashlib
import subprocess
import tempfile
from datetime import datetime, timezone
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

    mod_match = re.search(r"\bmodule\s+([a-zA-Z_][a-zA-Z0-9_$]*)", clean_src)
    mod_name = mod_match.group(1) if mod_match else "dut_top"

    port_pattern = re.findall(
        r"\b(input|output|inout)\b\s*(?:wire|reg|logic)?\s*(?:signed)?\s*(?:\[(\d+)\s*:\s*(\d+)\])?\s*([a-zA-Z0-9_$,\s]+?)(?=[;\)])",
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
                    sig_id = parts[3]
                    sig_name = parts[4]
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

def build_and_run_sim(verilog_src: str, iface: dict, stimulus_seq: list, work_dir: str, vcd_name: str = "sim.vcd") -> tuple:
    rtl_file = os.path.join(work_dir, "design.v")
