const $ = (id) => document.getElementById(id);
const fmt = (value, digits = 1) => Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : "--";
const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));

const appState = {
  latest: null,
  revision: -1,
  activeRobotId: localStorage.getItem("ginger-active-robot") || "robot_02",
  activeCamera: localStorage.getItem("ginger-active-robot") === "robot_01" ? "front" : "rgb",
  speed: 0.16,
  angular: 0.35,
  duration: 0.35,
  cameraSequence: 0,
  cameraSequenceAt: Date.now(),
  cameraFps: 0,
  streamCamera: "",
  cameraPumpGeneration: 0,
  cameraFrameUrl: "",
  visionEnabled: true,
  videoRecording: false,
  currentTaskId: "",
  commands: [],
  course: [],
  courseTracks: {},
  courseTrack: "industrial20",
  activeWeek: 1,
  completedWeeks: new Set(),
  recorder: null,
  recordingStarted: 0,
  recordChunks: [],
  recordTimer: null,
  roleSession: null,
  lastSnapshotErrorAt: 0,
  fleetItems: [],
};

function entry(name) { return appState.latest?.data?.[name] || {}; }
function fallbackData(name) { return entry(name).data || {}; }
function bridge() { return entry("bridge").data || {}; }
function scan() {
  const live = bridge().scan || {};
  if (live.ok) return live;
  const fallback = fallbackData("safety");
  return { ...fallback, ok: Boolean(fallback.nearest_m != null), points: fallback.points || [] };
}
function lidarDiagnostics() { return entry("lidar_diagnostics").data || {}; }
function schoolIntegration() { return entry("school_integration").data || {}; }
function joints() {
  const live = bridge().joints || {};
  if (live.values && Object.keys(live.values).length) return live;
  return { values: fallbackData("upper_body").joints || {}, age_s: entry("upper_body").age_s, count: Object.keys(fallbackData("upper_body").joints || {}).length };
}
function runtime() {
  return appState.latest?.runtime_by_robot?.[appState.activeRobotId]
    || (appState.latest?.robot_id === appState.activeRobotId ? appState.latest.runtime : null)
    || { robot_id: appState.activeRobotId, armed: false, remaining_s: 0 };
}

function setChip(element, text, state = "") {
  if (!element) return;
  element.textContent = text;
  element.className = `${element.className.split(" ")[0]} ${state}`.trim();
}

function setResult(id, text, state = "") {
  const element = $(id);
  if (!element) return;
  element.textContent = text;
  element.className = `action-result ${state}`.trim();
}

function toast(message, state = "ok") {
  const node = document.createElement("div");
  node.className = `toast ${state === "ok" ? "" : state}`.trim();
  node.innerHTML = `<i data-lucide="${state === "bad" ? "circle-x" : state === "warn" ? "triangle-alert" : "circle-check"}"></i><span>${escapeHtml(message)}</span>`;
  $("toastStack").appendChild(node);
  lucide.createIcons({ nodes: [node] });
  setTimeout(() => node.remove(), 5000);
}

