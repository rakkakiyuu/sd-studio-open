/* Pose editor for the mobile Pose page uses pure canvas with no third-party libraries and provides an 18-point OpenPose skeleton with draggable finger joints, whole-body move, mirror, rotate, scale, copy, delete, undo, and redo, a semi-transparent tracing background, and one JSON per pose under client data/poses/ following the data directory; Send to generation renders the skeleton as a standard-color ControlNet PNG, uploads it as a reference image, and sets preprocessor to none so the skeleton is not detected by OpenPose again; it relies only on app.js globals S, api(), toast(), and window.SDControl guarded with typeof so the editor still works if app.js fails, while the Android shell Control tab picks saved poses as ControlNet references via SDPose.renderPosePng and drawPoseThumb using the same skeleton drawing. */

(function () {
  "use strict";

  const pe = (id) => document.getElementById(id);

  // OpenPose COCO-18 with connection order and color scheme matching ControlNet openpose preprocessors.
  const LIMBS = [
    [1, 2], [1, 5], [2, 3], [3, 4], [5, 6], [6, 7], [1, 8], [8, 9], [9, 10],
    [1, 11], [11, 12], [12, 13], [1, 0], [0, 14], [14, 16], [0, 15], [15, 17],
  ];
  const COLORS = [
    [255, 0, 0], [255, 85, 0], [255, 170, 0], [255, 255, 0], [170, 255, 0],
    [85, 255, 0], [0, 255, 0], [0, 255, 85], [0, 255, 170], [0, 255, 255],
    [0, 170, 255], [0, 85, 255], [0, 0, 255], [85, 0, 255], [170, 0, 255],
    [255, 0, 255], [255, 0, 170], [255, 0, 85],
  ];
  // Default standing pose template (512x512 space), scaled to canvas size when adding people.
  const TEMPLATE = [
    [241, 77], [241, 120], [191, 118], [177, 183], [163, 252], [298, 118],
    [317, 182], [332, 245], [225, 241], [213, 359], [215, 454], [270, 240],
    [282, 360], [286, 456], [232, 59], [253, 60], [225, 70], [260, 72],
  ];
  const RATIOS = [
    { label: "竖 2:3", w: 832, h: 1216 },
    { label: "横 3:2", w: 1216, h: 832 },
    { label: "方 1:1", w: 1024, h: 1024 },
    { label: "竖 3:4", w: 896, h: 1152 },
    { label: "横 4:3", w: 1152, h: 896 },
  ];

  const state = {
    W: 832, H: 1216,
    people: [],          // Each person has 18 x and y coordinate pairs.
    sel: -1,
    mode: "joint",       // joint means dragging a joint and body means moving the whole person.
    bg: null,
    bgOpacity: 0.45,
    grid: true,
    history: [],
    redo: [],
    lib: [],
    libId: "",
    libName: "",
    drag: null,
  };

  let canvas = null;
  let ctx = null;
  let stage = null;

  /* Utilities. */

  function poseToast(message, kind) {
    if (typeof toast === "function") {
      toast(message, kind);
      return;
    }
    console.log(message);
  }

  async function poseApi(path, options) {
    if (typeof api === "function") return api(path, options || {});
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...(options || {}),
    });
    let data = {};
    try { data = await res.json(); } catch (error) { /* Empty response. */ }
    if (!res.ok) throw new Error(data.error || `请求失败 ${res.status}`);
    return data;
  }

  function clampPoint(point) {
    return [
      Math.min(Math.max(point[0], 0), state.W),
      Math.min(Math.max(point[1], 0), state.H),
    ];
  }

  function copyPeople(people) {
    return people.map((person) => person.map((point) => [point[0], point[1]]));
  }

  function bbox(points) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    for (const point of points) {
      minX = Math.min(minX, point[0]);
      minY = Math.min(minY, point[1]);
      maxX = Math.max(maxX, point[0]);
      maxY = Math.max(maxY, point[1]);
    }
    return { minX, minY, maxX, maxY, cx: (minX + maxX) / 2, cy: (minY + maxY) / 2 };
  }

  function snapshot() {
    return { W: state.W, H: state.H, people: copyPeople(state.people), sel: state.sel };
  }

  function restore(shot) {
    state.W = shot.W;
    state.H = shot.H;
    state.people = copyPeople(shot.people);
    state.sel = shot.sel;
    syncRatioSelect();
    fit();
  }

  function commit(before) {
    state.history.push(before);
    if (state.history.length > 50) state.history.shift();
    state.redo.length = 0;
    draw();
  }

  function undo() {
    if (!state.history.length) return;
    const current = snapshot();
    state.redo.push(current);
    restore(state.history.pop());
  }

  function redo() {
    if (!state.redo.length) return;
    const current = snapshot();
    state.history.push(current);
    restore(state.redo.pop());
  }

  /* Drawing */

  // width defaults to the current canvas width; selection-list thumbnails pass their own small canvas.
  function drawSkeletonOn(target, points, width) {
    const scale = (width || state.W) / 512;
    const stick = Math.max(3, 4 * scale);
    const radius = Math.max(3, 4 * scale);
    target.lineCap = "round";
    LIMBS.forEach((pair, index) => {
      const color = COLORS[index];
      const a = points[pair[0]];
      const b = points[pair[1]];
      target.strokeStyle = `rgb(${Math.round(color[0] * 0.6)},`
        + `${Math.round(color[1] * 0.6)},${Math.round(color[2] * 0.6)})`;
      target.lineWidth = stick;
      target.beginPath();
      target.moveTo(a[0], a[1]);
      target.lineTo(b[0], b[1]);
      target.stroke();
    });
    points.forEach((point, index) => {
      const color = COLORS[index];
      target.fillStyle = `rgb(${color[0]},${color[1]},${color[2]})`;
      target.beginPath();
      target.arc(point[0], point[1], radius, 0, Math.PI * 2);
      target.fill();
    });
  }

  function drawBackground() {
    if (!state.bg) return;
    const width = state.bg.naturalWidth || state.bg.width;
    const height = state.bg.naturalHeight || state.bg.height;
    const scale = Math.min(state.W / width, state.H / height);
    const drawW = width * scale;
    const drawH = height * scale;
    ctx.globalAlpha = state.bgOpacity;
    ctx.drawImage(state.bg, (state.W - drawW) / 2, (state.H - drawH) / 2, drawW, drawH);
    ctx.globalAlpha = 1;
  }

  function drawGrid() {
    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,.07)";
    ctx.lineWidth = Math.max(1, state.W / 900);
    for (let i = 1; i < 6; i += 1) {
      const x = (state.W * i) / 6;
      const y = (state.H * i) / 6;
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, state.H); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(state.W, y); ctx.stroke();
    }
    ctx.strokeStyle = "rgba(255,255,255,.14)";
    ctx.beginPath(); ctx.moveTo(state.W / 2, 0); ctx.lineTo(state.W / 2, state.H); ctx.stroke();
    ctx.restore();
  }

  function draw() {
    if (!ctx) return;
    ctx.save();
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, state.W, state.H);
    drawBackground();
    if (state.grid) drawGrid();
    state.people.forEach((person, index) => {
      if (index === state.sel) {
        const box = bbox(person);
        const pad = state.W * 0.02;
        ctx.save();
        ctx.setLineDash([state.W * 0.012, state.W * 0.01]);
        ctx.strokeStyle = "rgba(167,139,250,.9)";
        ctx.lineWidth = Math.max(2, state.W / 420);
        ctx.strokeRect(box.minX - pad, box.minY - pad,
                       box.maxX - box.minX + pad * 2, box.maxY - box.minY + pad * 2);
        ctx.restore();
      }
      drawSkeletonOn(ctx, person);
    });
    ctx.restore();

    if (pe("poseEmpty")) pe("poseEmpty").hidden = state.people.length > 0;
    if (pe("poseCount")) {
      pe("poseCount").textContent = state.people.length
        ? `${state.people.length} 人 · ${state.W}×${state.H}`
        : `${state.W}×${state.H}`;
    }
    if (pe("poseUndo")) pe("poseUndo").disabled = !state.history.length;
    if (pe("poseRedo")) pe("poseRedo").disabled = !state.redo.length;
    if (pe("poseMode")) {
      pe("poseMode").textContent = state.mode === "joint" ? "拖动：关节" : "拖动：整体";
    }
    if (pe("poseGrid")) pe("poseGrid").textContent = state.grid ? "网格：开" : "网格：关";
  }

  function fit() {
    if (!canvas || !ctx || !stage) return;
    const mobile = document.documentElement.classList.contains("mobile");
    const hostWidth = stage.clientWidth || (window.innerWidth - 28);
    const availW = Math.max(160, hostWidth - 2);
    const availH = Math.min(Math.max(200, window.innerHeight * (mobile ? 0.52 : 0.62)),
                            mobile ? 680 : 820);
    const scale = Math.min(availW / state.W, availH / state.H);
    const cssW = Math.max(120, Math.floor(state.W * scale));
    const cssH = Math.max(120, Math.floor(state.H * scale));
    canvas.style.width = `${cssW}px`;
    canvas.style.height = `${cssH}px`;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(state.W * dpr);
    canvas.height = Math.round(state.H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }

  /* Sizes. */

  function syncRatioSelect() {
    const select = pe("poseRatio");
    if (!select) return;
    select.innerHTML = RATIOS.map((item, index) =>
      `<option value="${index}">${item.label} ${item.w}×${item.h}</option>`).join("")
      + `<option value="custom">自定义 ${state.W}×${state.H}</option>`;
    const hit = RATIOS.findIndex((item) => item.w === state.W && item.h === state.H);
    select.value = hit >= 0 ? String(hit) : "custom";
  }

  function resizeCanvas(width, height) {
    const before = snapshot();
    const oldW = state.W;
    const oldH = state.H;
    state.W = width;
    state.H = height;
    if (state.people.length) {
      const scale = Math.min(width / oldW, height / oldH);
      const offsetX = (width - oldW * scale) / 2;
      const offsetY = (height - oldH * scale) / 2;
      state.people = state.people.map((person) =>
        person.map((point) => clampPoint([point[0] * scale + offsetX, point[1] * scale + offsetY])));
    }
    syncRatioSelect();
    fit();
    commit(before);
  }

  function templateForCanvas() {
    const xs = TEMPLATE.map((point) => point[0]);
    const ys = TEMPLATE.map((point) => point[1]);
    const minX = Math.min(...xs), maxX = Math.max(...xs);
    const minY = Math.min(...ys), maxY = Math.max(...ys);
    const scale = Math.min((state.H * 0.72) / (maxY - minY), (state.W * 0.8) / (maxX - minX));
    const cx = (minX + maxX) / 2;
    const cy = (minY + maxY) / 2;
    return TEMPLATE.map((point) => [
      (point[0] - cx) * scale + state.W / 2,
      (point[1] - cy) * scale + state.H / 2,
    ]);
  }

  /* Editing operations. */

  function addPerson() {
    const before = snapshot();
    state.people.push(templateForCanvas());
    state.sel = state.people.length - 1;
    commit(before);
  }

  function duplicatePerson() {
    if (state.sel < 0) return poseToast("先点一下要复制的人", "err");
    const before = snapshot();
    const copy = state.people[state.sel].map((point) =>
      clampPoint([point[0] + state.W * 0.06, point[1] + state.H * 0.03]));
    state.people.push(copy);
    state.sel = state.people.length - 1;
    commit(before);
  }

  function deletePerson() {
    if (state.sel < 0) return poseToast("先点一下要删的人", "err");
    const before = snapshot();
    state.people.splice(state.sel, 1);
    state.sel = Math.min(state.sel, state.people.length - 1);
    commit(before);
  }

  function clearAll() {
    if (!state.people.length) return;
    const button = pe("poseClearAll");
    if (button && button.dataset.arm !== "1") {
      button.dataset.arm = "1";
      button.textContent = "确认清空";
      setTimeout(() => {
        if (button.isConnected) { button.dataset.arm = ""; button.textContent = "清空"; }
      }, 3000);
      return;
    }
    if (button) { button.dataset.arm = ""; button.textContent = "清空"; }
    const before = snapshot();
    state.people = [];
    state.sel = -1;
    commit(before);
  }

  function transformPerson(mapper) {
    if (state.sel < 0) return poseToast("先点一下要改的人", "err");
    const before = snapshot();
    state.people[state.sel] = state.people[state.sel].map((point) => clampPoint(mapper(point)));
    commit(before);
  }

  function mirrorPerson() {
    if (state.sel < 0) return poseToast("先点一下要镜像的人", "err");
    const center = bbox(state.people[state.sel]).cx;
    transformPerson((point) => [center * 2 - point[0], point[1]]);
  }

  function rotatePerson(degrees) {
    if (state.sel < 0) return poseToast("先点一下要旋转的人", "err");
    const box = bbox(state.people[state.sel]);
    const radians = (degrees * Math.PI) / 180;
    const cos = Math.cos(radians);
    const sin = Math.sin(radians);
    transformPerson((point) => {
      const dx = point[0] - box.cx;
      const dy = point[1] - box.cy;
      return [box.cx + dx * cos - dy * sin, box.cy + dx * sin + dy * cos];
    });
  }

  function scalePerson(factor) {
    if (state.sel < 0) return poseToast("先点一下要缩放的人", "err");
    const box = bbox(state.people[state.sel]);
    transformPerson((point) => [
      box.cx + (point[0] - box.cx) * factor,
      box.cy + (point[1] - box.cy) * factor,
    ]);
  }

  /* Pointer interaction. */

  function toCanvas(event) {
    const rect = canvas.getBoundingClientRect();
    return [
      ((event.clientX - rect.left) * state.W) / Math.max(1, rect.width),
      ((event.clientY - rect.top) * state.H) / Math.max(1, rect.height),
    ];
  }

  function nearestPoint(x, y) {
    const rect = canvas.getBoundingClientRect();
    const tolerance = Math.max(14, (26 * state.W) / Math.max(1, rect.width));
    let best = null;
    state.people.forEach((person, personIndex) => {
      person.forEach((point, pointIndex) => {
        const distance = Math.hypot(point[0] - x, point[1] - y);
        if (distance <= tolerance && (!best || distance < best.distance)) {
          best = { person: personIndex, point: pointIndex, distance };
        }
      });
    });
    return best;
  }

  function personAt(x, y) {
    const rect = canvas.getBoundingClientRect();
    const pad = Math.max(10, (18 * state.W) / Math.max(1, rect.width));
    for (let index = state.people.length - 1; index >= 0; index -= 1) {
      const box = bbox(state.people[index]);
      if (x >= box.minX - pad && x <= box.maxX + pad
          && y >= box.minY - pad && y <= box.maxY + pad) {
        return index;
      }
    }
    return -1;
  }

  function onPointerDown(event) {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    if (state.drag && state.drag.pointerId !== event.pointerId) return;
    event.preventDefault();
    const [x, y] = toCanvas(event);
    const hit = nearestPoint(x, y);
    let drag = null;
    if (hit) {
      state.sel = hit.person;
      drag = {
        kind: state.mode === "joint" ? "joint" : "body",
        person: hit.person,
        point: hit.point,
        start: [x, y],
        orig: copyPeople([state.people[hit.person]])[0],
        before: snapshot(),
        pointerId: event.pointerId,
        moved: false,
      };
    } else {
      const index = personAt(x, y);
      if (index >= 0) {
        state.sel = index;
        drag = {
          kind: "body",
          person: index,
          start: [x, y],
          orig: copyPeople([state.people[index]])[0],
          before: snapshot(),
          pointerId: event.pointerId,
          moved: false,
        };
      } else {
        state.sel = -1;
      }
    }
    state.drag = drag;
    try { canvas.setPointerCapture(event.pointerId); } catch (error) { /* Ignore it if an old WebView lacks support. */ }
    draw();
  }

  function onPointerMove(event) {
    const drag = state.drag;
    if (!drag || drag.pointerId !== event.pointerId) return;
    event.preventDefault();
    const [x, y] = toCanvas(event);
    if (drag.kind === "joint") {
      state.people[drag.person][drag.point] = clampPoint([x, y]);
    } else {
      const box = bbox(drag.orig);
      let dx = x - drag.start[0];
      let dy = y - drag.start[1];
      dx = Math.min(Math.max(dx, -box.minX), state.W - box.maxX);
      dy = Math.min(Math.max(dy, -box.minY), state.H - box.maxY);
      state.people[drag.person] = drag.orig.map((point) => [point[0] + dx, point[1] + dy]);
    }
    drag.moved = true;
    draw();
  }

  function onPointerUp(event) {
    const drag = state.drag;
    if (!drag || drag.pointerId !== event.pointerId) return;
    state.drag = null;
    try { canvas.releasePointerCapture(event.pointerId); } catch (error) { /* Same as above. */ }
    if (drag.moved) commit(drag.before);
    else draw();
  }

  /* Background and export. */

  function setBackground(image) {
    const longSide = Math.max(image.naturalWidth || image.width, image.naturalHeight || image.height);
    const scale = longSide > 1536 ? 1536 / longSide : 1;
    state.bg = image;
    resizeCanvas(Math.max(64, Math.round((image.naturalWidth || image.width) * scale)),
                 Math.max(64, Math.round((image.naturalHeight || image.height) * scale)));
  }

  function fileToDataUrl(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("读文件失败"));
      reader.readAsDataURL(file);
    });
  }

  function loadImage(url) {
    return new Promise((resolve, reject) => {
      const image = new Image();
      image.onload = () => resolve(image);
      image.onerror = () => reject(new Error("这张图读不出来"));
      image.src = url;
    });
  }

  // Read pose from an image via backend ControlNet detection using DWPose or OpenPose, returning 18 skeleton points while resizing the canvas to the image ratio with the original as tracing background.
  async function detectPoseFromFile(file) {
    if (!file) return;
    const status = pe("poseStatus");
    if (status) status.textContent = "正在让 ControlNet 读姿势…（第一次可能要十几秒）";
    try {
      const dataUrl = await fileToDataUrl(file);
      const result = await poseApi("/api/pose/detect", {
        method: "POST",
        body: JSON.stringify({ data: dataUrl }),
      });
      const image = await loadImage(dataUrl);
      const before = snapshot();
      const imageWidth = image.naturalWidth || image.width;
      const imageHeight = image.naturalHeight || image.height;
      const longSide = Math.max(imageWidth, imageHeight);
      // Do not name it fit because an outer fit() is canvas auto-fit and shadowing it makes later fit() calls fail with fit is not a function.
      const shrink = longSide > 1536 ? 1536 / longSide : 1;
      const width = Math.max(64, Math.round(imageWidth * shrink));
      const height = Math.max(64, Math.round(imageHeight * shrink));
      state.W = width;
      state.H = height;
      state.bg = image;
      const detectWidth = Number(result.width) || width;
      const detectHeight = Number(result.height) || height;
      const scale = Math.min(width / detectWidth, height / detectHeight);
      const offsetX = (width - detectWidth * scale) / 2;
      const offsetY = (height - detectHeight * scale) / 2;
      state.people = (result.people || []).map((person) =>
        person.map((point) => clampPoint([point[0] * scale + offsetX,
                                          point[1] * scale + offsetY])));
      state.sel = state.people.length ? 0 : -1;
      syncRatioSelect();
      fit();
      commit(before);
      if (status) {
        status.textContent = `读出 ${state.people.length} 个人（${result.module}）；`
          + "直接拖关节改，或者「发送到出图台」用这张姿势。";
      }
      poseToast(`读出 ${state.people.length} 个人`, "ok");
    } catch (error) {
      if (status) status.textContent = `读姿势失败：${error.message}`;
      poseToast(`读姿势失败：${error.message}`, "err");
    }
  }

  function exportCanvas() {
    const output = document.createElement("canvas");
    output.width = state.W;
    output.height = state.H;
    const target = output.getContext("2d");
    target.fillStyle = "#000";
    target.fillRect(0, 0, state.W, state.H);
    state.people.forEach((person) => drawSkeletonOn(target, person));
    return output;
  }

  async function uploadPose() {
    const data = exportCanvas().toDataURL("image/png");
    return poseApi("/api/upload", { method: "POST", body: JSON.stringify({ data }) });
  }

  /* Render a saved pose as a black-background skeleton PNG using the same drawing as send-to-studio, so the phone control module can turn pose library entries into ControlNet reference images. */
  function renderPoseItem(item, W, H) {
    const output = document.createElement("canvas");
    output.width = Math.max(1, Math.round(W));
    output.height = Math.max(1, Math.round(H));
    const target = output.getContext("2d");
    target.fillStyle = "#000";
    target.fillRect(0, 0, output.width, output.height);
    (item.people || []).forEach((person) => drawSkeletonOn(target, person, output.width));
    return output;
  }

  // Draw small images in the selection list at 4x their display size internally so lines stay sharp instead of blurry when scaled down.
  function drawPoseThumb(canvas, item) {
    const W = Number(item.width) || 832;
    const H = Number(item.height) || 1216;
    const k = Math.min(216 / W, 300 / H);
    const inner = renderPoseItem(item, W * k, H * k);
    canvas.width = inner.width;
    canvas.height = inner.height;
    canvas.getContext("2d").drawImage(inner, 0, 0);
    return canvas;
  }

  async function sendToControlNet() {
    if (!state.people.length) return poseToast("画布上还没有人", "err");
    const status = pe("poseStatus");
    if (status) status.textContent = "正在传到出图台…";
    try {
      const result = await uploadPose();
      // The generation station now has an array of ControlNet slots: overwrite an existing skeleton slot or add an empty one, so the already attached depth image is not pushed out.
      const control = window.SDControl;
      if (!control || typeof control.sendPose !== "function") {
        if (status) status.textContent = "发送失败：出图台的参考图模块没加载好";
        return poseToast("出图台的参考图模块没加载好，刷新页面再试", "err");
      }
      control.sendPose({ id: result.id, url: result.url }, state.libName || "");
      if (typeof S !== "undefined" && S.showTab) S.showTab("gen");   // Mobile: return to generation page.
      else poseClose();                                             // On desktop, close the overlay to view reference images.
      if (status) status.textContent = "已送到出图台：到生成页写提示词，按需调强度，直接生成。";
      poseToast("已送到出图台（预处理器已关闭）", "ok");
    } catch (error) {
      if (status) status.textContent = `发送失败：${error.message}`;
      poseToast(`发送失败：${error.message}`, "err");
    }
  }

  async function savePng() {
    if (!state.people.length) return poseToast("画布上还没有人", "err");
    try {
      const result = await uploadPose();
      const link = document.createElement("a");
      link.href = `${result.url}?dl=1`;
      link.download = "pose.png";
      document.body.appendChild(link);
      link.click();
      link.remove();
      poseToast("已开始保存 PNG", "ok");
    } catch (error) {
      poseToast(`保存失败：${error.message}`, "err");
    }
  }

  /* Pose library. */

  function renderLibrary() {
    const list = pe("poseLibList");
    if (!list) return;
    if (pe("poseLibHint")) {
      pe("poseLibHint").textContent = state.lib.length
        ? `${state.lib.length} 个姿势 · 跟着客户端数据走` : "还没有存过姿势";
    }
    list.innerHTML = "";
    state.lib.forEach((item) => {
      const row = document.createElement("div");
      row.className = "pose-item";
      const name = document.createElement("span");
      name.className = "pose-item-name";
      name.textContent = item.name;
      const meta = document.createElement("span");
      meta.className = "pose-item-meta";
      meta.textContent = `${(item.people || []).length} 人 · ${item.width}×${item.height}`;
      const load = document.createElement("button");
      load.className = "ghost small";
      load.textContent = "载入";
      load.addEventListener("click", () => loadPose(item));
      const remove = document.createElement("button");
      remove.className = "ghost small danger";
      remove.textContent = "删除";
      remove.addEventListener("click", async () => {
        if (remove.dataset.arm !== "1") {
          remove.dataset.arm = "1";
          remove.textContent = "确认删除";
          setTimeout(() => {
            if (remove.isConnected) { remove.dataset.arm = ""; remove.textContent = "删除"; }
          }, 3000);
          return;
        }
        try {
          remove.disabled = true;
          const result = await poseApi("/api/poses/delete", { method: "POST", body: JSON.stringify({ id: item.id }) });
          if (!result.ok) throw new Error(result.error || "删除失败");
          if (state.libId === item.id) { state.libId = ""; state.libName = ""; }
          poseToast("已删除", "ok");
          await loadLibrary();
        } catch (error) {
          remove.disabled = false;
          poseToast(`删除失败：${error.message}`, "err");
        }
      });
      row.append(name, meta, load, remove);
      list.appendChild(row);
    });
  }

  async function loadLibrary() {
    try {
      const result = await poseApi("/api/poses");
      state.lib = result.poses || [];
      renderLibrary();
    } catch (error) {
      if (pe("poseLibHint")) pe("poseLibHint").textContent = `姿势库读不出来：${error.message}`;
      // Fixing only the small caption nobody sees is how saved-but-list-not-refreshed bugs slip through.
      poseToast(`姿势库没刷新：${error.message}`, "err");
    }
  }

  function loadPose(item) {
    const before = snapshot();
    state.W = Number(item.width) || state.W;
    state.H = Number(item.height) || state.H;
    state.people = copyPeople(item.people || []);
    state.sel = state.people.length ? 0 : -1;
    state.libId = item.id;
    state.libName = item.name;
    if (pe("poseName")) pe("poseName").value = item.name;
    syncRatioSelect();
    fit();
    commit(before);
    poseToast(`已载入「${item.name}」`, "ok");
  }

  async function savePose() {
    const name = (pe("poseName")?.value || "").trim();
    if (!name) return poseToast("先给姿势起个名字", "err");
    if (!state.people.length) return poseToast("画布上还没有人", "err");
    try {
      const overwrite = state.libId && name === state.libName;
      const result = await poseApi("/api/poses/save", {
        method: "POST",
        body: JSON.stringify({
          id: overwrite ? state.libId : "",
          name,
          width: state.W,
          height: state.H,
          people: state.people,
        }),
      });
      state.libId = result.id;
      state.libName = name;
      // Insert the row directly into the local list and redraw without depending on the next list request, which can fail under memory pressure with errors such as cannot start new thread or MemoryError in client.err.log and would leave only a success toast with an unchanged list.
      const saved = result.pose || {
        id: result.id, name, width: state.W, height: state.H,
        people: copyPeople(state.people), updated: Date.now() / 1000,
      };
      const index = state.lib.findIndex((item) => item.id === saved.id);
      if (index >= 0) state.lib[index] = saved;
      else state.lib.unshift(saved);
      renderLibrary();
      poseToast(overwrite ? "已更新姿势" : "已存进姿势库", "ok");
      loadLibrary();                    // Reconcile in the background; failures do not affect entries already displayed above.
    } catch (error) {
      poseToast(`保存失败：${error.message}`, "err");
    }
  }

  /* Initialization. */

  // On phone switch to the bottom Pose tab; on desktop open the same panel as a full-screen overlay.
  function poseOpen() {
    loadLibrary();                      // Fetch every time the library opens so users never see a stale snapshot.
    if (document.documentElement.classList.contains("mobile")) {
      if (window.SDStudio?.isCreateOpen?.()) window.SDStudio.enterEditor("pose");
      else if (typeof S !== "undefined" && S.showTab) S.showTab("models");
      requestAnimationFrame(fit);
      return;
    }
    document.documentElement.classList.add("pose-open");
    requestAnimationFrame(fit);
  }

  function poseClose() {
    if (document.documentElement.classList.contains("mobile")) {
      if (window.SDStudio?.closeEditor) window.SDStudio.closeEditor();
      return;
    }
    document.documentElement.classList.remove("pose-open");
  }

  // refresh is for external use because the phone tab switch does not call open(), so app.js must request a pose library refresh; renderPosePng and drawPoseThumb for the Control module turn saved poses into reference images.
  window.SDPose = {
    open: poseOpen,
    close: poseClose,
    refresh: loadLibrary,
    renderPosePng: (item) => renderPoseItem(
      item, Number(item.width) || 832, Number(item.height) || 1216).toDataURL("image/png"),
    drawPoseThumb,
  };

  function bind() {
    if (pe("btnPose")) pe("btnPose").addEventListener("click", poseOpen);
    if (pe("cnPose")) pe("cnPose").addEventListener("click", poseOpen);
    if (pe("poseClose")) pe("poseClose").addEventListener("click", poseClose);

    pe("poseAdd").addEventListener("click", addPerson);
    pe("poseDup").addEventListener("click", duplicatePerson);
    pe("poseDel").addEventListener("click", deletePerson);
    pe("poseClearAll").addEventListener("click", clearAll);
    pe("poseUndo").addEventListener("click", undo);
    pe("poseRedo").addEventListener("click", redo);
    pe("poseMode").addEventListener("click", () => {
      state.mode = state.mode === "joint" ? "body" : "joint";
      draw();
    });
    pe("poseMirror").addEventListener("click", mirrorPerson);
    pe("poseRotL").addEventListener("click", () => rotatePerson(-15));
    pe("poseRotR").addEventListener("click", () => rotatePerson(15));
    pe("poseBigger").addEventListener("click", () => scalePerson(1.12));
    pe("poseSmaller").addEventListener("click", () => scalePerson(0.89));
    pe("poseRatio").addEventListener("change", (event) => {
      const ratio = RATIOS[Number(event.target.value)];
      if (ratio) resizeCanvas(ratio.w, ratio.h);
    });
    pe("poseGrid").addEventListener("click", () => { state.grid = !state.grid; draw(); });
    pe("poseDetect").addEventListener("click", () => pe("poseDetectFile").click());
    pe("poseDetectFile").addEventListener("change", (event) => {
      const file = event.target.files && event.target.files[0];
      event.target.value = "";
      if (file) detectPoseFromFile(file);
    });
    pe("poseBgPick").addEventListener("click", () => pe("poseBgFile").click());
    pe("poseBgFile").addEventListener("change", (event) => {
      const file = event.target.files && event.target.files[0];
      event.target.value = "";
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        const image = new Image();
        image.onload = () => setBackground(image);
        image.onerror = () => poseToast("这张图读不出来", "err");
        image.src = reader.result;
      };
      reader.readAsDataURL(file);
    });
    pe("poseBgClear").addEventListener("click", () => { state.bg = null; draw(); });
    pe("poseBgOpacity").addEventListener("input", (event) => {
      state.bgOpacity = Number(event.target.value) || 0;
      draw();
    });
    pe("poseSave").addEventListener("click", savePose);
    pe("posePng").addEventListener("click", savePng);
    pe("poseSend").addEventListener("click", sendToControlNet);
    // The button next to Read pose from image opens the gallery directory directly so users can pick reference images there.
    if (pe("poseOpenImages")) {
      pe("poseOpenImages").addEventListener("click", async () => {
        try {
          const result = await poseApi("/api/open-folder", {
            method: "POST",
            body: JSON.stringify({ which: "images" }),
          });
          if (!result.ok) return poseToast(result.error || "打不开文件夹", "err");
          poseToast(`已打开图库目录：${result.path}`, "ok");
        } catch (error) {
          poseToast(`打不开文件夹：${error.message}`, "err");
        }
      });
    }

    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("pointercancel", onPointerUp);
    canvas.addEventListener("contextmenu", (event) => event.preventDefault());

    window.addEventListener("resize", () => fit());
    document.addEventListener("visibilitychange", () => { if (!document.hidden) fit(); });
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (document.documentElement.classList.contains("mobile")) {
        if (document.documentElement.getAttribute("data-tab") === "pose") poseClose();
      } else if (document.documentElement.classList.contains("pose-open")) {
        poseClose();
      }
    });
    new MutationObserver(() => {
      const open = document.documentElement.getAttribute("data-tab") === "pose"
        || document.documentElement.classList.contains("pose-open");
      if (open) {
        requestAnimationFrame(fit);
      }
    }).observe(document.documentElement, {
      attributes: true, attributeFilter: ["data-tab", "class"],
    });
  }

  function init() {
    canvas = pe("poseCanvas");
    if (!canvas) return;
    stage = pe("poseStage");
    ctx = canvas.getContext("2d");
    syncRatioSelect();
    bind();
    loadLibrary();
    fit();
    if (document.documentElement.getAttribute("data-tab") === "pose"
        || document.documentElement.classList.contains("pose-open")) {
      requestAnimationFrame(fit);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
