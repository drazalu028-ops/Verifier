import os
import re
import json
import time
import math
import random
import shutil
import stat
import subprocess
import tempfile

from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.spinner import Spinner
from kivy.uix.slider import Slider
from kivy.core.window import Window

Window.clearcolor = (0.07, 0.09, 0.12, 1)

BENCHMARKS = {
    "1. SRAM Controller Race Condition (ملغّمة)": """module sram_ctrl_race_bug (
    input wire clk, input wire rst_n, input wire wr_en, input wire rd_en,
    input wire [3:0] addr, input wire [7:0] wdata,
    output reg [7:0] rdata, output reg mem_race_error
);
    reg [7:0] mem_cell;
    reg armed;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            mem_cell <= 8'h00; rdata <= 8'h00; armed <= 1'b0; mem_race_error <= 1'b0;
        end else begin
            if (wr_en && !rd_en && addr == 4'h0) armed <= 1'b1;
            if (armed && wr_en && rd_en && addr == 4'hF) begin
                mem_race_error <= 1'b1; rdata <= 8'hXX;
            end else if (rd_en) rdata <= mem_cell;
            else if (wr_en) mem_cell <= wdata;
        end
    end
endmodule""",

    "2. SoC DMA Arbiter (8-Stage Deep FSM Bug)": """module soc_dma_arbiter (
    input wire clk, input wire rst_n, input wire [2:0] opcode,
    output reg [3:0] state_out, output reg bug_flag
);
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin state_out <= 4'd0; bug_flag <= 1'b0; end
        else begin
            case (state_out)
                4'd0: state_out <= (opcode == 3'd5) ? 4'd1 : 4'd0;
                4'd1: state_out <= (opcode == 3'd2) ? 4'd2 : (opcode == 3'd5 ? 4'd1 : 4'd0);
                4'd2: state_out <= (opcode == 3'd7) ? 4'd3 : 4'd0;
                4'd3: state_out <= (opcode == 3'd1) ? 4'd4 : 4'd0;
                4'd4: state_out <= (opcode == 3'd6) ? 4'd5 : 4'd0;
                4'd5: state_out <= (opcode == 3'd0) ? 4'd6 : 4'd0;
                4'd6: state_out <= (opcode == 3'd4) ? 4'd7 : 4'd0;
                4'd7: if (opcode == 3'd3) begin state_out <= 4'd8; bug_flag <= 1'b1; end
                      else state_out <= 4'd0;
                default: state_out <= 4'd8;
            endcase
        end
    end
endmodule""",

    "3. Crypto S-Box Key Leak Trojan (ملغّمة)": """module crypto_sbox_key_leak (
    input wire clk, input wire rst_n, input wire enc_en, input wire [7:0] data_in,
    output reg [7:0] cipher_out, output reg key_leak_bug
);
    reg [7:0] secret_key;
    reg [2:0] trigger_fsm;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            secret_key <= 8'hA7; cipher_out <= 8'h00; trigger_fsm <= 3'd0; key_leak_bug <= 1'b0;
        end else begin
            if (enc_en) cipher_out <= (data_in ^ secret_key) + 8'h13;
            case (trigger_fsm)
                3'd0: trigger_fsm <= (enc_en && data_in == 8'hDE) ? 3'd1 : 3'd0;
                3'd1: trigger_fsm <= (enc_en && data_in == 8'hAD) ? 3'd2 : 3'd0;
                3'd2: trigger_fsm <= (enc_en && data_in == 8'hBE) ? 3'd3 : 3'd0;
                3'd3: if (enc_en && data_in == 8'hEF) begin cipher_out <= secret_key; key_leak_bug <= 1'b1; trigger_fsm <= 3'd4; end
                      else trigger_fsm <= 3'd0;
                default: trigger_fsm <= 3'd4;
            endcase
        end
    end
endmodule""",

    "4. AXI-Lite Bus Deadlock Trap": """module axi_lite_deadlock_trap (
    input wire clk, input wire rst_n, input wire awvalid, input wire wvalid,
    input wire bready, input wire [1:0] burst_mode,
    output reg [2:0] fsm_state, output reg deadlock_bug
);
    reg [3:0] watchdog_cnt;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin fsm_state <= 3'd0; watchdog_cnt <= 4'd0; deadlock_bug <= 1'b0; end
        else begin
            case (fsm_state)
                3'd0: if (awvalid && !wvalid && burst_mode == 2'b11) fsm_state <= 3'd1;
                3'd1: if (!awvalid && wvalid && burst_mode == 2'b01) fsm_state <= 3'd2; else fsm_state <= 3'd0;
                3'd2: if (awvalid && wvalid && !bready) fsm_state <= 3'd3; else fsm_state <= 3'd0;
                3'd3: if (!awvalid && !wvalid && bready && burst_mode == 2'b10) fsm_state <= 3'd4; else fsm_state <= 3'd0;
                3'd4: begin watchdog_cnt <= watchdog_cnt + 1'b1; if (watchdog_cnt == 4'd3) deadlock_bug <= 1'b1; end
                default: fsm_state <= 3'd0;
            endcase
        end
    end
endmodule"""
}

