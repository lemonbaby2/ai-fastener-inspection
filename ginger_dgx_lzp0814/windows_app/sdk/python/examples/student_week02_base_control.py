"""Week 02: write an application command without robot URLs or ROS fields."""

from ginger_student_sdk import StudentGingerApp


def main() -> None:
    ginger = StudentGingerApp()
    print("可用命令:", len(ginger.available_commands()))

    # First run is a safe preview.  The response contains the normalized task
    # and the safety reason, which students can inspect in their report.
    print(ginger.forward(0.5))
    print(ginger.look_left())

    # In a supervised lab, the teacher arms the DGX runtime first.  Then a
    # student may opt into execution; the server can still reject the action.
    # print(ginger.forward(0.5, execute=True, confirm=True))


if __name__ == "__main__":
    main()
