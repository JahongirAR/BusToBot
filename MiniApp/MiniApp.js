(() => {
  "use strict";

  const telegram = window.Telegram && window.Telegram.WebApp;
  if (telegram) {
    telegram.ready();
    telegram.expand();
  }

  const elements = {
    map: document.getElementById("BusMap"),
    locate: document.getElementById("LocateButton"),
    search: document.getElementById("StopSearch"),
    searchButton: document.getElementById("SearchButton"),
    status: document.getElementById("Status"),
    results: document.getElementById("StopResults"),
    selectedStop: document.getElementById("SelectedStop"),
    routes: document.getElementById("RouteSelect"),
    arrivals: document.getElementById("ArrivalPanel"),
    lead: document.getElementById("LeadMinutes"),
    save: document.getElementById("SaveReminder"),
    reminderList: document.getElementById("ReminderList"),
  };
  let selectedStop = null;
  let refreshTimer = null;

  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    headers.set("X-Telegram-Init-Data", telegram ? telegram.initData : "");
    if (options.body) {
      headers.set("Content-Type", "application/json");
    }
    const response = await fetch(path, { ...options, headers });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.error || "So‘rov bajarilmadi.");
    }
    return result;
  }

  function setStatus(message) {
    elements.status.textContent = message;
  }

  function renderStops(stops) {
    elements.results.replaceChildren();
    if (!stops.length) {
      setStatus("Mos bekat topilmadi. Boshqa nom bilan qidirib ko‘ring.");
      return;
    }
    setStatus(`${stops.length} ta bekat topildi. Keraklisini tanlang.`);
    stops.forEach((stop) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `StopOption${selectedStop && selectedStop.id === stop.id ? " Selected" : ""}`;
      const name = document.createElement("span");
      name.textContent = stop.name;
      button.append(name);
      if (Number.isFinite(stop.distance_km)) {
        const distance = document.createElement("span");
        distance.className = "Distance";
        distance.textContent = `${stop.distance_km.toFixed(2)} km`;
        button.append(distance);
      }
      button.addEventListener("click", () => chooseStop(stop));
      elements.results.append(button);
    });
  }

  async function chooseStop(stop) {
    selectedStop = stop;
    elements.selectedStop.textContent = `Tanlangan bekat: ${stop.name}`;
    elements.routes.replaceChildren(new Option("Yo‘nalish tanlanmoqda…", ""));
    elements.routes.disabled = true;
    elements.save.disabled = true;
    elements.arrivals.textContent = "Kelish jadvali yuklanmoqda…";
    if (Number.isFinite(stop.lat) && Number.isFinite(stop.lon)) {
      const mapUrl = new URL("https://yandex.uz/map-widget/v1/");
      mapUrl.searchParams.set("l", "map");
      mapUrl.searchParams.set("ll", `${stop.lon},${stop.lat}`);
      mapUrl.searchParams.set("z", "16");
      elements.map.src = mapUrl.toString();
    }
    try {
      const result = await api(`/api/routes?stop_id=${encodeURIComponent(stop.id)}`);
      elements.routes.replaceChildren(new Option("Yo‘nalishni tanlang", ""));
      result.routes.forEach((route) => {
        elements.routes.add(new Option(route.label, route.id));
      });
      elements.routes.disabled = result.routes.length === 0;
      if (!result.routes.length) {
        elements.arrivals.textContent = "Bu bekat uchun yo‘nalish topilmadi.";
        setStatus("Tanlangan bekat bo‘yicha avtobus yo‘nalishi topilmadi.");
      } else {
        setStatus("Bekat tanlandi. Endi avtobus yo‘nalishini tanlang.");
      }
      elements.results.querySelectorAll(".StopOption").forEach((item) => {
        item.classList.toggle("Selected", item.firstChild.textContent === stop.name);
      });
    } catch (error) {
      elements.arrivals.textContent = error.message;
      setStatus(error.message);
    }
  }

  async function searchStops() {
    const query = elements.search.value.trim();
    setStatus("Bekatlar qidirilmoqda…");
    try {
      const result = await api(`/api/stops?q=${encodeURIComponent(query)}`);
      renderStops(result.stops);
    } catch (error) {
      setStatus(error.message);
    }
  }

  async function locateStops() {
    if (!navigator.geolocation) {
      setStatus("Bu qurilmada joylashuv aniqlanmaydi. Bekatni nomi bilan qidiring.");
      return;
    }
    let alreadyPrompted = false;
    try {
      alreadyPrompted = sessionStorage.getItem("BusBotLocationPrompted") === "1";
    } catch (_error) {
      // Some embedded browsers disable session storage; geolocation remains available.
    }
    if (alreadyPrompted) {
      setStatus("Joylashuv ruxsati bu sessiyada so‘ralgan. Bekatni nomi bilan qidiring.");
      return;
    }
    try {
      sessionStorage.setItem("BusBotLocationPrompted", "1");
    } catch (_error) {
      // Permission prompts are still initiated only by this explicit button press.
    }
    elements.locate.disabled = true;
    setStatus("Joylashuv aniqlanmoqda…");
    navigator.geolocation.getCurrentPosition(
      async (position) => {
        try {
          const params = new URLSearchParams({
            lat: String(position.coords.latitude),
            lon: String(position.coords.longitude),
          });
          const result = await api(`/api/nearby?${params.toString()}`);
          renderStops(result.stops);
        } catch (error) {
          setStatus(error.message);
        } finally {
          elements.locate.disabled = false;
        }
      },
      (error) => {
        const messages = {
          1: "Joylashuvga ruxsat berilmadi. Bekatni nomi bilan qidiring.",
          2: "Joylashuvni aniqlab bo‘lmadi. Bekatni nomi bilan qidiring.",
          3: "Joylashuv so‘rovi vaqtida javob kelmadi. Bekatni nomi bilan qidiring.",
        };
        setStatus(messages[error.code] || "Joylashuv aniqlanmadi. Bekatni qidirib ko‘ring.");
        elements.locate.disabled = false;
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 },
    );
  }

  async function loadArrivals() {
    if (!selectedStop || !elements.routes.value) {
      return;
    }
    const params = new URLSearchParams({
      stop_id: selectedStop.id,
      route_id: elements.routes.value,
    });
    try {
      const result = await api(`/api/arrivals?${params.toString()}`);
      elements.arrivals.replaceChildren();
      if (!result.arrivals.length) {
        elements.arrivals.textContent = "Hozircha keyingi jadval qatnovi topilmadi.";
      } else {
        result.arrivals.forEach((arrival) => {
          const time = document.createElement("span");
          time.className = "ArrivalTime";
          time.textContent = arrival.time;
          elements.arrivals.append(time);
        });
      }
      elements.save.disabled = false;
    } catch (error) {
      elements.arrivals.textContent = error.message;
      elements.save.disabled = true;
    }
  }

  async function loadReminders() {
    try {
      const result = await api("/api/reminders");
      elements.reminderList.replaceChildren();
      if (!result.reminders.length) {
        elements.reminderList.textContent = "Hozircha eslatma yo‘q.";
        return;
      }
      result.reminders.forEach((reminder) => {
        const row = document.createElement("div");
        row.className = "ReminderItem";
        const label = document.createElement("span");
        label.textContent = `${reminder.route} · ${reminder.stop} · ${reminder.lead_minutes} daqiqa oldin`;
        const remove = document.createElement("button");
        remove.className = "RemoveReminder";
        remove.type = "button";
        remove.textContent = "O‘chirish";
        remove.addEventListener("click", async () => {
          try {
            await api(`/api/reminders/${reminder.reminder_id}`, { method: "DELETE" });
            await loadReminders();
            setStatus("Eslatma o‘chirildi.");
          } catch (error) {
            setStatus(error.message);
          }
        });
        row.append(label, remove);
        elements.reminderList.append(row);
      });
    } catch (error) {
      elements.reminderList.textContent = error.message;
    }
  }

  async function saveReminder() {
    const leadMinutes = Number(elements.lead.value);
    if (!selectedStop || !elements.routes.value || !Number.isInteger(leadMinutes) || leadMinutes < 1 || leadMinutes > 180) {
      setStatus("Bekat, avtobus va 1–180 daqiqa oralig‘idagi eslatma vaqtini tanlang.");
      return;
    }
    elements.save.disabled = true;
    try {
      await api("/api/reminders", {
        method: "POST",
        body: JSON.stringify({
          stop_id: selectedStop.id,
          route_id: elements.routes.value,
          lead_minutes: leadMinutes,
        }),
      });
      setStatus("Eslatma saqlandi. Telegram xabari shu vaqtda yuboriladi.");
      await loadReminders();
    } catch (error) {
      setStatus(error.message);
    } finally {
      elements.save.disabled = false;
    }
  }

  elements.locate.addEventListener("click", locateStops);
  elements.searchButton.addEventListener("click", searchStops);
  elements.search.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      searchStops();
    }
  });
  elements.routes.addEventListener("change", () => {
    elements.save.disabled = !elements.routes.value;
    loadArrivals();
    if (refreshTimer) {
      window.clearInterval(refreshTimer);
    }
    refreshTimer = window.setInterval(loadArrivals, 60000);
  });
  elements.save.addEventListener("click", saveReminder);

  loadReminders();
})();