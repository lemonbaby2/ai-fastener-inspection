"""Week 13: inspect real LiDAR provenance before asking for mapping."""

from ginger_student_sdk import StudentGingerApp


def main() -> None:
    ginger = StudentGingerApp()
    lidar = ginger.lidar()
    print("LiDAR source:", lidar.get("source_kind"))
    print("LiDAR reason:", lidar.get("reason"))
    cloud = ginger.pointcloud()
    print("points:", cloud.get("points_count", 0), "trusted:", cloud.get("trusted", False))
    if cloud.get("trusted"):
        print(ginger.start_mapping())
    else:
        print("拒绝开始建图：先修复串口、/scan 新鲜度和坐标系，再提交实机任务。")


if __name__ == "__main__":
    main()
