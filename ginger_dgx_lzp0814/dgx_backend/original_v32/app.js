const state = {
  lastTaskId: "",
  lastOdom: null,
  pollingState: false,
  sim: {
    x: 0,
    y: 0,
    yaw: 0,
    trail: [{ x: 0, y: 0 }],
  },
};

const patrolState = {
  active: false,
  paused: false,
  pauseReason: "",
  index: 0,
  waypoints: [],
  currentTaskId: "",
  safetyTimer: null,
  workerRunning: false,
  safetyPolling: false,
  safetyBlockedSince: 0,
  safetyClearCount: 0,
  safetyReadFailures: 0,
  skippedWaypoints: 0,
};

const mapMetricState = {
  resolution: null,
  originX: 0,
  originY: 0,
  width: null,
  height: null,
  source: "",
};

const MAX_SAFETY_PAUSE_MS = 30000;
const REQUIRED_CLEAR_POLLS = 2;
const MAX_SAFETY_READ_FAILURES = 3;

const $ = (id) => document.getElementById(id);

const el = {
  title: $("view-title"),
  log: $("log-panel"),
  health: $("health-items"),
  sideHealth: $("side-health"),
  pixelPose: $("pixel-pose"),
  odomPose: $("odom-pose"),
  naviState: $("navi-state"),
  teleopState: $("teleop-state"),
  controllerState: $("controller-state"),
  lastTaskId: $("last-task-id"),
  bitmapMap: $("bitmap-map"),
  mapMarker: $("map-marker"),
  mapCurrentMarker: $("map-current-marker"),
  mapTargetMarker: $("map-target-marker"),
  mapMeterMeta: $("map-meter-meta"),
  bitmapMeta: $("bitmap-meta"),
  occMeta: $("occ-meta"),
  hdPose: $("hd-pose"),
  mapSource: $("map-source"),
  upperHomeJoints: $("upper-home-joints"),
  upperHomeGroups: $("upper-home-groups"),
  upperHomeTime: $("upper-home-time"),
  upperHomeLock: $("upper-home-lock"),
  upperPlanStatus: $("upper-plan-status"),
  upperPlanChanged: $("upper-plan-changed"),
  upperPlanDelta: $("upper-plan-delta"),
  upperPlanExecuted: $("upper-plan-executed"),
  upperPlanGroups: $("upper-plan-groups"),
  capabilities: $("upper-capabilities"),
  upperResult: $("upper-motion-result"),
  networkEth0: $("network-eth0"),
  networkWlan0: $("network-wlan0"),
  networkWifiConfig: $("network-wifi-config"),
  networkCableNeeded: $("network-cable-needed"),
  networkRecommendation: $("network-recommendation"),
  recommendedAccessLink: $("recommended-access-link"),
  recommendedAccessUrl: $("recommended-access-url"),
  recommendedAccessHint: $("recommended-access-hint"),
  wifiRouteStatus: $("wifi-route-status"),
  motionCanvas: $("motion-canvas"),
  chassisCanvas: $("chassis-canvas"),
  simPose: $("sim-pose"),
  lastMotion: $("last-motion"),
};

const upperControllerIds = {
  "head_pos_controller": $("upper-head-controller"),
  "left_hand_pos_controller": $("upper-left-hand-controller"),
  "right_hand_pos_controller": $("upper-right-hand-controller"),
  "left_arm_pos_controller": $("upper-left-arm-controller"),
  "right_arm_pos_controller": $("upper-right-arm-controller"),
  "unlimit_trunk_pos_controller": $("upper-trunk-controller"),
};

function setBootStatus(text, type = "ok") {
  const node = $("boot-status");
  if (!node) return;
  node.textContent = text;
  node.className = `boot-status boot-${type}`;
}

function logLine(title, payload) {
  if (!el.log) return;
  const stamp = new Date().toLocaleTimeString();
  const text = typeof payload === "string" ? payload : JSON.stringify(payload, null, 2);
  el.log.textContent = `[${stamp}] ${title}\n${text}\n\n${el.log.textContent || ""}`;
}

async function api(path, options = {}) {
  const { timeoutMs = 8000, ...fetchOptions } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let response;
  try {
    response = await fetch(path, {
      signal: controller.signal,
      headers: { "Content-Type": "application/json" },
      ...fetchOptions,
    });
  } catch (error) {
    if (error.name === "AbortError") {
      throw new Error(`${path} 请求超时，请稍后重试`);
    }
    throw error;
  } finally {
    window.clearTimeout(timer);
  }
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.error || data.trace || "request failed");
  }
  return data.data;
}

async function apiSlow(path, options = {}) {
  return api(path, { timeoutMs: 30000, ...options });
}

async function safeRefresh(label, fn) {
  try {
    return await fn();
  } catch (error) {
    logLine(label, error.message);
    return null;
  }
}

async function apiLegacy(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.error || data.trace || "request failed");
  }
  return data.data;
}

function clamp(value, min, max) {
  const num = Number(value);
  if (!Number.isFinite(num)) return min;
  return Math.min(max, Math.max(min, num));
}

function readNumber(id, fallback, min, max) {
  const input = $(id);
  if (!input) return fallback;
  const value = clamp(input.value, min, max);
  input.value = String(value);
  return value;
}

function readRange(id, labelId) {
  const input = $(id);
  const label = $(labelId);
  if (label && input) label.textContent = Number(input.value).toFixed(2);
  return input ? Number(input.value) : 0;
}

function confirmMotion(text) {
  return window.confirm(`${text}\n\n请确认现场已清空、急停可用、机器人周围没有人和障碍物。`);
}

function setPatrolStatus(text, type = "neutral") {
  const node = $("patrol-status");
  if (!node) return;
  node.textContent = `巡逻：${text}`;
  node.className = `result-box result-${type}`;
}

function parsePatrolWaypoints() {
  const raw = $("patrol-waypoints")?.value || "";
  return raw.split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith("#"))
    .map((line, index) => {
      const parts = line.split(/[,\s]+/).filter(Boolean);
      if (parts.length < 3) {
        throw new Error(`第 ${index + 1} 行至少需要 x,y,theta`);
      }
      const x = Number(parts[0]);
      const y = Number(parts[1]);
      const theta = Number(parts[2]);
      if (![x, y, theta].every(Number.isFinite)) {
        throw new Error(`第 ${index + 1} 行坐标不是有效数字`);
      }
      return {
        x,
        y,
        theta,
        type: 0,
        name: parts.slice(3).join("_") || `patrol_${index + 1}`,
      };
    });
}

function readPatrolWaypointFields() {
  const xInput = $("patrol-point-x");
  const yInput = $("patrol-point-y");
  const thetaInput = $("patrol-point-theta");
  const nameInput = $("patrol-point-name");
  if (!xInput || !yInput || !thetaInput) {
    throw new Error("巡逻点输入框未加载");
  }
  const x = Number(xInput.value);
  const y = Number(yInput.value);
  const theta = Number(thetaInput.value || 0);
  if (![x, y, theta].every(Number.isFinite)) {
    throw new Error("请先填写有效的 X、Y 和角度");
  }
  return {
    x,
    y,
    theta,
    name: (nameInput?.value || "").trim(),
  };
}

function previewPatrolWaypointFromFields() {
  try {
    const waypoint = readPatrolWaypointFields();
    drawMapPoseMarker(el.mapTargetMarker, waypoint.x, waypoint.y, waypoint.theta, waypoint.name || "target");
    setPatrolStatus(`已预览目标：${waypoint.name || "未命名"}`, "ok");
    return waypoint;
  } catch (error) {
    setPatrolStatus(error.message, "danger");
    return null;
  }
}

function addPatrolWaypointFromFields() {
  const nameInput = $("patrol-point-name");
  const target = $("patrol-waypoints");
  if (!target) return;
  const waypoint = previewPatrolWaypointFromFields();
  if (!waypoint) return;
  const name = waypoint.name || `point_${parsePatrolWaypoints().length + 1}`;
  const line = `${waypoint.x},${waypoint.y},${waypoint.theta},${name}`;
  target.value = target.value.trim() ? `${target.value.trim()}\n${line}` : line;
  if (nameInput) nameInput.value = "";
  setPatrolStatus(`已加入航点：${name}`, "ok");
}

function patrolSleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function patrolTaskId(index) {
  return `patrol-${Date.now()}-${index + 1}`;
}

function clearPatrolSafetyTimer() {
  if (patrolState.safetyTimer) {
    window.clearInterval(patrolState.safetyTimer);
    patrolState.safetyTimer = null;
  }
}

function resetPatrolSafetyRecovery() {
  patrolState.safetyBlockedSince = 0;
  patrolState.safetyClearCount = 0;
  patrolState.safetyReadFailures = 0;
}

function isSafetyBlocked(data) {
  if (!data || data.offline || data.ok === false) return true;
  return patrolForwardPathBlocked(data);
}

function patrolForwardPathBlocked(data) {
  const sectors = data?.sectors || {};
  const front_min_m = Number(sectors.front_min_m);
  const front_left_min_m = Number(sectors.front_left_min_m);
  const front_right_min_m = Number(sectors.front_right_min_m);
  const hardStop = Number(data?.hard_stop_m || 0.22);
  const obstacleStop = Number(data?.obstacle_stop_m || 0.6);
  if (!Number.isFinite(front_min_m)) return true;
  if (front_min_m < obstacleStop) return true;
  return [front_left_min_m, front_right_min_m]
    .filter(Number.isFinite)
    .some((distance) => distance < hardStop);
}

function safetyStatusSummary(data) {
  if (!data) return "无安全数据";
  if (data.error) return data.error;
  const sectors = data.sectors || {};
  return [
    `nearest=${data.nearest_m ?? "-"}m`,
    `front=${sectors.front_min_m ?? "-"}m`,
    `left=${sectors.left_min_m ?? sectors.front_left_min_m ?? "-"}m`,
    `right=${sectors.right_min_m ?? sectors.front_right_min_m ?? "-"}m`,
    `rear=${sectors.rear_min_m ?? "-"}m`,
  ].join(" / ");
}

