let doChart = null;
let tpChart = null;
let speciesLoaded = false;

// Tab switching
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

function setPill(el, text, cls) {
  el.textContent = text;
  el.className = `pill ${cls}`;
}

function fmtVal(val, unit = "") {
  if (val === null || val === undefined || Number.isNaN(val)) return "FAULT / N/A";
  return `${val}${unit ? " " + unit : ""}`;
}

function renderState(data) {
  // Status pills
  const fbEl = document.getElementById("fb-pill");
  if (data.firebase.enabled && !data.firebase.error) {
    setPill(fbEl, "Firebase: Connected", "pill-ok");
  } else {
    setPill(fbEl, `Firebase: ${data.firebase.error || "Offline"}`, "pill-danger");
  }

  const tgEl = document.getElementById("tg-pill");
  const chats = data.telegram.registered_chats || 0;
  if (data.telegram.online) {
    setPill(tgEl, `@${data.telegram.username || "bot"} (${chats} chat${chats === 1 ? "" : "s"})`, chats > 0 ? "pill-ok" : "pill-warn");
  } else {
    setPill(tgEl, `Telegram: ${data.telegram.error || "Offline"}`, "pill-danger");
  }

  // Species dropdown (populate once)
  const sel = document.getElementById("species-select");
  if (!speciesLoaded && Array.isArray(data.species_list)) {
    sel.innerHTML = "";
    data.species_list.forEach((sp) => {
      const opt = document.createElement("option");
      opt.value = sp.key;
      opt.textContent = sp.name;
      sel.appendChild(opt);
    });
    speciesLoaded = true;
  }
  if (data.settings) {
    sel.value = data.settings.species || "tilapia";
    if (document.activeElement !== document.getElementById("height-input")) {
      document.getElementById("height-input").value = data.settings.sensor_height_cm || 120;
    }
  }

  const a = data.analysis;
  if (a) {
    document.getElementById("last-updated").textContent = `Last update: ${a.timestamp} (${a.source})`;
    document.getElementById("kpi-vdo").textContent = `${a.virtual_do} mg/L`;
    document.getElementById("kpi-vdo-sub").textContent = `${a.do_source_model} | Sat: ${a.do_saturation} mg/L`;

    document.getElementById("kpi-ew").textContent = `${a.forecast_2h} mg/L`;
    document.getElementById("kpi-ew-sub").textContent = a.early_warning ? "WARNING: Projected DO dip!" : "Trend stable (2h horizon)";

    const rBadge = document.getElementById("kpi-risk");
    rBadge.textContent = a.risk_level;
    rBadge.className = "kpi-badge " + (a.risk_score === 0 ? "badge-healthy" : a.risk_score === 1 ? "badge-stress" : "badge-high");
    document.getElementById("kpi-risk-sub").textContent = `Species: ${a.species_name}`;

    const fCount = (a.faults || []).length;
    document.getElementById("kpi-fault").textContent = fCount === 0 ? "All OK" : `${fCount} Fault${fCount > 1 ? "s" : ""}`;
    document.getElementById("kpi-fault-sub").textContent = fCount === 0 ? "Probes within physical bounds" : "See sensor fault warnings below";

    // Hardware sensor cards
    const s = a.sensors || {};
    document.getElementById("s-temp").textContent = fmtVal(s.temp, "°C");
    document.getElementById("s-ph").textContent = fmtVal(s.ph);
    document.getElementById("s-tds").textContent = fmtVal(s.tds, "ppm");
    document.getElementById("s-ec").textContent = s.ec != null ? `EC: ${s.ec} µS/cm` : "EC: N/A";
    document.getElementById("s-ntu").textContent = fmtVal(s.ntu, "NTU");
    document.getElementById("s-depth").textContent = fmtVal(s.water_depth_cm, "cm");
    document.getElementById("s-dist").textContent = s.dist != null ? `Dist: ${s.dist} cm` : "Ultrasonic: N/A";
    document.getElementById("s-lux").textContent = fmtVal(s.lux, "lux");

    // Highlight faulted sensor cards
    const vf = a.valid_flags || {};
    const cardMap = { temp: "s-temp", ph: "s-ph", tds: "s-tds", ntu: "s-ntu", dist: "s-depth", lux: "s-lux" };
    Object.entries(cardMap).forEach(([k, id]) => {
      const card = document.getElementById(id).closest(".sensor");
      card.classList.toggle("fault", vf[k] === false);
    });

    // Causes, advisories, faults
    document.getElementById("causes-list").innerHTML = (a.causes || []).map((c) => `<li>${c}</li>`).join("");
    document.getElementById("advisories-list").innerHTML = (a.advisories || []).map((c) => `<li>${c}</li>`).join("");
    const fb = document.getElementById("faults-box");
    if (fCount > 0) {
      fb.classList.remove("hidden");
      document.getElementById("faults-list").innerHTML = a.faults.map((f) => `<li>${f}</li>`).join("");
    } else {
      fb.classList.add("hidden");
    }
  }

  renderCharts(data.history || []);
  renderAlerts(data.alerts || []);
  renderResearch(data.research || {});
}

