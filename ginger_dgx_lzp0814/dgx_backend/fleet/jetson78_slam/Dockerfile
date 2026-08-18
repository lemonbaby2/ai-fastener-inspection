FROM ros:noetic-ros-base-focal

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       ros-noetic-slam-gmapping \
       ros-noetic-map-server \
       ros-noetic-tf2-tools \
    && rm -rf /var/lib/apt/lists/*

COPY start_gmapping.sh /usr/local/bin/start_gmapping.sh
RUN chmod 0755 /usr/local/bin/start_gmapping.sh

ENTRYPOINT ["/usr/local/bin/start_gmapping.sh"]
