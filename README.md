The elevator controller design in this repository is designed by the group of 7 students from Vietnamese - German University.  
In this repository, there are:  
  - elevator.v - containing elevator controller design
  - test_elevator*.py files - containing different designs for the testbench GUI. 4_2 is for the real-life scenario simulation. 3_2 is for the logic signal simulation. 
The schematic design is also available on: [https://www.rapidrtl.com/](https://www.rapidrtl.com/?s=k0rigbhV2e)

The demonstration scripts of Elevator Controller use Python/Cocotb/Pygames.  
Usage:
```
pip install -r requirements.txt
python run_sim.py  
```
Division of work:

| Name | Work |
| --- | --- |
| Nguyen Thanh An | Designed the GUI testbench(es) for elevator controller system |
| Nguyen Minh Phu | Designed the error states and combined all parts together |
| Nguyen Duc Trung | Designed floor counter and timer logic for elevator controller system |
| Huynh Phu Vinh | Designed request register logic for elevator controller system |
| Pham Tran Minh Anh | Designed the finite state machine and scheduling and direction logic for elevator controller system |
| Nguyen Nhat Viet Ha | Designed the finite state machine and scheduling and direction logic for elevator controller system |
| Pham Gia Nghi | Designed the finite state machine and scheduling and direction logic for elevator controller system |  

All the design work also includes the Verilog design of the corresponding part.