async function pausePatrol() {
  if (!patrolState.active) return;
  const taskId = patrolState.currentTaskId || state.lastTaskId;
  await api("/api/navigation/cmd", {
    method: "POST",
    body: JSON.stringify({ task_id: taskId, command: "pause" }),
  });
  patrolState.paused = true;
  patrolState.pauseReason = "manual";
  setPatrolStatus("已暂停", "warn");
}

async function resumePatrol() {
  if (!patrolState.active) return;
  const taskId = patrolState.currentTaskId || state.lastTaskId;
  await api("/api/navigation/cmd", {
    method: "POST",
    body: JSON.stringify({ task_id: taskId, command: "resume" }),
  });
  patrolState.paused = false;
  patrolState.pauseReason = "";
  resetPatrolSafetyRecovery();
  setPatrolStatus("已恢复", "ok");
  if (!patrolState.workerRunning) runPatrolLoop();
}

async function cancelPatrol() {
  const taskId = patrolState.currentTaskId || state.lastTaskId;
  patrolState.active = false;
  patrolState.paused = false;
  patrolState.pauseReason = "";
  resetPatrolSafetyRecovery();
  clearPatrolSafetyTimer();
  if (taskId) {
    await api("/api/navigation/cmd", {
      method: "POST",
      body: JSON.stringify({ task_id: taskId, command: "cancel" }),
    });
  }
  setPatrolStatus("已取消", "danger");
}

async function skipCurrentPatrolWaypoint(reason) {
  const taskId = patrolState.currentTaskId || state.lastTaskId;
  if (taskId) {
    await api("/api/navigation/cmd", {
      method: "POST",
      body: JSON.stringify({ task_id: taskId, command: "cancel" }),
    });
  }
  const skipped = patrolState.waypoints[patrolState.index]?.name || `航点 ${patrolState.index + 1}`;
  patrolState.skippedWaypoints += 1;
  patrolState.index += 1;
  patrolState.paused = false;
  patrolState.pauseReason = "";
  resetPatrolSafetyRecovery();
  if (patrolState.index >= patrolState.waypoints.length) {
    if ($("patrol-loop")?.checked && patrolState.waypoints.length > 1) {
      patrolState.index = 0;
    } else {
      patrolState.active = false;
      clearPatrolSafetyTimer();
      setPatrolStatus(`${skipped} 阻塞超时，已停止：${reason}`, "danger");
      return;
    }
  }
  setPatrolStatus(`${skipped} 阻塞超时，跳到下一个航点：${reason}`, "warn");
  if (!patrolState.workerRunning) runPatrolLoop();
}

async function handlePatrolSafetyBlocked(data) {
  if (!patrolState.safetyBlockedSince) patrolState.safetyBlockedSince = Date.now();
  patrolState.safetyClearCount = 0;
  if (!patrolState.paused) {
    const taskId = patrolState.currentTaskId || state.lastTaskId;
    await api("/api/navigation/cmd", {
      method: "POST",
      body: JSON.stringify({ task_id: taskId, command: "pause" }),
    });
    patrolState.paused = true;
    patrolState.pauseReason = "safety";
    setPatrolStatus(`安全闸门触发，已暂停：${safetyStatusSummary(data)}`, "danger");
  }
  if (patrolState.pauseReason === "safety" && Date.now() - patrolState.safetyBlockedSince > MAX_SAFETY_PAUSE_MS) {
    await skipCurrentPatrolWaypoint(safetyStatusSummary(data));
  }
}

async function handlePatrolSafetyClear() {
  if (patrolState.pauseReason === "manual") return;
  if (patrolState.pauseReason !== "safety") {
    resetPatrolSafetyRecovery();
    return;
  }
  patrolState.safetyClearCount += 1;
  if (patrolState.safetyClearCount >= REQUIRED_CLEAR_POLLS) {
    await resumePatrol();
    setPatrolStatus("障碍已移开，自动恢复巡逻", "ok");
  } else {
    setPatrolStatus(`等待安全状态稳定 ${patrolState.safetyClearCount}/${REQUIRED_CLEAR_POLLS}`, "warn");
  }
}

async function patrolSafetyGuard() {
  if (!patrolState.active || patrolState.safetyPolling) return;
  if (patrolState.paused && patrolState.pauseReason === "manual") return;
  patrolState.safetyPolling = true;
  try {
    const data = await apiSlow("/api/safety/status");
    patrolState.safetyReadFailures = 0;
    if (isSafetyBlocked(data)) {
      await handlePatrolSafetyBlocked(data);
    } else {
      await handlePatrolSafetyClear();
    }
  } catch (error) {
    patrolState.safetyReadFailures += 1;
    if (patrolState.safetyReadFailures < MAX_SAFETY_READ_FAILURES) {
      setPatrolStatus(`安全状态读取失败 ${patrolState.safetyReadFailures}/${MAX_SAFETY_READ_FAILURES}，继续观察：${error.message}`, "warn");
      logLine("patrol_safety_read_retry", error.message);
      return;
    }
    try {
      await handlePatrolSafetyBlocked({ error: error.message });
    } catch (pauseError) {
      logLine("patrol pause after safety error", pauseError.message);
    }
    setPatrolStatus(`安全状态读取失败，已暂停：${error.message}`, "danger");
  } finally {
    patrolState.safetyPolling = false;
  }
}

function naviStateText(data) {
  const value = data?.navi_state?.value || {};
  return `${value.state_label || ""} ${value.description || ""}`.toLowerCase();
}

async function readPatrolNavigationState() {
  try {
    return await refreshState();
  } catch (error) {
    logLine("patrol_state_refresh", error.message);
    setPatrolStatus(`状态刷新暂时失败，导航命令已下发，继续等待：${error.message}`, "warn");
    return null;
  }
}

async function waitForPatrolStep() {
  const started = Date.now();
  while (patrolState.active && !patrolState.paused) {
    await patrolSafetyGuard();
    if (!patrolState.active || patrolState.paused) return "paused";
    const data = await readPatrolNavigationState();
    if (data) {
      const text = naviStateText(data);
      if (/success|succeed|arriv|reach|成功|完成/.test(text)) return "success";
      if (/fail|abort|cancel|失败|取消|终止/.test(text)) return "stopped";
    }
    if (Date.now() - started > 90000) return "timeout";
    await patrolSleep(2000);
  }
  return patrolState.active ? "paused" : "cancelled";
}

async function runPatrolLoop() {
  if (patrolState.workerRunning) return;
  patrolState.workerRunning = true;
  try {
    while (patrolState.active) {
      if (patrolState.paused) {
        await patrolSleep(500);
        continue;
      }
      const waypoint = patrolState.waypoints[patrolState.index];
      const taskId = patrolTaskId(patrolState.index);
      patrolState.currentTaskId = taskId;
      setPatrolStatus(`前往 ${waypoint.name} (${patrolState.index + 1}/${patrolState.waypoints.length})`, "warn");
      const data = await apiSlow("/api/navigation/goto", {
        method: "POST",
        body: JSON.stringify({ ...waypoint, task_id: taskId }),
      });
      state.lastTaskId = data.task_id || taskId;
      logLine("patrol_navi_to", data);
      const result = await waitForPatrolStep();
      if (!patrolState.active) break;
      if (patrolState.paused) {
        if (patrolState.pauseReason === "safety") {
          setPatrolStatus("因障碍暂停，等待清场自动恢复", "warn");
        }
        break;
      }
      const waitSec = clamp($("patrol-wait-sec")?.value || 3, 1, 60);
      setPatrolStatus(`${waypoint.name} ${result}，停留 ${waitSec}s`, result === "success" ? "ok" : "warn");
      await patrolSleep(waitSec * 1000);
      patrolState.index += 1;
      if (patrolState.index >= patrolState.waypoints.length) {
        if ($("patrol-loop")?.checked) patrolState.index = 0;
        else patrolState.active = false;
      }
    }
  } catch (error) {
    patrolState.active = false;
    patrolState.paused = false;
    setPatrolStatus(`停止：${error.message}`, "danger");
    logLine("patrol error", error.message);
  } finally {
    patrolState.workerRunning = false;
    if (!patrolState.active) clearPatrolSafetyTimer();
  }
}

async function startPatrol() {
  if (patrolState.active) {
    setPatrolStatus("已有巡逻任务在运行", "warn");
    return;
  }
  const waypoints = parsePatrolWaypoints();
  if (!waypoints.length) throw new Error("请至少填写一个航点");
  if (!confirmMotion("准备启动自动巡逻")) return;
  patrolState.active = true;
  patrolState.paused = false;
  patrolState.index = 0;
  patrolState.waypoints = waypoints;
  patrolState.currentTaskId = "";
  patrolState.pauseReason = "";
  patrolState.skippedWaypoints = 0;
  resetPatrolSafetyRecovery();
  clearPatrolSafetyTimer();
  patrolState.safetyTimer = window.setInterval(patrolSafetyGuard, 2000);
  await patrolSafetyGuard();
  if (patrolState.active && !patrolState.paused) runPatrolLoop();
}

function renderRows(container, rows) {
  if (!container) return;
  container.innerHTML = rows.map(([label, value]) => `
    <div class="status-row">
      <span>${label}</span>
      <strong>${value ?? "-"}</strong>
    </div>
  `).join("");
}

function formatInterface(item) {
  if (!item || !item.state) return "-";
  const addresses = item.addresses?.length ? ` / ${item.addresses.join(", ")}` : "";
  return `${item.state}${addresses}`;
}

function formatPose(data) {
  if (!data?.ok) return data?.error || "-";
  const p = data.value;
  return `x=${p.x}, y=${p.y}, theta=${p.theta}`;
}