function renderCharts(history) {
  if (typeof Chart === "undefined" || !history.length) return;
  const labels = history.map((h) => String(h.timestamp || "").slice(11, 19) || h.timestamp);
  const vdos = history.map((h) => h.virtual_do);
  const fcs = history.map((h) => h.forecast_2h);
  const temps = history.map((h) => h.temp);
  const phs = history.map((h) => h.ph);

  if (!doChart) {
    doChart = new Chart(document.getElementById("doChart"), {
      type: "line",
      data: {
        labels,
        datasets: [
          { label: "Virtual DO (mg/L)", data: vdos, borderColor: "#38bdf8", tension: 0.25 },
          { label: "2h Forecast DO", data: fcs, borderColor: "#f59e0b", borderDash: [5, 4], tension: 0.25 },
        ],
      },
      options: { animation: false, responsive: true, scales: { x: { ticks: { color: "#8da2c0" } }, y: { ticks: { color: "#8da2c0" } } } },
    });
  } else {
    doChart.data.labels = labels;
    doChart.data.datasets[0].data = vdos;
    doChart.data.datasets[1].data = fcs;
    doChart.update();
  }

  if (!tpChart) {
    tpChart = new Chart(document.getElementById("tpChart"), {
      type: "line",
      data: {
        labels,
        datasets: [
          { label: "Temp (°C)", data: temps, borderColor: "#fb7185", yAxisID: "y", tension: 0.25 },
          { label: "pH", data: phs, borderColor: "#34d399", yAxisID: "y1", tension: 0.25 },
        ],
      },
      options: {
        animation: false,
        responsive: true,
        scales: {
          x: { ticks: { color: "#8da2c0" } },
          y: { position: "left", ticks: { color: "#fb7185" } },
          y1: { position: "right", grid: { drawOnChartArea: false }, ticks: { color: "#34d399" } },
        },
      },
    });
  } else {
    tpChart.data.labels = labels;
    tpChart.data.datasets[0].data = temps;
    tpChart.data.datasets[1].data = phs;
    tpChart.update();
  }
}

function renderAlerts(alerts) {
  const tbody = document.getElementById("alerts-tbody");
  if (!alerts.length) {
    tbody.innerHTML = '<tr><td colspan="4">No alerts recorded yet.</td></tr>';
    return;
  }
  tbody.innerHTML = alerts.slice(0, 15).map((al) => {
    const t = String(al.timestamp || "").replace("T", " ").slice(0, 19);
    const cause = (al.causes && al.causes[0]) || "";
    return `<tr><td>${t}</td><td><strong>${al.risk_level}</strong></td><td>${al.virtual_do}</td><td>${cause}</td></tr>`;
  }).join("");
}