async function fetchJson(path, options = {}, timeoutMs = 15000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const sessionToken = appState.roleSession?.token || localStorage.getItem("ginger-role-token") || "";
    const robotScoped = ["/robot-api/", "/api/runtime/", "/api/ai/", "/api/conversation/", "/api/tasks/", "/api/tasks"]
      .some((prefix) => path.startsWith(prefix));
    const robotHeader = robotScoped ? { "X-Ginger-Robot-Id": appState.activeRobotId } : {};
    const response = await fetch(path, {
      ...options,
      cache: "no-store",
      headers: { "Content-Type": "application/json", ...(sessionToken ? { "X-Ginger-Session": sessionToken } : {}), ...robotHeader, ...(options.headers || {}) },
      signal: controller.signal,
    });
    const payload = await response.json();
    if (!response.ok || payload.ok === false) {
      const error = new Error(payload.error || payload.message || `HTTP ${response.status}`);
      error.payload = payload;
      error.status = response.status;
      throw error;
    }
    return payload;
  } catch (error) {
    if (error.name === "AbortError") throw new Error("请求超时");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function renderRoleSession() {
  const session = appState.roleSession;
  const label = $("roleSessionLabel");
  if (label) label.textContent = session ? `${session.display_name} · ${session.role}` : "访客";
  const button = $("openRoleLogin");
  if (button) button.classList.toggle("active", Boolean(session));
}

async function loadRoleSession() {
  const token = localStorage.getItem("ginger-role-token") || "";
  try {
    const response = await fetchJson("/api/auth/session", { headers: token ? { "X-Ginger-Session": token } : {} });
    appState.roleSession = response.session?.role && response.session.role !== "guest" ? response.session : null;
  } catch { appState.roleSession = null; }
  renderRoleSession();
}

async function loginRole(role) {
  const form = $("roleLoginForm");
  const displayName = String(new FormData(form).get("display_name") || "").trim();
  if (!displayName) { $("roleLoginError").textContent = "请填写显示名称"; return; }
  try {
    const result = await fetchJson("/api/auth/login", { method: "POST", body: JSON.stringify({ role, display_name: displayName }) });
    appState.roleSession = result.session;
    localStorage.setItem("ginger-role-token", result.session.token);
    renderRoleSession();
    $("roleLoginDialog").close();
    toast(`已进入${role === "teacher" ? "教师" : role === "student" ? "学生" : "开发者"}端`, "ok");
  } catch (error) { $("roleLoginError").textContent = error.message; }
}

async function logoutRole() {
  try { await fetchJson("/api/auth/logout", { method: "POST", body: "{}" }); } catch {}
  localStorage.removeItem("ginger-role-token");
  appState.roleSession = null;
  renderRoleSession();
  $("roleLoginDialog").close();
}

function taskStateClass(state) {
  if (["succeeded", "ready"].includes(state)) return "good";
  if (["failed", "rejected", "cancelled"].includes(state)) return "bad";
  if (["awaiting_confirmation", "executing", "clarification_required"].includes(state)) return "warn";
  return "";
}

function syncTask(task) {
  if (!task) return;
  appState.currentTaskId = task.task_id || "";
  setChip($("taskState"), String(task.state || "UNKNOWN").toUpperCase(), taskStateClass(task.state));
  const pending = task.state === "awaiting_confirmation";
  $("confirmTask").hidden = !pending;
  $("cancelTask").hidden = !pending;
}

function renderCommandOptions(items) {
  appState.commands = items;
  $("commandPreset").innerHTML = '<option value="">选择基础命令</option>' + items.map((item, index) => {
    const example = item.zh_examples?.[0] || item.yue_examples?.[0] || item.en_examples?.[0] || item.command_id;
    return `<option value="${index}">${String(index + 1).padStart(2, "0")} · ${escapeHtml(example)} · ${escapeHtml(item.command_id)}</option>`;
  }).join("");
}

async function loadCommands() {
  try {
    const result = await fetchJson("/api/commands");
    renderCommandOptions(result.items || []);
  } catch (error) {
    toast(`命令库加载失败：${error.message}`, "bad");
  }
}

function renderRuntime() {
  const state = runtime();
  const badge = $("runtimeBadge");
  badge.className = `runtime-badge ${state.armed ? "armed" : "locked"}`;
  badge.innerHTML = `<i data-lucide="${state.armed ? "unlock" : "lock"}"></i><span>${state.armed ? `已解锁 ${Math.ceil(state.remaining_s)}s` : "控制锁定"}</span>`;
  $("openArmDialog").title = state.armed ? "立即锁定控制" : "解锁控制";
  lucide.createIcons({ nodes: [badge] });
}

function renderSummary() {
  const link = entry("link");
  const bridgeEntry = entry("bridge");
  const currentScan = scan();
  const currentJoints = joints();
  const services = entry("dgx_services").items || [];
  $("linkLatency").textContent = link.latency_ms != null ? `${fmt(link.latency_ms, 1)} ms` : "--";
  $("activeLink").textContent = link.active_base_url ? link.active_base_url.replace(/^https?:\/\//, "") : "未连接";
  $("bridgeRate").textContent = bridgeEntry.ok ? `${fmt(bridgeEntry.poll_hz || 20, 1)} Hz` : "离线";
  $("bridgeAge").textContent = bridgeEntry.age_s != null ? `缓存 ${fmt(bridgeEntry.age_s, 2)}s` : "等待数据";
  $("nearestObstacle").textContent = currentScan.nearest_m != null ? `${fmt(currentScan.nearest_m, 3)} m` : "--";
  $("jointCount").textContent = currentJoints.count != null ? `${currentJoints.count} 轴` : "--";
  $("jointAge").textContent = currentJoints.age_s != null ? `回读 ${fmt(currentJoints.age_s, 2)}s` : "等待数据";
  const online = services.filter((item) => item.online).length;
  $("serviceCount").textContent = services.length ? `${online}/${services.length}` : "--";
  const connection = $("connectionState");
  connection.className = `connection ${link.ok ? "online" : "offline"}`;
  connection.querySelector("span").textContent = link.ok ? "机器人在线" : "机器人离线";
  renderRuntime();
  renderEdgeRuntime();
}

function renderEdgeRuntime() {
  const active = appState.fleetItems.find((item) => item.robot_id === appState.activeRobotId) || {};
  const health = entry("dgx_services").items || [];
  const voice = health.find((item) => /voice|whisper|sensevoice|command/i.test(String(item.name || item.service || "")));
  const lidar = lidarDiagnostics();
  const voiceNode = $("edgeVoiceState");
  const slamNode = $("edgeSlamState");
  const edgeLabel = $("edgeRuntimeLabel");
  if (edgeLabel) {
    const ip = active.wired_ip || active.hardware_ip || active.edge_robot_ip || "--";
    const edgeIp = active.edge_management_ip || active.wired_ip || "DGX local";
    edgeLabel.textContent = `${active.name || appState.activeRobotId} · hardware ${ip} · edge ${edgeIp} · MAC ${active.neighbor_mac || "待读取"}`;
  }
  if (voiceNode) {
    const ok = voice?.online === true;
    voiceNode.textContent = ok ? "语音服务在线" : "语音服务待现场验证";
    voiceNode.className = ok ? "edge-ok" : "edge-warn";
  }
  if (slamNode) {
    const ok = ["hardware_candidate", "hardware_verified"].includes(lidar.source_kind) && Number(lidar.points_count || 0) > 0;
    slamNode.textContent = ok ? `2D LiDAR 实时 · ${lidar.points_count} 点` : "2D LiDAR/ROS 待现场验证";
    slamNode.className = ok ? "edge-ok" : "edge-warn";
  }
}

function safetyClass(clear, available = true) { return !available ? "warn" : clear ? "good" : "bad"; }

function renderSafety() {
  const value = scan();
  const stop = Number(value.obstacle_stop_m || 0.6);
  const nearest = Number(value.nearest_m);
  const available = value.ok && Number.isFinite(nearest);
  const allClear = available && nearest >= stop && ["forward", "backward", "left", "right", "rotate"].every((key) => value[`clear_for_${key}`] !== false);
  const summary = !available ? "安全门离线" : allClear ? "全向可通行" : nearest < stop ? "近障阻断" : "部分方向阻断";
  $("safetySummary").textContent = summary;
  setChip($("driveSafety"), summary, safetyClass(allClear, available));
  const sectors = value.sectors || {};
  const rows = [
    ["front_min_m", "前方"], ["front_left_min_m", "左前"], ["front_right_min_m", "右前"],
    ["left_min_m", "左侧"], ["right_min_m", "右侧"], ["rear_min_m", "后方"],
  ];
  $("sectorGrid").innerHTML = rows.map(([key, label]) => {
    const rawDistance = sectors[key];
    const distance = Number(rawDistance);
    const valid = rawDistance !== null && rawDistance !== undefined && rawDistance !== "" && Number.isFinite(distance);
    const state = !valid ? "" : distance < stop ? "blocked" : distance < stop * 1.5 ? "caution" : "";
    return `<div class="${state}"><span>${label}</span><strong>${valid ? `${fmt(distance, 2)}m` : "--"}</strong></div>`;
  }).join("");
  const gates = [["forward","前进"],["backward","后退"],["left","左移"],["right","右移"],["rotate","旋转"]];
  $("directionGates").innerHTML = gates.map(([key, label]) => {
    const clear = Boolean(value[`clear_for_${key}`]);
    return `<div class="${clear ? "clear" : ""}"><span>${label}</span><strong>${clear ? "允许" : "阻断"}</strong></div>`;
  }).join("");
  const lidar = lidarDiagnostics();
  const sourceLabel = lidar.source_kind ? ` · ${lidar.source_kind}` : "";
  $("lidarStatus").textContent = available ? `实时扫描 ${fmt(value.age_s, 2)}s${sourceLabel}` : `${lidar.source_kind || "offline"} · ${lidar.reason || "等待扫描"}`;
  $("lidarPoints").textContent = `${value.points_count || value.valid_count || 0} 点`;
  const pointMeta = $("pointcloudMeta");
  if (pointMeta) {
    const transport = lidar.transport || {};
    pointMeta.textContent = available
      ? `${value.source_topic || "/scan"} · ${value.frame_id || "frame?"} · ${value.points_count || value.valid_count || 0} 个有效点 · ${value.points_xy?.length || 0} 个坐标点`
      : `${transport.state || "endpoint_offline"} · ${transport.wired_interface || "wired?"} carrier=${transport.carrier ?? "?"} · 安全输入不可用`;
  }
  $("jointFreshness").textContent = joints().age_s != null ? `回读 ${fmt(joints().age_s, 2)}s` : "回读离线";
  $("jointFreshness").className = `safety-pill ${joints().age_s < 0.8 ? "good" : "bad"}`;
  drawLidar("lidarCanvas", value);
  drawLidar("driveLidarCanvas", value);
}

function drawLidar(id, value) {
  const canvas = $(id);
  if (!canvas) return;
  const context = canvas.getContext("2d");
  const width = canvas.width;
  const height = canvas.height;
  const cx = width / 2;
  const cy = height / 2;
  const radius = Math.min(width, height) * 0.43;
  const maxRange = Math.min(8, Math.max(3, Number(value.range_max || 5)));
  context.clearRect(0, 0, width, height);
  context.fillStyle = "#fbfcfc";
  context.fillRect(0, 0, width, height);
  context.strokeStyle = "#dbe2df";
  context.lineWidth = 1;
  [0.25, 0.5, 0.75, 1].forEach((scale) => {
    context.beginPath(); context.arc(cx, cy, radius * scale, 0, Math.PI * 2); context.stroke();
  });
  context.beginPath(); context.moveTo(cx, cy - radius); context.lineTo(cx, cy + radius); context.moveTo(cx - radius, cy); context.lineTo(cx + radius, cy); context.stroke();
  context.fillStyle = "#8b9692";
  context.font = "11px Segoe UI";
  context.fillText(`${fmt(maxRange, 0)}m`, cx + 4, cy - radius + 13);
  const stop = Number(value.obstacle_stop_m || 0.6);
  for (const point of value.points || []) {
    const angle = Number(point[0]);
    const distance = Number(point[1]);
    if (!Number.isFinite(angle) || !Number.isFinite(distance) || distance > maxRange) continue;
    const r = Math.max(2, distance / maxRange * radius);
    const x = cx - Math.sin(angle) * r;
    const y = cy - Math.cos(angle) * r;
    context.fillStyle = distance < stop ? "#b32632" : distance < stop * 1.5 ? "#c46a0a" : "#2868a9";
    context.fillRect(x - 1.5, y - 1.5, 3, 3);
  }
  context.fillStyle = "#17201d";
  context.fillRect(cx - 12, cy - 17, 24, 34);
  context.fillStyle = "#55c6a5";
  context.beginPath(); context.moveTo(cx, cy - 22); context.lineTo(cx - 6, cy - 13); context.lineTo(cx + 6, cy - 13); context.closePath(); context.fill();
}

function renderCamera() {
  const cameras = entry("cameras").items || {};
  let current = cameras[appState.activeCamera] || {};
  if (!current.ok && !current.has_cached_frame) {
    const fallback = Object.values(cameras).find((item) => item.ok || item.has_cached_frame);
    if (fallback) { appState.activeCamera = fallback.id; current = fallback; }
  }
  document.querySelectorAll("[data-camera]").forEach((button) => {
    const item = cameras[button.dataset.camera] || {};
    button.classList.toggle("active", button.dataset.camera === appState.activeCamera);
    button.classList.toggle("unavailable", !item.ok && !item.has_cached_frame);
  });
  const ready = Boolean(current.ok || current.has_cached_frame);
  const live = Boolean(current.ok && !current.stale);
  if (!live) appState.cameraFps = 0;
  $("cameraEmpty").style.display = ready ? "none" : "flex";
  $("cameraName").textContent = current.label || appState.activeCamera;
  const resolution = current.width && current.height ? `${current.width}x${current.height} · ` : "";
  const transport = current.transport === "wifi" ? "Wi-Fi" : current.transport === "wired" ? "RJ45" : "";
  $("cameraBytes").textContent = current.bytes
    ? `${resolution}${Math.round(current.bytes / 1024)} KB · ${fmt(current.latency_ms, 0)} ms${transport ? ` · ${transport}` : ""}`
    : "--";
  $("cameraStatus").textContent = live
    ? `实时帧 #${current.sequence || 0}`
    : ready ? `${current.stale ? "缓存已过期" : "缓存等待"} ${fmt(current.unchanged_for_s, 1)}s` : "等待相机";
  if (ready && appState.streamCamera !== appState.activeCamera) {
    appState.streamCamera = appState.activeCamera;
    startCameraPump(appState.activeCamera);
  }
  $("cameraFps").textContent = `${fmt(appState.cameraFps, 1)} FPS`;
  renderVision();
}

function startCameraPump(cameraId) {
  const generation = ++appState.cameraPumpGeneration;
  let frames = 0;
  let measuredAt = Date.now();
  const pump = async () => {
    if (generation !== appState.cameraPumpGeneration) return;
    const started = performance.now();
    let frameChanged = false;
    try {
      const response = await fetch(`/api/fleet/${appState.activeRobotId}/camera/${cameraId}.jpg?t=${Date.now()}`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const responseSequence = Number(response.headers.get("X-Frame-Sequence") || 0);
      if (!(responseSequence > 0 && responseSequence <= appState.cameraSequence)) {
        const blob = await response.blob();
        if (generation !== appState.cameraPumpGeneration) return;
        const url = URL.createObjectURL(blob);
        const image = $("cameraFrame");
        const previous = appState.cameraFrameUrl;
        image.onload = () => {
          image.classList.add("ready");
          if (previous) URL.revokeObjectURL(previous);
        };
        image.src = url;
        appState.cameraFrameUrl = url;
        appState.cameraSequence = responseSequence || appState.cameraSequence + 1;
        frameChanged = true;
        frames += 1;
        const now = Date.now();
        if (now - measuredAt >= 1000) {
          appState.cameraFps = frames * 1000 / (now - measuredAt);
          frames = 0;
          measuredAt = now;
        }
      }
    } catch {
      $("cameraFrame").classList.remove("ready");
    }
    if (generation === appState.cameraPumpGeneration) {
      setTimeout(pump, Math.max(0, (frameChanged ? 80 : 400) - (performance.now() - started)));
    }
  };
  pump();
}

function renderVision() {
  const result = entry("vision").items?.[appState.activeCamera] || {};
  const camera = entry("cameras").items?.[appState.activeCamera] || {};
  const detections = appState.visionEnabled && result.ok ? (result.detections || []) : [];
  const settings = entry("vision").settings || {};
  if (settings.confidence != null && document.activeElement !== $("visionConfidence")) {
    $("visionConfidence").value = Number(settings.confidence).toFixed(2);
  }
  $("visionLatency").textContent = result.ok
    ? `${camera.stale ? "缓存识别" : `${fmt(result.inference_ms, 1)} ms`} · #${result.camera_sequence || 0} · ${detections.length} 目标`
    : "-- ms";
  $("detectionList").innerHTML = detections.length
    ? detections.map((item) => `<span><strong>${escapeHtml(item.label_zh || item.label)}</strong>${Math.round(Number(item.confidence) * 100)}%</span>`).join("")
    : `<span>${result.error ? "识别服务离线" : appState.visionEnabled ? "当前帧未检出目标" : "YOLO 已暂停"}</span>`;
  drawDetections(result, detections);
}

function drawDetections(result, detections) {
  const canvas = $("detectionCanvas");
  const stage = canvas.parentElement;
  const dpr = window.devicePixelRatio || 1;
  const displayWidth = stage.clientWidth;
  const displayHeight = stage.clientHeight;
  if (canvas.width !== Math.round(displayWidth * dpr) || canvas.height !== Math.round(displayHeight * dpr)) {
    canvas.width = Math.round(displayWidth * dpr);
    canvas.height = Math.round(displayHeight * dpr);
  }
  const context = canvas.getContext("2d");
  context.clearRect(0, 0, canvas.width, canvas.height);
  const sourceWidth = Number(result.width || 0);
  const sourceHeight = Number(result.height || 0);
  if (!sourceWidth || !sourceHeight || !detections.length) return;
  const scale = Math.min(displayWidth / sourceWidth, displayHeight / sourceHeight);
  const offsetX = (displayWidth - sourceWidth * scale) / 2;
  const offsetY = (displayHeight - sourceHeight * scale) / 2;
  context.scale(dpr, dpr);
  context.font = "600 12px Segoe UI";
  context.lineWidth = 2;
  detections.forEach((item) => {
    const [x1, y1, x2, y2] = item.box || [];
    if (![x1, y1, x2, y2].every((value) => Number.isFinite(Number(value)))) return;
    const x = offsetX + Number(x1) * scale;
    const y = offsetY + Number(y1) * scale;
    const width = (Number(x2) - Number(x1)) * scale;
    const height = (Number(y2) - Number(y1)) * scale;
    const label = `${item.label_zh || item.label} ${Math.round(Number(item.confidence) * 100)}%`;
    const textWidth = context.measureText(label).width + 10;
    context.strokeStyle = "#55e0b5";
    context.fillStyle = "rgba(10, 28, 22, .84)";
    context.strokeRect(x, y, width, height);
    context.fillRect(x, Math.max(0, y - 22), textWidth, 22);
    context.fillStyle = "#f4fffb";
    context.fillText(label, x + 5, Math.max(15, y - 7));
  });
  context.setTransform(1, 0, 0, 1, 0, 0);
}

function jointValue(raw, key) {
  if (typeof raw === "number") return key === "position" ? raw : null;
  const value = raw?.[key];
  return Number.isFinite(Number(value)) ? Number(value) : null;
}

function renderJoints() {
  const values = joints().values || {};
  const filter = $("jointFilter").value.trim().toLowerCase();
  const rows = Object.entries(values).filter(([name]) => !filter || name.toLowerCase().includes(filter)).sort(([a], [b]) => a.localeCompare(b));
  if (!rows.length) {
    $("jointRows").innerHTML = '<tr><td colspan="6" class="table-empty">没有匹配的关节回读</td></tr>';
    return;
  }
  $("jointRows").innerHTML = rows.map(([name, raw]) => {
    const position = jointValue(raw, "position");
    const velocity = jointValue(raw, "velocity");
    const effort = jointValue(raw, "effort");
    const degrees = position == null ? null : position * 180 / Math.PI;
    const percent = position == null ? 50 : Math.max(0, Math.min(100, 50 + position / Math.PI * 50));
    return `<tr><td>${escapeHtml(name)}</td><td>${position == null ? "--" : fmt(position, 5)}</td><td>${degrees == null ? "--" : `${fmt(degrees, 2)}°`}</td><td>${velocity == null ? "--" : fmt(velocity, 4)}</td><td>${effort == null ? "--" : fmt(effort, 3)}</td><td><div class="joint-bar"><i style="width:${percent}%"></i></div></td></tr>`;
  }).join("");
}

function renderServices() {
  const services = entry("dgx_services").items || [];
  $("serviceList").innerHTML = services.map((item) => `<div class="service-item"><i class="${item.online ? "online" : ""}"></i><div><strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.role)}</span></div><em>${item.online ? `${fmt(item.latency_ms, 1)} ms` : "OFFLINE"}</em></div>`).join("") || '<div class="table-empty">等待服务状态</div>';
  const command = services.find((item) => item.name.includes("命令"));
  setChip($("modelStatus"), command?.online ? "语音命令在线" : "语音模型待验收", command?.online ? "good" : "warn");
  loadEdgeModelManifest();
}

let edgeManifestLoaded = false;
async function loadEdgeModelManifest() {
  if (edgeManifestLoaded) return;
  try {
    const result = await fetchJson("/api/edge/models", {}, 5000);
    const edge = result.edge_budget || {};
    const voice = result.voice || {};
    const vlm = result.vlm || {};
    const node = $("modelManifestSummary");
    if (node) node.textContent = `Jetson ${result.jetson_ip || "--"} · ${edge.memory_profile || "8GB profile"} · ASR ${voice.quantization || "--"} ${voice.estimated_weights_mb || "--"}MB · VLM ${vlm.status || "candidate"}`;
    edgeManifestLoaded = true;
  } catch (error) {
    const node = $("modelManifestSummary");
    if (node) node.textContent = `Jetson 模型清单待现场 SSH 验收：${error.message}`;
  }
}

function renderMap() {
  const value = bridge().map || {};
  const odom = bridge().odom || {};
  if (value.ok) {
    $("mapMeta").textContent = `${value.width || "--"}×${value.height || "--"} · ${fmt(value.resolution, 3)} m/格 · 已知 ${value.known_cells || 0}`;
    setChip($("mapStatus"), `地图 ${fmt(value.age_s, 2)}s`, value.age_s < 2 ? "good" : "warn");
  } else {
    const fallback = fallbackData("map");
    $("mapMeta").textContent = fallback.offline ? "地图离线" : "等待 /occ_map";
    setChip($("mapStatus"), "地图未连接", "bad");
  }
  if (odom.ok) $("mapStatus").textContent += ` · x ${fmt(odom.x, 2)} y ${fmt(odom.y, 2)}`;
  const slam = fallbackData("slam");
  const topics = slam.matched_topics || [];
  const nodes = slam.matched_nodes || [];
  const has2d = Boolean(scan().ok || topics.includes("/scan"));
  const hasDepth = topics.includes("/depth/scan") || Boolean(entry("cameras").items?.depth?.ok);
  const hasImu = nodes.some((value) => /imu/i.test(value)) || JSON.stringify(fallbackData("state")).includes("imu");
  const hasRtk = topics.some((value) => /rtk|gnss|gps|fix/i.test(value));
  const hasLidar3d = topics.some((value) => /livox|velodyne|ouster|lidar.*points/i.test(value));
  const lidar = lidarDiagnostics();
  const lidarTrusted = Boolean(lidar.navigation_allowed || ["hardware_candidate", "hardware_verified"].includes(lidar.source_kind));
  const rows = [["2D LiDAR", has2d && lidarTrusted], ["深度相机", hasDepth], ["IMU", hasImu], ["RTK", hasRtk], ["FAST-LIVO2", hasLidar3d && hasImu]];
  $("fusionStatus").innerHTML = rows.map(([label, ok]) => `<div class="${ok ? "ready" : "blocked"}"><span>${label}</span><strong>${ok ? "就绪" : "缺少输入"}</strong></div>`).join("");
}

function renderRolePlatform() {
  const lidar = lidarDiagnostics();
  const sourceKind = lidar.source_kind || "unknown";
  const sourceState = lidar.navigation_allowed ? "good" : ["simulated", "rosbag", "offline", "stale"].includes(sourceKind) ? "bad" : "warn";
  setChip($("lidarSourceKind"), sourceKind, sourceState);
  if ($("lidarTruthSubtitle")) {
    $("lidarTruthSubtitle").textContent = lidar.reason || "等待 DGX /api/lidar/diagnostics";
  }
  if ($("lidarTruthSummary")) {
    const scanInfo = lidar.scan || {};
    const transport = lidar.transport || {};
    $("lidarTruthSummary").innerHTML = [
      ["型号提示", lidar.model_hint || "RPLIDAR A2-family"],
      ["链路状态", transport.state || "unknown"],
      ["DGX 有线载波", transport.carrier == null ? "unknown" : `${transport.wired_interface || "wired"}: ${transport.carrier}`],
      ["安全数据可信", ["hardware_candidate", "hardware_verified"].includes(sourceKind) ? "可用于安全监测" : "不可用于动作放行"],
      ["扫描点数", scanInfo.points_count ?? "--"],
      ["frame_id", scanInfo.frame_id || "--"],
      ["最近障碍", scanInfo.nearest_m != null ? `${fmt(scanInfo.nearest_m, 3)} m` : "--"],
      ["来源地址", scanInfo.source_url || "--"],
    ].map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
  }
  if ($("lidarCheckList")) {
    $("lidarCheckList").innerHTML = (lidar.checks || []).map((item) => (
      `<div class="${item.ok ? "ok" : "fail"}"><i data-lucide="${item.ok ? "circle-check" : "triangle-alert"}"></i><span>${escapeHtml(item.name)}</span><strong>${escapeHtml(item.detail)}</strong></div>`
    )).join("") || `<div class="fail"><i data-lucide="triangle-alert"></i><span>diagnostics</span><strong>waiting</strong></div>`;
  }
  if ($("lidarProbeCommands")) {
    $("lidarProbeCommands").textContent = (lidar.ginger_probe_commands || []).join("\n") || "lsusb\nrostopic hz /scan";
  }

  const school = schoolIntegration();
  setChip($("schoolAdapterState"), school.ok ? "adapter ready" : "待学校接口", school.ok ? "good" : "warn");
  if ($("schoolIntegrationSummary")) {
    $("schoolIntegrationSummary").innerHTML = [
      ["接入模式", school.mode || "adapter_pending"],
      ["适配器地址", school.adapter_url || "待学校提供"],
      ["客户端策略", school.client_policy || "Windows 客户端不直连数据库"],
      ["推荐链路", school.recommended_flow || "Qt App -> DGX API -> School Adapter -> School Server"],
    ].map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
  }
  if ($("schoolEndpointList")) {
    $("schoolEndpointList").innerHTML = (school.required_endpoints || []).map((item) => (
      `<div class="ok"><i data-lucide="plug"></i><span>接口</span><strong>${escapeHtml(item)}</strong></div>`
    )).join("");
  }
  lucide.createIcons();
}

function render(snapshot) {
  appState.latest = snapshot;
  renderSummary();
  renderSafety();
  renderCamera();
  renderJoints();
  renderServices();
  renderMap();
  renderRolePlatform();
}

function receive(snapshot) {
  if (!snapshot || snapshot.revision === appState.revision) return;
  appState.revision = snapshot.revision;
  render(snapshot);
}

function connectEvents() {
  // Fleet snapshots are polled per selected robot. The legacy SSE stream is robot_01-only.
}

async function fallbackSnapshot() {
  try {
    receive(await fetchJson(`/api/fleet/${appState.activeRobotId}/snapshot`, {}, 3000));
  } catch (error) {
    if (Date.now() - appState.lastSnapshotErrorAt > 15000) {
      appState.lastSnapshotErrorAt = Date.now();
      toast(`${appState.activeRobotId} 状态读取失败：${error.message}`, "bad");
    }
  }
}

async function robotAction(path, body, resultId, label) {
  setResult(resultId, `${label}：发送中`, "warn");
  try {
    const response = await fetchJson(`/robot-api${path.slice(4)}`, { method: "POST", body: JSON.stringify(body) }, 60000);
    const trace = response.data?._dgx;
    const suffix = trace ? ` · ${fmt(trace.latency_ms, 0)} ms · 单次转发` : "";
    setResult(resultId, `${label}：完成${suffix}`, "ok");
    toast(`${label}完成`);
    return response;
  } catch (error) {
    setResult(resultId, `${label}：${error.message}`, "bad");
    toast(`${label}：${error.message}`, "bad");
    throw error;
  }
}

async function emergencyStop(source = "网页急停") {
  for (const id of ["quickResult", "driveResult", "upperResult"]) setResult(id, `${source}：发送中`, "warn");
  try {
    await fetchJson("/robot-api/safety/estop", { method: "POST", body: "{}" }, 60000);
    for (const id of ["quickResult", "driveResult", "upperResult"]) setResult(id, `${source}：已执行`, "ok");
    toast("急停命令已发送");
  } catch (error) {
    for (const id of ["quickResult", "driveResult"]) setResult(id, `${source}：${error.message}`, "bad");
    toast(`急停失败：${error.message}`, "bad");
  }
}

function motionPayload(kind) {
  const payload = { linear_x: 0, linear_y: 0, angular_z: 0, duration_sec: appState.duration, auto_enable: true };
  if (kind === "forward") payload.linear_x = appState.speed;
  if (kind === "backward") payload.linear_x = -appState.speed;
  if (kind === "left") payload.linear_y = appState.speed;
  if (kind === "right") payload.linear_y = -appState.speed;
  if (kind === "rotate-left") payload.angular_z = appState.angular;
  if (kind === "rotate-right") payload.angular_z = -appState.angular;
  return payload;
}

async function sendMotion(kind) {
  const names = { forward: "前进", backward: "后退", left: "左移", right: "右移", "rotate-left": "左转", "rotate-right": "右转" };
  await robotAction("/api/manual/pulse", motionPayload(kind), "driveResult", names[kind]);
  setResult("quickResult", `${names[kind]}：完成`, "ok");
}

function syncGear(value) {
  appState.speed = Number(value);
  $("speedSlider").value = String(appState.speed);
  $("speedOutput").textContent = `${fmt(appState.speed, 2)} m/s`;
  $("driveMode").textContent = `${appState.speed <= .1 ? "低速挡" : appState.speed >= .25 ? "快速挡" : "标准挡"} · ${fmt(appState.speed, 2)} m/s`;
  document.querySelectorAll("[data-gear]").forEach((button) => button.classList.toggle("active", Number(button.dataset.gear) === appState.speed));
}

async function sendUpper(path, body, label) { return robotAction(path, body, "upperResult", label); }

async function sendAi(text, source = "text") {
  const trimmed = text.trim();
  if (!trimmed) return toast("请输入命令", "warn");
  $("commandResult").textContent = "命令解析中...";
  try {
    const result = await fetchJson("/api/ai/text", { method: "POST", body: JSON.stringify({ text: trimmed, execute: $("executeToggle").checked, source }) }, 60000);
    $("commandResult").textContent = JSON.stringify(result, null, 2);
    syncTask(result.task);
    toast(result.accepted ? `${result.plan?.label || "命令"}已解析` : "命令被模型门控拒绝", result.accepted ? "ok" : "warn");
    return result;
  } catch (error) {
    const payload = error.payload || {};
    if (payload.task) syncTask(payload.task);
    $("commandResult").textContent = JSON.stringify(payload.ok === false ? payload : { error: error.message }, null, 2);
    toast(`任务未执行：${error.message}`, payload.task?.state === "rejected" ? "warn" : "bad");
    throw error;
  }
}

async function confirmCurrentTask() {
  if (!appState.currentTaskId) return toast("没有等待确认的任务", "warn");
  try {
    const result = await fetchJson(`/api/tasks/${appState.currentTaskId}/confirm`, {
      method: "POST",
      body: JSON.stringify({ confirmation: "确认执行任务" }),
    }, 60000);
    syncTask(result.task);
    $("commandResult").textContent = JSON.stringify(result, null, 2);
    toast(result.task?.state === "succeeded" ? "任务执行完成" : `任务状态：${result.task?.state || "未知"}`);
  } catch (error) {
    if (error.payload?.task) syncTask(error.payload.task);
    toast(`任务确认失败：${error.message}`, "bad");
  }
}

async function cancelCurrentTask() {
  if (!appState.currentTaskId) return toast("没有可取消的任务", "warn");
  try {
    const result = await fetchJson(`/api/tasks/${appState.currentTaskId}/cancel`, { method: "POST", body: "{}" }, 30000);
    syncTask(result.task);
    $("commandResult").textContent = JSON.stringify(result, null, 2);
    toast("任务已取消", "warn");
  } catch (error) {
    if (error.payload?.task) syncTask(error.payload.task);
    toast(`取消失败：${error.message}`, "bad");
  }
}

async function uploadVoice(file) {
  $("voiceResult").textContent = "上传并转写中...";
  const form = new FormData();
  form.append("audio", file, file.name || "recording.webm");
  try {
    const response = await fetch("/api/ai/voice", { method: "POST", headers: { "X-Ginger-Execute": String($("executeToggle").checked), "X-Ginger-Robot-Id": appState.activeRobotId }, body: form });
    const result = await response.json();
    if (!response.ok || result.ok === false) throw new Error(result.error || `HTTP ${response.status}`);
    $("voiceResult").textContent = JSON.stringify(result, null, 2);
    $("commandText").value = result.transcription?.text || result.text || "";
    syncTask(result.task);
    toast(`语音识别：${result.transcription?.text || result.text}`);
  } catch (error) {
    $("voiceResult").textContent = `错误：${error.message}`;
    toast(`语音处理失败：${error.message}`, "bad");
  }
}

async function toggleRecording() {
  if (appState.recorder?.state === "recording") {
    appState.recorder.stop();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) return toast("当前浏览器不允许网页录音，请选择音频文件", "warn");
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const recorder = new MediaRecorder(stream);
    appState.recorder = recorder;
    appState.recordChunks = [];
    recorder.ondataavailable = (event) => { if (event.data.size) appState.recordChunks.push(event.data); };
    recorder.onstop = () => {
      clearInterval(appState.recordTimer);
      $("recordButton").classList.remove("recording");
      $("recordState").textContent = "处理中";
      stream.getTracks().forEach((track) => track.stop());
      const blob = new Blob(appState.recordChunks, { type: recorder.mimeType || "audio/webm" });
      uploadVoice(new File([blob], "recording.webm", { type: blob.type }));
    };
    recorder.start(250);
    appState.recordingStarted = Date.now();
    $("recordButton").classList.add("recording");
    $("recordState").textContent = "正在录音";
    appState.recordTimer = setInterval(() => {
      const seconds = Math.floor((Date.now() - appState.recordingStarted) / 1000);
      $("recordTimer").textContent = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
      if (seconds >= 30 && recorder.state === "recording") recorder.stop();
    }, 250);
  } catch (error) {
    toast(`无法录音：${error.message}`, "bad");
  }
}

function showMediaResult(message, data = null, state = "ok") {
  const element = $("mediaResult");
  element.className = `action-result ${state}`;
  element.textContent = message;
  if (data?.download_url) {
    const link = document.createElement("a");
    link.href = data.download_url;
    link.textContent = "打开文件";
    link.target = "_blank";
    link.rel = "noopener";
    element.append(" · ", link);
  }
}

async function takePhoto() {
  try {
    const result = await fetchJson("/api/media/photo", { method: "POST", body: JSON.stringify({ camera_id: appState.activeCamera }) });
    showMediaResult(`照片已保存 · ${Math.round(result.data.bytes / 1024)} KB`, result.data);
    toast("照片已保存到 DGX");
  } catch (error) {
    showMediaResult(`拍照失败：${error.message}`, null, "bad");
  }
}

async function snapshotAll() {
  try {
    const sessionId = `web_${new Date().toISOString().replace(/[-:.TZ]/g, "")}_${crypto.randomUUID?.().slice(0, 8) || Math.random().toString(16).slice(2, 10)}`;
    const result = await fetchJson("/api/media/dataset/capture", {
      method: "POST",
      body: JSON.stringify({ session_id: sessionId, camera_ids: ["front", "sence", "back", "rgb"] }),
    });
    showMediaResult(`数据集 ${result.data.session_id} · ${result.data.count}/4`, result.data.images?.[0]);
    toast(`已保存 ${result.data.count} 路照片`);
  } catch (error) {
    showMediaResult(`四路采集失败：${error.message}`, null, "bad");
  }
}

async function toggleVideoRecording() {
  const button = $("toggleVideo");
  try {
    const path = appState.videoRecording ? "/api/media/record/stop" : "/api/media/record/start";
    const body = appState.videoRecording ? {} : { camera_id: appState.activeCamera };
    const result = await fetchJson(path, { method: "POST", body: JSON.stringify(body) });
    appState.videoRecording = Boolean(result.data.active);
    button.classList.toggle("recording", appState.videoRecording);
    button.querySelector("span").textContent = appState.videoRecording ? "停止" : "录像";
    button.title = appState.videoRecording ? "停止录像" : "开始录像";
    showMediaResult(
      appState.videoRecording ? `正在录制 ${result.data.camera_id}` : `录像已保存 · ${result.data.frames || 0} 帧`,
      appState.videoRecording ? null : result.data,
      appState.videoRecording ? "warn" : "ok",
    );
  } catch (error) {
    showMediaResult(`录像失败：${error.message}`, null, "bad");
  }
}

function loadCourseProgress() {
  try {
    const values = JSON.parse(localStorage.getItem(`ginger-course-progress-${appState.courseTrack}`) || "[]");
    appState.completedWeeks = new Set(values.filter((value) => Number.isInteger(value) && value >= 1 && value <= appState.course.length));
  } catch {
    appState.completedWeeks = new Set();
  }
}

function saveCourseProgress() {
  localStorage.setItem(`ginger-course-progress-${appState.courseTrack}`, JSON.stringify([...appState.completedWeeks].sort((a, b) => a - b)));
}

function renderCourse() {
  const selected = appState.course.find((item) => item.week === appState.activeWeek);
  if (!selected) return;
  $("courseWeeks").innerHTML = appState.course.map((item) => `
    <button class="course-week ${item.week === appState.activeWeek ? "active" : ""} ${appState.completedWeeks.has(item.week) ? "complete" : ""}" data-course-week="${item.week}">
      <span>${String(item.week).padStart(2, "0")}</span><div><strong>${escapeHtml(item.title)}</strong><small>${escapeHtml(item.role)} · ${escapeHtml(item.priority)}</small></div><i data-lucide="${appState.completedWeeks.has(item.week) ? "circle-check" : "circle"}"></i>
    </button>`).join("");
  $("courseDetail").innerHTML = `
    <div class="course-kicker"><span>第 ${selected.week} 周</span>${selected.phase ? `<span>${escapeHtml(selected.phase)}</span>` : ""}${selected.hours ? `<span>${selected.hours} h</span>` : ""}<span>${escapeHtml(selected.priority)}</span><span>${escapeHtml(selected.role)}</span></div>
    <h2>${escapeHtml(selected.title)}</h2>
    <div class="course-section"><h3>本周任务</h3><ol>${selected.tasks.map((task) => `<li>${escapeHtml(task)}</li>`).join("")}</ol></div>
    <div class="course-facts"><div><span>实践操作</span><strong>${escapeHtml(selected.lab)}</strong></div><div><span>预期产出</span><strong>${escapeHtml(selected.output)}</strong></div><div class="safety"><span>安全边界</span><strong>${escapeHtml(selected.safety)}</strong></div></div>`;
  $("weekComplete").checked = appState.completedWeeks.has(selected.week);
  $("previousWeek").disabled = selected.week === 1;
  $("nextWeek").disabled = selected.week === appState.course.length;
  setChip($("courseProgress"), `${appState.completedWeeks.size}/${appState.course.length} 周`, appState.completedWeeks.size === appState.course.length ? "good" : "");
  lucide.createIcons({ nodes: [$("courseWeeks")] });
}

async function loadCourse() {
  try {
    const [industrialResponse, researchResponse] = await Promise.all([
      fetch("/static/course_20_weeks.json", { cache: "no-store" }),
      fetch("/static/course_52_weeks.json", { cache: "no-store" }),
    ]);
    if (!industrialResponse.ok || !researchResponse.ok) throw new Error(`HTTP ${industrialResponse.status}/${researchResponse.status}`);
    const industrial = await industrialResponse.json();
    const phases = await researchResponse.json();
    const research = phases.flatMap((phase) => phase.weeks_detail.map((week) => ({
      week: week.week, title: week.title, tasks: week.tasks, output: week.output,
      role: phase.role, priority: phase.priority, lab: week.lab, safety: week.safety,
      phase: `${phase.phase} · ${phase.title}`, hours: week.hours,
    })));
    appState.courseTracks = { industrial20: industrial, research52: research };
    appState.course = appState.courseTracks[appState.courseTrack];
    loadCourseProgress();
    renderCourse();
  } catch (error) {
    $("courseDetail").innerHTML = `<div class="table-empty">课程加载失败：${escapeHtml(error.message)}</div>`;
  }
}

async function submitIdea(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const body = Object.fromEntries(form.entries());
  body.week = appState.activeWeek;
  body.track = appState.courseTrack;
  setResult("ideaResult", "正在提交并写入审计记录...", "warn");
  try {
    const result = await fetchJson("/api/course/ideas", { method: "POST", body: JSON.stringify(body) });
    setResult("ideaResult", `已提交 ${result.data.idea_id} · 第 ${result.data.week} 周`, "ok");
    event.currentTarget.reset();
  } catch (error) {
    setResult("ideaResult", `提交失败：${error.message}`, "bad");
  }
}

function formatLogTime(value) {
  if (!value) return "--";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? String(value) : date.toLocaleString("zh-CN", { hour12: false });
}

function renderFleet(items) {
  appState.fleetItems = items;
  $("fleetGrid").innerHTML = items.map((item) => {
    const wired = item.wired_online ? "在线" : "离线";
    const wifi = item.wifi_online ? "在线" : "离线";
    const identity = item.hardware_identity_verified ? "MAC 已验证" : `MAC ${item.hardware_identity || "待验证"}`;
    const jetson = item.expected_jetson_ip
      ? `Jetson ${item.jetson_identity_verified ? "已验证" : (item.jetson_identity || "待验证")}`
      : `Jetson ${item.jetson_ip || "未配置"}`;
    const readiness = item.control_ready ? "可控" : "待双链路/安全验收";
    return `
    <article class="fleet-card ${item.online ? "online" : "offline"} ${item.robot_id === appState.activeRobotId ? "selected" : ""}" data-robot-id="${escapeHtml(item.robot_id)}" role="button" tabindex="0" aria-pressed="${item.robot_id === appState.activeRobotId}">
      <header><span>${escapeHtml(item.robot_id)}</span><i></i></header>
      <h2>${escapeHtml(item.name)}</h2>
      <dl>
        <div><dt>运行状态</dt><dd>${item.enabled ? (item.online ? "在线" : "离线") : "未启用"}</dd></div>
        <div><dt>有线 ${escapeHtml(item.wired_ip || "--")}</dt><dd>${wired}</dd></div>
        <div><dt>无线 ${escapeHtml(item.wifi_ip || "--")}</dt><dd>${wifi}</dd></div>
        <div><dt>控制门禁</dt><dd>${readiness}</dd></div>
        <div><dt>硬件身份</dt><dd>${escapeHtml(identity)} · ${escapeHtml(item.neighbor_mac || "--")} · ${escapeHtml(jetson)}</dd></div>
        <div><dt>模型配置</dt><dd>${escapeHtml(item.model_profile)}</dd></div>
        <div><dt>端口</dt><dd>${item.native_port} / ${item.state_bridge_port}</dd></div>
      </dl>
    </article>`;
  }).join("") || '<div class="table-empty">没有设备配置</div>';
  $("fleetGrid").querySelectorAll("[data-robot-id]").forEach((card) => {
    const activate = () => selectRobot(card.dataset.robotId);
    card.addEventListener("click", activate);
    card.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); activate(); }
    });
  });
}