function formatOdom(data) {
  if (!data?.ok) return data?.error || "-";
  const p = data.value;
  return `x=${Number(p.x).toFixed(3)}, y=${Number(p.y).toFixed(3)}, yaw=${Number(p.yaw_deg).toFixed(1)}°`;
}

function finiteNumber(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}

function normalizeMetricMapMeta(raw, source) {
  if (!raw) return null;
  const resolution = finiteNumber(raw.resolution);
  if (!resolution || resolution <= 0) return null;
  const originList = Array.isArray(raw.origin_list) ? raw.origin_list : [];
  const originX = finiteNumber(raw.origin_x ?? raw.x ?? originList[0]) ?? 0;
  const originY = finiteNumber(raw.origin_y ?? raw.y ?? originList[1]) ?? 0;
  const width = finiteNumber(raw.width ?? raw.image_width ?? raw.map_width ?? el.bitmapMap?.naturalWidth);
  const height = finiteNumber(raw.height ?? raw.image_height ?? raw.map_height ?? el.bitmapMap?.naturalHeight);
  return { resolution, originX, originY, width, height, source };
}

function extractMetricMapMeta(data) {
  const localYaml = data?.local_map_bundle?.yaml || data?.yaml;
  const candidates = [
    [data?.occ_map_info?.ok ? data.occ_map_info.value : null, "occ_map_info"],
    [data?.static_occ_map_info?.ok ? data.static_occ_map_info.value : null, "static_occ_map_info"],
    [data?.map, "map"],
    [localYaml, "map.yaml"],
  ];
  for (const [raw, source] of candidates) {
    const meta = normalizeMetricMapMeta(raw, source);
    if (meta) return meta;
  }
  return null;
}

function pixelToMetric(x, y) {
  if (!mapMetricState.resolution) return null;
  const width = mapMetricState.width || el.bitmapMap?.naturalWidth;
  const height = mapMetricState.height || el.bitmapMap?.naturalHeight;
  if (!width || !height) return null;
  const px = finiteNumber(x);
  const py = finiteNumber(y);
  if (px === null || py === null) return null;
  return {
    x: mapMetricState.originX + px * mapMetricState.resolution,
    y: mapMetricState.originY + (height - py) * mapMetricState.resolution,
    widthM: width * mapMetricState.resolution,
    heightM: height * mapMetricState.resolution,
  };
}

function metricTextAtPixel(x, y) {
  const metric = pixelToMetric(x, y);
  if (!metric) return "";
  return ` / 米制 x=${metric.x.toFixed(2)}m, y=${metric.y.toFixed(2)}m`;
}

function updateMetricMapOverlay(data) {
  const meta = extractMetricMapMeta(data);
  if (!meta) {
    mapMetricState.resolution = null;
    if (el.mapMeterMeta) el.mapMeterMeta.textContent = "米制信息不可用，当前显示像素坐标";
    return;
  }
  Object.assign(mapMetricState, meta);
  const width = meta.width || el.bitmapMap?.naturalWidth || 0;
  const height = meta.height || el.bitmapMap?.naturalHeight || 0;
  const widthM = width ? (width * meta.resolution).toFixed(2) : "-";
  const heightM = height ? (height * meta.resolution).toFixed(2) : "-";
  if (el.mapMeterMeta) {
    el.mapMeterMeta.textContent = `${meta.resolution} m/px，原点 ${meta.originX.toFixed(2)},${meta.originY.toFixed(2)}m，范围 ${widthM}x${heightM}m，+X→ +Y↑`;
  }
}

function setUpperResult(text, type = "neutral") {
  if (!el.upperResult) return;
  el.upperResult.textContent = `最近结果：${text}`;
  el.upperResult.className = `result-box result-${type}`;
}

function updateRangeLabels() {
  readRange("head-yaw-target", "head-yaw-target-value");
  readRange("head-pitch-target", "head-pitch-target-value");
  readRange("head-roll-target", "head-roll-target-value");
  readRange("hand-close-target", "hand-close-target-value");
  readRange("finger-target", "finger-target-value");
  readRange("arm-delta", "arm-delta-value");
  readRange("shoulder-delta", "shoulder-delta-value");
  readRange("wrist-delta", "wrist-delta-value");
}

function drawRobot(ctx, x, y, yaw, color) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(-yaw);
  ctx.fillStyle = color;
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.rect(-14, -10, 28, 20);
  ctx.fill();
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(14, 0);
  ctx.lineTo(24, -7);
  ctx.lineTo(24, 7);
  ctx.closePath();
  ctx.fillStyle = "#f0b84d";
  ctx.fill();
  ctx.restore();
}

function drawSimCanvas(canvas) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  ctx.clearRect(0, 0, width, height);

  ctx.fillStyle = "#f8fbfa";
  ctx.fillRect(0, 0, width, height);
  ctx.strokeStyle = "rgba(20,32,29,0.08)";
  ctx.lineWidth = 1;
  for (let x = 20; x < width; x += 28) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke();
  }
  for (let y = 20; y < height; y += 28) {
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke();
  }

  const scale = 900;
  const cx = width / 2;
  const cy = height / 2;
  const toScreen = (p) => ({ x: cx + p.y * scale, y: cy - p.x * scale });

  ctx.strokeStyle = "#207464";
  ctx.lineWidth = 4;
  ctx.lineJoin = "round";
  ctx.beginPath();
  state.sim.trail.forEach((p, index) => {
    const s = toScreen(p);
    if (index === 0) ctx.moveTo(s.x, s.y);
    else ctx.lineTo(s.x, s.y);
  });
  ctx.stroke();

  const robot = toScreen(state.sim);
  drawRobot(ctx, robot.x, robot.y, state.sim.yaw, "#207464");

  ctx.fillStyle = "#66736f";
  ctx.font = "14px Microsoft YaHei, sans-serif";
  ctx.fillText("屏幕轨迹：根据底盘脉冲估算，Odom 会同步刷新真实读数", 16, height - 18);
}

function renderSim() {
  drawSimCanvas(el.motionCanvas);
  drawSimCanvas(el.chassisCanvas);
  if (el.simPose) {
    el.simPose.textContent = `x=${state.sim.x.toFixed(3)}, y=${state.sim.y.toFixed(3)}, yaw=${(state.sim.yaw * 180 / Math.PI).toFixed(1)}°`;
  }
}

function applyPulseToSim(linearX, linearY, angularZ, duration, label) {
  const dt = Number(duration);
  const yaw0 = state.sim.yaw;
  const cos = Math.cos(yaw0);
  const sin = Math.sin(yaw0);
  state.sim.x += (linearX * cos - linearY * sin) * dt;
  state.sim.y += (linearX * sin + linearY * cos) * dt;
  state.sim.yaw += angularZ * dt;
  state.sim.trail.push({ x: state.sim.x, y: state.sim.y });
  if (state.sim.trail.length > 200) state.sim.trail.shift();
  if (el.lastMotion) {
    el.lastMotion.textContent = `${label}：x=${linearX}, y=${linearY}, z=${angularZ}, ${duration}s`;
  }
  renderSim();
}

function resetSim() {
  state.sim = { x: 0, y: 0, yaw: 0, trail: [{ x: 0, y: 0 }] };
  if (el.lastMotion) el.lastMotion.textContent = "已重置展示轨迹";
  renderSim();
}

async function refreshHealth() {
  const data = await api("/api/health");
  const rows = [
    ["CCU", data.offline ? "OFFLINE" : "ONLINE"],
    ["ginger.service", data.ginger_service || "-"],
    ["/NaviTo", data.navito_service ? "ONLINE" : "OFFLINE"],
    ["/SetPose", data.setpose_service ? "ONLINE" : "OFFLINE"],
    ["/NaviCmd", data.navi_cmd_service ? "ONLINE" : "OFFLINE"],
    ["/move_base", data.move_base_node ? "RUNNING" : "MISSING"],
  ];
  renderRows(el.health, rows);
  renderRows(el.sideHealth, rows.slice(0, 4));
  setBootStatus("控制脚本已启动，机器人连接正常", "ok");
  return data;
}

async function refreshState() {
  const data = await api("/api/state");
  if (data.offline) {
    [el.pixelPose, el.odomPose, el.naviState, el.teleopState, el.controllerState].forEach((node) => {
      if (node) node.textContent = data.error || "offline";
    });
    return data;
  }
  if (el.pixelPose) el.pixelPose.textContent = formatPose(data.pixel_pose);
  if (el.odomPose) el.odomPose.textContent = formatOdom(data.odom);
  if (el.naviState) el.naviState.textContent = data.navi_state?.ok ? `${data.navi_state.value.state_label} / ${data.navi_state.value.description || "-"}` : data.navi_state?.error || "-";
  if (el.teleopState) el.teleopState.textContent = data.teleop?.ok ? `${data.teleop.success ? "ACTIVE" : "IDLE"} / ${data.teleop.message}` : data.teleop?.error || "-";
  if (el.controllerState) el.controllerState.textContent = data.omni_controller?.ok && data.omni_controller.value ? data.omni_controller.value.state : data.omni_controller?.error || "unknown";
  state.lastTaskId = data.last_task_id || state.lastTaskId;
  if (el.lastTaskId) el.lastTaskId.textContent = state.lastTaskId || "-";
  if (data.odom?.ok) state.lastOdom = data.odom.value;
  if (data.pixel_pose?.ok) drawMapPoseMarker(el.mapCurrentMarker, data.pixel_pose.value.x, data.pixel_pose.value.y, data.pixel_pose.value.theta, "current");
  return data;
}

function controllerText(data, name) {
  const item = data.controllers?.[name];
  if (!item) return "-";
  return `${item.state} / ${item.resources?.length || 0} joints`;
}

