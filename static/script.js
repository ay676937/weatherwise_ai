const form = document.getElementById("search-form");
const input = document.getElementById("city-input");
const btn = document.getElementById("search-btn");
const locBtn = document.getElementById("loc-btn");
const unitBtn = document.getElementById("unit-btn");
const themeBtn = document.getElementById("theme-btn");
const optsBtn = document.getElementById("opts-btn");
const optionsPanel = document.getElementById("options-panel");
const statusEl = document.getElementById("status");
const dashboard = document.getElementById("dashboard");
const recentEl = document.getElementById("recent");
const optDays = document.getElementById("opt-days");
const optActivity = document.getElementById("opt-activity");
const optTheme = document.getElementById("opt-theme");
const optProfession = document.getElementById("opt-profession");

let unit = localStorage.getItem("ww_unit") || "C";
let lastData = null;
let lastQuery = null;
let map = null;
let mapMarker = null;
let tempChart = null;
let rainChart = null;

const PROF_ACTIVITY = {
  general: "general", student: "general", farmer: "farming",
  traveler: "travel", athlete: "sports", office: "general",
};

function loadPrefs() {
  optDays.value = localStorage.getItem("ww_days") || "7";
  const theme = localStorage.getItem("ww_theme") || "dark";
  optTheme.value = theme;
  applyTheme(theme);
  unitBtn.textContent = unit === "C" ? "°C" : "°F";
  if (window.WW_USER && window.WW_USER.profession) {
    const p = window.WW_USER.profession;
    if (optProfession) optProfession.value = p;
    optActivity.value = PROF_ACTIVITY[p] || localStorage.getItem("ww_activity") || "general";
  } else {
    optActivity.value = localStorage.getItem("ww_activity") || "general";
  }
}

function savePrefs() {
  localStorage.setItem("ww_days", optDays.value);
  localStorage.setItem("ww_activity", optActivity.value);
  localStorage.setItem("ww_theme", optTheme.value);
  localStorage.setItem("ww_unit", unit);
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  themeBtn.textContent = theme === "dark" ? "🌙" : "☀️";
  setTimeout(() => { if (map) map.invalidateSize(); }, 100);
}

function setStatus(message, type = "") {
  statusEl.textContent = message || "";
  statusEl.className = "status" + (type ? ` ${type}` : "");
}

function toDisplayTemp(celsius) {
  if (celsius == null || Number.isNaN(celsius)) return "—";
  if (unit === "F") return `${Math.round((celsius * 9) / 5 + 32)}°F`;
  return `${Math.round(celsius)}°C`;
}

function toChartTemp(celsius) {
  if (celsius == null || Number.isNaN(celsius)) return null;
  if (unit === "F") return Math.round((celsius * 9) / 5 + 32);
  return Math.round(celsius);
}

function formatHour(iso) {
  try { return new Date(iso).toLocaleTimeString([], { hour: "numeric", hour12: true }); }
  catch { return iso; }
}

function formatDay(iso) {
  try {
    return new Date(iso + "T12:00:00").toLocaleDateString([], {
      weekday: "short", month: "short", day: "numeric",
    });
  } catch { return iso; }
}

function getRecents() {
  try { return JSON.parse(localStorage.getItem("ww_recents") || "[]"); }
  catch { return []; }
}

function saveRecent(name) {
  if (!name || String(name).startsWith("Your location")) return;
  let list = getRecents().filter((x) => x.toLowerCase() !== name.toLowerCase());
  list.unshift(name);
  list = list.slice(0, 6);
  localStorage.setItem("ww_recents", JSON.stringify(list));
  renderRecents();
}

function renderRecents() {
  const list = getRecents();
  if (!list.length) {
    recentEl.classList.add("hidden");
    recentEl.innerHTML = "";
    return;
  }
  recentEl.classList.remove("hidden");
  recentEl.innerHTML = list.map((c) =>
    `<button type="button" class="recent-chip" data-city="${c}">${c}</button>`
  ).join("");
  recentEl.querySelectorAll(".recent-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      input.value = chip.dataset.city;
      fetchWeather({ city: chip.dataset.city });
    });
  });
}

