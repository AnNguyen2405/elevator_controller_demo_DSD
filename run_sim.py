import os
from pathlib import Path
from cocotb_tools.runner import get_runner


def main():
    sim = os.getenv("SIM", "icarus")
    proj_path = Path(__file__).resolve().parent

    runner = get_runner(sim)
    runner.build(
        sources=[proj_path / "elevator.v"],
        hdl_toplevel="elevator_controller",
        always=True,
    )

    runner.test(
        hdl_toplevel="elevator_controller",
        test_module="test_elevator_4_2",
    )


if __name__ == "__main__":
    main()