async function refreshUpperStatus() {
  const data = await apiSlow("/api/upper_body/status");
  Object.entries(upperControllerIds).forEach(([name, node]) => {
    if (node) node.textContent = data.offline ? data.error || "offline" : controllerText(data, name);
  });
  const fingerNames = ["left_thumb", "left_index", "left_middle", "left_ring", "left_pinky", "right_thumb", "right_index", "right_middle", "right_ring", "right_pinky"];
  const readable = fingerNames.filter((name) => data.joints?.[name]).length;
  if ($("upper-finger-state")) $("upper-finger-state").textContent = `${readable}/10 joints readable`;
  return data;
}

function scheduleUpperStatusRefresh() {
  window.setTimeout(async () => {
    try {
      await refreshUpperStatus();
    } catch (error) {
      logLine("upper_status background error", error.message);
    }
  }, 100);
}

function formatSnapshotTime(seconds) {
  if (!Number.isFinite(Number(seconds))) return "未捕获";
  return new Date(Number(seconds) * 1000).toLocaleString();
}

async function refreshUpperHome() {
  const data = await api("/api/upper_body/home");
  if (el.upperHomeJoints) el.upperHomeJoints.textContent = `${Number(data.joint_count || 0)} / 31`;
  if (el.upperHomeGroups) el.upperHomeGroups.textContent = `${Number(data.group_count || 0)} / 6`;
  if (el.upperHomeTime) el.upperHomeTime.textContent = formatSnapshotTime(data.snapshot?.captured_at);
  if (el.upperHomeLock) el.upperHomeLock.textContent = data.real_execution_locked ? "已锁定" : "异常";
  if ($("upper-home-source")) $("upper-home-source").textContent = data.snapshot?.source_topic || "/ginger/joint_states";
  if (el.upperPlanStatus && !data.available) el.upperPlanStatus.textContent = "等待快照";
  return data;
}

async function captureUpperBodyHome() {
  const confirmed = window.confirm("确认机器人当前姿态就是需要保存的初始状态？\n\n本操作只读取 31 个关节并保存快照，不会发送动作命令。");
  if (!confirmed) return null;
  const label = $("upper-home-label")?.value?.trim() || "operator_confirmed_home";
  setUpperResult("正在只读捕获 31 个上半身关节", "warn");
  const data = await apiSlow("/api/upper_body/home/capture", {
    method: "POST",
    body: JSON.stringify({ confirm: "CAPTURE_HOME_OK", label }),
  });
  logLine("capture_upper_body_home", data);
  setUpperResult(data.captured ? `已捕获 ${data.joint_count}/31 关节、${data.group_count}/6 分组` : data.reason || "捕获失败", data.captured ? "ok" : "danger");
  await refreshUpperHome();
  return data;
}

async function refreshUpperReadiness() {
  const data = await apiSlow("/api/upper_body/readiness");
  const readiness = data.readiness || {};
  const summary = ["head", "left_hand", "right_hand", "left_arm", "right_arm", "trunk"]
    .map((key) => `${key}:${readiness[key]?.state || "unknown"}`)
    .join(" / ");
  if ($("upper-readiness-summary")) $("upper-readiness-summary").textContent = summary;
  if ($("upper-switch-service")) $("upper-switch-service").textContent = data.summary?.controller_switch_service_online ? "ONLINE" : "MISSING";
  if ($("upper-homing-service")) $("upper-homing-service").textContent = data.summary?.homing_services_online ? "ONLINE" : "MISSING";
  return data;
}

async function refreshCapabilities() {
  const data = await api("/api/upper_body/capabilities");
  const labels = { verified: "已验证", candidate: "候选", blocked: "未开放" };
  if (el.capabilities) {
    el.capabilities.innerHTML = (data.items || []).map((item) => `
      <div class="capability-item">
        <span class="capability-badge ${item.status || "blocked"}">${labels[item.status] || item.status}</span>
        <div>
          <strong>${item.label || item.part}</strong>
          <span>${item.website || "-"}</span>
          <span>${item.limit || "-"}</span>
          <span>${item.note || ""}</span>
        </div>
      </div>
    `).join("");
  }
  return data;
}

async function refreshNetwork() {
  const data = await api("/api/network/status");
  if (el.networkEth0) el.networkEth0.textContent = formatInterface(data.eth0);
  if (el.networkWlan0) el.networkWlan0.textContent = formatInterface(data.wlan0);
  if (el.networkWifiConfig) el.networkWifiConfig.textContent = data.wifi_configured ? `${data.wifi_connections?.length || 0} profile(s)` : "未配置";
  if (el.networkCableNeeded) el.networkCableNeeded.textContent = data.requires_debug_cable_now ? "当前仍需要" : "Wi-Fi 可访问";
  if (el.networkRecommendation) el.networkRecommendation.textContent = data.recommendation || "-";

  const firstIpv4 = (iface) => {
    const address = (iface?.addresses || []).find((value) => /^\d+\.\d+\.\d+\.\d+\/\d+$/.test(value));
    return address ? address.split("/")[0] : "";
  };
  const wifiIp = firstIpv4(data.wlan0);
  const cableIp = firstIpv4(data.eth0);
  const useWifi = Boolean(data.wifi_connected && wifiIp);
  const host = useWifi ? wifiIp : (cableIp || window.location.hostname);
  let integratedOrigin = "";
  try {
    if (window.top && window.top !== window) integratedOrigin = window.top.location.origin;
  } catch (_) {
    // Cross-origin embedding falls back to the robot's direct address.
  }
  const accessUrl = integratedOrigin || `http://${host}:${window.location.port || "8765"}`;
  if (el.recommendedAccessLink) {
    el.recommendedAccessLink.href = accessUrl;
    el.recommendedAccessLink.textContent = useWifi ? "机器人 Wi-Fi 地址" : "机器人网线地址";
  }
  if (el.recommendedAccessUrl) el.recommendedAccessUrl.textContent = accessUrl;
  if (el.recommendedAccessHint) {
    el.recommendedAccessHint.textContent = useWifi
      ? "机器人 Wi-Fi 已连接，其他同学连接同一网络后可直接打开此地址。"
      : "机器人 Wi-Fi 当前未连接，请使用调试网线访问；恢复可用的 2.4GHz 网络后会自动切换为 Wi-Fi 地址。";
  }
  if (el.wifiRouteStatus) {
    el.wifiRouteStatus.textContent = [
      "ip rule:",
      data.ip_rules || "-",
      "table 240:",
      data.wifi_policy_routes || "-",
      "route check:",
      data.wifi_policy_route_check || "-",
    ].join("\n");
  }
  return data;
}

async function refreshMap() {
  let data;
  try {
    data = await api("/api/map/info");
    if (el.bitmapMap) {
      el.bitmapMap.src = `/api/map/bitmap.png?t=${Date.now()}`;
      el.bitmapMap.hidden = false;
    }
  } catch (error) {
    data = await api("/api/map/local/info");
    if (el.bitmapMap) {
      el.bitmapMap.src = `/api/map/local.png?t=${Date.now()}`;
      el.bitmapMap.hidden = false;
    }
  }
  if (el.bitmapMeta) el.bitmapMeta.textContent = data.bit_map_meta?.ok ? `${data.bit_map_meta.value.width}x${data.bit_map_meta.value.height} / ${data.bit_map_meta.value.data_len} bytes` : data.bitmap?.width ? `${data.bitmap.width}x${data.bitmap.height}` : "-";
  if (el.occMeta) el.occMeta.textContent = data.occ_map_info?.ok ? JSON.stringify(data.occ_map_info.value) : data.map?.resolution ? `resolution=${data.map.resolution}` : "-";
  if (el.hdPose) el.hdPose.textContent = data.hd_map_init_pose?.ok ? JSON.stringify(data.hd_map_init_pose.value) : "-";
  if (el.mapSource) el.mapSource.textContent = data.source || "runtime /bit_map";
  updateMetricMapOverlay(data);
  return data;
}

function capabilityText(value) {
  return value ? "可用" : "证据不足";
}

async function refreshSlamStatus() {
  const data = await apiSlow("/api/slam/status");
  if ($("slam-readonly")) $("slam-readonly").textContent = data.read_only ? "只读" : "异常";
  if ($("slam-mapping-capable")) $("slam-mapping-capable").textContent = capabilityText(data.mapping_capable);
  if ($("slam-display-capable")) $("slam-display-capable").textContent = capabilityText(data.map_display_capable);
  if ($("slam-navigation-capable")) $("slam-navigation-capable").textContent = capabilityText(data.navigation_capable);
  if ($("slam-topics")) $("slam-topics").textContent = (data.checks?.scan_inputs || []).join(", ") || "未发现";
  if ($("slam-nodes")) $("slam-nodes").textContent = (data.checks?.slam_nodes || []).join(", ") || "未发现";
  if ($("slam-services")) $("slam-services").textContent = (data.checks?.mapping_services || []).join(", ") || "未发现";
  if ($("slam-started")) $("slam-started").textContent = data.mapping_started ? "是" : "否";
  logLine("slam_readonly_status", data);
  return data;
}

function setDownloadLink(id, href) {
  const link = $(id);
  if (!link) return;
  link.href = href || "#";
  link.hidden = !href;
}

async function captureSlamSnapshot() {
  const data = await apiSlow("/api/slam/snapshot", {
    method: "POST",
    body: JSON.stringify({ read_only: true }),
  });
  if ($("slam-snapshot-result")) {
    $("slam-snapshot-result").textContent = `最近快照：${data.snapshot_id}，${data.map_image?.width || "-"}x${data.map_image?.height || "-"}，ZIP ${Number(data.zip_bytes || 0)} bytes`;
    $("slam-snapshot-result").className = "result-box result-ok";
  }
  setDownloadLink("slam-snapshot-zip", data.downloads?.zip);
  setDownloadLink("slam-snapshot-png", data.downloads?.png);
  setDownloadLink("slam-snapshot-json", data.downloads?.json);
  setDownloadLink("slam-snapshot-pgm", data.downloads?.pgm);
  setDownloadLink("slam-snapshot-yaml", data.downloads?.yaml);
  if (data.downloads?.png && el.bitmapMap) el.bitmapMap.src = `${data.downloads.png}?t=${Date.now()}`;
  logLine("slam_snapshot_created", data);
  return data;
}