function renderAlerts(alerts) {
  const el = document.getElementById("alerts");
  if (!alerts || !alerts.length) {
    el.classList.add("hidden");
    el.innerHTML = "";
    return;
  }
  el.classList.remove("hidden");
  el.innerHTML = alerts.map((a) => `
    <div class="alert-card ${a.severity || "low"}">
      <span class="alert-icon">${a.icon || "⚠️"}</span>
      <div class="alert-body"><h4>${a.title}</h4><p>${a.message}</p></div>
    </div>`).join("");
}

function renderNews(links) {
  const el = document.getElementById("news-links");
  if (!links || !links.length) {
    el.innerHTML = "<p class='muted'>No news links.</p>";
    return;
  }
  const icons = ["🌊", "📰", "🚨"];
  el.innerHTML = links.map((n, i) => `
    <a class="news-link" href="${n.url}" target="_blank" rel="noopener noreferrer">
      <span class="nl-icon">${icons[i] || "🔗"}</span>
      <span><span class="nl-title">${n.title}</span>
      <span class="nl-sub">Google News</span></span>
    </a>`).join("");
}

function renderHourly(items) {
  document.getElementById("hourly").innerHTML = items.map((h) => `
    <div class="hour-card">
      <div class="time">${formatHour(h.time)}</div>
      <div class="t">${toDisplayTemp(h.temperature)}</div>
      <div class="rain">${h.precipitation_probability != null ? h.precipitation_probability + "%" : "—"}</div>
    </div>`).join("");
}

function renderDaily(items) {
  const days = optDays.value || "7";
  document.getElementById("daily-title").textContent = days === "3" ? "3-day forecast" : "7-day forecast";
  document.getElementById("daily").innerHTML = items.map((d) => `
    <div class="day-card">
      <div><div class="date">${formatDay(d.date)}</div><div class="desc">${d.description || ""}</div></div>
      <div class="day-temps">${toDisplayTemp(d.max)}<span class="min">${toDisplayTemp(d.min)}</span></div>
      <div class="day-rain">${d.rain_chance != null ? d.rain_chance + "%" : "—"}</div>
    </div>`).join("");
}

function chartColors() {
  const dark = document.documentElement.getAttribute("data-theme") !== "light";
  return {
    grid: dark ? "rgba(255,255,255,0.08)" : "rgba(15,23,42,0.08)",
    text: dark ? "#8b9bb8" : "#64748b",
    temp: "#5b9dff",
    rain: "#8b7cff",
  };
}

function renderCharts(hourly) {
  const labels = (hourly || []).map((h) => formatHour(h.time));
  const temps = (hourly || []).map((h) => toChartTemp(h.temperature));
  const rains = (hourly || []).map((h) => h.precipitation_probability);
  const c = chartColors();
  const common = {
    responsive: true,
    maintainAspectRatio: true,
    plugins: { legend: { display: false } },
    scales: {
      x: { ticks: { color: c.text, maxRotation: 0, autoSkip: true, maxTicksLimit: 8 }, grid: { color: c.grid } },
      y: { ticks: { color: c.text }, grid: { color: c.grid } },
    },
  };

  if (tempChart) tempChart.destroy();
  if (rainChart) rainChart.destroy();

  tempChart = new Chart(document.getElementById("tempChart"), {
    type: "line",
    data: {
      labels,
      datasets: [{
        data: temps,
        borderColor: c.temp,
        backgroundColor: "rgba(91,157,255,0.15)",
        fill: true,
        tension: 0.35,
        pointRadius: 2,
      }],
    },
    options: common,
  });

  rainChart = new Chart(document.getElementById("rainChart"), {
    type: "bar",
    data: {
      labels,
      datasets: [{
        data: rains,
        backgroundColor: "rgba(139,124,255,0.55)",
        borderRadius: 4,
      }],
    },
    options: {
      ...common,
      scales: {
        ...common.scales,
        y: { ...common.scales.y, min: 0, max: 100 },
      },
    },
  });
}