async function selectRobot(robotId) {
  if (!robotId || robotId === appState.activeRobotId) return;
  appState.activeRobotId = robotId;
  localStorage.setItem("ginger-active-robot", robotId);
  appState.revision = -1;
  appState.latest = null;
  appState.cameraPumpGeneration += 1;
  appState.cameraSequence = 0;
  appState.cameraFps = 0;
  appState.streamCamera = "";
  appState.activeCamera = robotId === "robot_01" ? "front" : "rgb";
  $("cameraFrame").classList.remove("ready");
  $("cameraFrame").removeAttribute("src");
  toast(`已切换到 ${robotId}`, "ok");
  let fleet = [];
  try { fleet = (await fetchJson("/api/fleet")).items || []; } catch (error) { toast(`设备清单刷新失败：${error.message}`, "bad"); }
  renderFleet(fleet);
  renderDeviceList(fleet);
  updateDeviceCurrent(fleet.find((item) => item.robot_id === robotId));
  await fallbackSnapshot();
}

function deviceStateClass(item) {
  if (!item.enabled) return "offline";
  if (item.online) return item.read_only ? "read-only" : "online";
  return "offline";
}

function deviceStateLabel(item) {
  if (!item.enabled) return "未启用";
  if (item.online) return item.read_only ? "只读在线" : "在线";
  return "离线";
}

