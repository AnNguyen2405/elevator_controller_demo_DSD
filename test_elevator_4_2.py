import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, FallingEdge, Timer
import pygame

WIDTH, HEIGHT = 1460, 820

# Colors
BG = (14, 16, 22)
BLOCK_BG = (24, 28, 38)
HEADER_BG = (34, 40, 54)
WIRE_OFF = (55, 62, 76)
WIRE_ON = (46, 204, 113)      # Bright green when 1-bit wire is 1
WIRE_BUS = (241, 196, 15)     # Amber when multi-bit bus != 0
WIRE_ERR = (231, 76, 60)      # Red when fault / alarm / brake active
TEXT = (236, 240, 248)
MUTED = (135, 144, 160)
CYAN = (26, 188, 156)
PURPLE = (155, 89, 182)
BLUE = (52, 152, 219)

STATE_NAMES = {
    0: "CALLING", 1: "MOVING_UP", 2: "MOVING_DOWN", 3: "STOPPING",
    4: "DOOR_OPENING", 5: "DOOR_OPEN", 6: "DOOR_CLOSING", 7: "NEXT_STOP", 8: "ERROR",
}
ERROR_NAMES = {
    0: "NONE", 1: "EMERGENCY", 2: "INTERLOCK", 3: "TRAVEL_TMO",
    4: "DOOR_TMO", 5: "POSITION", 6: "MISSED_STOP", 7: "DOOR_RETRY",
}

SPEED_LEVELS = [
    ("PAUSED", None),
    ("0.5 Hz (2.0s/clk)", 60),
    ("1 Hz (1.0s/clk)", 30),
    ("2 Hz (0.5s/clk)", 15),
    ("5 Hz (0.2s/clk)", 6),
]

TICKS_PER_FLOOR = 4
DOOR_TRAVEL_TICKS = 3


def safe_int(sig, default=0):
    try:
        return int(sig.value)
    except ValueError:
        return default


def wire_color(active, bus=False, err=False):
    if err and active:
        return WIRE_ERR
    if bus and active:
        return WIRE_BUS
    return WIRE_ON if active else WIRE_OFF


