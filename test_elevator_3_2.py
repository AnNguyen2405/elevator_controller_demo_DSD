from collections import deque
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge
import pygame

# Window & Layout Constants
WIDTH, HEIGHT = 1280, 740
FLOORS = 4
SHAFT_X, SHAFT_W = 55, 145
SHAFT_TOP, SHAFT_BOTTOM = 75, 455
FLOOR_SPAN = (SHAFT_BOTTOM - SHAFT_TOP) / (FLOORS - 1)

# Timing & Animation Constants
TICKS_PER_FLOOR = 6     # 6 Verilog clock cycles per floor (< MOVE_TIMEOUT=12)
WAVE_HISTORY = 36       # Number of clock cycles shown in waveform viewer
TARGET_FPS = 60         # Smooth 60 FPS rendering
FRAMES_PER_TICK = 7     # ~8.5 Verilog clocks/sec

# Colors
BG_COLOR = (20, 22, 28)
PANEL_COLOR = (30, 34, 42)
CARD_COLOR = (38, 43, 53)
SHAFT_COLOR = (15, 17, 22)
GRID_COLOR = (48, 53, 64)
TEXT_COLOR = (235, 238, 245)
MUTED_TEXT = (145, 152, 165)
ACCENT_BLUE = (52, 152, 219)
ACCENT_CYAN = (26, 188, 156)
ACCENT_GREEN = (46, 204, 113)
ACCENT_AMBER = (241, 196, 15)
ACCENT_RED = (231, 76, 60)
ACCENT_PURPLE = (155, 89, 182)
BTN_OFF = (55, 60, 70)

STATE_NAMES = {
    0: "CALLING",
    1: "MOVING_UP",
    2: "MOVING_DOWN",
    3: "STOPPING",
    4: "DOOR_OPENING",
    5: "DOOR_OPEN",
    6: "DOOR_CLOSING",
    7: "NEXT_STOP",
    8: "ERROR",
}

STATE_SHORT = {
    0: "CALL",
    1: "UP",
    2: "DOWN",
    3: "STOP",
    4: "D_OPN",
    5: "OPEN",
    6: "D_CLS",
    7: "NEXT",
    8: "ERR",
}

ERROR_NAMES = {
    0: "NONE",
    1: "ERR_EMERGENCY",
    2: "ERR_INTERLOCK",
    3: "ERR_TRAVEL_TIMEOUT",
    4: "ERR_DOOR_TIMEOUT",
    5: "ERR_POSITION",
    6: "ERR_MISSED_STOP",
    7: "ERR_DOOR_RETRY",
}


def safe_int(sig, default=0):
    try:
        return int(sig.value)
    except ValueError:
        return default


def lerp(a, b, t):
    return a + (b - a) * t