function renderDeviceList(items) {
  const list = $("deviceList");
  if (!list) return;
  const visible = items.filter((item) => item.robot_id === "robot_01" || item.robot_id === "robot_02" || item.enabled);
  list.innerHTML = visible.map((item) => {
    const stateClass = deviceStateClass(item);
    const ip = item.wired_ip || item.edge_management_ip || (item.online ? item.active_base_url : "无固定 IP");
    return `<button class="device-card ${stateClass} ${item.robot_id === appState.activeRobotId ? "selected" : ""}" data-robot-id="${escapeHtml(item.robot_id)}" role="button" aria-pressed="${item.robot_id === appState.activeRobotId}">
      <i></i>
      <span class="device-card-name"><strong>${escapeHtml(item.name || item.robot_id)}</strong><small>${escapeHtml(item.robot_id)} · ${escapeHtml(ip)}</small></span>
      <span class="device-card-state">${deviceStateLabel(item)}</span>
    </button>`;
  }).join("") || '<div class="device-empty">没有设备配置</div>';
  list.querySelectorAll("[data-robot-id]").forEach((card) => {
    const activate = () => selectRobot(card.dataset.robotId);
    card.addEventListener("click", activate);
    card.addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); activate(); } });
  });
}

function updateDeviceCurrent(item) {
  const name = $("deviceCurrentName");
  const state = $("deviceCurrentState");
  if (!name || !state) return;
  if (!item) { name.textContent = appState.activeRobotId; state.textContent = "等待设备清单"; return; }
  name.textContent = `${item.name || item.robot_id} · ${item.robot_id}`;
  const parts = [];
  if (item.expected_topology) parts.push(item.expected_topology);
  parts.push(`MAC ${item.neighbor_mac || "待读取"} / 期望 ${item.expected_mac || "未配置"}`);
  parts.push(item.expected_jetson_ip
    ? `Jetson ${item.jetson_ip || "待读取"} / 期望 ${item.expected_jetson_ip} · ${item.jetson_identity_verified ? "已验证" : (item.jetson_identity || "未验证")}`
    : `Jetson ${item.jetson_ip || "未配置"} · MAC 当前主身份`);
  parts.push(item.online ? (item.read_only ? "只读在线 · 不可控" : "在线 · 可控") : "离线");
  if (item.probe?.error && !item.online) parts.push(`探测：${item.probe.error}`);
  state.textContent = parts.join(" · ");
  state.className = `device-current-state ${!item.enabled ? "bad" : item.online ? (item.read_only ? "warn" : "ok") : "bad"}`;
}