function ensureMap() {
  if (map) return map;
  map = L.map("map", { zoomControl: true });
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: "&copy; OpenStreetMap",
  }).addTo(map);
  return map;
}

function updateMap(lat, lon, label, tempText) {
  if (lat == null || lon == null) return;
  const m = ensureMap();
  m.setView([lat, lon], 11);
  if (mapMarker) { m.removeLayer(mapMarker); mapMarker = null; }
  const icon = L.divIcon({
    className: "",
    html: `<div class="temp-marker">${tempText}</div>`,
    iconSize: [70, 32],
    iconAnchor: [35, 16],
  });
  mapMarker = L.marker([lat, lon], { icon }).addTo(m);
  mapMarker.bindPopup(`<strong>${label || "Location"}</strong><br>${tempText}`).openPopup();
  document.getElementById("map-caption").textContent =
    `${label || "Location"} · ${Number(lat).toFixed(3)}, ${Number(lon).toFixed(3)}`;
  setTimeout(() => m.invalidateSize(), 150);
}

function renderDashboard(data) {
  lastData = data;
  const loc = data.location || {};
  const cur = data.current || {};
  const tips = data.tips || {};
  const aqi = data.aqi || {};
  const placeName = loc.name || "Unknown place";

  document.getElementById("location-name").textContent = placeName;
  const parts = [];
  if (loc.admin1) parts.push(loc.admin1);
  if (loc.country) parts.push(loc.country);
  if (loc.resolved_city && loc.resolved_from) parts.push(`(weather for ${loc.resolved_city})`);
  if (loc.latitude != null) parts.push(`${Number(loc.latitude).toFixed(2)}°, ${Number(loc.longitude).toFixed(2)}°`);
  document.getElementById("location-meta").textContent = parts.join(" · ");

  const tempText = toDisplayTemp(cur.temperature);
  document.getElementById("current-temp").textContent = tempText;
  document.getElementById("current-desc").textContent = cur.description || "";
  document.getElementById("feels-like").textContent = toDisplayTemp(cur.feels_like);
  document.getElementById("humidity").textContent = cur.humidity != null ? `${Math.round(cur.humidity)}%` : "—";
  document.getElementById("wind").textContent = cur.wind_speed != null ? `${Math.round(cur.wind_speed)} km/h` : "—";
  document.getElementById("precip").textContent = cur.precipitation != null ? `${cur.precipitation} mm` : "—";

  const aqiEl = document.getElementById("aqi-value");
  if (aqi.us_aqi != null) {
    aqiEl.textContent = `${aqi.us_aqi} · ${aqi.label || ""}`;
    aqiEl.className = "value " + (aqi.level || "");
  } else {
    aqiEl.textContent = "—";
    aqiEl.className = "value";
  }

  document.getElementById("map-badge").classList.remove("hidden");
  document.getElementById("map-badge-temp").textContent = tempText;
  document.getElementById("tips-emoji").textContent = tips.emoji || "🌤️";
  document.getElementById("tip-outfit").textContent = tips.outfit || "";
  document.getElementById("tip-activity").textContent = tips.activity || "";

  renderAlerts(data.alerts || []);
  renderNews(data.news || []);
  renderHourly(data.hourly || []);
  renderDaily(data.daily || []);
  renderCharts(data.hourly || []);

  dashboard.classList.remove("hidden");
  updateMap(loc.latitude, loc.longitude, placeName, tempText);
  saveRecent(placeName);
}