@cocotb.test()
async def run_elevator_sim(dut):
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Verilog Elevator Co-Simulation — Smooth 60 FPS Signal & Waveform Viewer")

    font_xs = pygame.font.SysFont("consolas", 13)
    font_sm = pygame.font.SysFont("consolas", 15)
    font_md = pygame.font.SysFont("consolas", 16, bold=True)
    title_font = pygame.font.SysFont("consolas", 20, bold=True)

    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    wave_keys = [
        "req", "at_flr", "found", "chosen", "state",
        "timer", "m_up", "m_dn", "d_opn", "d_cls", "brake", "alarm"
    ]
    waves = {k: deque([0] * WAVE_HISTORY, maxlen=WAVE_HISTORY) for k in wave_keys}

    async def reset_system():
        dut.rst_n.value = 0
        dut.request.value = 0
        dut.floor_sensor.value = 0
        dut.at_floor.value = 1
        dut.door_closed.value = 1
        dut.door_locked.value = 1
        dut.door_opened.value = 0
        dut.obstacle.value = 0
        dut.emergency.value = 0
        for _ in range(3):
            await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
        dut.rst_n.value = 1
        await RisingEdge(dut.clk)
        for k in wave_keys:
            waves[k].extend([0] * WAVE_HISTORY)

    await reset_system()

    car_ticks = 0
    door_pos = 0.0
    prev_car_pos = curr_car_pos = 0.0
    prev_door_pos = curr_door_pos = 0.0
    frame_substep = FRAMES_PER_TICK

    pulse_request = 0
    obstacle_active = False
    emergency_active = False
    fault_jam_door = False
    fault_stall_motor = False
    paused = False
    step_once = False
    tick_count = 0

    floor_btns = [pygame.Rect(235, 76 + (3 - f) * 40, 155, 34) for f in range(FLOORS)]
    btn_obstacle = pygame.Rect(235, 244, 155, 32)
    btn_emergency = pygame.Rect(235, 282, 155, 32)
    btn_jam = pygame.Rect(235, 320, 155, 32)
    btn_stall = pygame.Rect(235, 358, 155, 32)
    btn_pause = pygame.Rect(235, 404, 155, 32)
    btn_step = pygame.Rect(235, 442, 155, 32)
    btn_reset = pygame.Rect(235, 480, 155, 32)

    clock_fps = pygame.time.Clock()
    running = True
    sig = {}

    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_0, pygame.K_1, pygame.K_2, pygame.K_3):
                    pulse_request |= 1 << (event.key - pygame.K_0)
                elif event.key == pygame.K_o:
                    obstacle_active = not obstacle_active
                elif event.key == pygame.K_e:
                    emergency_active = not emergency_active
                elif event.key == pygame.K_j:
                    fault_jam_door = not fault_jam_door
                elif event.key == pygame.K_m:
                    fault_stall_motor = not fault_stall_motor
                elif event.key == pygame.K_SPACE:
                    paused = not paused
                elif event.key == pygame.K_s:
                    step_once = True
                elif event.key == pygame.K_r:
                    car_ticks, door_pos, tick_count = 0, 0.0, 0
                    prev_car_pos = curr_car_pos = 0.0
                    prev_door_pos = curr_door_pos = 0.0
                    frame_substep = FRAMES_PER_TICK
                    obstacle_active = emergency_active = fault_jam_door = fault_stall_motor = False
                    await reset_system()
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for f, rect in enumerate(floor_btns):
                    if rect.collidepoint(event.pos):
                        pulse_request |= 1 << f
                if btn_obstacle.collidepoint(event.pos):
                    obstacle_active = not obstacle_active
                elif btn_emergency.collidepoint(event.pos):
                    emergency_active = not emergency_active
                elif btn_jam.collidepoint(event.pos):
                    fault_jam_door = not fault_jam_door
                elif btn_stall.collidepoint(event.pos):
                    fault_stall_motor = not fault_stall_motor
                elif btn_pause.collidepoint(event.pos):
                    paused = not paused
                elif btn_step.collidepoint(event.pos):
                    step_once = True
                elif btn_reset.collidepoint(event.pos):
                    car_ticks, door_pos, tick_count = 0, 0.0, 0
                    prev_car_pos = curr_car_pos = 0.0
                    prev_door_pos = curr_door_pos = 0.0
                    frame_substep = FRAMES_PER_TICK
                    obstacle_active = emergency_active = fault_jam_door = fault_stall_motor = False
                    await reset_system()

        should_tick = False
        if not sig:
            should_tick = True
        elif step_once:
            should_tick = True
            step_once = False
            frame_substep = FRAMES_PER_TICK
        elif not paused:
            frame_substep += 1
            if frame_substep >= FRAMES_PER_TICK:
                should_tick = True
                frame_substep = 0

        if should_tick:
            prev_car_pos = curr_car_pos
            prev_door_pos = curr_door_pos

            await FallingEdge(dut.clk)

            m_up = safe_int(dut.motor_up)
            m_down = safe_int(dut.motor_down)
            d_open_cmd = safe_int(dut.door_open_cmd)
            d_close_cmd = safe_int(dut.door_close_cmd)
            brake = safe_int(dut.brake_lock)

            if not brake and not fault_stall_motor:
                if m_up:
                    car_ticks = min(3 * TICKS_PER_FLOOR, car_ticks + 1)
                elif m_down:
                    car_ticks = max(0, car_ticks - 1)

            if not fault_jam_door:
                if d_open_cmd:
                    door_pos = min(1.0, door_pos + 0.25)
                elif d_close_cmd:
                    door_pos = max(0.0, door_pos - 0.25)

            curr_car_pos = car_ticks / TICKS_PER_FLOOR
            curr_door_pos = door_pos

            if fault_stall_motor and (m_up or m_down):
                at_flr = 0
            else:
                at_flr = 1 if (car_ticks % TICKS_PER_FLOOR == 0) else 0

            nearest_floor = round(car_ticks / TICKS_PER_FLOOR)
            d_closed = 1 if door_pos <= 0.01 else 0
            d_locked = 1 if door_pos <= 0.01 else 0
            d_opened = 1 if door_pos >= 0.99 else 0

            req_driven = pulse_request
            dut.request.value = req_driven
            dut.floor_sensor.value = nearest_floor
            dut.at_floor.value = at_flr
            dut.door_closed.value = d_closed
            dut.door_locked.value = d_locked
            dut.door_opened.value = d_opened
            dut.obstacle.value = 1 if obstacle_active else 0
            dut.emergency.value = 1 if emergency_active else 0
            pulse_request = 0

            await RisingEdge(dut.clk)
            tick_count += 1

            sig = {
                "request": req_driven,
                "req_next": safe_int(dut.req_next),
                "pending": safe_int(dut.pending_requests),
                "floor_sensor": nearest_floor,
                "at_floor": at_flr,
                "door_closed": d_closed,
                "door_locked": d_locked,
                "door_opened": d_opened,
                "obstacle": int(obstacle_active),
                "emergency": int(emergency_active),
                "busy": safe_int(dut.busy),
                "sel_dir_up": safe_int(dut.u_select.direction_up),
                "sel_cur_flr": safe_int(dut.u_select.current_floor),
                "sel_chosen": safe_int(dut.u_select.chosen),
                "sel_found": safe_int(dut.u_select.found),
                "state": safe_int(dut.u_fsm.state),
                "target_floor": safe_int(dut.u_fsm.target_floor),
                "current_floor": safe_int(dut.u_fsm.current_floor),
                "direction_up": safe_int(dut.u_fsm.direction_up),
                "timer": safe_int(dut.u_fsm.timer),
                "retry_count": safe_int(dut.u_fsm.retry_count),
                "error_code": safe_int(dut.u_fsm.error_code),
                "motor_up": safe_int(dut.u_out.motor_up),
                "motor_down": safe_int(dut.u_out.motor_down),
                "door_open_cmd": safe_int(dut.u_out.door_open_cmd),
                "door_close_cmd": safe_int(dut.u_out.door_close_cmd),
                "brake_lock": safe_int(dut.u_out.brake_lock),
                "alarm": safe_int(dut.u_out.alarm),
            }

            waves["req"].append(1 if sig["req_next"] else 0)
            waves["at_flr"].append(sig["at_floor"])
            waves["found"].append(sig["sel_found"])
            waves["chosen"].append(sig["sel_chosen"])
            waves["state"].append(sig["state"])
            waves["timer"].append(sig["timer"])
            waves["m_up"].append(sig["motor_up"])
            waves["m_dn"].append(sig["motor_down"])
            waves["d_opn"].append(sig["door_open_cmd"])
            waves["d_cls"].append(sig["door_close_cmd"])
            waves["brake"].append(sig["brake_lock"])
            waves["alarm"].append(sig["alarm"])

        alpha = 1.0 if paused else min(1.0, (frame_substep + 1) / FRAMES_PER_TICK)
        smooth_car_pos = lerp(prev_car_pos, curr_car_pos, alpha)
        smooth_door_pos = lerp(prev_door_pos, curr_door_pos, alpha)

        # ==================== RENDER UI AT 60 FPS ====================
        screen.fill(BG_COLOR)
        header = f"VERILOG ELEVATOR RTL SIGNAL & WAVEFORM VIEWER   |   CLK TICK: {tick_count} {'[PAUSED]' if paused else ''}"
        screen.blit(title_font.render(header, True, ACCENT_AMBER if paused else TEXT_COLOR), (25, 14))

        # --- COLUMN 1: ELEVATOR SHAFT & CONTROLS ---
        pygame.draw.rect(screen, SHAFT_COLOR, (SHAFT_X, SHAFT_TOP - 20, SHAFT_W, SHAFT_BOTTOM - SHAFT_TOP + 85), border_radius=8)
        for f in range(FLOORS):
            fy = int(SHAFT_BOTTOM - f * FLOOR_SPAN)
            pygame.draw.line(screen, (65, 70, 82), (SHAFT_X - 10, fy + 40), (SHAFT_X + SHAFT_W + 10, fy + 40), 2)
            lbl = font_md.render(f"F{f}", True, ACCENT_AMBER if sig["current_floor"] == f else MUTED_TEXT)
            screen.blit(lbl, (SHAFT_X - 35, fy + 8))

        car_y = round(SHAFT_BOTTOM - smooth_car_pos * FLOOR_SPAN) - 18
        car_rect = pygame.Rect(SHAFT_X + 16, car_y, SHAFT_W - 32, 56)
        car_border = ACCENT_RED if sig["state"] == 8 else (ACCENT_GREEN if sig["door_opened"] else ACCENT_BLUE)
        pygame.draw.rect(screen, (45, 52, 64), car_rect, border_radius=6)
        pygame.draw.rect(screen, car_border, car_rect, 3, border_radius=6)

        panel_w = round(((car_rect.width - 10) / 2) * (1.0 - smooth_door_pos))
        if panel_w > 0:
            pygame.draw.rect(screen, (125, 135, 150), (car_rect.x + 5, car_rect.y + 5, panel_w, car_rect.height - 10))
            pygame.draw.rect(screen, (125, 135, 150), (car_rect.right - 5 - panel_w, car_rect.y + 5, panel_w, car_rect.height - 10))

        screen.blit(font_md.render("CONTROLS", True, TEXT_COLOR), (235, 50))
        for f, rect in enumerate(floor_btns):
            is_req = bool(((sig["pending"] | pulse_request) >> f) & 1)
            pygame.draw.rect(screen, ACCENT_AMBER if is_req else BTN_OFF, rect, border_radius=5)
            txt_col = (20, 20, 20) if is_req else TEXT_COLOR
            screen.blit(font_md.render(f"Floor {f} [{f}]", True, txt_col), (rect.x + 14, rect.y + 8))

        ctrl_buttons = [
            (btn_obstacle, f"Obstacle [O]:{'ON' if obstacle_active else 'OFF'}", ACCENT_AMBER if obstacle_active else BTN_OFF),
            (btn_emergency, f"Emerg [E]:{'ON' if emergency_active else 'OFF'}", ACCENT_RED if emergency_active else BTN_OFF),
            (btn_jam, f"Jam Door [J]:{'ON' if fault_jam_door else 'OFF'}", ACCENT_RED if fault_jam_door else BTN_OFF),
            (btn_stall, f"Stall Mtr[M]:{'ON' if fault_stall_motor else 'OFF'}", ACCENT_RED if fault_stall_motor else BTN_OFF),
            (btn_pause, "Resume [SPC]" if paused else "Pause [SPC]", ACCENT_PURPLE if paused else (55, 75, 95)),
            (btn_step, "Step 1 Clk [S]", (55, 85, 105)),
            (btn_reset, "Reset [R]", (60, 95, 130)),
        ]
        for rect, label, col in ctrl_buttons:
            pygame.draw.rect(screen, col, rect, border_radius=5)
            screen.blit(font_xs.render(label, True, TEXT_COLOR), (rect.x + 10, rect.y + 9))

        pygame.draw.rect(screen, PANEL_COLOR, (25, 555, 365, 160), border_radius=8)
        screen.blit(font_md.render("PHYSICAL SENSORS -> DUT INPUTS", True, ACCENT_CYAN), (40, 565))
        sensor_rows = [
            (f"floor_sensor = {sig['floor_sensor']}", f"at_floor    = {sig['at_floor']}"),
            (f"door_closed  = {sig['door_closed']}", f"door_locked = {sig['door_locked']}"),
            (f"door_opened  = {sig['door_opened']}", f"obstacle    = {sig['obstacle']}"),
            (f"emergency    = {sig['emergency']}", f"request     = {sig['request']:04b}"),
        ]
        for i, (left_s, right_s) in enumerate(sensor_rows):
            y = 595 + i * 27
            screen.blit(font_sm.render(left_s, True, TEXT_COLOR), (40, y))
            screen.blit(font_sm.render(right_s, True, ACCENT_AMBER if "= 1" in right_s else TEXT_COLOR), (215, y))

        # --- COLUMN 2: MODULE-BY-MODULE SIGNAL FLOW ---
        col2_x, col2_w = 410, 415
        pygame.draw.rect(screen, PANEL_COLOR, (col2_x, 50, col2_w, 665), border_radius=8)
        screen.blit(font_md.render("MODULE SIGNAL FLOW (HIERARCHICAL)", True, ACCENT_BLUE), (col2_x + 15, 62))

        def draw_signal_card(y, h, title, accent, items, full_width_row=None):
            pygame.draw.rect(screen, CARD_COLOR, (col2_x + 14, y, col2_w - 28, h), border_radius=6)
            pygame.draw.rect(screen, accent, (col2_x + 14, y, 5, h), border_radius=3)
            screen.blit(font_md.render(title, True, accent), (col2_x + 28, y + 8))
            for idx, item in enumerate(items):
                name, val, active = item[0], item[1], item[2]
                custom_col = item[3] if len(item) > 3 else None
                col_idx = idx % 2
                row_idx = idx // 2
                ix = col2_x + 28 + col_idx * 190
                iy = y + 34 + row_idx * 24
                val_col = custom_col if custom_col is not None else (ACCENT_GREEN if active else MUTED_TEXT)
                screen.blit(font_sm.render(f"{name}:", True, TEXT_COLOR), (ix, iy))
                screen.blit(font_md.render(str(val), True, val_col), (ix + 102, iy))

            if full_width_row is not None:
                fw_name, fw_val, fw_active, fw_col = full_width_row
                fw_row_idx = (len(items) + 1) // 2
                ix = col2_x + 28
                iy = y + 34 + fw_row_idx * 24
                val_col = fw_col if fw_col is not None else (ACCENT_GREEN if fw_active else MUTED_TEXT)
                screen.blit(font_sm.render(f"{fw_name}:", True, TEXT_COLOR), (ix, iy))
                screen.blit(font_md.render(str(fw_val), True, val_col), (ix + 102, iy))

        draw_signal_card(92, 92, "1. Top-Level Wires (elevator_controller)", ACCENT_CYAN, [
            ("req_next", f"{sig['req_next']:04b}", sig["req_next"] > 0),
            ("pending", f"{sig['pending']:04b}", sig["pending"] > 0),
            ("busy", sig["busy"], sig["busy"] == 1),
            ("dir_up", sig["direction_up"], sig["direction_up"] == 1),
        ])

        pygame.draw.line(screen, ACCENT_CYAN, (col2_x + col2_w // 2, 184), (col2_x + col2_w // 2, 204), 2)
        screen.blit(font_xs.render("req_next, current_floor, direction_up", True, MUTED_TEXT), (col2_x + 85, 187))

        draw_signal_card(206, 92, "2. floor_select (u_select)", ACCENT_AMBER, [
            ("in:cur_flr", f"F{sig['sel_cur_flr']}", True),
            ("in:dir_up", sig["sel_dir_up"], sig["sel_dir_up"] == 1),
            ("out:found", sig["sel_found"], sig["sel_found"] == 1),
            ("out:chosen", f"F{sig['sel_chosen']}", sig["sel_found"] == 1),
        ])

        pygame.draw.line(screen, ACCENT_AMBER, (col2_x + col2_w // 2, 298), (col2_x + col2_w // 2, 318), 2)
        screen.blit(font_xs.render("chosen, found -> target_floor", True, MUTED_TEXT), (col2_x + 115, 301))

        is_error = (sig["state"] == 8) or (sig["error_code"] > 0)
        st_name = STATE_NAMES.get(sig["state"], str(sig["state"]))
        err_name = ERROR_NAMES.get(sig["error_code"], str(sig["error_code"]))
        fsm_accent = ACCENT_RED if is_error else ACCENT_PURPLE
        state_col = ACCENT_RED if sig["state"] == 8 else (ACCENT_GREEN if sig["state"] != 0 else MUTED_TEXT)
        err_col = ACCENT_RED if sig["error_code"] > 0 else MUTED_TEXT

        draw_signal_card(
            320, 145, "3. elevator_fsm (u_fsm)", fsm_accent,
            [
                ("state", st_name, sig["state"] != 0, state_col),
                ("target_flr", f"F{sig['target_floor']}", True),
                ("cur_floor", f"F{sig['current_floor']}", True),
                ("timer", f"{sig['timer']} ticks", sig["timer"] > 0),
            ],
            full_width_row=("error_code", f"{err_name} (retry {sig['retry_count']}/3)", sig["error_code"] > 0, err_col),
        )

        pygame.draw.line(screen, fsm_accent, (col2_x + col2_w // 2, 465), (col2_x + col2_w // 2, 485), 2)
        screen.blit(font_xs.render("state, error_code -> combinational drivers", True, MUTED_TEXT), (col2_x + 75, 468))

        draw_signal_card(487, 120, "4. elevator_outputs (u_out)", ACCENT_GREEN, [
            ("motor_up", sig["motor_up"], sig["motor_up"] == 1),
            ("motor_down", sig["motor_down"], sig["motor_down"] == 1),
            ("door_open", sig["door_open_cmd"], sig["door_open_cmd"] == 1),
            ("door_close", sig["door_close_cmd"], sig["door_close_cmd"] == 1),
            ("brake_lock", sig["brake_lock"], sig["brake_lock"] == 1, ACCENT_RED if sig["brake_lock"] else MUTED_TEXT),
            ("alarm", sig["alarm"], sig["alarm"] == 1, ACCENT_RED if sig["alarm"] else MUTED_TEXT),
        ])

        pygame.draw.rect(screen, CARD_COLOR, (col2_x + 14, 620, col2_w - 28, 80), border_radius=6)
        screen.blit(font_md.render("ACTIVE SIGNAL PATH:", True, ACCENT_RED if is_error else ACCENT_AMBER), (col2_x + 26, 628))
        path_line1 = f"req_next({sig['req_next']:04b}) -> u_select(chosen=F{sig['sel_chosen']}, found={sig['sel_found']})"
        path_line2 = f"-> u_fsm({st_name}, tmr={sig['timer']}) -> u_out(M={sig['motor_up']}{sig['motor_down']}, D={sig['door_open_cmd']}{sig['door_close_cmd']})"
        screen.blit(font_xs.render(path_line1, True, TEXT_COLOR), (col2_x + 26, 653))
        screen.blit(font_xs.render(path_line2, True, ACCENT_RED if is_error else ACCENT_CYAN), (col2_x + 26, 673))

        # --- COLUMN 3: LIVE TIMING WAVEFORM VIEWER ---
        col3_x, col3_w = 845, 410
        pygame.draw.rect(screen, PANEL_COLOR, (col3_x, 50, col3_w, 665), border_radius=8)
        screen.blit(font_md.render(f"LIVE WAVEFORMS (LAST {WAVE_HISTORY} CLOCKS)", True, ACCENT_GREEN), (col3_x + 15, 62))

        wave_specs = [
            ("req_next!=0", "req", "bit", ACCENT_AMBER),
            ("at_floor", "at_flr", "bit", ACCENT_CYAN),
            ("u_sel.found", "found", "bit", ACCENT_AMBER),
            ("u_sel.chosen", "chosen", "bus", ACCENT_AMBER),
            ("u_fsm.state", "state", "state", ACCENT_PURPLE),
            ("u_fsm.timer", "timer", "bus", ACCENT_CYAN),
            ("motor_up", "m_up", "bit", ACCENT_GREEN),
            ("motor_down", "m_dn", "bit", ACCENT_GREEN),
            ("door_open", "d_opn", "bit", ACCENT_BLUE),
            ("door_close", "d_cls", "bit", ACCENT_BLUE),
            ("brake_lock", "brake", "bit", ACCENT_RED),
            ("alarm", "alarm", "bit", ACCENT_RED),
        ]

        plot_x = col3_x + 115
        plot_w = col3_w - 130
        step_w = plot_w / WAVE_HISTORY

        for i in range(0, WAVE_HISTORY + 1, 4):
            gx = int(plot_x + i * step_w)
            pygame.draw.line(screen, GRID_COLOR, (gx, 92), (gx, 700), 1)

        for idx, (label, key, kind, color) in enumerate(wave_specs):
            row_y = 95 + idx * 50
            row_h = 34
            pygame.draw.rect(screen, SHAFT_COLOR, (plot_x, row_y, plot_w, row_h), border_radius=3)
            screen.blit(font_xs.render(label, True, TEXT_COLOR), (col3_x + 12, row_y + 10))

            samples = list(waves[key])
            if kind == "bit":
                pts = []
                for i, val in enumerate(samples):
                    x0 = plot_x + i * step_w
                    x1 = plot_x + (i + 1) * step_w
                    vy = row_y + 6 if val else row_y + row_h - 6
                    if i > 0:
                        prev_vy = row_y + 6 if samples[i - 1] else row_y + row_h - 6
                        if prev_vy != vy:
                            pts.append((x0, prev_vy))
                    pts.append((x0, vy))
                    pts.append((x1, vy))
                if len(pts) >= 2:
                    pygame.draw.lines(screen, color, False, pts, 2)
            else:
                i = 0
                while i < len(samples):
                    val = samples[i]
                    j = i + 1
                    while j < len(samples) and samples[j] == val:
                        j += 1
                    bx0 = int(plot_x + i * step_w)
                    bx1 = int(plot_x + j * step_w)
                    bw = max(2, bx1 - bx0)
                    box_col = ACCENT_RED if (kind == "state" and val == 8) else color
                    pygame.draw.rect(screen, (35, 42, 52), (bx0, row_y + 3, bw, row_h - 6))
                    pygame.draw.rect(screen, box_col, (bx0, row_y + 3, bw, row_h - 6), 1)
                    if bw >= 26:
                        txt = STATE_SHORT.get(val, str(val)) if kind == "state" else str(val)
                        screen.blit(font_xs.render(txt, True, TEXT_COLOR), (bx0 + 4, row_y + 9))
                    i = j

        pygame.display.flip()
        clock_fps.tick(TARGET_FPS)

    pygame.quit()