function renderTaskLog(items) {
  $("taskLog").innerHTML = items.map((item) => `
    <article class="log-item"><div><span class="state-dot ${taskStateClass(item.state)}"></span><strong>${escapeHtml(item.parse?.command?.command_id || item.raw_text || "任务")}</strong><code>${escapeHtml(item.task_id)}</code></div><p>${escapeHtml(item.history?.at(-1)?.reason || item.execution?.reason || "")}</p><time>${formatLogTime(item.updated_at)} · ${escapeHtml(item.state)}</time></article>`).join("") || '<div class="table-empty">暂无任务</div>';
}

function renderAuditLog(items) {
  $("auditLog").innerHTML = items.map((item) => {
    const detail = Object.fromEntries(Object.entries(item).filter(([key]) => !["at", "event"].includes(key)));
    return `<article class="log-item"><div><strong>${escapeHtml(item.event || "event")}</strong></div><p>${escapeHtml(JSON.stringify(detail))}</p><time>${formatLogTime(item.at)}</time></article>`;
  }).join("") || '<div class="table-empty">暂无审计事件</div>';
}

function renderStudentStatusCards() {
  const items = [
    ["01", "连接对象", "核对设备编号、IP、在线状态，确认不是连到另一台 Ginger。"],
    ["02", "安全状态", "看急停、近障、状态新鲜度和安全门摘要，异常时不发运动。"],
    ["03", "本体状态", "看心跳、电量、关节回读、延迟和机器人健康状态。"],
    ["04", "任务状态", "看任务是否开放、执行中、等待确认或已拒绝。"],
    ["05", "权限状态", "看控制锁、角色和任务授权；未解锁只做观察和采集。"],
    ["06", "相机状态", "看实时帧、FPS、帧龄、YOLO 识别框和错误提示。"],
    ["07", "雷达状态", "看点数、来源话题、最近障碍和点云坐标，不用缓存冒充实测。"],
    ["08", "执行反馈", "每次按钮、语音和 Python 调库后看结果提示与审计日志。"],
  ];
  const container = $("studentStatusCards");
  if (!container) return;
  container.innerHTML = items.map(([index, title, text]) => `
    <article class="student-status-card"><span>${index}</span><h2>${escapeHtml(title)}</h2><p>${escapeHtml(text)}</p></article>
  `).join("");
}

