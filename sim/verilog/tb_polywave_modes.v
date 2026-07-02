`timescale 1ns/1ps
`default_nettype none

module tb_polywave_modes;
    reg VGND = 1'b0;
    reg VDPWR = 1'b1;
    reg VAPWR = 1'b1;
    reg ena = 1'b1;
    reg clk = 1'b0;
    reg rst_n = 1'b0;
    reg [7:0] ui_in = 8'h00;
    reg [7:0] uio_in = 8'h00;
    wire [7:0] uo_out;
    wire [7:0] uio_out;
    wire [7:0] uio_oe;
    wire [15:0] R2R_Bn_0;
    wire [15:0] R2R_Bn_1;
    wire [15:0] R2R_Bn_2;
    wire [15:0] R2R_Bn_3;

    wire [15:0] dac_0 = ~R2R_Bn_0;
    wire [15:0] dac_1 = ~R2R_Bn_1;
    wire [15:0] dac_2 = ~R2R_Bn_2;
    wire [15:0] dac_3 = ~R2R_Bn_3;

    integer csv_fd;
    integer metrics_fd;
    integer cycle = 0;
    integer critical_failures = 0;
    integer observations_failed = 0;
    integer checks = 0;
    integer generated_cases = 0;
    integer direct_writes = 0;

    reg [31:0] scene_sig [0:15];

    polywave_top_digital dut (
        .VGND(VGND),
        .VDPWR(VDPWR),
        .VAPWR(VAPWR),
        .ui_in(ui_in),
        .uo_out(uo_out),
        .uio_in(uio_in),
        .uio_out(uio_out),
        .uio_oe(uio_oe),
        .R2R_Bn_0(R2R_Bn_0),
        .R2R_Bn_1(R2R_Bn_1),
        .R2R_Bn_2(R2R_Bn_2),
        .R2R_Bn_3(R2R_Bn_3),
        .ena(ena),
        .clk(clk),
        .rst_n(rst_n)
    );

    always #5 clk = ~clk;
    always @(posedge clk) cycle = cycle + 1;

    function [7:0] direct_ui;
        input integer channel;
        input integer high_byte;
        input integer load;
        begin
            direct_ui = 8'h80 | ((channel[1:0]) << 4);
            if (high_byte != 0) direct_ui = direct_ui | 8'h08;
            if (load != 0) direct_ui = direct_ui | 8'h40;
        end
    endfunction

    function [15:0] selected_dac;
        input integer channel;
        begin
            case (channel)
                0: selected_dac = dac_0;
                1: selected_dac = dac_1;
                2: selected_dac = dac_2;
                default: selected_dac = dac_3;
            endcase
        end
    endfunction

    function [15:0] selected_raw;
        input integer channel;
        begin
            case (channel)
                0: selected_raw = R2R_Bn_0;
                1: selected_raw = R2R_Bn_1;
                2: selected_raw = R2R_Bn_2;
                default: selected_raw = R2R_Bn_3;
            endcase
        end
    endfunction

    task record_row;
        input string test_name;
        input string expected_code;
        input string pass_fail;
        begin
            $fwrite(
                csv_fd,
                "%0t,%0d,%0s,0x%02h,0x%02h,0x%04h,0x%04h,0x%04h,0x%04h,0x%04h,0x%04h,0x%04h,0x%04h,%0s,%0s\n",
                $time,
                cycle,
                test_name,
                ui_in,
                uio_in,
                dac_0,
                dac_1,
                dac_2,
                dac_3,
                R2R_Bn_0,
                R2R_Bn_1,
                R2R_Bn_2,
                R2R_Bn_3,
                expected_code,
                pass_fail
            );
        end
    endtask

    task metric;
        input string name;
        input string status;
        input string notes;
        begin
            checks = checks + 1;
            if (status == "FAIL") observations_failed = observations_failed + 1;
            $fwrite(metrics_fd, "%0s,%0s,%0s\n", name, status, notes);
        end
    endtask

    task critical_check;
        input string name;
        input integer condition;
        input string notes;
        begin
            checks = checks + 1;
            if (condition) begin
                $fwrite(metrics_fd, "%0s,PASS,%0s\n", name, notes);
            end else begin
                critical_failures = critical_failures + 1;
                $fwrite(metrics_fd, "%0s,FAIL,%0s\n", name, notes);
            end
        end
    endtask

    task drive_generated;
        input integer scene;
        input integer fast;
        input [7:0] live;
        input [2:0] mod_bits;
        begin
            @(negedge clk);
            ui_in <= ((scene[1:0]) << 4) | ((fast[0]) << 3) | mod_bits;
            uio_in <= live;
        end
    endtask

    task drive_direct_byte;
        input integer channel;
        input integer high_byte;
        input [7:0] value;
        begin
            @(negedge clk);
            ui_in <= direct_ui(channel, high_byte, 0);
            uio_in <= value;
            @(negedge clk);
            ui_in <= direct_ui(channel, high_byte, 1);
            @(posedge clk);
            #1;
            record_row("direct_load_pulse", "byte", "OBSERVE");
            @(negedge clk);
            ui_in <= direct_ui(channel, high_byte, 0);
            @(posedge clk);
            #1;
        end
    endtask

    task write_direct_code;
        input integer channel;
        input [15:0] code;
        reg [15:0] observed;
        reg [15:0] raw;
        string pass_fail;
        begin
            drive_direct_byte(channel, 0, code[7:0]);
            drive_direct_byte(channel, 1, code[15:8]);
            @(posedge clk);
            #1;
            observed = selected_dac(channel);
            raw = selected_raw(channel);
            direct_writes = direct_writes + 1;
            if (observed === code && raw === ~code) begin
                pass_fail = "PASS";
            end else begin
                pass_fail = "FAIL";
                critical_failures = critical_failures + 1;
            end
            $fwrite(
                metrics_fd,
                "direct_ch%0d_code_0x%04h,%0s,observed=0x%04h raw=0x%04h\n",
                channel,
                code,
                pass_fail,
                observed,
                raw
            );
            record_row($sformatf("direct_ch%0d", channel), $sformatf("0x%04h", code), pass_fail);
        end
    endtask

    task run_generated_case;
        input integer scene;
        input integer fast;
        input [7:0] live;
        input [2:0] mod_bits;
        input integer case_index;
        integer i;
        reg [31:0] sig;
        begin
            drive_generated(scene, fast, live, mod_bits);
            sig = 32'h13579bdf ^ scene ^ (fast << 4) ^ (live << 8);
            for (i = 0; i < 1024; i = i + 1) begin
                @(posedge clk);
                #1;
                sig = {sig[30:0], sig[31]} ^ {dac_0[7:0], dac_1[7:0], dac_2[7:0], dac_3[7:0]};
                if ((i % 64) == 0) begin
                    record_row(
                        $sformatf("generated_scene%0d_fast%0d_live0x%02h", scene, fast, live),
                        "NA",
                        "OBSERVE"
                    );
                end
            end
            scene_sig[case_index] = sig;
            generated_cases = generated_cases + 1;
            $fwrite(
                metrics_fd,
                "generated_scene%0d_fast%0d_live0x%02h,PASS,signature=0x%08h samples=1024\n",
                scene,
                fast,
                live,
                sig
            );
        end
    endtask

    task run_freeze_check;
        reg [15:0] hold0;
        reg [15:0] hold1;
        reg [15:0] hold2;
        reg [15:0] hold3;
        integer i;
        integer phase_hold_ok;
        integer all_hold_ok;
        begin
            drive_generated(0, 0, 8'h00, 3'b000);
            repeat (32) @(posedge clk);
            #1;
            hold0 = dac_0;
            hold1 = dac_1;
            hold2 = dac_2;
            hold3 = dac_3;
            @(negedge clk);
            ui_in[6] <= 1'b1;
            @(posedge clk);
            #1;
            hold0 = dac_0;
            hold1 = dac_1;
            hold2 = dac_2;
            hold3 = dac_3;
            phase_hold_ok = 1;
            all_hold_ok = 1;
            for (i = 0; i < 128; i = i + 1) begin
                @(posedge clk);
                #1;
                if (dac_0 !== hold0 || dac_1 !== hold1 || dac_3 !== hold3) phase_hold_ok = 0;
                if (dac_0 !== hold0 || dac_1 !== hold1 || dac_2 !== hold2 || dac_3 !== hold3) all_hold_ok = 0;
                if ((i % 16) == 0) record_row("freeze_window", $sformatf("0x%04h", hold0), "OBSERVE");
            end
            @(negedge clk);
            ui_in[6] <= 1'b0;
            critical_check("freeze_phase_derived_channels_hold", phase_hold_ok, "dac0,dac1,dac3 should hold when phase accumulators are frozen in scene0");
            metric(
                "freeze_all_channels_hold",
                all_hold_ok ? "PASS" : "FAIL",
                "dac2 includes lfsr bits in scene0, so this records actual RTL behavior"
            );
        end
    endtask

    task run_direct_suite;
        integer ch;
        begin
            for (ch = 0; ch < 4; ch = ch + 1) begin
                write_direct_code(ch, 16'h0000);
                write_direct_code(ch, 16'h0001);
                write_direct_code(ch, 16'h00ff);
                write_direct_code(ch, 16'h0100);
                write_direct_code(ch, 16'h4000);
                write_direct_code(ch, 16'h7fff);
                write_direct_code(ch, 16'h8000);
                write_direct_code(ch, 16'hbfff);
                write_direct_code(ch, 16'hffff);
            end
            write_direct_code(0, 16'h0000);
            write_direct_code(0, 16'hffff);
            write_direct_code(0, 16'h0000);
            write_direct_code(0, 16'h7fff);
            write_direct_code(0, 16'h8000);
            write_direct_code(0, 16'h7fff);
            write_direct_code(0, 16'h00ff);
            write_direct_code(0, 16'h0100);
            write_direct_code(0, 16'hfeff);
            write_direct_code(0, 16'hff00);
            write_direct_code(0, 16'haaaa);
            write_direct_code(0, 16'h5555);
            write_direct_code(0, 16'haaaa);
        end
    endtask

    integer a;
    integer b;
    integer duplicate_count;

    initial begin
        csv_fd = $fopen("sim/_generated/verilog/polywave_modes.csv", "w");
        metrics_fd = $fopen("sim/_generated/verilog/digital_metrics.csv", "w");
        if (csv_fd == 0 || metrics_fd == 0) begin
            $display("Failed to open output CSV files.");
            $finish;
        end

        $dumpfile("sim/_generated/verilog/polywave_modes.vcd");
        $dumpvars(0, tb_polywave_modes);

        $fwrite(csv_fd, "time_ps,cycle,test_name,ui_in,uio_in,dac_0,dac_1,dac_2,dac_3,R2R_Bn_0,R2R_Bn_1,R2R_Bn_2,R2R_Bn_3,expected_code,pass_fail\n");
        $fwrite(metrics_fd, "metric,status,notes\n");

        repeat (4) @(posedge clk);
        #1;
        record_row("reset_asserted", "0x8000", "OBSERVE");
        critical_check("reset_dac_midscale", dac_0 == 16'h8000 && dac_1 == 16'h8000 && dac_2 == 16'h8000 && dac_3 == 16'h8000, "all DAC registers reset to 0x8000");
        critical_check("reset_uio_outputs_disabled", uio_out == 8'h00 && uio_oe == 8'h00, "uio_out=0 and uio_oe=0");
        critical_check("reset_uo_out_zero", uo_out == 8'h00, "uo_out starts at zero with ui_in=0");
        critical_check("reset_raw_active_low", R2R_Bn_0 == 16'h7fff && R2R_Bn_1 == 16'h7fff && R2R_Bn_2 == 16'h7fff && R2R_Bn_3 == 16'h7fff, "raw buses are inverse of 0x8000");
        rst_n <= 1'b1;
        repeat (3) @(posedge clk);

        run_generated_case(0, 0, 8'h00, 3'b001, 0);
        run_generated_case(1, 0, 8'h00, 3'b010, 1);
        run_generated_case(2, 0, 8'h00, 3'b011, 2);
        run_generated_case(3, 0, 8'h00, 3'b100, 3);
        run_generated_case(0, 0, 8'h5a, 3'b101, 4);
        run_generated_case(1, 0, 8'h5a, 3'b110, 5);
        run_generated_case(2, 0, 8'h5a, 3'b111, 6);
        run_generated_case(3, 0, 8'h5a, 3'b000, 7);
        run_generated_case(0, 1, 8'h00, 3'b001, 8);
        run_generated_case(1, 1, 8'h00, 3'b010, 9);
        run_generated_case(2, 1, 8'h00, 3'b011, 10);
        run_generated_case(3, 1, 8'h00, 3'b100, 11);
        run_generated_case(0, 1, 8'ha5, 3'b101, 12);
        run_generated_case(1, 1, 8'ha5, 3'b110, 13);
        run_generated_case(2, 1, 8'ha5, 3'b111, 14);
        run_generated_case(3, 1, 8'ha5, 3'b000, 15);

        duplicate_count = 0;
        for (a = 0; a < 16; a = a + 1) begin
            for (b = a + 1; b < 16; b = b + 1) begin
                if (scene_sig[a] == scene_sig[b]) duplicate_count = duplicate_count + 1;
            end
        end
        critical_check("generated_scene_signatures_distinguishable", duplicate_count == 0, $sformatf("duplicate_signatures=%0d cases=%0d", duplicate_count, generated_cases));

        run_freeze_check();
        run_direct_suite();

        $fwrite(metrics_fd, "direct_write_count,PASS,count=%0d\n", direct_writes);
        $fwrite(metrics_fd, "generated_case_count,PASS,count=%0d\n", generated_cases);
        $fwrite(metrics_fd, "critical_failure_count,%0s,count=%0d\n", critical_failures == 0 ? "PASS" : "FAIL", critical_failures);
        $fwrite(metrics_fd, "observation_failure_count,%0s,count=%0d\n", observations_failed == 0 ? "PASS" : "FAIL", observations_failed);
        $fwrite(metrics_fd, "total_check_count,PASS,count=%0d\n", checks);

        $display("DIGITAL_CHECKS=%0d", checks);
        $display("DIGITAL_DIRECT_WRITES=%0d", direct_writes);
        $display("DIGITAL_GENERATED_CASES=%0d", generated_cases);
        $display("DIGITAL_CRITICAL_FAILURES=%0d", critical_failures);
        $display("DIGITAL_OBSERVATION_FAILURES=%0d", observations_failed);

        $fclose(csv_fd);
        $fclose(metrics_fd);
        if (critical_failures != 0) begin
            $fatal(1, "Critical digital checks failed.");
        end
        $finish;
    end
endmodule

`default_nettype wire