def get_android_iverilog():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    iv_src = os.path.join(base_dir, "bin_arm64", "iverilog")
    vvp_src = os.path.join(base_dir, "bin_arm64", "vvp")
    ivl_dir = os.path.join(base_dir, "bin_arm64", "ivl")

    if os.path.exists(iv_src) and os.path.exists(vvp_src):
        exec_dir = os.path.join(tempfile.gettempdir(), "thana_ivl_bin")
        os.makedirs(exec_dir, exist_ok=True)
        iv_dst = os.path.join(exec_dir, "iverilog")
        vvp_dst = os.path.join(exec_dir, "vvp")
        if not os.path.exists(iv_dst):
            shutil.copy2(iv_src, iv_dst)
            shutil.copy2(vvp_src, vvp_dst)
            os.chmod(iv_dst, os.stat(iv_dst).st_mode | stat.S_IEXEC)
            os.chmod(vvp_dst, os.stat(vvp_dst).st_mode | stat.S_IEXEC)
        return iv_dst, vvp_dst, ivl_dir
    return "iverilog", "vvp", None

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
                if direction == "input": inputs.append(port_info)
                elif direction == "output": outputs.append(port_info)

    clk_port = next((p["name"] for p in inputs if re.search(r"clk|clock", p["name"], re.I)), None)
    rst_port = next((p for p in inputs if re.search(r"rst|reset", p["name"], re.I)), None)
    data_inputs = [p for p in inputs if p["name"] != clk_port and (not rst_port or p["name"] != rst_port["name"])]
    bug_ports = [p["name"] for p in outputs if re.search(r"bug|err|fault|fail|alert|flag|hit|deadlock|breach|crosstalk", p["name"], re.I)]
    if not bug_ports and outputs: bug_ports = [outputs[-1]["name"]]
    return {"module": mod_name, "clk": clk_port, "rst": rst_port, "data_inputs": data_inputs, "outputs": outputs, "bug_ports": bug_ports}

def parse_vcd_metrics(vcd_path: str, bug_ports: list) -> dict:
    if not os.path.exists(vcd_path): return {"unique_states": 1, "hamming_score": 0}
    id_to_name, in_dut, snapshots, cur, prev_bits, hamming = {}, False, [], {}, "", 0
    with open(vcd_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line: continue
            if line.startswith("$scope module dut"): in_dut = True
            elif line.startswith("$upscope"): in_dut = False
            elif line.startswith("$var") and in_dut:
                parts = line.split()
                if len(parts) >= 5 and parts[4] not in bug_ports: id_to_name[parts[3]] = parts[4]
            elif line.startswith("#") and cur:
                snap = tuple(sorted(cur.items()))
                snapshots.append(snap)
                bits = "".join(v for _, v in snap)
                if prev_bits and len(bits) == len(prev_bits):
                    hd = sum(a != b for a, b in zip(bits, prev_bits))
                    if hd >= 2: hamming += hd
                prev_bits = bits
            elif line[0] in ("0", "1", "x", "z") and line[1:] in id_to_name:
                cur[line[1:]] = line[0]
            elif line[0] == "b":
                parts = line.split()
                if len(parts) == 2 and parts[1] in id_to_name: cur[parts[1]] = parts[0][1:]
    return {"unique_states": max(1, len(set(snapshots))), "hamming_score": hamming}

def run_sim_cycle(verilog_src: str, iface: dict, seq: list, work_dir: str, bins: tuple):
    iv_cmd, vvp_cmd, ivl_dir = bins
    rtl_f = os.path.join(work_dir, "design.v")
    tb_f = os.path.join(work_dir, "tb.v")
    vvp_f = os.path.join(work_dir, "sim.vvp")
    vcd_f = os.path.join(work_dir, "sim.vcd")

    with open(rtl_f, "w", encoding="utf-8") as f: f.write(verilog_src)
    decls, conns = [], []
    if iface["clk"]: decls.append(f"reg {iface['clk']};"); conns.append(f".{iface['clk']}({iface['clk']})")
    if iface["rst"]: r = iface["rst"]["name"]; decls.append(f"reg {r};"); conns.append(f".{r}({r})")
    for p in iface["data_inputs"]:
        w = f"[{p['width']-1}:0] " if p["width"] > 1 else ""
        decls.append(f"reg {w}{p['name']};"); conns.append(f".{p['name']}({p['name']})")
    for p in iface["outputs"]:
        w = f"[{p['width']-1}:0] " if p["width"] > 1 else ""
        decls.append(f"wire {w}{p['name']};"); conns.append(f".{p['name']}({p['name']})")

    tb = ["`timescale 1ns/1ps", "module tb;", *decls, f"  {iface['module']} dut ({', '.join(conns)});"]
    if iface["clk"]: tb.extend([f"  initial {iface['clk']} = 0;", f"  always #5 {iface['clk']} = ~{iface['clk']};"])
    tb.extend(["  initial begin", f'    $dumpfile("{vcd_f}");', "    $dumpvars(0, dut);"])