async function runStationarySlamBuild(event) {
  event?.preventDefault();
  const form = $("stationary-slam-form");
  if (!form) return null;
  const confirmed = window.confirm("确认启动一次静止 SLAM 建图会话？\n\n机器人不会收到任何底盘运动命令；流程会启动建图、等待、保存地图，并强制切回 SLAM 空闲态。");
  if (!confirmed) return null;
  const submit = form.querySelector("button[type='submit']");
  if (submit) submit.disabled = true;
  if ($("stationary-slam-result")) {
    $("stationary-slam-result").textContent = "最近建图：正在静止采集";
    $("stationary-slam-result").className = "result-box result-warn";
  }
  try {
    const data = await api("/api/slam/stationary_build", {
      method: "POST",
      timeoutMs: 90000,
      body: JSON.stringify({
        map_name: form.elements.map_name.value.trim(),
        duration_sec: Number(form.elements.duration_sec.value),
        confirm: "STATIONARY_MAPPING_OK",
      }),
    });
    const counts = data.occupancy?.counts || {};
    if ($("slam-known-cells")) $("slam-known-cells").textContent = String(data.occupancy?.known_cells ?? 0);
    if ($("slam-occupied-cells")) $("slam-occupied-cells").textContent = String(counts.occupied ?? 0);
    if ($("slam-map-saved")) $("slam-map-saved").textContent = data.saved ? "原厂成功" : data.exported ? "独立导出成功" : "失败";
    if ($("slam-idle-restored")) $("slam-idle-restored").textContent = data.idle_restored ? "是" : "否";
    if ($("stationary-slam-result")) {
      $("stationary-slam-result").textContent = `最近建图：${data.started ? "已启动" : "未启动"}，已知格 ${data.occupancy?.known_cells ?? 0}，导出 ${data.exported ? "成功" : "失败"}，底盘命令 ${data.robot_motion_commands ?? 0}`;
      $("stationary-slam-result").className = `result-box ${data.exported && data.idle_restored ? "result-ok" : "result-warn"}`;
    }
    if (data.snapshot?.downloads) {
      setDownloadLink("slam-snapshot-zip", data.snapshot.downloads.zip);
      setDownloadLink("slam-snapshot-png", data.snapshot.downloads.png);
      setDownloadLink("slam-snapshot-json", data.snapshot.downloads.json);
      setDownloadLink("slam-snapshot-pgm", data.snapshot.downloads.pgm);
      setDownloadLink("slam-snapshot-yaml", data.snapshot.downloads.yaml);
      if ($("slam-snapshot-result")) $("slam-snapshot-result").textContent = `最近快照：${data.snapshot.snapshot_id}`;
    }
    await Promise.allSettled([refreshMap(), refreshSlamStatus()]);
    logLine("stationary_slam_build", data);
    return data;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function refreshVisionQuick() {
  const data = await apiSlow("/api/vision/quick");
  const modules = data.python3?.modules || {};
  const pointcloudProbe = data.pointcloud_probe || {};
  const pointcloudTopics = data.pointcloud_topics || [];
  if ($("vision-devices")) $("vision-devices").textContent = (data.video_devices || []).join(", ") || "未发现";
  if ($("vision-topics")) $("vision-topics").textContent = (data.camera_topics || []).map((item) => item.topic).join(", ") || "未发现";
  if ($("vision-pointcloud-topics")) $("vision-pointcloud-topics").textContent = pointcloudTopics.map((item) => item.topic).join(", ") || "未发现";
  if ($("vision-pointcloud-sample")) {
    const fields = (pointcloudProbe.fields || []).map((item) => item.name).join(",");
    $("vision-pointcloud-sample").textContent = pointcloudProbe.sample_received
      ? `${pointcloudProbe.frame_id || "-"} / ${pointcloudProbe.width || 0}x${pointcloudProbe.height || 0} / ${fields || "-"}`
      : pointcloudProbe.available
        ? `话题存在，未采到样本：${pointcloudProbe.error || "-"}`
        : "未发现";
  }
  if ($("vision-camera-ready")) $("vision-camera-ready").textContent = capabilityText(data.camera_input_available);
  if ($("vision-actions")) $("vision-actions").textContent = String((data.actions_invoked || []).length);
  if ($("vision-opencv")) $("vision-opencv").textContent = capabilityText(data.opencv_available);
  if ($("vision-native-runtime")) $("vision-native-runtime").textContent = capabilityText(data.darknet_native_available);
  if ($("vision-ultralytics")) $("vision-ultralytics").textContent = capabilityText(modules.ultralytics);
  if ($("vision-inference-ready")) $("vision-inference-ready").textContent = data.inference_ready_now ? "是" : "否";
  if ($("vision-recommendation")) {
    $("vision-recommendation").textContent = `最近结果：${data.integration_feasible ? "摄像头与 OpenCV 链路可接入" : "输入或 OpenCV 环境待补齐"}；${data.recommended_next_step || "-"}`;
    $("vision-recommendation").className = `result-box ${data.integration_feasible ? "result-ok" : "result-warn"}`;
  }
  logLine("vision_quick_status", data);
  return data;
}

async function runYoloSmoke(event) {
  event?.preventDefault();
  const form = $("yolo-smoke-form");
  if (!form) return null;
  const submit = form.querySelector("button[type='submit']");
  if (submit) submit.disabled = true;
  if ($("vision-recommendation")) {
    $("vision-recommendation").textContent = "最近结果：正在读取单帧并运行 YOLOv3-tiny CPU 推理";
    $("vision-recommendation").className = "result-box result-warn";
  }
  try {
    const data = await api("/api/vision/yolo/smoke", {
      method: "POST",
      timeoutMs: 90000,
      body: JSON.stringify({
        device: form.elements.device.value,
        input_size: Number(form.elements.input_size.value),
        confidence: Number(form.elements.confidence.value),
        nms_threshold: Number(form.elements.nms_threshold.value),
      }),
    });
    const image = $("yolo-result-image");
    if (image) {
      image.src = `${data.image_url}?t=${Date.now()}`;
      image.hidden = false;
    }
    if ($("yolo-result-empty")) $("yolo-result-empty").hidden = true;
    setDownloadLink("yolo-result-download", data.image_url);
    setDownloadLink("yolo-result-json", data.json_url);
    if ($("yolo-model")) $("yolo-model").textContent = `${data.model} / ${data.backend}`;
    if ($("yolo-inference-ms")) $("yolo-inference-ms").textContent = `${Number(data.timing_ms?.inference || 0).toFixed(1)} ms`;
    if ($("yolo-detection-count")) $("yolo-detection-count").textContent = String(data.detection_count || 0);
    if ($("yolo-motion-count")) $("yolo-motion-count").textContent = String((data.actions_invoked || []).length);
    if ($("yolo-detections")) $("yolo-detections").textContent = JSON.stringify(data.detections || [], null, 2);
    if ($("vision-inference-ready")) $("vision-inference-ready").textContent = "是";
    if ($("vision-recommendation")) {
      $("vision-recommendation").textContent = `最近结果：真实单帧推理完成，检测 ${data.detection_count || 0} 个目标，推理 ${Number(data.timing_ms?.inference || 0).toFixed(1)} ms`;
      $("vision-recommendation").className = "result-box result-ok";
    }
    logLine("yolo_single_frame", data);
    return data;
  } finally {
    if (submit) submit.disabled = false;
  }
}

async function loadLocalMap() {
  const data = await api("/api/map/local/info");
  if (data.available) {
    if (el.bitmapMap) el.bitmapMap.src = `/api/map/local.png?t=${Date.now()}`;
    if (el.mapSource) el.mapSource.textContent = "local map bundle";
    logLine("load_local_map", data);
    return data;
  }
  const runtime = await refreshMap();
  logLine("load_local_map fallback", {
    reason: data.reason || "local map bundle unavailable",
    fallback: "runtime /bit_map",
    runtime,
  });
  return runtime;
}

function thetaToCssDegrees(theta) {
  const value = Number(theta || 0);
  if (!Number.isFinite(value)) return 0;
  return Math.abs(value) <= Math.PI * 2 ? value * 180 / Math.PI : value;
}

function drawMapPoseMarker(marker, x, y, theta = 0, label = "") {
  if (!marker || !el.bitmapMap?.naturalWidth || !el.bitmapMap?.naturalHeight) return;
  const left = (Number(x) / el.bitmapMap.naturalWidth) * 100;
  const top = (Number(y) / el.bitmapMap.naturalHeight) * 100;
  if (![left, top].every(Number.isFinite)) return;
  marker.hidden = false;
  marker.style.left = `${left}%`;
  marker.style.top = `${top}%`;
  marker.style.transform = `translate(-50%, -50%) rotate(${thetaToCssDegrees(theta)}deg)`;
  marker.title = label;
}

function drawMapMarker(x, y) {
  drawMapPoseMarker(el.mapMarker, x, y, 0, "marker");
}

function setFormCoords(x, y) {
  ["set-pose-form", "goto-form"].forEach((id) => {
    const form = $(id);
    if (!form) return;
    form.elements.x.value = Number(x).toFixed(2);
    form.elements.y.value = Number(y).toFixed(2);
  });
  const patrolX = $("patrol-point-x");
  const patrolY = $("patrol-point-y");
  if (patrolX) patrolX.value = Number(x).toFixed(2);
  if (patrolY) patrolY.value = Number(y).toFixed(2);
}

async function sendPulse(linearX, linearY, angularZ, duration, autoEnable, label) {
  if (!confirmMotion(`准备执行底盘动作：${label}`)) return;
  const data = await api("/api/manual/pulse", {
    method: "POST",
    body: JSON.stringify({
      linear_x: linearX,
      linear_y: linearY,
      angular_z: angularZ,
      duration_sec: duration,
      auto_enable: autoEnable,
    }),
  });
  logLine("manual_pulse", data);
  if (data.executed === false) {
    const reason = data.reason || "底盘安全门阻止动作";
    setBootStatus(`底盘动作未执行：${reason}`, "warn");
    if (el.lastMotion) el.lastMotion.textContent = `未执行：${reason}`;
    await refreshState();
    return;
  }
  applyPulseToSim(Number(data.linear_x ?? linearX), Number(data.linear_y ?? linearY), Number(data.angular_z ?? angularZ), Number(data.duration_sec ?? duration), label);
  const distanceCm = Number(data.odom_delta?.distance_cm);
  if (el.lastMotion && Number.isFinite(distanceCm)) {
    const blocker = data.keyboard_teleop_true?.success === false ? `；keyboard_teleop: ${data.keyboard_teleop_true.message || "failed"}` : "";
    el.lastMotion.textContent = `${label}：命令已发到 ${data.topic}，odom 实测 ${distanceCm.toFixed(4)}cm${blocker}`;
  }
  await refreshState();
}

async function sendHeadYaw(target) {
  if (!confirmMotion(`准备控制头部 neck_yaw 到 ${target} rad`)) return;
  const duration = readNumber("head-duration", 4, 2, 8);
  const data = await apiSlow("/api/upper_body/head_yaw", {
    method: "POST",
    timeoutMs: 60000,
    body: JSON.stringify({ target_rad: target, duration_sec: duration, confirm: "HEAD_ABS_OK" }),
  });
  logLine("head_yaw", data);
  setUpperResult(data.executed ? `头部已到 ${target} rad` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function sendHeadJoint(joint, target) {
  if (!confirmMotion(`准备控制头部 ${joint} 到 ${target} rad`)) return;
  const duration = readNumber("head-duration", 4, 2, 8);
  const data = await apiSlow("/api/upper_body/head_joint", {
    method: "POST",
    timeoutMs: 60000,
    body: JSON.stringify({ joint_key: joint, target_rad: target, duration_sec: duration, confirm: "HEAD_JOINT_OK" }),
  });
  logLine("head_joint", data);
  setUpperResult(data.executed ? `${joint} 已到 ${target} rad` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function sendHand(side, pose) {
  const label = `${side === "left" ? "左手" : "右手"}${pose === "close" ? "握拳" : "恢复"}`;
  if (!confirmMotion(`准备执行${label}`)) return;
  const target = readRange("hand-close-target", "hand-close-target-value");
  const duration = readNumber("hand-duration", 2, 0.8, 5);
  const endpoint = side === "left" ? "/api/upper_body/left_hand" : "/api/upper_body/right_hand";
  const confirm = side === "left" ? "LEFT_HAND_OK" : "RIGHT_HAND_OK";
  const data = await api(endpoint, {
    method: "POST",
    body: JSON.stringify({ pose, close_target: target, duration_sec: duration, confirm }),
  });
  logLine("hand_pose", data);
  setUpperResult(data.executed ? `${label}完成` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function sendFinger(pose) {
  const form = $("finger-form");
  const side = form.elements.side.value;
  const finger = form.elements.finger.value;
  const target = readRange("finger-target", "finger-target-value");
  const duration = readNumber("hand-duration", 2, 0.8, 5);
  const label = `${side === "left" ? "左手" : "右手"}${finger}${pose === "bend" ? "弯曲" : "恢复"}`;
  if (!confirmMotion(`准备执行${label}`)) return;
  const data = await api("/api/upper_body/hand_finger", {
    method: "POST",
    body: JSON.stringify({ side, finger, pose, target_value: target, duration_sec: duration, confirm: "HAND_FINGER_OK" }),
  });
  logLine("hand_finger", data);
  setUpperResult(data.executed ? `${label}完成` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function sendArm(side, pose) {
  const delta = readRange("arm-delta", "arm-delta-value");
  const duration = readNumber("arm-duration", 3, 1, 6);
  const label = `${side === "left" ? "左臂" : "右臂"}${pose === "bend" ? "屈肘" : "恢复"}`;
  if (!confirmMotion(`准备执行${label}`)) return;
  const data = await api("/api/upper_body/arm", {
    method: "POST",
    body: JSON.stringify({ side, pose, delta_rad: delta, duration_sec: duration, confirm: "ARM_ELBOW_OK" }),
  });
  logLine("arm_elbow", data);
  setUpperResult(data.executed ? `${label}完成` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function sendWrist(pose) {
  const form = $("wrist-form");
  const side = form.elements.side.value;
  const joint = form.elements.joint_key.value;
  const delta = joint.startsWith("shoulder_")
    ? readRange("shoulder-delta", "shoulder-delta-value")
    : readRange("wrist-delta", "wrist-delta-value");
  const duration = readNumber("arm-duration", 3, 1, 6);
  const label = `${side === "left" ? "左腕" : "右腕"} ${joint} ${pose === "bend" ? "动作" : "恢复"}`;
  if (!confirmMotion(`准备执行${label}`)) return;
  const data = await api("/api/upper_body/arm_joint", {
    method: "POST",
    body: JSON.stringify({ side, joint_key: joint, pose, delta_rad: delta, duration_sec: duration, confirm: "ARM_JOINT_OK" }),
  });
  logLine("arm_joint", data);
  setUpperResult(data.executed ? `${label}完成` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function sendArmJointButton(button) {
  const side = button.getAttribute("side");
  const joint = button.getAttribute("joint");
  const pose = button.getAttribute("pose");
  const deltaSource = button.getAttribute("delta-source") || "wrist";
  const delta = deltaSource === "shoulder"
    ? readRange("shoulder-delta", "shoulder-delta-value")
    : readRange("wrist-delta", "wrist-delta-value");
  const duration = readNumber("arm-duration", 3, 1, 6);
  const label = button.textContent.trim();
  if (!confirmMotion(`准备执行${label}，请确认手臂周围没有人或障碍物`)) return;
  const data = await api("/api/upper_body/arm_joint", {
    method: "POST",
    body: JSON.stringify({ side, joint_key: joint, pose, delta_rad: delta, duration_sec: duration, confirm: "ARM_JOINT_OK" }),
  });
  logLine("arm_joint_button", data);
  setUpperResult(data.executed ? `${label}完成` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function sendWristControl(button) {
  const side = button.getAttribute("side");
  const joint = button.getAttribute("joint");
  const pose = button.getAttribute("pose");
  const direction = Number(button.getAttribute("direction") || "1");
  const delta = Math.abs(readRange("wrist-delta", "wrist-delta-value")) * direction;
  const duration = readNumber("arm-duration", 3, 1, 6);
  const sideLabel = side === "left" ? "左腕" : "右腕";
  const directionLabel = pose === "restore" ? "恢复" : (direction < 0 ? "负向" : "正向");
  const label = `${sideLabel} ${joint} ${directionLabel}`;
  if (!confirmMotion(`准备执行${label}`)) return;
  const data = await api("/api/upper_body/arm_joint", {
    method: "POST",
    body: JSON.stringify({
      side,
      joint_key: joint,
      pose,
      delta_rad: delta,
      duration_sec: duration,
      confirm: "ARM_JOINT_OK",
    }),
  });
  logLine("wrist_control", data);
  setUpperResult(data.executed ? `${label}完成` : data.reason || "未执行", data.executed ? "ok" : "danger");
  scheduleUpperStatusRefresh();
}

async function resetUpperBodyHome() {
  const duration = readNumber("reset-home-duration", 3, 1.5, 6);
  if (!window.confirm("确认生成完整上半身恢复计划？\n\n本操作只比较当前状态和已保存快照，不会发送任何动作命令。")) return;
  setUpperResult("正在生成 31 关节只读恢复计划", "warn");
  const data = await api("/api/upper_body/reset_home", {
    method: "POST",
    timeoutMs: 30000,
    body: JSON.stringify({ confirm: "RESET_HOME_OK", duration_sec: duration, dry_run: true }),
  });
  logLine("reset_upper_body_home", data);
  if (el.upperPlanStatus) el.upperPlanStatus.textContent = data.planned ? "已生成" : "未生成";
  if (el.upperPlanChanged) el.upperPlanChanged.textContent = data.planned ? `${Number(data.changed_joint_count || 0)} / 31` : "-";
  if (el.upperPlanDelta) el.upperPlanDelta.textContent = data.planned ? `${Number(data.max_abs_delta_rad || 0).toFixed(4)} rad` : "-";
  if (el.upperPlanExecuted) el.upperPlanExecuted.textContent = data.executed ? "异常：是" : "否";
  if (el.upperPlanGroups) {
    el.upperPlanGroups.textContent = data.planned
      ? Object.entries(data.groups || {}).map(([name, group]) => `${name}: ${group.changed_joint_count}/${group.joints?.length || 0} changed, max ${Number(group.max_abs_delta_rad || 0).toFixed(4)} rad, controller ${group.controller_state}`).join("\n")
      : data.reason || "计划未生成";
  }
  setUpperResult(data.planned ? `恢复计划已生成：${data.changed_joint_count || 0} 个关节存在差异，真实执行保持锁定` : data.reason || "计划未生成", data.planned ? "ok" : "warn");
  await refreshUpperStatus();
  return data;
}

const sleep = (ms) => new Promise((resolve) => window.setTimeout(resolve, ms));

async function demoPost(path, body, label) {
  const data = await api(path, {
    method: "POST",
    timeoutMs: 45000,
    body: JSON.stringify(body),
  });
  logLine(label, data);
  return data;
}

async function demoPulse(label, linearX, linearY, angularZ, duration) {
  const data = await demoPost("/api/manual/pulse", {
    linear_x: linearX,
    linear_y: linearY,
    angular_z: angularZ,
    duration_sec: duration,
    auto_enable: true,
  }, `demo_${label}`);
  applyPulseToSim(Number(data.linear_x ?? linearX), Number(data.linear_y ?? linearY), Number(data.angular_z ?? angularZ), Number(data.duration_sec ?? duration), label);
  return data;
}

function demoHead(target) {
  return demoPost("/api/upper_body/head_yaw", {
    target_rad: target,
    duration_sec: 2.5,
    confirm: "HEAD_ABS_OK",
  }, `demo_head_${target}`);
}

function demoHand(side, pose) {
  return demoPost(`/api/upper_body/${side}_hand`, {
    pose,
    close_target: readNumber("demo-hand-amp", 0.85, 0.20, 0.85),
    duration_sec: 1.5,
    confirm: side === "left" ? "LEFT_HAND_OK" : "RIGHT_HAND_OK",
  }, `demo_${side}_hand_${pose}`);
}

function demoArm(side, joint, pose, delta = 0.60) {
  return demoPost("/api/upper_body/arm_joint", {
    side,
    joint_key: joint,
    pose,
    delta_rad: delta,
    duration_sec: 2.5,
    confirm: "ARM_JOINT_OK",
  }, `demo_${side}_${joint}_${pose}`);
}

async function runDemoSequence(kind) {
  const demoSpeed = readNumber("demo-speed", 0.50, 0.20, 1.00);
  const headAmp = readNumber("demo-head-amp", 0.75, 0.20, 0.80);
  const armAmp = readNumber("demo-arm-amp", 0.70, 0.20, 0.70);
  const elbowAmp = Math.min(0.70, Math.max(0.20, armAmp * 0.85));
  const halfMeterDuration = clamp(0.5 / Math.max(demoSpeed, 0.01), 0.10, 1.50);
  const oneMeterDuration = clamp(1.0 / Math.max(demoSpeed, 0.01), 0.10, 1.50);
  const names = {
    square_show: "方形走位 + 上半身联动",
    upper_show: "原地上半身展示",
    wave_drive: "前进展示 + 招手恢复",
  };
  const title = names[kind] || kind;
  if (!confirmMotion(`准备执行演示：${title}。请确认机器人四周至少 1.5m 空旷，手臂周围无人。`)) return;
  logLine("demo_start", title);
  if (kind === "upper_show") {
    await demoHead(-headAmp);
    await Promise.allSettled([
      demoArm("left", "shoulder_pitch", "bend", armAmp),
      demoArm("right", "shoulder_pitch", "bend", armAmp),
      demoHand("left", "close"),
      demoHand("right", "close"),
    ]);
    await sleep(500);
    await demoHead(headAmp);
    await Promise.allSettled([
      demoArm("left", "shoulder_pitch", "restore", armAmp),
      demoArm("right", "shoulder_pitch", "restore", armAmp),
      demoHand("left", "restore"),
      demoHand("right", "restore"),
    ]);
    await demoHead(0);
  } else if (kind === "wave_drive") {
    await Promise.allSettled([
      demoPulse("前进约0.5m", demoSpeed, 0, 0, halfMeterDuration),
      demoHead(-headAmp),
      demoArm("right", "shoulder_pitch", "bend", armAmp),
      demoHand("right", "close"),
    ]);
    await Promise.allSettled([
      demoHead(headAmp),
      demoArm("right", "elbow_pitch", "bend", elbowAmp),
    ]);
    await Promise.allSettled([
      demoPulse("后退归位约0.5m", -demoSpeed, 0, 0, halfMeterDuration),
      demoHead(0),
      demoArm("right", "shoulder_pitch", "restore", armAmp),
      demoArm("right", "elbow_pitch", "restore", elbowAmp),
      demoHand("right", "restore"),
    ]);
  } else {
    await Promise.allSettled([
      demoPulse("前进约1m", demoSpeed, 0, 0, oneMeterDuration),
      demoHead(-headAmp),
      demoArm("right", "shoulder_pitch", "bend", armAmp),
      demoHand("right", "close"),
    ]);
    await Promise.allSettled([
      demoPulse("右移约0.5m", 0, -demoSpeed, 0, halfMeterDuration),
      demoHead(headAmp),
      demoArm("left", "elbow_pitch", "bend", elbowAmp),
    ]);
    await Promise.allSettled([
      demoPulse("左移归位约0.5m", 0, demoSpeed, 0, halfMeterDuration),
      demoHand("left", "close"),
    ]);
    await Promise.allSettled([
      demoPulse("后退归位约1m", -demoSpeed, 0, 0, oneMeterDuration),
      demoHead(0),
      demoArm("right", "shoulder_pitch", "restore", armAmp),
      demoArm("left", "elbow_pitch", "restore", elbowAmp),
      demoHand("right", "restore"),
      demoHand("left", "restore"),
    ]);
  }
  await refreshState();
  await refreshUpperStatus();
  logLine("demo_done", title);
}

function bindNavigation() {
  document.querySelectorAll(".nav-item").forEach((button) => {
    button.addEventListener("click", () => {
      const target = button.dataset.viewTarget;
      document.querySelectorAll(".nav-item").forEach((item) => item.classList.toggle("active", item === button));
      document.querySelectorAll(".view").forEach((view) => view.classList.toggle("active", view.id === `view-${target}`));
      const titleMap = { dashboard: "总览", chassis: "底盘控制", upper: "上半身控制", navigation: "地图导航", network: "网络与部署", logs: "运行日志" };
      if (el.title) el.title.textContent = titleMap[target] || target;
      renderSim();
    });
  });
}

function bindForms() {
  $("pulse-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      await sendPulse(
        clamp(form.elements.linear_x.value, -1.00, 1.00),
        clamp(form.elements.linear_y.value, -1.00, 1.00),
        clamp(form.elements.angular_z.value, -1.00, 1.00),
        clamp(form.elements.duration_sec.value, 0.10, 1.50),
        form.elements.auto_enable.checked,
        "教师精细脉冲"
      );
    } catch (error) {
      logLine("manual_pulse error", error.message);
    }
  });

  $("nav-vel-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      const data = await api("/api/navigation/velocity", {
        method: "POST",
        body: JSON.stringify({
          linear_max: clamp(form.elements.linear_max.value, 0.02, 1.00),
          angular_max: clamp(form.elements.angular_max.value, 0.05, 1.50),
        }),
      });
      logLine("navi_velocity", data);
    } catch (error) {
      logLine("navi_velocity error", error.message);
    }
  });

  $("set-pose-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!confirmMotion("准备发送 SetPose 定位初始化")) return;
    const form = event.currentTarget;
    try {
      const data = await api("/api/navigation/set_pose", {
        method: "POST",
        body: JSON.stringify({ x: Number(form.elements.x.value), y: Number(form.elements.y.value), theta: Number(form.elements.theta.value) }),
      });
      logLine("set_pose", data);
      await refreshState();
    } catch (error) {
      logLine("set_pose error", error.message);
    }
  });

  $("goto-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!confirmMotion("准备发送 NaviTo 导航任务")) return;
    const form = event.currentTarget;
    try {
      const data = await api("/api/navigation/goto", {
        method: "POST",
        body: JSON.stringify({
          x: Number(form.elements.x.value),
          y: Number(form.elements.y.value),
          theta: Number(form.elements.theta.value),
          type: Number(form.elements.type.value),
          task_id: form.elements.task_id.value,
          name: form.elements.name.value,
        }),
      });
      state.lastTaskId = data.task_id || state.lastTaskId;
      logLine("navi_to", data);
      await refreshState();
    } catch (error) {
      logLine("navi_to error", error.message);
    }
  });

  $("patrol-preview-waypoint")?.addEventListener("click", () => {
    previewPatrolWaypointFromFields();
  });

  $("patrol-add-waypoint")?.addEventListener("click", () => {
    addPatrolWaypointFromFields();
  });

  $("patrol-start")?.addEventListener("click", async () => {
    try {
      await startPatrol();
    } catch (error) {
      setPatrolStatus(error.message, "danger");
      logLine("patrol_start error", error.message);
    }
  });

  $("patrol-pause")?.addEventListener("click", async () => {
    try {
      await pausePatrol();
    } catch (error) {
      setPatrolStatus(`暂停失败：${error.message}`, "danger");
      logLine("patrol_pause error", error.message);
    }
  });

  $("patrol-resume")?.addEventListener("click", async () => {
    try {
      await resumePatrol();
    } catch (error) {
      setPatrolStatus(`恢复失败：${error.message}`, "danger");
      logLine("patrol_resume error", error.message);
    }
  });

  $("patrol-cancel")?.addEventListener("click", async () => {
    try {
      await cancelPatrol();
    } catch (error) {
      setPatrolStatus(`取消失败：${error.message}`, "danger");
      logLine("patrol_cancel error", error.message);
    }
  });

  $("upper-motion-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const dryRun = form.elements.dry_run.checked;
    if (!dryRun && !confirmMotion("准备执行高级最小动作测试")) return;
    try {
      const data = await api("/api/upper_body/minimal_motion", {
        method: "POST",
        body: JSON.stringify({
          part: form.elements.part.value,
          delta_rad: clamp(form.elements.delta_rad.value, -0.20, 0.20),
          duration_sec: clamp(form.elements.duration_sec.value, 1, 6),
          dry_run: dryRun,
          confirm: form.elements.confirm.value,
        }),
      });
      logLine("upper_body_minimal_motion", data);
      setUpperResult(data.executed ? "高级最小动作已执行" : data.reason || (data.dry_run ? "dry-run 计划已生成" : "未执行"), data.executed ? "ok" : "warn");
    } catch (error) {
      logLine("upper_body_minimal_motion error", error.message);
      setUpperResult(error.message, "danger");
    }
  });

  $("finger-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    try { await sendFinger("bend"); } catch (error) { logLine("finger error", error.message); }
  });

  $("wrist-form")?.addEventListener("submit", async (event) => {
    event.preventDefault();
    try { await sendWrist("bend"); } catch (error) { logLine("wrist error", error.message); }
  });
}

function bindButtons() {
  $("refresh-all")?.addEventListener("click", refreshAll);
  $("refresh-upper")?.addEventListener("click", async () => {
    await refreshUpperStatus();
    await refreshUpperReadiness();
    await refreshCapabilities();
  });
  $("clear-log")?.addEventListener("click", () => { if (el.log) el.log.textContent = ""; });
  $("refresh-map")?.addEventListener("click", async () => { try { await refreshMap(); } catch (e) { logLine("refresh_map error", e.message); } });
  $("load-local-map")?.addEventListener("click", async () => { try { await loadLocalMap(); } catch (e) { logLine("load_local_map error", e.message); } });
  $("enable-teleop")?.addEventListener("click", async () => {
    try {
      const data = await api("/api/teleop/local", { method: "POST", body: JSON.stringify({ enabled: true }) });
      logLine("teleop_enable", data);
      await refreshState();
    } catch (e) { logLine("teleop_enable error", e.message); }
  });
  $("reset-sim")?.addEventListener("click", resetSim);

  document.querySelectorAll("[data-pulse]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const speed = readNumber("drive-speed", 0.5, 0.05, 1.0);
        await sendPulse(
          Number(button.getAttribute("x")) * speed,
          Number(button.getAttribute("y")) * speed,
          Number(button.getAttribute("z")) * speed,
          0.8,
          true,
          `${button.textContent.trim()} ${speed.toFixed(1)}`
        );
      } catch (error) {
        logLine("drive_button error", error.message);
      }
    });
  });

  document.querySelectorAll("[data-demo]").forEach((button) => {
    button.addEventListener("click", async () => {
      try { await runDemoSequence(button.dataset.demo); } catch (error) { logLine("demo error", error.message); }
    });
  });

  document.querySelectorAll("[data-teleop]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        const enabled = button.dataset.teleop === "true";
        const data = await api("/api/teleop/local", { method: "POST", body: JSON.stringify({ enabled }) });
        logLine("teleop", data);
        await refreshState();
      } catch (error) { logLine("teleop error", error.message); }
    });
  });

  document.querySelectorAll("[data-nav-cmd]").forEach((button) => {
    button.addEventListener("click", async () => {
      const command = button.dataset.navCmd;
      if (!window.confirm(`确认发送导航 ${command} 指令？`)) return;
      try {
        const data = await api("/api/navigation/cmd", {
          method: "POST",
          body: JSON.stringify({ command, task_id: state.lastTaskId }),
        });
        logLine(`navi_${command}`, data);
        await refreshState();
      } catch (error) { logLine("navi_cmd error", error.message); }
    });
  });

  document.querySelectorAll("[data-head-yaw]").forEach((button) => {
    button.addEventListener("click", async () => { try { await sendHeadYaw(Number(button.dataset.headYaw)); } catch (e) { logLine("head_yaw error", e.message); } });
  });
  document.querySelectorAll("[data-head-joint]").forEach((button) => {
    button.addEventListener("click", async () => { try { await sendHeadJoint(button.dataset.headJoint, Number(button.dataset.target)); } catch (e) { logLine("head_joint error", e.message); } });
  });
  $("send-head-yaw")?.addEventListener("click", async () => { try { await sendHeadYaw(readRange("head-yaw-target", "head-yaw-target-value")); } catch (e) { logLine("head_yaw error", e.message); } });
  $("send-head-pitch")?.addEventListener("click", async () => { try { await sendHeadJoint("neck_pitch", readRange("head-pitch-target", "head-pitch-target-value")); } catch (e) { logLine("head_pitch error", e.message); } });
  $("send-head-roll")?.addEventListener("click", async () => { try { await sendHeadJoint("neck_roll", readRange("head-roll-target", "head-roll-target-value")); } catch (e) { logLine("head_roll error", e.message); } });
  $("reset-upper-home")?.addEventListener("click", async () => { try { await resetUpperBodyHome(); } catch (e) { logLine("reset_home error", e.message); setUpperResult(e.message, "danger"); } });
  $("capture-upper-home")?.addEventListener("click", async () => { try { await captureUpperBodyHome(); } catch (e) { logLine("capture_home error", e.message); setUpperResult(e.message, "danger"); } });
  $("refresh-slam")?.addEventListener("click", async () => { try { await refreshSlamStatus(); } catch (e) { logLine("slam_status error", e.message); } });
  $("capture-slam-snapshot")?.addEventListener("click", async () => { try { await captureSlamSnapshot(); } catch (e) { logLine("slam_snapshot error", e.message); } });
  $("stationary-slam-form")?.addEventListener("submit", async (event) => { try { await runStationarySlamBuild(event); } catch (e) { logLine("stationary_slam error", e.message); if ($("stationary-slam-result")) $("stationary-slam-result").textContent = `最近建图：${e.message}`; } });
  $("refresh-vision")?.addEventListener("click", async () => { try { await refreshVisionQuick(); } catch (e) { logLine("vision_quick error", e.message); } });
  $("yolo-smoke-form")?.addEventListener("submit", async (event) => { try { await runYoloSmoke(event); } catch (e) { logLine("yolo_smoke error", e.message); if ($("vision-recommendation")) $("vision-recommendation").textContent = `最近结果：${e.message}`; } });

  document.querySelectorAll("[data-hand]").forEach((button) => {
    button.addEventListener("click", async () => { try { await sendHand(button.dataset.hand, button.dataset.pose); } catch (e) { logLine("hand error", e.message); } });
  });
  $("restore-finger")?.addEventListener("click", async () => { try { await sendFinger("restore"); } catch (e) { logLine("finger_restore error", e.message); } });

  document.querySelectorAll("[data-arm]").forEach((button) => {
    button.addEventListener("click", async () => { try { await sendArm(button.dataset.arm, button.dataset.armPose); } catch (e) { logLine("arm error", e.message); } });
  });
  document.querySelectorAll("[data-arm-joint]").forEach((button) => {
    button.addEventListener("click", async () => { try { await sendArmJointButton(button); } catch (e) { logLine("arm_joint_button error", e.message); } });
  });
  document.querySelectorAll("[data-wrist-control]").forEach((button) => {
    button.addEventListener("click", async () => { try { await sendWristControl(button); } catch (e) { logLine("wrist_control error", e.message); } });
  });
  $("restore-wrist")?.addEventListener("click", async () => { try { await sendWrist("restore"); } catch (e) { logLine("wrist_restore error", e.message); } });

  document.querySelectorAll("input[type='range']").forEach((input) => input.addEventListener("input", updateRangeLabels));

  el.bitmapMap?.addEventListener("click", (event) => {
    if (!el.bitmapMap.naturalWidth || !el.bitmapMap.naturalHeight) return;
    const rect = el.bitmapMap.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * el.bitmapMap.naturalWidth;
    const y = ((event.clientY - rect.top) / rect.height) * el.bitmapMap.naturalHeight;
    setFormCoords(x, y);
    previewPatrolWaypointFromFields();
    const metric = pixelToMetric(x, y);
    if (el.mapMeterMeta) el.mapMeterMeta.textContent += metricTextAtPixel(x, y);
    logLine("map_click", { x: Number(x.toFixed(2)), y: Number(y.toFixed(2)), metric });
  });
}

