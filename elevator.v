`timescale 1ns/1ps

// 1. Top-level Module
module elevator_controller #(
    parameter OPEN_TICKS=4, MOVE_TIMEOUT=12, DOOR_TIMEOUT=8, MAX_RETRY=3
)(
    input clk, rst_n,
    input [3:0] request,
    input [1:0] floor_sensor,
    input at_floor, door_closed, door_locked, door_opened,
    input obstacle, emergency,
    output motor_up, motor_down, door_open_cmd, door_close_cmd,
    output [3:0] pending_requests,
    output [3:0] state,
    output [2:0] error_code,
    output [1:0] current_floor,
    output brake_lock, alarm, busy
);
    localparam CALLING=0;
    wire [3:0] req_next = pending_requests | request;
    wire [1:0] chosen;
    wire found, direction_up;
    assign busy = (state != CALLING);

    floor_select u_select(
        .direction_up(direction_up), .current_floor(current_floor),
        .req_next(req_next), .chosen(chosen), .found(found)
    );

    elevator_fsm #(
        .OPEN_TICKS(OPEN_TICKS), .MOVE_TIMEOUT(MOVE_TIMEOUT),
        .DOOR_TIMEOUT(DOOR_TIMEOUT), .MAX_RETRY(MAX_RETRY)
    ) u_fsm(
        .clk(clk), .rst_n(rst_n), .req_next(req_next), .floor_sensor(floor_sensor),
        .at_floor(at_floor), .door_closed(door_closed), .door_locked(door_locked),
        .door_opened(door_opened), .obstacle(obstacle), .emergency(emergency),
        .chosen(chosen), .found(found), .pending_requests(pending_requests),
        .state(state), .error_code(error_code), .current_floor(current_floor),
        .direction_up(direction_up)
    );

    elevator_outputs u_out(
        .state(state), .error_code(error_code), .door_closed(door_closed),
        .door_locked(door_locked), .obstacle(obstacle), .emergency(emergency),
        .motor_up(motor_up), .motor_down(motor_down), .door_open_cmd(door_open_cmd),
        .door_close_cmd(door_close_cmd), .brake_lock(brake_lock), .alarm(alarm)
    );
endmodule

// 2. Floor Selection Module
module floor_select(
    input direction_up,
    input [1:0] current_floor,
    input [3:0] req_next,
    output reg [1:0] chosen,
    output reg found
);
    integer i;
    always @* begin
        chosen = current_floor;
        found = 0;
        if(direction_up) begin
            for(i=0; i<4; i=i+1)
                if(i>current_floor && req_next[i] && !found) begin chosen=i; found=1; end
            if(!found) for(i=3; i>=0; i=i-1)
                if(i<current_floor && req_next[i] && !found) begin chosen=i; found=1; end
        end else begin
            for(i=3; i>=0; i=i-1)
                if(i<current_floor && req_next[i] && !found) begin chosen=i; found=1; end
            if(!found) for(i=0; i<4; i=i+1)
                if(i>current_floor && req_next[i] && !found) begin chosen=i; found=1; end
        end
    end
endmodule

// 3. Main FSM Module
module elevator_fsm #(
    parameter OPEN_TICKS=4, MOVE_TIMEOUT=12, DOOR_TIMEOUT=8, MAX_RETRY=3
)(
    input clk, rst_n,
    input [3:0] req_next,
    input [1:0] floor_sensor,
    input at_floor, door_closed, door_locked, door_opened,
    input obstacle, emergency,
    input [1:0] chosen,
    input found,
    output reg [3:0] pending_requests,
    output reg [3:0] state,
    output reg [2:0] error_code,
    output reg [1:0] current_floor,
    output reg direction_up
);
    localparam CALLING=0, MOVING_UP=1, MOVING_DOWN=2, STOPPING=3,
               DOOR_OPENING=4, DOOR_OPEN=5, DOOR_CLOSING=6, NEXT_STOP=7, ERROR=8;
    localparam ERR_NONE=0, ERR_EMERGENCY=1, ERR_INTERLOCK=2,
               ERR_TRAVEL_TIMEOUT=3, ERR_DOOR_TIMEOUT=4, ERR_POSITION=5,
               ERR_MISSED_STOP=6, ERR_DOOR_RETRY=7;

    reg [7:0] timer;
    reg [1:0] target_floor;
    reg [2:0] retry_count;

    always @(posedge clk or negedge rst_n) begin
        if(!rst_n) begin
            state<=CALLING; pending_requests<=0; current_floor<=0;
            target_floor<=0; timer<=0; error_code<=0; direction_up<=1; retry_count<=0;
        end else begin
            if(state==ERROR) begin state<=ERROR; pending_requests<=0; end
            else if(emergency) begin state<=ERROR; error_code<=ERR_EMERGENCY; pending_requests<=0; end
            else if((state==MOVING_UP || state==MOVING_DOWN) && (!door_closed || !door_locked)) begin
                state<=ERROR; error_code<=ERR_INTERLOCK; pending_requests<=0;
            end else begin
                pending_requests<=req_next;
                case(state)
                    CALLING, NEXT_STOP: begin
                        timer<=0;
                        if(req_next[current_floor]) begin
                            pending_requests[current_floor]<=0;
                            state<=STOPPING;
                        end else if(found) begin
                            target_floor<=chosen;
                            if(!door_closed || !door_locked) begin
                                state<=ERROR; error_code<=ERR_INTERLOCK; pending_requests<=0;
                            end else if(chosen>current_floor) begin direction_up<=1; state<=MOVING_UP; end
                            else begin direction_up<=0; state<=MOVING_DOWN; end
                        end else state<=CALLING;
                    end
                    MOVING_UP, MOVING_DOWN: begin
                        if(at_floor) begin
                            if((state==MOVING_UP && floor_sensor<=current_floor) ||
                               (state==MOVING_DOWN && floor_sensor>=current_floor)) begin
                                state<=ERROR; error_code<=ERR_POSITION; pending_requests<=0;
                            end else begin
                                current_floor<=floor_sensor; timer<=0;
                                if(req_next[floor_sensor]) begin
                                    pending_requests[floor_sensor]<=0;
                                    state<=STOPPING;
                                end else if(floor_sensor==target_floor) state<=STOPPING;
                            end
                        end else if(timer>=MOVE_TIMEOUT-1) begin
                            state<=ERROR; error_code<=ERR_TRAVEL_TIMEOUT; pending_requests<=0;
                        end else timer<=timer+1'b1;
                    end
                    STOPPING: begin
                        timer<=0;
                        if(!at_floor || floor_sensor!=current_floor) begin
                            state<=ERROR; error_code<=ERR_MISSED_STOP; pending_requests<=0;
                        end else state<=DOOR_OPENING;
                    end
                    DOOR_OPENING: begin
                        if(door_opened) begin timer<=0; state<=DOOR_OPEN; end
                        else if(timer>=DOOR_TIMEOUT-1) begin
                            state<=ERROR; error_code<=ERR_DOOR_TIMEOUT; pending_requests<=0;
                        end else timer<=timer+1'b1;
                    end
                    DOOR_OPEN: begin
                        if(timer>=OPEN_TICKS-1) begin timer<=0; state<=DOOR_CLOSING; end
                        else timer<=timer+1'b1;
                    end
                    DOOR_CLOSING: begin
                        if(obstacle) begin
                            timer<=0;
                            if(retry_count>=MAX_RETRY) begin
                                state<=ERROR; error_code<=ERR_DOOR_RETRY; pending_requests<=0;
                            end else begin retry_count<=retry_count+1'b1; state<=DOOR_OPENING; end
                        end
                        else if(door_closed && door_locked) begin timer<=0; retry_count<=0; state<=NEXT_STOP; end
                        else if(timer>=DOOR_TIMEOUT-1) begin
                            state<=ERROR; error_code<=ERR_DOOR_TIMEOUT; pending_requests<=0;
                        end else timer<=timer+1'b1;
                    end
                    default: begin state<=ERROR; error_code<=ERR_POSITION; pending_requests<=0; end
                endcase
            end
        end
    end
endmodule

// 4. Output Logic Module
module elevator_outputs(
    input [3:0] state,
    input [2:0] error_code,
    input door_closed, door_locked, obstacle, emergency,
    output reg motor_up, motor_down, door_open_cmd, door_close_cmd,
    output reg brake_lock, alarm
);
    localparam MOVING_UP=1, MOVING_DOWN=2, DOOR_OPENING=4, DOOR_CLOSING=6, ERROR=8;
    localparam ERR_DOOR_TIMEOUT=4, ERR_DOOR_RETRY=7;

    always @* begin
        motor_up=0; motor_down=0; door_open_cmd=0; door_close_cmd=0;
        brake_lock=0; alarm=0;
        case(state)
            MOVING_UP: motor_up=door_closed && door_locked && !emergency && error_code==0;
            MOVING_DOWN: motor_down=door_closed && door_locked && !emergency && error_code==0;
            DOOR_OPENING: door_open_cmd=!emergency && error_code==0;
            DOOR_CLOSING: door_close_cmd=!obstacle && !emergency && error_code==0;
            ERROR: begin
                alarm=1;
                brake_lock=(error_code!=ERR_DOOR_TIMEOUT && error_code!=ERR_DOOR_RETRY);
            end
        endcase
    end
endmodule