function renderResearch(research) {
  const m = research.metrics;
  const fl = research.fl;
  if (m && m.virtual_do_full) {
    const v = m.virtual_do_full;
    const rc = m.risk_classifier;
    const ew = m.early_warning_2h;
    document.getElementById("model-metrics-table").innerHTML = `
      <table>
        <thead><tr><th>Module</th><th>Model</th><th>Chrono Test Score</th></tr></thead>
        <tbody>
          <tr><td>Virtual DO (5-Sensor)</td><td>${v.best_model}</td><td>RMSE=${v.candidates[v.best_model].rmse} mg/L, R²=${v.candidates[v.best_model].r2}</td></tr>
          <tr><td>ESP32 Edge Virtual DO</td><td>Ridge (6 feats)</td><td>RMSE=${v.edge_ridge.rmse} mg/L, R²=${v.edge_ridge.r2}</td></tr>
          <tr><td>3-Class Risk Classifier</td><td>HistGradientBoosting</td><td>Acc=${(rc.accuracy * 100).toFixed(2)}%, Macro-F1=${rc.macro_f1}</td></tr>
          <tr><td>2h Early-Warning Forecaster</td><td>Ridge-Delta</td><td>RMSE=${ew.metrics.rmse}, R²=${ew.metrics.r2}, Low-DO F1=${ew.low_do_alert_lt_4_5.f1}</td></tr>
        </tbody>
      </table>`;
  }
  if (fl && fl.strategies) {
    const st = fl.strategies;
    document.getElementById("fl-metrics-table").innerHTML = `
      <table>
        <thead><tr><th>Strategy (8 Real Ponds)</th><th>Weighted RMSE</th><th>Macro RMSE</th><th>MAE</th></tr></thead>
        <tbody>
          <tr><td>Local-Only</td><td>${st.local_only.weighted_rmse}</td><td>${st.local_only.macro_rmse}</td><td>${st.local_only.weighted_mae}</td></tr>
          <tr><td>Centralized</td><td>${st.centralized.weighted_rmse}</td><td>${st.centralized.macro_rmse}</td><td>${st.centralized.weighted_mae}</td></tr>
          <tr><td>FedAvg Global (${fl.rounds} rounds)</td><td>${st.fedavg_global.weighted_rmse}</td><td>${st.fedavg_global.macro_rmse}</td><td>${st.fedavg_global.weighted_mae}</td></tr>
          <tr><td><strong>Personalized FL</strong></td><td><strong>${st.personalized_fl.weighted_rmse}</strong></td><td><strong>${st.personalized_fl.macro_rmse}</strong></td><td><strong>${st.personalized_fl.weighted_mae}</strong></td></tr>
        </tbody>
      </table>`;
  }
}

async function fetchState() {
  try {
    const r = await fetch("/api/state");
    if (r.ok) renderState(await r.json());
  } catch (e) { /* retry on next tick */ }
}

async function triggerSim(scenario) {
  await fetch(`/api/simulate/${scenario}`, { method: "POST" });
  await fetchState();
}

document.getElementById("btn-save-settings").addEventListener("click", async () => {
  const species = document.getElementById("species-select").value;
  const sensor_height_cm = parseFloat(document.getElementById("height-input").value) || 120;
  await fetch("/api/settings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ species, sensor_height_cm }),
  });
  await fetchState();
});

document.getElementById("btn-tg-test").addEventListener("click", async () => {
  const r = await fetch("/api/telegram/test", { method: "POST" });
  const j = await r.json();
  alert(j.ok ? `Test alert sent to ${j.chats} chat(s)!` : j.message);
});

document.getElementById("manual-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    temp: parseFloat(document.getElementById("m-temp").value),
    ph: parseFloat(document.getElementById("m-ph").value),
    tds: parseFloat(document.getElementById("m-tds").value),
    ntu: parseFloat(document.getElementById("m-ntu").value),
    dist: parseFloat(document.getElementById("m-dist").value),
    lux: parseFloat(document.getElementById("m-lux").value),
    notify_telegram: document.getElementById("m-tg").checked,
  };
  const r = await fetch("/api/manual_predict", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const res = await r.json();
  const cls = res.risk_score === 0 ? "badge-healthy" : res.risk_score === 1 ? "badge-stress" : "badge-high";
  document.getElementById("manual-result-body").innerHTML = `
    <div class="kpi-badge ${cls}">${res.risk_level}</div>
    <p><strong>Virtual DO:</strong> ${res.virtual_do} mg/L (${res.do_source_model})</p>
    <p><strong>2h Forecast:</strong> ${res.forecast_2h} mg/L ${res.early_warning ? "⚠️ Early Warning" : ""}</p>
    <p><strong>Causes:</strong> ${(res.causes || []).join("; ")}</p>
    <p><strong>Actions:</strong> ${(res.advisories || []).join("; ")}</p>
    ${(res.faults || []).length ? `<p style="color:#f87171"><strong>Faults:</strong> ${res.faults.join("; ")}</p>` : ""}
  `;
});

fetchState();
setInterval(fetchState, 4000);