def draw_wire(surface, points, active, label="", font=None, label_pos=None, bus=False, err=False):
    col = wire_color(active, bus, err)
    width = 4 if active else 2
    if active:
        glow = (col[0] // 3, col[1] // 3, col[2] // 3)
        pygame.draw.lines(surface, glow, False, points, 8)
    pygame.draw.lines(surface, col, False, points, width)
    pygame.draw.circle(surface, col, points[0], 3)
    pygame.draw.circle(surface, col, points[-1], 4 if active else 3)

    if label and font and label_pos:
        surface.blit(font.render(label, True, col if active else MUTED), label_pos)


def draw_module_box(
    surface, rect, title, subtitle, accent,
    in_pins, out_pins, internals,
    font_xs, font_sm, font_md,
    in_step=25, out_step=32, badge_text=None
):
    """
    Draws a hardware module block with explicit Input Pins on the left edge,
    Output Pins on the right edge, and optional center badge / internal registers.
    """
    pygame.draw.rect(surface, BLOCK_BG, rect, border_radius=8)
    pygame.draw.rect(
        surface, HEADER_BG,
        (rect.x, rect.y, rect.width, 46),
        border_top_left_radius=8, border_top_right_radius=8
    )
    pygame.draw.rect(surface, accent, rect, 2, border_radius=8)

    surface.blit(font_md.render(title, True, accent), (rect.x + 12, rect.y + 6))
    surface.blit(font_xs.render(subtitle, True, MUTED), (rect.x + 12, rect.y + 26))

    in_coords = {}
    out_coords = {}

    # Input Pins along Left Edge
    for idx, (pin_name, val_str, active, is_bus, is_err) in enumerate(in_pins):
        py = rect.y + 66 + idx * in_step
        px = rect.left
        in_coords[pin_name] = (px, py)
        col = wire_color(active, is_bus, is_err)
        pygame.draw.rect(surface, col, (px - 4, py - 4, 8, 8))
        surface.blit(font_xs.render(f"{pin_name}: {val_str}", True, col if active else TEXT), (px + 10, py - 7))

    # Optional centered logic gate badge (used for OR gate)
    if badge_text:
        badge_rect = pygame.Rect(rect.centerx - 22, rect.y + 66, 44, 34)
        pygame.draw.rect(surface, (18, 21, 29), badge_rect, border_radius=6)
        pygame.draw.rect(surface, accent, badge_rect, 1, border_radius=6)
        lbl = font_md.render(badge_text, True, accent)
        surface.blit(lbl, (badge_rect.centerx - lbl.get_width() // 2, badge_rect.centery - lbl.get_height() // 2))

    # Output Pins along Right Edge
    for idx, (pin_name, val_str, active, is_bus, is_err) in enumerate(out_pins):
        py = rect.y + 66 + idx * out_step
        px = rect.right
        out_coords[pin_name] = (px, py)
        col = wire_color(active, is_bus, is_err)
        pygame.draw.rect(surface, col, (px - 4, py - 4, 8, 8))
        lbl = font_xs.render(f"{pin_name}: {val_str}", True, col if active else TEXT)
        surface.blit(lbl, (px - lbl.get_width() - 10, py - 7))

    # Internal Registers Box
    if internals:
        int_h = 14 + len(internals) * 20
        int_rect = pygame.Rect(rect.x + 12, rect.bottom - int_h - 10, rect.width - 24, int_h)
        pygame.draw.rect(surface, (18, 21, 29), int_rect, border_radius=5)
        pygame.draw.rect(surface, (50, 58, 72), int_rect, 1, border_radius=5)
        for idx, (text_str, col) in enumerate(internals):
            surface.blit(font_xs.render(text_str, True, col), (int_rect.x + 8, int_rect.y + 6 + idx * 20))

    return in_coords, out_coords


@cocotb.test()
async def run_schematic_sim(dut):
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Verilog RTL Pin-Accurate Module & Wire Schematic")

    font_xs = pygame.font.SysFont("consolas", 12)
    font_sm = pygame.font.SysFont("consolas", 14, bold=True)
    font_md = pygame.font.SysFont("consolas", 16, bold=True)
    font_lg = pygame.font.SysFont("consolas", 19, bold=True)

    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    pins = {
        "rst_n": 1,
        "req0": 0, "req1": 0, "req2": 0, "req3": 0,
        "fs_bit1": 0, "fs_bit0": 0,
        "at_floor": 1,
        "door_closed": 1,
        "door_locked": 1,
        "door_opened": 0,
        "obstacle": 0,
        "emergency": 0,
    }

    car_ticks = 0
    door_ticks = 0
    auto_plant = True

    def drive_pins():
        req_val = (pins["req3"] << 3) | (pins["req2"] << 2) | (pins["req1"] << 1) | pins["req0"]
        fs_val = (pins["fs_bit1"] << 1) | pins["fs_bit0"]
        dut.rst_n.value = pins["rst_n"]
        dut.request.value = req_val
        dut.floor_sensor.value = fs_val
        dut.at_floor.value = pins["at_floor"]
        dut.door_closed.value = pins["door_closed"]
        dut.door_locked.value = pins["door_locked"]
        dut.door_opened.value = pins["door_opened"]
        dut.obstacle.value = pins["obstacle"]
        dut.emergency.value = pins["emergency"]

    async def do_reset():
        nonlocal car_ticks, door_ticks
        car_ticks = 0
        door_ticks = 0
        pins.update({
            "rst_n": 0, "req0": 0, "req1": 0, "req2": 0, "req3": 0,
            "fs_bit1": 0, "fs_bit0": 0, "at_floor": 1,
            "door_closed": 1, "door_locked": 1, "door_opened": 0,
            "obstacle": 0, "emergency": 0,
        })
        drive_pins()
        await RisingEdge(dut.clk)
        await RisingEdge(dut.clk)
        await FallingEdge(dut.clk)
        pins["rst_n"] = 1
        drive_pins()
        await Timer(1, unit="ns")

    await do_reset()

    input_defs = [
        ("rst_n", "rst_n [R]"),
        ("req0", "request[0] [0]"),
        ("req1", "request[1] [1]"),
        ("req2", "request[2] [2]"),
        ("req3", "request[3] [3]"),
        ("fs_bit1", "floor_sensor[1]"),
        ("fs_bit0", "floor_sensor[0]"),
        ("at_floor", "at_floor [A]"),
        ("door_closed", "door_closed [C]"),
        ("door_locked", "door_locked [L]"),
        ("door_opened", "door_opened [D]"),
        ("obstacle", "obstacle [O]"),
        ("emergency", "emergency [E]"),
    ]
    switch_rects = {
        key: pygame.Rect(20, 74 + idx * 49, 175, 36)
        for idx, (key, _) in enumerate(input_defs)
    }

    btn_step = pygame.Rect(20, 758, 155, 42)
    btn_slower = pygame.Rect(185, 758, 115, 42)
    btn_speed = pygame.Rect(310, 758, 210, 42)
    btn_faster = pygame.Rect(530, 758, 115, 42)
    btn_plant = pygame.Rect(665, 758, 225, 42)
    btn_reset = pygame.Rect(905, 758, 145, 42)

    speed_idx = 2
    pending_steps = 0
    clk_ticks = 0
    frame_div = 0
    clock_fps = pygame.time.Clock()
    running = True

    while running:
        pins_changed = False
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for key, rect in switch_rects.items():
                    if rect.collidepoint(event.pos):
                        pins[key] ^= 1
                        pins_changed = True
                if btn_step.collidepoint(event.pos):
                    pending_steps += 1
                elif btn_slower.collidepoint(event.pos):
                    speed_idx = max(0, speed_idx - 1)
                    frame_div = 0
                elif btn_faster.collidepoint(event.pos):
                    speed_idx = min(len(SPEED_LEVELS) - 1, speed_idx + 1)
                    frame_div = 0
                elif btn_speed.collidepoint(event.pos):
                    speed_idx = 2 if speed_idx == 0 else 0
                    frame_div = 0
                elif btn_plant.collidepoint(event.pos):
                    auto_plant = not auto_plant
                elif btn_reset.collidepoint(event.pos):
                    await do_reset()
                    clk_ticks = 0
                    pending_steps = 0
            elif event.type == pygame.KEYDOWN:
                key_map = {
                    pygame.K_r: "rst_n", pygame.K_0: "req0", pygame.K_1: "req1",
                    pygame.K_2: "req2", pygame.K_3: "req3", pygame.K_a: "at_floor",
                    pygame.K_c: "door_closed", pygame.K_l: "door_locked",
                    pygame.K_d: "door_opened", pygame.K_o: "obstacle", pygame.K_e: "emergency",
                }
                if event.key in key_map:
                    pins[key_map[event.key]] ^= 1
                    pins_changed = True
                elif event.key == pygame.K_SPACE:
                    pending_steps += 1
                elif event.key == pygame.K_LEFT:
                    speed_idx = max(0, speed_idx - 1)
                    frame_div = 0
                elif event.key == pygame.K_RIGHT:
                    speed_idx = min(len(SPEED_LEVELS) - 1, speed_idx + 1)
                    frame_div = 0
                elif event.key == pygame.K_p:
                    speed_idx = 2 if speed_idx == 0 else 0
                    frame_div = 0

        if pins_changed:
            drive_pins()
            await Timer(1, unit="ns")

        do_posedge = False
        if pending_steps > 0:
            do_posedge = True
            pending_steps -= 1
        else:
            _, interval = SPEED_LEVELS[speed_idx]
            if interval is not None:
                frame_div += 1
                if frame_div >= interval:
                    do_posedge = True
                    frame_div = 0

        if do_posedge:
            await RisingEdge(dut.clk)
            clk_ticks += 1
            await FallingEdge(dut.clk)

            if auto_plant:
                m_up = safe_int(dut.motor_up)
                m_dn = safe_int(dut.motor_down)
                d_opn = safe_int(dut.door_open_cmd)
                d_cls = safe_int(dut.door_close_cmd)
                brake = safe_int(dut.brake_lock)

                if not brake and m_up:
                    car_ticks = min(3 * TICKS_PER_FLOOR, car_ticks + 1)
                elif not brake and m_dn:
                    car_ticks = max(0, car_ticks - 1)

                if d_opn:
                    door_ticks = min(DOOR_TRAVEL_TICKS, door_ticks + 1)
                elif d_cls:
                    door_ticks = max(0, door_ticks - 1)

                at_flr = 1 if (car_ticks % TICKS_PER_FLOOR == 0) else 0
                nearest_flr = round(car_ticks / TICKS_PER_FLOOR)
                pins["at_floor"] = at_flr
                pins["fs_bit1"] = (nearest_flr >> 1) & 1
                pins["fs_bit0"] = nearest_flr & 1
                pins["door_closed"] = 1 if door_ticks == 0 else 0
                pins["door_locked"] = 1 if door_ticks == 0 else 0
                pins["door_opened"] = 1 if door_ticks == DOOR_TRAVEL_TICKS else 0
                pins["req0"] = pins["req1"] = pins["req2"] = pins["req3"] = 0

                drive_pins()
                await Timer(1, unit="ns")

        req_bus = (pins["req3"] << 3) | (pins["req2"] << 2) | (pins["req1"] << 1) | pins["req0"]
        fs_bus = (pins["fs_bit1"] << 1) | pins["fs_bit0"]
        s = {
            "rst_n": pins["rst_n"],
            "req": req_bus,
            "fs": fs_bus,
            "at_floor": pins["at_floor"],
            "door_closed": pins["door_closed"],
            "door_locked": pins["door_locked"],
            "door_opened": pins["door_opened"],
            "obstacle": pins["obstacle"],
            "emergency": pins["emergency"],
            "req_next": safe_int(dut.req_next),
            "pending": safe_int(dut.pending_requests),
            "chosen": safe_int(dut.chosen),
            "found": safe_int(dut.found),
            "dir_up": safe_int(dut.direction_up),
            "busy": safe_int(dut.busy),
            "state": safe_int(dut.state),
            "err": safe_int(dut.error_code),
            "cur_flr": safe_int(dut.current_floor),
            "target_flr": safe_int(dut.u_fsm.target_floor),
            "timer": safe_int(dut.u_fsm.timer),
            "retry": safe_int(dut.u_fsm.retry_count),
            "m_up": safe_int(dut.motor_up),
            "m_dn": safe_int(dut.motor_down),
            "d_opn": safe_int(dut.door_open_cmd),
            "d_cls": safe_int(dut.door_close_cmd),
            "brake": safe_int(dut.brake_lock),
            "alarm": safe_int(dut.alarm),
        }

        # ==================== RENDER SCHEMATIC ====================
        screen.fill(BG)
        speed_label, _ = SPEED_LEVELS[speed_idx]
        title = f"PIN-ACCURATE RTL SCHEMATIC (elevator_controller)  |  CLK: {clk_ticks} ({clk_ticks*10}ns)  |  Speed: {speed_label}"
        screen.blit(font_lg.render(title, True, TEXT), (20, 14))
        screen.blit(
            font_xs.render(
                "Left pins = Module Inputs  |  Right pins = Module Outputs  |  Dark inner box = Internal Registers",
                True, CYAN,
            ),
            (20, 42),
        )

        # Top-Level Boundary Frame
        top_box = pygame.Rect(225, 66, 995, 672)
        pygame.draw.rect(screen, (36, 42, 54), top_box, 1, border_radius=10)
        screen.blit(font_xs.render("module elevator_controller (Top-Level Wrapper)", True, MUTED), (240, 72))

        # Module Rectangles (widened req_next block with generous spacing)
        rect_or = pygame.Rect(265, 112, 290, 132)
        rect_sel = pygame.Rect(615, 95, 275, 175)
        rect_fsm = pygame.Rect(555, 305, 345, 415)
        rect_out = pygame.Rect(960, 305, 240, 315)

        # Draw Module Boxes
        or_in, or_out = draw_module_box(
            screen, rect_or,
            "req_next (OR Glue)", "assign req_next = pending | request", CYAN,
            in_pins=[
                ("request", f"{s['req']:04b}", s["req"] > 0, True, False),
                ("pending", f"{s['pending']:04b}", s["pending"] > 0, True, False),
            ],
            out_pins=[
                ("req_next", f"{s['req_next']:04b}", s["req_next"] > 0, True, False),
            ],
            internals=[],
            font_xs=font_xs, font_sm=font_sm, font_md=font_md,
            in_step=34, out_step=34, badge_text="OR"
        )

        sel_in, sel_out = draw_module_box(
            screen, rect_sel,
            "floor_select (u_select)", "Combinational SCAN Scheduler", BLUE,
            in_pins=[
                ("direction_up", str(s["dir_up"]), s["dir_up"] == 1, False, False),
                ("current_floor", f"F{s['cur_flr']}", s["cur_flr"] > 0, True, False),
                ("req_next[3:0]", f"{s['req_next']:04b}", s["req_next"] > 0, True, False),
            ],
            out_pins=[
                ("found", str(s["found"]), s["found"] == 1, False, False),
                ("chosen[1:0]", f"F{s['chosen']}", s["found"] == 1, True, False),
            ],
            internals=[],
            font_xs=font_xs, font_sm=font_sm, font_md=font_md,
        )

        fsm_in, fsm_out = draw_module_box(
            screen, rect_fsm,
            "elevator_fsm (u_fsm)", "Sequential @ posedge clk", PURPLE,
            in_pins=[
                ("rst_n", str(s["rst_n"]), s["rst_n"] == 1, False, False),
                ("req_next[3:0]", f"{s['req_next']:04b}", s["req_next"] > 0, True, False),
                ("chosen[1:0]", f"F{s['chosen']}", s["found"] == 1, True, False),
                ("found", str(s["found"]), s["found"] == 1, False, False),
                ("floor_sensor", f"F{s['fs']}", s["fs"] > 0, True, False),
                ("at_floor", str(s["at_floor"]), s["at_floor"] == 1, False, False),
                ("door_closed", str(s["door_closed"]), s["door_closed"] == 1, False, False),
                ("door_locked", str(s["door_locked"]), s["door_locked"] == 1, False, False),
                ("door_opened", str(s["door_opened"]), s["door_opened"] == 1, False, False),
                ("obstacle", str(s["obstacle"]), s["obstacle"] == 1, False, False),
                ("emergency", str(s["emergency"]), s["emergency"] == 1, False, True),
            ],
            out_pins=[
                ("pending_req", f"{s['pending']:04b}", s["pending"] > 0, True, False),
                ("state[3:0]", f"{s['state']}", s["state"] > 0, True, s["state"] == 8),
                ("error_code", f"{s['err']}", s["err"] > 0, False, True),
                ("current_floor", f"F{s['cur_flr']}", s["cur_flr"] > 0, True, False),
                ("direction_up", str(s["dir_up"]), s["dir_up"] == 1, False, False),
            ],
            internals=[
                (f"STATE: {STATE_NAMES.get(s['state'], s['state'])}", WIRE_ERR if s["state"] == 8 else WIRE_ON),
                (f"ERROR: {ERROR_NAMES.get(s['err'], s['err'])}", WIRE_ERR if s["err"] else MUTED),
                (f"target_floor=F{s['target_flr']}  timer={s['timer']}  retry={s['retry']}/3", CYAN),
            ],
            font_xs=font_xs, font_sm=font_sm, font_md=font_md,
        )

        out_in, out_out = draw_module_box(
            screen, rect_out,
            "elevator_outputs (u_out)", "Combinational Interlock Decoder", WIRE_ON,
            in_pins=[
                ("state[3:0]", str(s["state"]), s["state"] > 0, True, s["state"] == 8),
                ("error_code", str(s["err"]), s["err"] > 0, False, True),
                ("door_closed", str(s["door_closed"]), s["door_closed"] == 1, False, False),
                ("door_locked", str(s["door_locked"]), s["door_locked"] == 1, False, False),
                ("obstacle", str(s["obstacle"]), s["obstacle"] == 1, False, False),
                ("emergency", str(s["emergency"]), s["emergency"] == 1, False, True),
            ],
            out_pins=[
                ("motor_up", str(s["m_up"]), s["m_up"] == 1, False, False),
                ("motor_down", str(s["m_dn"]), s["m_dn"] == 1, False, False),
                ("door_open_cmd", str(s["d_opn"]), s["d_opn"] == 1, False, False),
                ("door_close_cmd", str(s["d_cls"]), s["d_cls"] == 1, False, False),
                ("brake_lock", str(s["brake"]), s["brake"] == 1, False, True),
                ("alarm", str(s["alarm"]), s["alarm"] == 1, False, True),
            ],
            internals=[],
            font_xs=font_xs, font_sm=font_sm, font_md=font_md,
        )

        # ==================== ROUTE EXACT PIN-TO-PIN WIRES ====================
        # 1. External Switches -> Module Input Pins
        for key, _ in input_defs:
            r = switch_rects[key]
            start = (r.right, r.centery)
            val = pins[key]
            if key == "rst_n":
                p = fsm_in["rst_n"]
                draw_wire(screen, [start, (242, start[1]), (242, p[1]), p], val)
            elif key.startswith("req"):
                p = or_in["request"]
                draw_wire(screen, [start, (234, start[1]), (234, p[1]), p], val, bus=True)
            elif key in ("fs_bit1", "fs_bit0"):
                p = fsm_in["floor_sensor"]
                draw_wire(screen, [start, (315, start[1]), (315, p[1]), p], val, bus=True)
            elif key == "at_floor":
                p = fsm_in["at_floor"]
                draw_wire(screen, [start, (335, start[1]), (335, p[1]), p], val)
            elif key == "door_closed":
                p1 = fsm_in["door_closed"]
                p2 = out_in["door_closed"]
                draw_wire(screen, [start, (355, start[1]), (355, p1[1]), p1], val)
                draw_wire(screen, [(355, p1[1]), (355, 728), (930, 728), (930, p2[1]), p2], val)
            elif key == "door_locked":
                p1 = fsm_in["door_locked"]
                p2 = out_in["door_locked"]
                draw_wire(screen, [start, (375, start[1]), (375, p1[1]), p1], val)
                draw_wire(screen, [(375, p1[1]), (375, 718), (937, 718), (937, p2[1]), p2], val)
            elif key == "door_opened":
                p = fsm_in["door_opened"]
                draw_wire(screen, [start, (395, start[1]), (395, p[1]), p], val)
            elif key == "obstacle":
                p1 = fsm_in["obstacle"]
                p2 = out_in["obstacle"]
                draw_wire(screen, [start, (415, start[1]), (415, p1[1]), p1], val)
                draw_wire(screen, [(415, p1[1]), (415, 708), (944, 708), (944, p2[1]), p2], val)
            elif key == "emergency":
                p1 = fsm_in["emergency"]
                p2 = out_in["emergency"]
                draw_wire(screen, [start, (435, start[1]), (435, p1[1]), p1], val, err=True)
                draw_wire(screen, [(435, p1[1]), (435, 698), (951, 698), (951, p2[1]), p2], val, err=True)

        # 2. req_next -> u_select.req_next & u_fsm.req_next
        p_or_out = or_out["req_next"]
        p_sel_req = sel_in["req_next[3:0]"]
        p_fsm_req = fsm_in["req_next[3:0]"]
        draw_wire(screen, [p_or_out, (580, p_or_out[1]), (580, p_sel_req[1]), p_sel_req], s["req_next"] > 0, bus=True)
        draw_wire(screen, [(580, p_or_out[1]), (580, 265), (530, 265), (530, p_fsm_req[1]), p_fsm_req], s["req_next"] > 0, bus=True)

        # 3. u_select (found, chosen) -> u_fsm (found, chosen)
        p_sel_fnd = sel_out["found"]
        p_fsm_fnd = fsm_in["found"]
        draw_wire(screen, [p_sel_fnd, (905, p_sel_fnd[1]), (905, 285), (505, 285), (505, p_fsm_fnd[1]), p_fsm_fnd], s["found"] == 1)

        p_sel_chs = sel_out["chosen[1:0]"]
        p_fsm_chs = fsm_in["chosen[1:0]"]
        draw_wire(screen, [p_sel_chs, (898, p_sel_chs[1]), (898, 277), (515, 277), (515, p_fsm_chs[1]), p_fsm_chs], s["found"] == 1, bus=True)

        # 4. u_fsm feedback -> u_select & OR gate
        p_fsm_pend = fsm_out["pending_req"]
        p_or_pend = or_in["pending"]
        draw_wire(screen, [p_fsm_pend, (915, p_fsm_pend[1]), (915, 293), (250, 293), (250, p_or_pend[1]), p_or_pend], s["pending"] > 0, bus=True)

        p_fsm_cur = fsm_out["current_floor"]
        p_sel_cur = sel_in["current_floor"]
        draw_wire(screen, [p_fsm_cur, (922, p_fsm_cur[1]), (922, 78), (585, 78), (585, p_sel_cur[1]), p_sel_cur], s["cur_flr"] > 0, bus=True)

        p_fsm_dir = fsm_out["direction_up"]
        p_sel_dir = sel_in["direction_up"]
        draw_wire(screen, [p_fsm_dir, (930, p_fsm_dir[1]), (930, 86), (595, 86), (595, p_sel_dir[1]), p_sel_dir], s["dir_up"] == 1)

        # 5. u_fsm (state, error_code) -> u_out (state, error_code)
        draw_wire(screen, [fsm_out["state[3:0]"], out_in["state[3:0]"]], s["state"] > 0, bus=True, err=(s["state"] == 8))
        draw_wire(screen, [fsm_out["error_code"], out_in["error_code"]], s["err"] > 0, err=True)

        # 6. u_out Output Pins -> External Top-Level LEDs
        out_led_specs = [
            ("motor_up", s["m_up"], False),
            ("motor_down", s["m_dn"], False),
            ("door_open_cmd", s["d_opn"], False),
            ("door_close_cmd", s["d_cls"], False),
            ("brake_lock", s["brake"], True),
            ("alarm", s["alarm"], True),
        ]
        for pin_name, val, is_err in out_led_specs:
            p_start = out_out[pin_name]
            p_led = (1250, p_start[1])
            draw_wire(screen, [p_start, p_led], val == 1, err=is_err)
            led_col = (WIRE_ERR if is_err else WIRE_ON) if val else WIRE_OFF
            pygame.draw.circle(screen, led_col, p_led, 9)
            pygame.draw.circle(screen, TEXT, p_led, 9, 1)
            screen.blit(font_sm.render(f"{pin_name}={val}", True, led_col if val else MUTED), (p_led[0] + 15, p_led[1] - 8))

        # Top-Level Status LEDs
        p_busy_led = (1250, 130)
        busy_col = WIRE_BUS if s["busy"] else WIRE_OFF
        pygame.draw.circle(screen, busy_col, p_busy_led, 9)
        pygame.draw.circle(screen, TEXT, p_busy_led, 9, 1)
        screen.blit(font_sm.render(f"busy={s['busy']} (state!=0)", True, busy_col if s["busy"] else MUTED), (p_busy_led[0] + 15, p_busy_led[1] - 8))

        p_flr_led = (1250, 165)
        pygame.draw.circle(screen, CYAN, p_flr_led, 9)
        pygame.draw.circle(screen, TEXT, p_flr_led, 9, 1)
        screen.blit(font_sm.render(f"current_floor=F{s['cur_flr']}", True, CYAN), (p_flr_led[0] + 15, p_flr_led[1] - 8))

        # Draw External Input Toggle Switches on Left
        for key, label in input_defs:
            r = switch_rects[key]
            val = pins[key]
            bg = (35, 95, 65) if val else BLOCK_BG
            border = WIRE_ON if val else WIRE_OFF
            if key == "emergency" and val:
                bg, border = (110, 35, 35), WIRE_ERR
            pygame.draw.rect(screen, bg, r, border_radius=5)
            pygame.draw.rect(screen, border, r, 2, border_radius=5)
            screen.blit(font_xs.render(f"{label}: {val}", True, TEXT if val else MUTED), (r.x + 10, r.y + 11))

        # Bottom Control Bar
        pygame.draw.rect(screen, (45, 115, 185), btn_step, border_radius=6)
        screen.blit(font_sm.render("+1 CLK [SPACE]", True, TEXT), (btn_step.x + 18, btn_step.y + 12))

        pygame.draw.rect(screen, BLOCK_BG, btn_slower, border_radius=6)
        pygame.draw.rect(screen, CYAN, btn_slower, 2, border_radius=6)
        screen.blit(font_sm.render("- Slower", True, CYAN), (btn_slower.x + 20, btn_slower.y + 12))

        is_paused = (speed_idx == 0)
        pygame.draw.rect(screen, (140, 75, 45) if is_paused else (40, 120, 80), btn_speed, border_radius=6)
        screen.blit(font_sm.render(f"{speed_label}", True, TEXT), (btn_speed.x + 18, btn_speed.y + 12))

        pygame.draw.rect(screen, BLOCK_BG, btn_faster, border_radius=6)
        pygame.draw.rect(screen, CYAN, btn_faster, 2, border_radius=6)
        screen.blit(font_sm.render("+ Faster", True, CYAN), (btn_faster.x + 20, btn_faster.y + 12))

        pygame.draw.rect(screen, (35, 105, 95) if auto_plant else (110, 65, 40), btn_plant, border_radius=6)
        screen.blit(font_sm.render(f"Auto-Sensors: {'ON' if auto_plant else 'OFF'}", True, TEXT), (btn_plant.x + 24, btn_plant.y + 12))

        pygame.draw.rect(screen, (145, 50, 50), btn_reset, border_radius=6)
        screen.blit(font_sm.render("Reset DUT", True, TEXT), (btn_reset.x + 32, btn_reset.y + 12))

        pygame.display.flip()
        clock_fps.tick(30)

    pygame.quit()