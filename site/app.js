"use strict";

(() => {
  const DATA = "data/";
  const SVGNS = "http://www.w3.org/2000/svg";
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December"];
  const $ = (selector, root = document) => root.querySelector(selector);
  const view = $("#view");
  const state = { meta: null, index: null, indexPromise: null, councils: new Map(), map: null };

  // ---------- helpers ----------
  const fmt = (value) => Number(value).toLocaleString("en-GB");
  const share = (part, whole) => (whole ? Math.round((100 * part) / whole) : 0);
  const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;",
  })[c]);
  const count = (n, one, many) => `${fmt(n)} ${n === 1 ? one : many}`;
  function ordinal(n) {
    const suffixes = ["th", "st", "nd", "rd"];
    const v = n % 100;
    return `${fmt(n)}${suffixes[(v - 20) % 10] || suffixes[v] || suffixes[0]}`;
  }
  const yearsText = () => `${state.meta.years[0]} and ${state.meta.years[state.meta.years.length - 1]}`;
  const cssVar = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const schoolLink = (la, urn) => `#/school/${encodeURIComponent(la)}/${urn}`;

  async function getJSON(path) {
    const response = await fetch(DATA + path, { cache: "no-cache" });
    if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
    return response.json();
  }
  function loadIndex() {
    if (!state.indexPromise) {
      state.indexPromise = getJSON("schools.json").then((data) => {
        state.index = data.rows.map((row) => ({
          urn: row[0], name: row[1], town: row[2], postcode: row[3], la: row[4], phase: row[5], lat: row[6],
          lon: row[7], c: row[8], k: row[9], rank: row[10], key: `${row[1]} ${row[2]} ${row[3]}`.toLowerCase(),
        }));
        return state.index;
      });
    }
    return state.indexPromise;
  }
  function loadCouncil(code) {
    if (!state.councils.has(code)) state.councils.set(code, getJSON(`la/${code}.json`));
    return state.councils.get(code);
  }

  // ---------- tooltip ----------
  const tooltip = $("#tooltip");
  function showTip(html, x, y) {
    tooltip.innerHTML = html;
    tooltip.hidden = false;
    const box = tooltip.getBoundingClientRect();
    let left = x + 14;
    let top = y + 14;
    if (left + box.width > window.innerWidth - 8) left = x - box.width - 14;
    if (top + box.height > window.innerHeight - 8) top = y - box.height - 14;
    tooltip.style.left = `${Math.max(8, left)}px`;
    tooltip.style.top = `${Math.max(8, top)}px`;
  }
  const hideTip = () => { tooltip.hidden = true; };

  // ---------- bar chart ----------
  function el(tag, attrs = {}, parent = null) {
    const node = document.createElementNS(SVGNS, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    if (parent) parent.appendChild(node);
    return node;
  }
  function barChart(host, values, { labels, tickEvery = 1, bands = [], height = 200, format = fmt, tip } = {}) {
    host.innerHTML = "";
    const width = Math.max(260, host.clientWidth);
    const m = { top: 18, right: 6, bottom: 26, left: 6 };
    const max = Math.max(1, ...values.filter((v) => v != null));
    const slot = (width - m.left - m.right) / values.length;
    const gap = Math.min(4, slot * 0.25);
    const y = (v) => m.top + (1 - v / max) * (height - m.top - m.bottom);
    const svg = el("svg", { width, height, viewBox: `0 0 ${width} ${height}` }, host);
    for (const [from, to] of bands) {
      el("rect", { x: m.left + from * slot, y: m.top - 10, width: (to - from) * slot, height: height - m.top - m.bottom + 10,
        class: "band" }, svg);
    }
    el("line", { x1: m.left, x2: width - m.right, y1: height - m.bottom, y2: height - m.bottom, class: "baseline" }, svg);
    values.forEach((value, i) => {
      const x = m.left + i * slot + gap / 2;
      const h = Math.max(value > 0 ? 2 : 0, height - m.bottom - y(value || 0));
      const bar = el("rect", { x, y: height - m.bottom - h, width: Math.max(1, slot - gap), height: h, rx: Math.min(4, (slot - gap) / 2),
        class: "bar" }, svg);
      if (values.length <= 12 && value != null) {
        const text = el("text", { x: x + (slot - gap) / 2, y: height - m.bottom - h - 5, "text-anchor": "middle", class: "value" }, svg);
        text.textContent = format(value);
      }
      if (labels && i % tickEvery === 0) {
        const text = el("text", { x: x + (slot - gap) / 2, y: height - 8, "text-anchor": "middle" }, svg);
        text.textContent = labels[i];
      }
      if (tip) {
        const hit = el("rect", { x: m.left + i * slot, y: m.top - 10, width: slot, height: height - m.top - m.bottom + 10,
          fill: "transparent" }, svg);
        hit.addEventListener("pointermove", (event) => { bar.classList.add("muted"); showTip(tip(i, value), event.clientX, event.clientY); });
        hit.addEventListener("pointerleave", () => { bar.classList.remove("muted"); hideTip(); });
      }
    });
    return svg;
  }
  function tableView(headers, rows) {
    return `<details class="table-view"><summary>Show as a table</summary><table class="data"><thead><tr>${
      headers.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${
      rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></details>`;
  }
  const hourLabel = (h) => (h === 0 ? "midnight" : h === 12 ? "noon" : h < 12 ? `${h}am` : `${h - 12}pm`);

  // ---------- search ----------
  function searchBox(id) {
    return `<div class="search" role="search">
      <label for="${id}">Find a school</label>
      <div class="search-row"><input id="${id}" type="text" autocomplete="off" spellcheck="false" role="combobox"
        aria-autocomplete="list" aria-expanded="false" aria-controls="${id}-list" placeholder="School name, town or postcode"></div>
      <p class="hint" id="${id}-hint">Type a school's name, or a postcode to see the schools nearby.</p>
      <ul class="suggestions" id="${id}-list" role="listbox" hidden></ul>
    </div>`;
  }
  function bindSearch(id) {
    const input = $(`#${id}`);
    const list = $(`#${id}-list`);
    const hint = $(`#${id}-hint`);
    let items = [];
    let active = -1;
    let timer = null;
    const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; };
    const go = (item) => { if (item) window.location.hash = schoolLink(item.la, item.urn); };
    function show(found, note) {
      items = found;
      active = -1;
      hint.textContent = note || "Type a school's name, or a postcode to see the schools nearby.";
      if (!found.length) { close(); return; }
      list.innerHTML = found.map((item, i) => `<li role="option" id="${id}-opt-${i}" aria-selected="false" data-i="${i}">
        <span><strong>${esc(item.name)}</strong><br><span class="where">${esc([item.town, item.postcode].filter(Boolean).join(", "))}${
        item.distance != null ? ` · ${item.distance.toFixed(1)} miles` : ""}</span></span>
        <span class="n">${count(item.c, "child hurt", "children hurt")}</span></li>`).join("");
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }
    async function update() {
      const text = input.value.trim();
      if (text.length < 2) { show([]); return; }
      await loadIndex();
      const compact = text.toUpperCase().replace(/\s+/g, "");
      if (/^[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}$/.test(compact) || /^[A-Z]{1,2}\d[A-Z\d]?$/.test(compact)) {
        hint.textContent = "Looking up the postcode with postcodes.io…";
        try {
          const full = compact.length > 4 && /\d[A-Z]{2}$/.test(compact);
          const url = full ? `https://api.postcodes.io/postcodes/${compact}` : `https://api.postcodes.io/outcodes/${compact}`;
          const response = await fetch(url);
          const body = await response.json();
          if (!response.ok || !body.result) throw new Error("not found");
          const origin = { lat: body.result.latitude, lon: body.result.longitude };
          const nearest = state.index.map((item) => ({ ...item, distance: miles(origin, item) }))
            .sort((a, b) => a.distance - b.distance).slice(0, 10);
          show(nearest, `The 10 schools nearest ${esc(body.result.postcode || body.result.outcode)}.`);
        } catch (error) {
          show([], "We could not find that postcode.");
        }
        return;
      }
      const query = text.toLowerCase();
      const starts = [];
      const contains = [];
      for (const item of state.index) {
        const at = item.key.indexOf(query);
        if (at === 0) starts.push(item);
        else if (at > 0) contains.push(item);
        if (starts.length >= 12) break;
      }
      show(starts.concat(contains).slice(0, 12));
    }
    input.addEventListener("focus", () => { loadIndex(); });
    input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(update, 120); });
    input.addEventListener("keydown", (event) => {
      if (list.hidden) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        active = (active + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        [...list.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === active)));
        input.setAttribute("aria-activedescendant", `${id}-opt-${active}`);
      } else if (event.key === "Enter") {
        event.preventDefault();
        go(items[Math.max(0, active)]);
      } else if (event.key === "Escape") {
        close();
      }
    });
    list.addEventListener("click", (event) => {
      const li = event.target.closest("li");
      if (li) go(items[Number(li.dataset.i)]);
    });
    document.addEventListener("click", (event) => { if (!event.target.closest(".search")) close(); });
  }
  function miles(a, b) {
    const rad = Math.PI / 180;
    const dLat = (b.lat - a.lat) * rad;
    const dLon = (b.lon - a.lon) * rad;
    const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
    return 3958.8 * 2 * Math.asin(Math.sqrt(h));
  }

  // ---------- home ----------
  function renderHome() {
    const { meta } = state;
    const n = meta.national;
    const nearShare = share(n.children_hurt_near_schools, n.children_hurt);
    view.innerHTML = `
      <section class="wrap hero">
        <p class="eyebrow">Police-recorded road casualties · England · ${meta.years[0]} to ${meta.years[meta.years.length - 1]}</p>
        <h1>How safe are the roads around your child's school?</h1>
        <p class="lede">Between ${yearsText()}, police recorded <strong>${fmt(n.children_hurt_near_schools)}</strong> children
          hurt walking or cycling within ${meta.radius} metres of a school in England, <strong>${nearShare}%</strong> of all
          the children hurt walking or cycling. <strong>${fmt(n.children_ksi_near_schools)}</strong> were killed or seriously injured.</p>
        ${searchBox("home-search")}
      </section>
      <section class="wrap section">
        <div class="tiles">
          <div class="tile"><p class="label">Children hurt near schools</p><p class="value">${fmt(n.children_hurt_near_schools)}</p>
            <p class="delta">walking or cycling, within ${meta.radius} m, ${meta.years[0]}–${meta.years[meta.years.length - 1]}</p></div>
          <div class="tile"><p class="label">Killed or seriously injured</p><p class="value">${fmt(n.children_ksi_near_schools)}</p>
            <p class="delta">including ${count(n.children_killed_near_schools, "child", "children")} killed</p></div>
          <div class="tile"><p class="label">On the school run</p><p class="value">${share(n.school_run_near_schools, n.children_hurt_near_schools)}%</p>
            <p class="delta">weekdays 7:30–9:30am and 2:30–5:30pm</p></div>
          <div class="tile"><p class="label">Schools with a child hurt nearby</p><p class="value">${share(meta.schools_with_any, meta.schools)}%</p>
            <p class="delta">${fmt(meta.schools_with_any)} of ${fmt(meta.schools)} schools</p></div>
        </div>
        <div class="grid-2">
          <figure class="chart-card"><figcaption><strong>When children are hurt near schools</strong>
            <span>Weekdays, by hour of the day. Shaded: school-run hours.</span></figcaption>
            <div class="chart" id="hour-chart" role="img" aria-label="Bar chart of children hurt near schools by hour of the weekday"></div>
            ${tableView(["Hour", "Children hurt"], n.hourly_weekday.map((v, h) => [hourLabel(h), fmt(v)]))}
          </figure>
          <figure class="chart-card"><figcaption><strong>Who is hurt: where children live</strong>
            <span>Share of children hurt near schools, by deprivation of their home area (1 = most deprived 10%)</span></figcaption>
            <div class="chart" id="imd-chart" role="img" aria-label="Bar chart of children hurt by home-area deprivation decile"></div>
            ${tableView(["Decile", "Share"], n.deprivation.map((v, i) => [String(i + 1), v == null ? "–" : `${v}%`]))}
          </figure>
        </div>
      </section>
      <section class="wrap section" aria-labelledby="top-title">
        <h2 id="top-title">Schools with the most children hurt nearby</h2>
        <p class="section-lede">Children hurt walking or cycling within ${meta.radius} m of each school, ${meta.years[0]} to ${meta.years[meta.years.length - 1]}. Schools in busy town centres see more traffic and more people, so read these as where danger is concentrated, not as a judgement on the school.</p>
        <div class="filter-row"><label for="council-pick"><strong>Or see a council:</strong></label>
          <select id="council-pick"><option value="">Choose a council…</option>${
          meta.councils.map((c) => `<option value="${esc(c.code)}">${esc(c.name)}</option>`).join("")}</select></div>
        <div class="table-wrap"><table class="data"><thead><tr><th class="num">Rank</th><th class="text">School</th>
          <th class="text">Council</th><th class="num">Children hurt</th><th class="num">Killed or seriously injured</th></tr></thead>
          <tbody>${meta.top.slice(0, 25).map((s) => `<tr><td class="num">${s.rank}</td><td class="text"><a href="${schoolLink(s.la_code, s.urn)}">${esc(s.name)}</a></td>
          <td class="text">${esc(s.la)}</td><td class="num">${fmt(s.c)}</td><td class="num">${fmt(s.k)}</td></tr>`).join("")}</tbody></table></div>
      </section>
      ${actionCards()}`;
    bindSearch("home-search");
    $("#council-pick").addEventListener("change", (event) => {
      if (event.target.value) window.location.hash = `#/council/${event.target.value}`;
    });
    const drawCharts = () => {
      barChart($("#hour-chart"), n.hourly_weekday, {
        labels: n.hourly_weekday.map((_, h) => hourLabel(h)), tickEvery: 6, bands: [[7.5, 9.5], [14.5, 17.5]],
        tip: (h, v) => `<strong>${hourLabel(h)} to ${hourLabel((h + 1) % 24)}</strong>${count(v, "child", "children")} hurt`,
      });
      barChart($("#imd-chart"), n.deprivation.map((v) => v ?? 0), {
        labels: n.deprivation.map((_, i) => String(i + 1)), format: (v) => `${Math.round(v)}%`,
        tip: (i, v) => `<strong>Decile ${i + 1}</strong>${v.toFixed(1)}% of children hurt near schools`,
      });
    };
    drawCharts();
    state.redraw = drawCharts;
  }

  function actionCards() {
    return `<section class="wrap section" aria-labelledby="act-title">
      <h2 id="act-title">What parents and schools can ask for</h2>
      <div class="cards">
        <article><h3>A School Street</h3><p>A timed closure of the road outside the school at the start and end of the day, so children can walk and cycle in without traffic. Councils run these under traffic orders.</p></article>
        <article><h3>20 mph limits</h3><p>Lower speeds make collisions less likely and less severe. Councils can set 20 mph limits and zones on the roads they manage.</p></article>
        <article><h3>Safer crossings and routes</h3><p>Zebra and signal crossings, wider pavements, and protected cycle routes on the ways children actually travel. Start by asking the council's road safety team to assess the area.</p></article>
      </div></section>`;
  }

  // ---------- school ----------
  async function renderSchool(code, urn) {
    view.innerHTML = '<p class="wrap loading">Loading the school…</p>';
    let council;
    try {
      council = await loadCouncil(code);
    } catch (error) {
      view.innerHTML = '<p class="wrap loading">We could not find that school. <a href="#/">Search again</a>.</p>';
      return;
    }
    const school = council.schools.find((item) => item.urn === urn);
    if (!school) {
      view.innerHTML = '<p class="wrap loading">We could not find that school. <a href="#/">Search again</a>.</p>';
      return;
    }
    const { meta } = state;
    document.title = `${school.name}: SchoolRadius`;
    const ages = school.low != null && school.high != null ? `Ages ${school.low}–${school.high}` : "";
    const address = [school.street, school.town, school.postcode].filter(Boolean).join(", ");
    const summary = school.c > 0 ?
      `Between ${yearsText()}, police recorded <strong>${count(school.c, "child", "children")}</strong> hurt walking or cycling within ${meta.radius} metres of this school${
      school.k ? `, <strong>${fmt(school.k)}</strong> of them killed or seriously injured` : ""}. That ranks it ${ordinal(school.rank)} of ${fmt(meta.schools)} schools in England and ${ordinal(school.rank_la)} of ${fmt(school.n_la)} in ${esc(council.name)}.` :
      `Police recorded no children hurt walking or cycling within ${meta.radius} metres of this school between ${yearsText()}. ${
      school.a ? `${count(school.a, "person", "people")} of other ages were hurt walking or cycling nearby.` : ""} Police data does not record near misses or the traffic that stops children walking at all.`;
    view.innerHTML = `
      <div class="wrap school-head">
        <p class="crumbs"><a href="#/">England</a> › <a href="#/council/${esc(council.code)}">${esc(council.name)}</a></p>
        <h1>${esc(school.name)}</h1>
        <p class="school-meta"><span class="badge">${esc(school.phase)}</span><span class="badge">${esc(school.sector)}</span>
          ${ages ? `<span>${ages}</span>` : ""}${school.pupils ? `<span>${fmt(school.pupils)} pupils</span>` : ""}<span>${esc(address)}</span></p>
        <p class="summary">${summary}</p>
        <div class="tiles">
          <div class="tile"><p class="label">Children hurt</p><p class="value">${fmt(school.c)}</p><p class="delta">${fmt(school.cp)} walking · ${fmt(school.cb)} cycling</p></div>
          <div class="tile"><p class="label">Killed or seriously injured</p><p class="value">${fmt(school.k)}</p><p class="delta">${school.f ? `including ${fmt(school.f)} killed` : "children"}</p></div>
          <div class="tile"><p class="label">On the school run</p><p class="value">${fmt(school.sr)}</p><p class="delta">weekdays 7:30–9:30am, 2:30–5:30pm</p></div>
          <div class="tile"><p class="label">People of all ages</p><p class="value">${fmt(school.a)}</p><p class="delta">hurt walking or cycling, ${fmt(school.ak)} seriously</p></div>
        </div>
        <figure class="chart-card map-card">
          <figcaption><strong>Where people were hurt within ${meta.radius} m</strong>
            <span>Each dot is a collision in which someone walking or cycling was hurt, ${meta.years[0]} to ${meta.years[meta.years.length - 1]}. Select a dot for details.</span></figcaption>
          <div class="map" id="map" role="region" aria-label="Map of collisions near the school"></div>
          <div class="map-tools">
            <div class="legend" aria-label="Legend"><span><i style="background:var(--sev-ksi)"></i>Child killed or seriously injured</span>
              <span><i style="background:var(--sev-slight)"></i>Child slightly injured</span>
              <span><i style="border:2px solid var(--adult);width:10px;height:10px"></i>Adults only</span></div>
            <div class="segmented" role="group" aria-label="Show"><button type="button" class="seg" data-show="children" aria-pressed="true">Children</button>
              <button type="button" class="seg" data-show="all" aria-pressed="false">All ages</button></div>
          </div>
        </figure>
        <div class="facts">
          <figure class="chart-card"><figcaption><strong>Children hurt each year</strong><span>Walking or cycling, within ${meta.radius} m</span></figcaption>
            <div class="chart" id="year-chart"></div></figure>
          <figure class="chart-card"><figcaption><strong>Roads where children were hurt</strong><span>Numbered roads only</span></figcaption>
            ${school.roads.length ? `<ul class="list-plain">${school.roads.map(([road, n]) => `<li><span>${esc(road)}</span><span>${count(n, "child", "children")}</span></li>`).join("")}</ul>` :
            '<p class="note">None of the children were hurt on a numbered (A, B or M) road.</p>'}</figure>
          <figure class="chart-card"><figcaption><strong>Speed limit where children were hurt</strong><span>Limit on the road at the collision</span></figcaption>
            <div class="chart" id="speed-chart"></div></figure>
        </div>
      </div>
      ${letterSection(school, council)}`;
    const incidents = school.inc.map((id) => council.incidents[id]);
    drawSchoolMap(school, incidents, "children");
    for (const button of document.querySelectorAll(".seg[data-show]")) {
      button.addEventListener("click", () => {
        for (const other of document.querySelectorAll(".seg[data-show]")) other.setAttribute("aria-pressed", String(other === button));
        drawSchoolMap(school, incidents, button.dataset.show);
      });
    }
    const drawCharts = () => {
      barChart($("#year-chart"), school.y, { labels: meta.years.map(String), height: 170 });
      barChart($("#speed-chart"), school.speed, { labels: ["20 mph", "30 mph", "40+ mph"], height: 170 });
    };
    drawCharts();
    state.redraw = drawCharts;
    bindLetter(school, council);
  }

  function destroyMap() {
    if (state.map) { state.map.remove(); state.map = null; }
  }
  function drawSchoolMap(school, incidents, show) {
    if (typeof L === "undefined") { $("#map").textContent = "The map could not be loaded."; return; }
    destroyMap();
    const map = L.map("map", { scrollWheelZoom: false }).setView([school.lat, school.lon], 15);
    state.map = map;
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    const accent = cssVar("--accent") || "#2a78d6";
    const circle = L.circle([school.lat, school.lon], { radius: state.meta.radius, color: accent, weight: 2, fillOpacity: 0.04 }).addTo(map);
    map.fitBounds(circle.getBounds(), { padding: [12, 12] });
    const ksi = cssVar("--sev-ksi") || "#b3261e";
    const slight = cssVar("--sev-slight") || "#f28b55";
    const adult = cssVar("--adult") || "#898781";
    const ordered = [...incidents].sort((a, b) => (b[7] > 0) - (a[7] > 0) || b[6] - a[6]);
    for (const item of ordered) {
      const [lat, lon, year, month, weekday, hour, severity, children, people, mode, road, speed] = item;
      if (lat == null || lon == null) continue;
      if (show === "children" && children === 0) continue;
      const style = children > 0 ?
        { radius: severity <= 2 ? 7 : 5.5, color: "#fff", weight: 1.5, fillColor: severity <= 2 ? ksi : slight, fillOpacity: 0.95 } :
        { radius: 5, color: adult, weight: 2, fill: false };
      const outcome = severity === 1 ? "killed" : severity === 2 ? "seriously injured" : "slightly injured";
      const how = mode === "both" ? "walking and cycling" : mode === "cyclist" ? "cycling" : "walking";
      const who = children > 0 ? `${count(children, "child", "children")}${people > children ? ` and ${count(people - children, "adult", "adults")}` : ""}` : count(people, "adult", "adults");
      const when = `${MONTHS[month - 1] || ""} ${year}${hour >= 0 ? `, ${weekday ? "weekday" : "weekend"} ${hourLabel(hour)}` : ""}`;
      const where = [road, speed ? `${speed} mph limit` : null].filter(Boolean).join(", ");
      L.circleMarker([lat, lon], style).addTo(map)
        .bindPopup(`<strong>${esc(who)} hurt ${how}</strong><br>Worst injury: ${outcome}<br>${esc(when)}${where ? `<br>${esc(where)}` : ""}`);
    }
    L.circleMarker([school.lat, school.lon], { radius: 9, color: "#fff", weight: 3, fillColor: accent, fillOpacity: 1 })
      .addTo(map).bindPopup(`<strong>${esc(school.name)}</strong>`);
  }

  // ---------- evidence letter ----------
  function letterSection(school) {
    return `<section class="wrap section letter" aria-labelledby="letter-title">
      <h2 id="letter-title">Ask the council to act</h2>
      <p class="section-lede">A letter to the council's road safety team, filled in with this school's figures. Add your details, check it, and send it yourself by email or post. SchoolRadius does not send or store anything.</p>
      <div class="letter-form">
        <div><label for="letter-name">Your name</label><input id="letter-name" type="text" autocomplete="name"></div>
        <div><label for="letter-role">You are writing as</label><select id="letter-role">
          <option>a parent of a pupil at the school</option><option>a local resident</option><option>a governor at the school</option>
          <option>a member of staff at the school</option><option>a pupil at the school</option></select></div>
      </div>
      <label class="visually-hidden" for="letter-text">Letter</label>
      <textarea id="letter-text" spellcheck="true"></textarea>
      <div class="letter-actions"><button type="button" class="button" id="letter-copy">Copy the letter</button>
        <button type="button" class="button secondary" id="letter-download">Download as a text file</button>
        <span class="note" id="letter-status" aria-live="polite"></span></div>
      <p class="note">Most roads near schools are managed by the local council. Motorways and major trunk roads are run by National Highways, and red routes in London by Transport for London.</p>
    </section>`;
  }
  function letterText(school, council, name, role) {
    const { meta } = state;
    const first = meta.years[0];
    const lastYear = meta.years[meta.years.length - 1];
    const address = [school.street, school.town, school.postcode].filter(Boolean).join(", ");
    const lines = [];
    lines.push(`To: Road Safety Team, ${council.name}`);
    lines.push(`Subject: Request for a road safety assessment around ${school.name}${school.postcode ? ` (${school.postcode})` : ""}`);
    lines.push("");
    lines.push("Dear Road Safety Team,");
    lines.push("");
    lines.push(`I am writing as ${role} about road safety around ${school.name}${address ? `, ${address}` : ""}.`);
    lines.push("");
    if (school.c > 0) {
      let facts = `Police-recorded road casualty data (STATS19), published by the Department for Transport, show that between ${first} and ${lastYear}, ${count(school.c, "child", "children")} aged under 16 ${school.c === 1 ? "was" : "were"} injured while walking or cycling within ${meta.radius} metres of the school.`;
      if (school.k) {
        facts += school.c === 1 ? " The child was killed or seriously injured." :
          ` ${fmt(school.k)} of them ${school.k === 1 ? "was" : "were"} killed or seriously injured.`;
      }
      if (school.sr) facts += ` ${fmt(school.sr)} of these injuries happened on weekdays during school-run hours (7:30 to 9:30am and 2:30 to 5:30pm).`;
      lines.push(facts);
      const extra = [];
      if (school.roads.length === 1) extra.push(`The numbered road with the most child casualties was the ${school.roads[0][0]} (${school.roads[0][1]}).`);
      else if (school.roads.length) extra.push(`The numbered roads with the most child casualties were ${school.roads.map(([road, n]) => `the ${road} (${n})`).join(", ").replace(/, ([^,]*)$/, " and $1")}.`);
      const fast = school.speed[1] + school.speed[2];
      if (fast) extra.push(`${fmt(fast)} of the children were hurt on roads with a speed limit of 30 mph or more.`);
      if (extra.length) { lines.push(""); lines.push(extra.join(" ")); }
    } else {
      lines.push(`Police-recorded road casualty data (STATS19), published by the Department for Transport, show no children injured walking or cycling within ${meta.radius} metres of the school between ${first} and ${lastYear}. Police data does not record near misses, or the traffic that stops families walking and cycling at all.`);
    }
    if (school.a > school.c) {
      lines.push("");
      lines.push(`In the same period, ${count(school.a, "person", "people")} of all ages ${school.a === 1 ? "was" : "were"} injured walking or cycling within ${meta.radius} metres of the school.`);
    }
    lines.push("");
    lines.push("The Department for Transport's child casualty factsheet (2025) reports that 70% of children aged 6 to 11 who were killed or seriously injured on the roads were within 500 metres of a school for their age.");
    lines.push("");
    lines.push("I would be grateful if the council would:");
    lines.push("1. assess the roads outside the school for a School Street, closing them to through traffic at the start and end of the school day;");
    lines.push("2. consider a 20 mph limit on the surrounding roads;");
    lines.push("3. review the crossings, junctions and pavements on the routes children use to reach the school; and");
    lines.push("4. share any collision analysis or plans the council already has for this area.");
    lines.push("");
    lines.push("Please could you let me know who is responsible for this area and what the next steps would be.");
    lines.push("");
    lines.push("Yours faithfully,");
    lines.push(name || "[Your name]");
    lines.push("");
    lines.push(`Sources: Department for Transport road casualty statistics (STATS19), ${first} to ${lastYear}; Department for Education, Get Information about Schools. Analysis by SchoolRadius (${window.location.origin}${window.location.pathname}${schoolLink(council.code, school.urn)}), an independent open-source project. Contains public sector information licensed under the Open Government Licence v3.0.`);
    return lines.join("\n");
  }
  function bindLetter(school, council) {
    const text = $("#letter-text");
    const nameInput = $("#letter-name");
    const role = $("#letter-role");
    let edited = false;
    const refresh = () => { if (!edited) text.value = letterText(school, council, nameInput.value.trim(), role.value); };
    text.addEventListener("input", () => { edited = true; });
    nameInput.addEventListener("input", () => { edited = false; refresh(); });
    role.addEventListener("change", () => { edited = false; refresh(); });
    refresh();
    $("#letter-copy").addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(text.value);
        $("#letter-status").textContent = "Copied. Check the details before you send it.";
      } catch (error) {
        text.select();
        $("#letter-status").textContent = "Press Ctrl+C (or ⌘C) to copy the selected letter.";
      }
    });
    $("#letter-download").addEventListener("click", () => {
      const blob = new Blob([text.value], { type: "text/plain;charset=utf-8" });
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `road-safety-letter-${school.urn}.txt`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
  }

  // ---------- councils ----------
  async function renderCouncil(code) {
    view.innerHTML = '<p class="wrap loading">Loading the council…</p>';
    let council;
    try {
      council = await loadCouncil(code);
    } catch (error) {
      view.innerHTML = '<p class="wrap loading">We could not find that council. <a href="#/councils">See all councils</a>.</p>';
      return;
    }
    document.title = `${council.name}: SchoolRadius`;
    const schools = [...council.schools].sort((a, b) => a.rank_la - b.rank_la || a.name.localeCompare(b.name));
    const total = schools.reduce((sum, s) => sum + s.c, 0);
    const ksi = schools.reduce((sum, s) => sum + s.k, 0);
    const withAny = schools.filter((s) => s.c > 0).length;
    const phases = [...new Set(schools.map((s) => s.phase))].sort();
    view.innerHTML = `<div class="wrap">
      <p class="crumbs"><a href="#/">England</a> › <a href="#/councils">Councils</a></p>
      <h1>${esc(council.name)}</h1>
      <p class="summary">${count(withAny, "school", "schools")} of ${fmt(schools.length)} had at least one child hurt walking or cycling within ${state.meta.radius} m between ${yearsText()}. Across the area's schools, ${count(total, "child was", "children were")} hurt near a school${ksi ? `, ${fmt(ksi)} killed or seriously injured` : ""}. A child hurt near two schools counts for both.</p>
      <div class="filter-row"><input id="council-filter" type="text" placeholder="Filter by school name" aria-label="Filter by school name">
        <select id="council-phase" aria-label="School type"><option value="">All types</option>${phases.map((p) => `<option>${esc(p)}</option>`).join("")}</select></div>
      <div class="table-wrap"><table class="data"><thead><tr><th class="num">Rank</th><th class="text">School</th><th class="text">Type</th>
        <th class="num">Children hurt</th><th class="num">Killed or seriously injured</th><th class="num">On the school run</th><th class="num">All ages</th></tr></thead>
        <tbody id="council-rows"></tbody></table></div></div>`;
    const draw = () => {
      const query = $("#council-filter").value.trim().toLowerCase();
      const phase = $("#council-phase").value;
      const rows = schools.filter((s) => (!query || s.name.toLowerCase().includes(query)) && (!phase || s.phase === phase));
      $("#council-rows").innerHTML = rows.map((s) => `<tr><td class="num">${s.rank_la}</td><td class="text"><a href="${schoolLink(council.code, s.urn)}">${esc(s.name)}</a></td>
        <td class="text">${esc(s.phase)}</td><td class="num">${fmt(s.c)}</td><td class="num">${fmt(s.k)}</td><td class="num">${fmt(s.sr)}</td><td class="num">${fmt(s.a)}</td></tr>`).join("") ||
        '<tr><td colspan="7">No schools match.</td></tr>';
    };
    $("#council-filter").addEventListener("input", draw);
    $("#council-phase").addEventListener("change", draw);
    draw();
    state.redraw = null;
  }

  function renderCouncils() {
    document.title = "Councils: SchoolRadius";
    const councils = state.meta.councils;
    view.innerHTML = `<div class="wrap"><p class="crumbs"><a href="#/">England</a></p><h1>Councils</h1>
      <p class="summary">Children hurt walking or cycling within ${state.meta.radius} m of schools in each local authority area, ${yearsText()}. A child hurt near two schools counts for both.</p>
      <div class="table-wrap"><table class="data"><thead><tr><th class="text">Council</th><th class="num">Schools</th>
        <th class="num">Schools with a child hurt nearby</th><th class="num">Children hurt near its schools</th></tr></thead><tbody>${
      councils.map((c) => `<tr><td class="text"><a href="#/council/${esc(c.code)}">${esc(c.name)}</a></td><td class="num">${fmt(c.schools)}</td>
        <td class="num">${fmt(c.with_any)}</td><td class="num">${fmt(c.c)}</td></tr>`).join("")}</tbody></table></div></div>`;
    state.redraw = null;
  }

  // ---------- method ----------
  function renderMethod() {
    document.title = "Method: SchoolRadius";
    const { meta } = state;
    const statusMark = (status) => ({ match: '<span class="check-ok">✓ matches</span>', close: '<span class="check-close">≈ within 1%</span>' })[status] ||
      '<span class="check-diff">≠ differs</span>';
    const totals = meta.checks.totals.map((c) => `<tr><td class="text">${esc(c.measure)}</td><td class="num">${fmt(c.published)}</td>
      <td class="num">${fmt(c.computed)}</td><td>${statusMark(c.status)}</td></tr>`).join("");
    const proximity = meta.checks.dft_proximity.map((c) => `<tr><td class="text">Aged ${esc(c.ages)}</td><td class="num">${c.published}%</td>
      <td class="num">${c.computed == null ? "–" : `${c.computed}%`}</td><td class="num">${fmt(c.casualties)}</td></tr>`).join("");
    view.innerHTML = `<div class="wrap prose"><h1>How SchoolRadius works</h1>
      <div class="method-grid"><div>
        <h3>Data</h3>
        <p>Road casualties come from the Department for Transport's police-recorded road casualty data (STATS19) for the latest five years, ${meta.years[0]} to ${meta.years[meta.years.length - 1]}. Schools come from the Department for Education's Get Information about Schools register: ${fmt(meta.schools)} open state-funded and independent schools in England that teach children of school age, with their grid references.</p>
        <h3>Method</h3>
        <ul>
          <li>Each collision and school has a British National Grid reference in metres. A k-d tree finds every collision within ${meta.radius} m in a straight line of each school.</li>
          <li>"Children" are casualties aged 0 to 15, the Department for Transport's definition. SchoolRadius counts children hurt walking or cycling, because they are the ones travelling to school on foot or by bike.</li>
          <li>"Killed or seriously injured" uses the severity the police recorded. School-run hours are weekdays 7:30 to 9:30am and 2:30 to 5:30pm; term dates are not taken into account.</li>
          <li>Schools are ranked by children hurt, then by those killed or seriously injured, then by people of all ages hurt walking or cycling. Schools with the same figures share a rank.</li>
        </ul>
        <h3>Limitations</h3>
        <ul>
          <li>Not every injury is reported to the police, especially slight ones, and near misses are never recorded.</li>
          <li>A busy road near a large school will see more casualties than a quiet one. The figures show where children are hurt, not whether a school or council is at fault.</li>
          <li>A collision near two schools counts for both. National totals count each child once.</li>
          <li>Schools that have closed since a collision are not included; schools that have opened are.</li>
        </ul>
      </div><div>
        <h3>Checked against the Department for Transport</h3>
        <p>Every build recomputes figures the Department for Transport has published, from the same files.</p>
        <table class="data"><thead><tr><th class="text">Great Britain, ${meta.checks.totals_year}</th><th class="num">Published</th><th class="num">SchoolRadius</th><th></th></tr></thead><tbody>${totals}</tbody></table>
        <p>The child casualty factsheet found that most children killed or seriously injured were close to a school for their age (straight-line distance to the nearest open school whose age range includes the child, England). SchoolRadius repeats that analysis for ${meta.years[0]} to ${meta.years[meta.years.length - 1]} using today's open schools:</p>
        <table class="data"><thead><tr><th class="text">Children killed or seriously injured</th><th class="num">DfT factsheet</th><th class="num">SchoolRadius</th><th class="num">Casualties</th></tr></thead><tbody>${proximity}</tbody></table>
        <p class="note">Sources: <a href="https://www.gov.uk/government/statistics/reported-road-casualties-great-britain-child-casualty-factsheet/reported-road-casualties-great-britain-child-casualty-factsheet-2025">Child casualty factsheet, 2025</a>; <a href="https://www.gov.uk/government/statistics/reported-road-casualties-great-britain-final-results-2025/rrcgb-2025-introduction-and-main-findings">Reported road casualties Great Britain 2025</a>; <a href="https://www.gov.uk/government/statistical-data-sets/road-safety-open-data">road safety open data</a>; <a href="https://get-information-schools.service.gov.uk/">Get Information about Schools</a>.</p>
      </div></div></div>`;
    state.redraw = null;
  }

  // ---------- startup ----------
  async function init() {
    try {
      state.meta = await getJSON("meta.json");
    } catch (error) {
      view.innerHTML = '<p class="wrap loading">The data could not be loaded. Please refresh the page in a moment.</p>';
      return;
    }
    const built = new Date(state.meta.generated_at);
    $("#generated").textContent = `Road casualty data ${state.meta.years[0]} to ${state.meta.years[state.meta.years.length - 1]}. Built ${
      built.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" })}.`;
    window.addEventListener("hashchange", () => { hideTip(); route(); window.scrollTo(0, 0); });
    let timer = null;
    window.addEventListener("resize", () => {
      clearTimeout(timer);
      timer = setTimeout(() => { if (state.redraw) state.redraw(); }, 150);
    });
    route();
  }
  function route() {
    const parts = window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
    destroyMap();
    state.redraw = null;
    document.title = "SchoolRadius: road danger around every school in England";
    if (parts[0] === "school" && parts.length >= 3) return renderSchool(parts[1], Number(parts[2]));
    if (parts[0] === "council" && parts[1]) return renderCouncil(parts[1]);
    if (parts[0] === "councils") return renderCouncils();
    if (parts[0] === "method") return renderMethod();
    return renderHome();
  }

  init();
})();