async function loadFleetAndLogs() {
  $("refreshFleet").disabled = true;
  try {
    const [fleet, tasks, audit] = await Promise.all([
      fetchJson("/api/fleet"), fetchJson("/api/tasks?limit=100"), fetchJson("/api/runtime/audit"),
    ]);
    renderFleet(fleet.items || []);
    renderDeviceList(fleet.items || []);
    updateDeviceCurrent((fleet.items || []).find((item) => item.robot_id === appState.activeRobotId));
    renderTaskLog(tasks.items || []);
    renderAuditLog(audit.items || []);
  } catch (error) {
    toast(`设备日志刷新失败：${error.message}`, "bad");
  } finally {
    $("refreshFleet").disabled = false;
  }
}

function bindUi() {
  $("openRoleLogin")?.addEventListener("click", () => $("roleLoginDialog").showModal());
  document.querySelectorAll("[data-login-role]").forEach((button) => button.addEventListener("click", () => loginRole(button.dataset.loginRole)));
  $("roleLogout")?.addEventListener("click", logoutRole);
  document.querySelectorAll("[data-view]").forEach((button) => button.addEventListener("click", () => {
    document.querySelectorAll("[data-view]").forEach((item) => item.classList.toggle("active", item === button));
    document.querySelectorAll(".view").forEach((view) => view.classList.toggle("active", view.id === `view-${button.dataset.view}`));
    if (button.dataset.view === "fleet") loadFleetAndLogs();
    if (button.dataset.view === "reports") {
      const frame = $("reportFrame");
      if (frame) frame.src = frame.src; // reload to pick up regenerated report
    }
  }));
  document.querySelectorAll("[data-role-pick]").forEach((button) => button.addEventListener("click", () => {
    const target = button.dataset.rolePick === "developer" ? "fleet" : "course";
    document.querySelector(`[data-view="${target}"]`)?.click();
  }));
  $("teacherMaterialShortcut")?.addEventListener("click", () => document.querySelector('[data-view="course"]')?.click());
  $("studentTaskShortcut")?.addEventListener("click", () => document.querySelector('[data-view="course"]')?.click());
  $("developerLogShortcut")?.addEventListener("click", () => document.querySelector('[data-view="fleet"]')?.click());
  document.querySelectorAll("[data-camera]").forEach((button) => button.addEventListener("click", () => {
    appState.activeCamera = button.dataset.camera;
    appState.cameraSequence = 0;
    appState.streamCamera = "";
    $("cameraFrame").classList.remove("ready");
    renderCamera();
    if (appState.activeRobotId === "robot_01") {
      fetchJson("/api/camera/select", { method: "POST", body: JSON.stringify({ camera_id: appState.activeCamera }) }, 5000).catch(() => {});
    }
  }));
  $("takePhoto").addEventListener("click", takePhoto);
  $("snapshotAll").addEventListener("click", snapshotAll);
  $("toggleVideo").addEventListener("click", toggleVideoRecording);
  $("visionToggle").addEventListener("change", (event) => {
    appState.visionEnabled = event.target.checked;
    renderVision();
  });
  $("visionConfidence").addEventListener("change", async (event) => {
    try {
      const result = await fetchJson("/api/vision/config", {
        method: "POST",
        body: JSON.stringify({ confidence: Number(event.target.value), low_light: "off" }),
      });
      toast(`YOLO 已切换：阈值 ${Number(result.data.confidence).toFixed(2)} · 原图优先`);
    } catch (error) {
      toast(`YOLO 设置失败：${error.message}`, "bad");
    }
  });
  document.querySelectorAll("[data-gear]").forEach((button) => button.addEventListener("click", () => syncGear(button.dataset.gear)));
  $("speedSlider").addEventListener("input", (event) => syncGear(event.target.value));
  $("angularSlider").addEventListener("input", (event) => { appState.angular = Number(event.target.value); $("angularOutput").textContent = `${fmt(appState.angular, 2)} rad/s`; });
  $("durationSlider").addEventListener("input", (event) => { appState.duration = Number(event.target.value); $("durationOutput").textContent = `${fmt(appState.duration, 2)} s`; });
  document.querySelectorAll("[data-motion]").forEach((button) => button.addEventListener("click", () => sendMotion(button.dataset.motion).catch(() => {})));
  document.querySelectorAll("[data-action='stop']").forEach((button) => button.addEventListener("click", () => emergencyStop("停止")));
  $("estopButton").addEventListener("click", () => emergencyStop("急停"));
  $("teleopToggle").addEventListener("change", (event) => robotAction("/api/teleop/local", { enabled: event.target.checked }, "driveResult", event.target.checked ? "启用本地遥控" : "关闭本地遥控").catch(() => { event.target.checked = !event.target.checked; }));
  $("headYaw").addEventListener("input", (event) => $("headYawOutput").textContent = `${event.target.value}°`);
  $("sendHeadYaw").addEventListener("click", () => sendUpper("/api/upper_body/head_yaw", { target_rad: Number($("headYaw").value) * Math.PI / 180, duration_sec: 3, confirm: "HEAD_ABS_OK" }, "头部 Yaw").catch(() => {}));
  document.querySelectorAll("[data-hand]").forEach((button) => button.addEventListener("click", () => {
    const side = button.dataset.hand;
    const pose = button.dataset.pose;
    sendUpper(`/api/upper_body/${side}_hand`, { pose, duration_sec: 2, confirm: side === "left" ? "LEFT_HAND_OK" : "RIGHT_HAND_OK" }, `${side === "left" ? "左" : "右"}手${pose === "close" ? "抓握" : "张开"}`).catch(() => {});
  }));
  document.querySelectorAll("[data-arm]").forEach((button) => button.addEventListener("click", () => {
    sendUpper("/api/upper_body/arm_joint", { side: button.dataset.arm, joint_key: button.dataset.joint, pose: button.dataset.pose, delta_rad: 0.18, duration_sec: 2.5, confirm: button.dataset.joint === "elbow_pitch" ? "ARM_ELBOW_OK" : "ARM_JOINT_OK" }, "手臂动作").catch(() => {});
  }));
  $("resetHome").addEventListener("click", () => sendUpper("/api/upper_body/reset_home", { confirm: "RESET_HOME_OK", duration_sec: 3, dry_run: false }, "恢复 Home").catch(() => {}));
  $("jointFilter").addEventListener("input", renderJoints);
  $("sendCommand").addEventListener("click", () => sendAi($("commandText").value).catch(() => {}));
  $("commandPreset").addEventListener("change", (event) => {
    const command = appState.commands[Number(event.target.value)];
    if (command) $("commandText").value = command.zh_examples?.[0] || command.en_examples?.[0] || command.command_id;
  });
  $("confirmTask").addEventListener("click", confirmCurrentTask);
  $("cancelTask").addEventListener("click", cancelCurrentTask);
  $("commandText").addEventListener("keydown", (event) => { if ((event.ctrlKey || event.metaKey) && event.key === "Enter") sendAi(event.target.value).catch(() => {}); });
  document.querySelectorAll(".command-panel .command-examples button").forEach((button) => button.addEventListener("click", () => { $("commandText").value = button.textContent; sendAi(button.textContent).catch(() => {}); }));
  $("speakResult").addEventListener("click", () => { if ("speechSynthesis" in window) speechSynthesis.speak(new SpeechSynthesisUtterance($("commandText").value || "没有可朗读的命令")); });
  $("recordButton").addEventListener("click", toggleRecording);
  $("audioFile").addEventListener("change", (event) => { if (event.target.files[0]) uploadVoice(event.target.files[0]); });
  $("courseWeeks").addEventListener("click", (event) => {
    const button = event.target.closest("[data-course-week]");
    if (!button) return;
    appState.activeWeek = Number(button.dataset.courseWeek);
    renderCourse();
  });
  $("courseTrack").addEventListener("change", (event) => {
    appState.courseTrack = event.target.value;
    appState.course = appState.courseTracks[appState.courseTrack] || [];
    appState.activeWeek = 1;
    loadCourseProgress();
    renderCourse();
  });
  $("weekComplete").addEventListener("change", (event) => {
    if (event.target.checked) appState.completedWeeks.add(appState.activeWeek);
    else appState.completedWeeks.delete(appState.activeWeek);
    saveCourseProgress();
    renderCourse();
  });
  $("previousWeek").addEventListener("click", () => { appState.activeWeek = Math.max(1, appState.activeWeek - 1); renderCourse(); });
  $("nextWeek").addEventListener("click", () => { appState.activeWeek = Math.min(appState.course.length || 20, appState.activeWeek + 1); renderCourse(); });
  $("ideaForm").addEventListener("submit", submitIdea);
  $("refreshFleet").addEventListener("click", loadFleetAndLogs);
  $("refreshDeviceList")?.addEventListener("click", loadFleetAndLogs);
  $("openArmDialog").addEventListener("click", async () => {
    if (runtime().armed) {
      try { await fetchJson("/api/runtime/disarm", { method: "POST", body: JSON.stringify({ reason: "operator locked" }) }); toast("控制已锁定", "warn"); await fallbackSnapshot(); } catch (error) { toast(error.message, "bad"); }
    } else {
      $("armError").textContent = "";
      $("armDialog").showModal();
    }
  });
  $("armForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    const body = {
      physical_estop_ready: form.get("physical_estop_ready") === "on",
      area_clear: form.get("area_clear") === "on",
      operator_present: form.get("operator_present") === "on",
      confirmation: form.get("confirmation"),
      ttl_s: Number(form.get("ttl_s")),
    };
    try {
      await fetchJson("/api/runtime/arm", { method: "POST", body: JSON.stringify(body) });
      $("armDialog").close();
      event.target.reset();
      toast("控制已解锁");
      await fallbackSnapshot();
    } catch (error) { $("armError").textContent = error.message; }
  });
}

function start() {
  lucide.createIcons();
  bindUi();
  renderStudentStatusCards();
  loadRoleSession();
  loadCommands();
  loadCourse();
  syncGear(0.16);
  connectEvents();
  fallbackSnapshot();
  if (appState.activeRobotId === "robot_01") {
    fetchJson("/api/camera/select", { method: "POST", body: JSON.stringify({ camera_id: appState.activeCamera }) }, 5000).catch(() => {});
  }
  loadFleetAndLogs();
  setInterval(fallbackSnapshot, 1000);
  setInterval(renderRuntime, 1000);
  setInterval(() => { if (document.hidden) return; loadFleetAndLogs().catch(() => {}); }, 8000);
  setInterval(() => $("clock").textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false }), 1000);
}

document.addEventListener("DOMContentLoaded", start);