async function fetchWeather(query) {
  lastQuery = query;
  setStatus("Fetching weather…", "loading");
  btn.disabled = true;
  locBtn.disabled = true;
  dashboard.classList.add("hidden");

  const days = optDays.value || "7";
  const activity = optActivity.value || "general";
  let url = `/api/weather?days=${encodeURIComponent(days)}&activity=${encodeURIComponent(activity)}&`;
  if (query.lat != null && query.lon != null) {
    url += `lat=${encodeURIComponent(query.lat)}&lon=${encodeURIComponent(query.lon)}`;
  } else if (query.city) {
    url += `city=${encodeURIComponent(query.city)}`;
  }

  try {
    const res = await fetch(url);
    if (res.status === 401 || res.redirected) {
      window.location.href = "/login";
      return;
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Something went wrong.");
    setStatus("");
    renderDashboard(data);
  } catch (err) {
    setStatus(err.message || "Could not load weather.", "error");
  } finally {
    btn.disabled = false;
    locBtn.disabled = false;
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const city = input.value.trim();
  if (!city) return;
  fetchWeather({ city });
});

unitBtn.addEventListener("click", () => {
  unit = unit === "C" ? "F" : "C";
  localStorage.setItem("ww_unit", unit);
  unitBtn.textContent = unit === "C" ? "°C" : "°F";
  if (lastData) renderDashboard(lastData);
});

themeBtn.addEventListener("click", () => {
  const next = optTheme.value === "dark" ? "light" : "dark";
  optTheme.value = next;
  applyTheme(next);
  savePrefs();
  if (lastData) renderCharts(lastData.hourly || []);
});

optsBtn.addEventListener("click", () => optionsPanel.classList.toggle("hidden"));

optDays.addEventListener("change", () => { savePrefs(); if (lastQuery) fetchWeather(lastQuery); });
optActivity.addEventListener("change", () => { savePrefs(); if (lastQuery) fetchWeather(lastQuery); });
optTheme.addEventListener("change", () => {
  applyTheme(optTheme.value);
  savePrefs();
  if (lastData) renderCharts(lastData.hourly || []);
});

if (optProfession) {
  optProfession.addEventListener("change", async () => {
    const profession = optProfession.value;
    optActivity.value = PROF_ACTIVITY[profession] || "general";
    savePrefs();
    try {
      await fetch("/api/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profession, home_city: (window.WW_USER && window.WW_USER.homeCity) || "" }),
      });
      if (window.WW_USER) window.WW_USER.profession = profession;
    } catch (_) {}
    if (lastQuery) fetchWeather(lastQuery);
  });
}

locBtn.addEventListener("click", () => {
  if (!window.isSecureContext && location.hostname !== "localhost" && location.hostname !== "127.0.0.1") {
    setStatus("Location needs http://127.0.0.1:5000 or HTTPS.", "error");
    return;
  }
  if (!navigator.geolocation) {
    setStatus("Geolocation not supported. Search by city.", "error");
    return;
  }
  setStatus("Getting your location… allow access if asked.", "loading");
  locBtn.disabled = true;
  navigator.geolocation.getCurrentPosition(
    (pos) => fetchWeather({ lat: pos.coords.latitude, lon: pos.coords.longitude }),
    (err) => {
      locBtn.disabled = false;
      let msg = "Could not get location. ";
      if (err.code === 1) msg += "Permission denied — allow location or search by city.";
      else if (err.code === 3) msg += "Timed out. Try again or search by city.";
      else msg += "Search by city instead.";
      setStatus(msg, "error");
    },
    { enableHighAccuracy: true, timeout: 15000, maximumAge: 60000 }
  );
});

loadPrefs();
renderRecents();

const home = (window.WW_USER && window.WW_USER.homeCity) || "";
const params = new URLSearchParams(window.location.search);
const qCity = params.get("city");
if (qCity) {
  input.value = qCity;
  fetchWeather({ city: qCity });
} else if (home) {
  input.value = home;
  fetchWeather({ city: home });
} else {
  input.value = "Lucknow";
  fetchWeather({ city: "Lucknow" });
}