async function refreshAll() {
  setBootStatus("控制脚本已启动，正在读取机器人状态", "warn");
  if (el.sideHealth && el.sideHealth.textContent.includes("正在加载")) {
    el.sideHealth.textContent = "控制脚本已启动，正在读取机器人状态...";
  }
  const fastTasks = [
    safeRefresh("health warning", refreshHealth),
    safeRefresh("state warning", refreshState),
    safeRefresh("capabilities warning", refreshCapabilities),
    safeRefresh("network warning", refreshNetwork),
    safeRefresh("map warning", refreshMap),
    safeRefresh("upper home warning", refreshUpperHome),
    safeRefresh("slam warning", refreshSlamStatus),
    safeRefresh("vision warning", refreshVisionQuick),
  ];
  const results = await Promise.allSettled(fastTasks);
  if (!results.some((result) => result.status === "fulfilled" && result.value)) {
    setBootStatus("控制脚本已启动，状态刷新暂时失败", "warn");
    if (el.sideHealth) el.sideHealth.textContent = "页面按钮可用，但机器人状态暂时读取失败；可点“刷新全部状态”重试。";
  }
  renderSim();

  // Upper-body probes can take 10+ seconds on the robot. Run them after the
  // dashboard becomes interactive so slow ROS reads do not make the page feel frozen.
  window.setTimeout(() => safeRefresh("upper_status warning", refreshUpperStatus), 50);
  window.setTimeout(() => safeRefresh("upper_readiness warning", refreshUpperReadiness), 250);
}

function bootstrap() {
  document.documentElement.classList.add("app-ready");
  setBootStatus("控制脚本已启动，按钮可以使用", "ok");
  bindNavigation();
  bindForms();
  bindButtons();
  updateRangeLabels();
  renderSim();
  refreshAll();
  window.setInterval(() => {
    if (state.pollingState) return;
    state.pollingState = true;
    refreshState()
      .catch((error) => logLine("poll_state error", error.message))
      .finally(() => { state.pollingState = false; });
  }, 8000);
}

if (!window.__gingerAppBootstrapped) {
  window.__gingerAppBootstrapped = true;
  bootstrap();
}
