(() => {
  const $ = (s) => document.querySelector(s);
  const NA = new Set(CONFIG.naValues.map((v) => v.toLowerCase()));
  const norm = (s) => (s ?? "").toString().trim().toLowerCase();
  const clean = (v) => { v = (v ?? "").toString().trim(); return NA.has(v.toLowerCase()) ? "" : v; };
  const key = (s) => clean(s).toUpperCase();

  const state = {
    tab: "clips",
    data: { clips: { headers: [], rows: [] }, bands: { headers: [], rows: [] } },
    showAlts: false,         // afficher aussi les « autres versions » d'une même chanson
    dateFrom: "", dateTo: "", // filtre de dates (AAAA-MM-JJ) de l'onglet Clips
    bandKey: "",            // groupe choisi depuis une fiche : n'affiche que ses clips
    bandIndex: new Map(),   // NOM -> ligne groupe
    clipsAllByBand: new Map(), // clé -> toutes les lignes, autres versions comprises
    clipsByBand: new Map(), // NOM -> [lignes clip]
    search: "", filters: {}, onlyFav: false, onlyMA: false,
    sort: { col: null, desc: false }, page: 1,
  };

  // ---------- Utilitaires ----------
  const col = (headers, name) => headers.find((h) => norm(h) === norm(name));
  // Le lien groupe <-> clip se fait UNIQUEMENT par l'ID Metal Archives (les homonymes existent).
  // ID vide = groupe absent de la table des groupes = pas de lien.
  const normId = (v) => clean(v).replace(/\s/g, "");
  const bandId = (row) => { const h = col(state.data.bands.headers, CONFIG.bands.maIdCol); return h ? normId(row[h]) : ""; };
  const clipId = (row) => { const h = col(state.data.clips.headers, CONFIG.clips.maIdCol); return h ? normId(row[h]) : ""; };
  const isHttp = (u) => /^https?:\/\//i.test(u || "");
  const bandName = (row) => {
    for (const c of CONFIG.bands.nameCols) { const h = col(state.data.bands.headers, c); if (h && clean(row[h])) return clean(row[h]); }
    return "";
  };
  const isFav = (row) => {
    const h = col(state.data.clips.headers, CONFIG.clips.favCol);
    if (!h) return false;
    const v = norm(clean(row[h]));
    return v !== "" && v !== "false" && v !== "0" && v !== "no" && v !== "non";
  };
  const ytId = (url) => {
    const m = url.match(/(?:youtu\.be\/|v=|\/embed\/|\/shorts\/)([\w-]{11})/);
    return m ? m[1] : null;
  };
  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  // Clip sans lien en base : lien vers une recherche YouTube (groupe + titre)
  const hasUrl = (row) => /^https?:/i.test(clean(row[col(state.data.clips.headers, CONFIG.clips.urlCol)]));
  const searchLink = (row) => {
    const h = state.data.clips.headers, c = CONFIG.clips;
    const q = [clean(row[col(h, c.bandCol)]), clean(row[col(h, c.titleCol)])].filter(Boolean).join(" ");
    const url = "https://www.youtube.com/results?search_query=" + encodeURIComponent(q);
    return `<a class="nosearch" href="${esc(url)}" target="_blank" rel="noopener" title="Cette vidéo n'est pas encore en base. Ce lien ouvre une recherche YouTube qui devrait donner le bon résultat.">🔍 Pas encore en base</a>`;
  };

  function parseUrl(url, allowEmpty) {
    return new Promise((resolve, reject) => {
      Papa.parse(encodeURI(url), {
        download: true, header: true, skipEmptyLines: "greedy",
        complete: (r) => (r.meta.fields && r.meta.fields.length > 1 && (r.data.length || allowEmpty))
          ? resolve({ headers: r.meta.fields, rows: r.data }) : reject(new Error("fichier vide ou invalide : " + url)),
        error: reject,
      });
    });
  }
  // essaie la source principale, puis le fichier de secours
  async function load(cfg) {
    try { return await parseUrl(cfg.file, cfg.allowEmpty); }
    catch (e) { if (!cfg.fallback) throw e; console.warn("Source principale indisponible, utilisation du secours", e); return parseUrl(cfg.fallback, cfg.allowEmpty); }
  }

  // ---------- Metal Archives ----------
  // Le fichier ma_cache.json est rempli par tools/update_ma_cache.py (voir le README).
  // Pour chaque groupe dont l'ID est dans ce fichier, les infos de Metal Archives remplacent
  // celles de la feuille ; sinon (pas d'ID, groupe introuvable) la feuille est conservée.
  async function applyMetalArchives() {
    if (!CONFIG.maCacheFile || !CONFIG.bands.maFields) return;
    let cache = {};
    try {
      const r = await fetch(CONFIG.maCacheFile, { cache: "no-cache" });
      if (r.ok) cache = await r.json();
    } catch (e) { console.warn("ma_cache.json indisponible : infos de la feuille uniquement", e); return; }
    const bh = state.data.bands.headers;
    let idH = col(bh, CONFIG.bands.maIdCol);
    if (!idH) { idH = CONFIG.bands.maIdCol; bh.push(idH); }
    const fields = CONFIG.bands.maFields;
    for (const name of Object.keys(fields)) if (!col(bh, name)) bh.push(name);   // colonnes que la feuille n'a pas (Status, Label…)
    for (const r of state.data.bands.rows) {
      const rec = cache[normId(r[idH])];
      if (!rec || rec.error) continue;
      for (const [name, key] of Object.entries(fields)) {
        const v = rec[key];
        if (v !== undefined && v !== null && String(v).trim() !== "") r[col(bh, name)] = String(v);
      }
      r.__ma = rec.checked || true;
    }
    // ID présent sur un clip mais groupe absent de la table des groupes : on crée la fiche depuis Metal Archives
    const known = new Set(state.data.bands.rows.map((r) => normId(r[idH])));
    const clipIdH = col(state.data.clips.headers, CONFIG.clips.maIdCol), clipBandH = col(state.data.clips.headers, CONFIG.clips.bandCol);
    const nameHdr = col(bh, CONFIG.bands.nameCols[0]) || CONFIG.bands.nameCols[0];
    if (clipIdH && !col(bh, CONFIG.bands.nameCols[0])) bh.push(nameHdr);
    for (const c of state.data.clips.rows) {
      const id = normId(c[clipIdH]), rec = cache[id];
      if (!id || known.has(id) || !rec || rec.error) continue;
      known.add(id);
      const r = {};
      r[idH] = id;
      r[nameHdr] = clean(c[clipBandH]) || rec.name || id;
      for (const [name, key] of Object.entries(fields)) {
        const v = rec[key];
        if (v !== undefined && v !== null && String(v).trim() !== "") r[col(bh, name)] = String(v);
      }
      r.__ma = rec.checked || true;
      state.data.bands.rows.push(r);
    }
  }

  // ---------- Date et durée YouTube (data/yt_cache.json, rempli par tools/update_yt_cache.py) ----------
  const MONTHS_FR = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
  const YT_ID = /(?:youtu\.be\/|youtube(?:-nocookie)?\.com\/(?:watch\?(?:[^#]*&)?v=|shorts\/|embed\/|live\/|v\/))([A-Za-z0-9_-]{11})/;
  const fmtDate = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || ""); return m ? `${+m[3]} ${MONTHS_FR[+m[2] - 1]} ${m[1]}` : ""; };
  const fmtDuration = (s) => {
    s = Math.round(+s); if (!(s > 0)) return "";
    const h = Math.floor(s / 3600), mi = Math.floor((s % 3600) / 60), se = s % 60, p = (n) => String(n).padStart(2, "0");
    return h ? `${h}:${p(mi)}:${p(se)}` : `${p(mi)}:${p(se)}`;
  };
  async function applyYouTube() {
    if (!CONFIG.ytCacheFile) return;
    let cache = {};
    try {
      const r = await fetch(CONFIG.ytCacheFile, { cache: "no-cache" });
      if (r.ok) cache = await r.json();
    } catch (e) { console.warn("yt_cache.json indisponible", e); return; }
    const h = state.data.clips.headers, urlH = col(h, CONFIG.clips.urlCol);
    if (!urlH) return;
    const dH = CONFIG.ytDateCol && col(h, CONFIG.ytDateCol), tH = CONFIG.ytDurationCol && col(h, CONFIG.ytDurationCol);
    for (const r of state.data.clips.rows) {
      const m = YT_ID.exec(clean(r[urlH]));
      const rec = m && cache[m[1]];
      if (!rec || rec.error) continue;
      if (dH && !clean(r[dH]) && rec.date) r[dH] = fmtDate(rec.date);
      if (tH && !clean(r[tH]) && rec.duration) r[tH] = fmtDuration(rec.duration);
    }
  }

  // ---------- Initialisation ----------
  async function init() {
    $("#status").textContent = "Chargement…";
    try {
      const [clips, bands] = await Promise.all([load(CONFIG.clips), load(CONFIG.bands)]);
      state.data.clips = clips; state.data.bands = bands;
    } catch (e) {
      // on montre la vue tableau pour que le message d'erreur soit visible
      document.querySelectorAll(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "view-table"));
      $("#status").textContent = "Impossible de charger les CSV : " + e;
      return;
    }
    state.data.shorts = { headers: [], rows: [] };         // facultatif : un fichier absent ne bloque rien
    if (CONFIG.shorts && CONFIG.shorts.file) {
      try { state.data.shorts = await parseUrl(CONFIG.shorts.file, true); } catch (e) { console.info("Pas de Shorts :", e.message || e); }
    }
    // ignore les lignes sans nom de groupe (ex. ligne vide remplie de #N/A)
    const bandH = col(state.data.clips.headers, CONFIG.clips.bandCol);
    state.data.clips.rows = state.data.clips.rows.filter((r) => clean(r[bandH]));
    // « autres versions » : même groupe + même chanson (colonne ALT OF = lien de la vidéo mise en avant)
    state.data.clips.alts = [];
    const altH = col(state.data.clips.headers, "ALT OF"), urlH0 = col(state.data.clips.headers, CONFIG.clips.urlCol);
    if (altH && urlH0) {
      const byUrl = new Map(state.data.clips.rows.map((r) => [clean(r[urlH0]), r]));
      const main = [];
      for (const r of state.data.clips.rows) {
        const m = byUrl.get(clean(r[altH]));
        if (clean(r[altH]) && m) { r.__altOf = m; (m.__alts ||= []).push(r); state.data.clips.alts.push(r); } else main.push(r);
      }
      state.data.clips.all = state.data.clips.rows;
      state.data.clips.rows = main;
    }
    const nameH = CONFIG.bands.nameCols.map((c) => col(state.data.bands.headers, c)).filter(Boolean);
    state.data.bands.rows = state.data.bands.rows.filter((r) => nameH.some((h) => clean(r[h])));
    await applyYouTube();
    // infos Metal Archives (data/ma_cache.json) : prioritaires sur la feuille quand l'ID est connu
    await applyMetalArchives();
    // index des groupes
    // (un groupe sans ID reçoit une clé unique : il s'affiche, mais aucun clip ne peut s'y rattacher)
    state.data.bands.rows.forEach((r, i) => { r.__k = bandId(r) || "row-" + i; state.bandIndex.set(r.__k, r); });
    // clips par groupe + compléments depuis les groupes
    for (const r of state.data.clips.rows.concat(state.data.clips.alts)) {
      const k = clipId(r);
      r.__k = state.bandIndex.has(k) ? k : "";
      if (!r.__k) continue;
      (state.clipsAllByBand.get(k) || state.clipsAllByBand.set(k, []).get(k)).push(r);     // avec les autres versions (pour les totaux)
      if (!r.__altOf) {
        if (!state.clipsByBand.has(k)) state.clipsByBand.set(k, []);
        state.clipsByBand.get(k).push(r);
      }
      const b = state.bandIndex.get(k);
      if (b) for (const [cc, bc] of Object.entries(CONFIG.clips.fillFromBands)) {
        const ch = col(state.data.clips.headers, cc), bh = col(state.data.bands.headers, bc);
        if (ch && bh && !clean(r[ch]) && clean(b[bh])) r[ch] = b[bh];
      }
    }
    if (CONFIG.shorts) {
      const sh = state.data.shorts, idH = col(sh.headers, CONFIG.shorts.maIdCol);
      for (const r of sh.rows) { const id = idH ? normId(r[idH]) : ""; r.__k = state.bandIndex.has(id) ? id : ""; }
    }
    await loadProfiles();
    $("#count-clips").textContent = (state.data.clips.all || state.data.clips.rows).length; // total réel, doublons compris
    $("#count-bands").textContent = state.data.bands.rows.length;
    bindEvents();
    const fromHash = (location.hash || "").slice(1);
    switchTab(TABS.includes(fromHash) ? fromHash : "home");
  }

  // ---------- Profils (data/profiles.json, modifié depuis la revue : pas de connexion, juste un choix de profil) ----------
  // Rien de secret dans ce fichier : pseudo, identifiant et favoris (groupes par ID, styles, pays). Le profil choisi est retenu dans ce navigateur.
  async function loadProfiles() {
    state.profiles = []; state.profile = null;
    try {
      const r = await fetch(CONFIG.profilesFile || "data/profiles.json", { cache: "no-cache" });
      if (r.ok) state.profiles = ((await r.json()).profiles || []).filter((p) => p && p.id && p.pseudo);
    } catch (e) { console.info("Pas de profils :", e.message || e); }
    let saved = ""; try { saved = localStorage.getItem("mc_profile") || ""; } catch (e) { /* sans importance */ }
    state.profile = state.profiles.find((p) => p.id === saved) || null;
    const box = $("#profile-box"), sel = $("#profile-sel");
    if (!box || !state.profiles.length) return;            // aucun profil : le menu n'apparaît pas
    sel.innerHTML = `<option value="">Non connecté</option>` + state.profiles.map((p) => `<option value="${esc(p.id)}">${esc(p.pseudo)}</option>`).join("");
    sel.value = state.profile ? state.profile.id : "";
    box.classList.remove("hidden");
    sel.addEventListener("change", () => {
      state.profile = state.profiles.find((p) => p.id === sel.value) || null;
      try { localStorage.setItem("mc_profile", sel.value); } catch (e) { /* sans importance */ }
      if (state.tab === "home" && window.VIEWS && window.VIEWS.home) window.VIEWS.home.show();
    });
  }

  // ---------- Événements ----------
  function bindEvents() {
    document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => switchTab(b.dataset.tab)));
    let t; $("#search").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { state.search = e.target.value; state.page = 1; render(); }, 150); });
    $("#show-alts").checked = state.showAlts;   // le navigateur restaure parfois la case cochée après un rechargement : on force l'état par défaut
    $("#show-alts").addEventListener("change", (e) => { state.showAlts = e.target.checked; state.page = 1; render(); });
    $("#status").addEventListener("click", (e) => {      // lien du message de résultats : bascule « Autres versions »
      if (!e.target.closest("[data-toggle-alts]")) return;
      state.showAlts = !state.showAlts; $("#show-alts").checked = state.showAlts; state.page = 1; render();
    });
    $("#only-fav").addEventListener("change", (e) => { state.onlyFav = e.target.checked; state.page = 1; render(); });
    $("#only-ma").checked = false;
    $("#only-ma").addEventListener("change", (e) => { state.onlyMA = e.target.checked; state.page = 1; render(); });
    $("#plist-all").addEventListener("click", () => {
      const max = CONFIG.playlistBatch || 50;
      if (window.PLAYER) window.PLAYER.addMany(filtered(), max);
    });
    $("#reset").addEventListener("click", () => { state.search = ""; state.filters = {}; state.onlyFav = false; state.onlyMA = false; $("#only-ma").checked = false; state.sort = defaultSort(state.tab); $("#search").value = ""; $("#only-fav").checked = false; state.showAlts = false; $("#show-alts").checked = false; state.dateFrom = state.dateTo = ""; state.bandKey = ""; buildFilters(); state.page = 1; render(); });
    bindDateBar();
    $("#modal-close").addEventListener("click", closeModal);
    $("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") closeModal(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });
  }

  function defaultSort(tab) {
    const ds = CONFIG[tab].defaultSort, dh = ds && col(state.data[tab].headers, ds.col);
    return dh ? { col: dh, desc: !!ds.desc } : { col: null, desc: false };
  }

  const lab = (h) => { const L = CONFIG.labels || {}, k = Object.keys(L).find((x) => norm(x) === norm(h)); return k ? L[k] : h; };
  const TABS = ["home", "clips", "bands", "map", "games"];
  const maUrl = (id) => `https://www.metal-archives.com/bands/_/${id}`;
  // bouton « Powered by Metal Archives » (même style partout : carte, fiche, lecteur, pied de page) ; rien si le groupe n'a pas de fiche
  const maBtn = (id, name, cls = "") => /^\d+$/.test(String(id || "")) ? `<a class="bma ${cls}" href="${maUrl(id)}" target="_blank" rel="noopener" title="Voir la fiche de ${esc(name)} sur Metal Archives"><span class="bma-orn">✠</span><span class="bma-by">Powered by</span><span class="bma-name">Metal Archives</span><span class="bma-go">↗</span></a>` : "";
  const isTable = (tab) => tab === "clips" || tab === "bands";

  // ouvre l'onglet Groupes avec des filtres préremplis, ex. { "Country of origin": "France" }
  function gotoBands(filters) {
    closeModal();
    switchTab("bands");
    for (const [name, val] of Object.entries(filters || {})) {
      const h = col(state.data.bands.headers, name);
      if (h) state.filters[h] = Array.isArray(val) ? val : [val];
    }
    buildFilters(); render();
  }

  // ouvre l'onglet Clips avec uniquement les clips d'un groupe (clé = ID du groupe)
  function gotoClips(bandKey) {
    closeModal();
    switchTab("clips");
    state.bandKey = bandKey || "";
    state.showAlts = false; $("#show-alts").checked = false;
    buildFilters(); render();
    window.scrollTo(0, 0);
  }

  // ---------- Filtre de dates ----------
  const dayUTC = (d) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
  const isoOf = (ms) => new Date(ms).toISOString().slice(0, 10);
  const isoToMs = (iso) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || ""); return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : null; };
  function presetRange(btn) {
    const t = dayUTC(new Date());
    if (btn.dataset.year) return [isoOf(Date.UTC(new Date().getFullYear(), 0, 1)), isoOf(t)];
    return [isoOf(t - 86400000 * +btn.dataset.days), isoOf(t)];
  }
  function syncDateBar() {
    const bar = $("#datebar"), on = state.tab === "clips" && !!col(state.data.clips.headers, CONFIG.clips.dateCol);
    bar.classList.toggle("hidden", !on);
    $("#plist-all").classList.toggle("hidden", state.tab !== "clips");
    $("#date-from").value = state.dateFrom; $("#date-to").value = state.dateTo;
    bar.querySelectorAll("#date-quick button").forEach((b) => {
      const [f, t] = presetRange(b);
      b.classList.toggle("on", state.dateFrom === f && state.dateTo === t);
    });
  }
  function bindDateBar() {
    const apply = () => { state.page = 1; render(); };
    $("#date-from").addEventListener("change", (e) => { state.dateFrom = e.target.value; apply(); });
    $("#date-to").addEventListener("change", (e) => { state.dateTo = e.target.value; apply(); });
    $("#date-clear").addEventListener("click", () => { state.dateFrom = state.dateTo = ""; apply(); });
    $("#date-quick").addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      [state.dateFrom, state.dateTo] = presetRange(b); apply();
    });
  }

  function switchTab(tab) {
    // les autres pages peuvent couper ce qu'elles font (ex. le son du jeu « Quel morceau ? »)
    if (window.VIEWS) for (const [name, v] of Object.entries(window.VIEWS)) if (name !== tab && v.hide) v.hide();
    // quelle vue afficher ?
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    const viewId = "view-" + (isTable(tab) ? "table" : tab);
    document.querySelectorAll(".view").forEach((v) => v.classList.toggle("hidden", v.id !== viewId));
    try { history.replaceState(null, "", "#" + tab); } catch (e) { /* sans importance */ }
    if (!isTable(tab)) {
      state.tab = tab;
      window.scrollTo(0, 0);
      if (window.VIEWS && window.VIEWS[tab]) window.VIEWS[tab].show();
      return;
    }
    state.tab = tab; state.search = ""; state.filters = {}; state.onlyFav = false; state.onlyMA = false; state.page = 1;
    $("#only-ma").checked = false; $("#only-ma-label").style.display = tab === "bands" ? "" : "none";
    if (tab === "bands") $("#ma-count").textContent = "· " + state.data.bands.rows.filter((r) => /^\d+$/.test(r.__k)).length.toLocaleString("fr-FR");
    state.dateFrom = state.dateTo = ""; state.bandKey = "";
    state.sort = defaultSort(tab);
    $("#search").value = ""; $("#only-fav").checked = false;
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
    $("#only-fav").parentElement.style.display = tab === "clips" && col(state.data.clips.headers, CONFIG.clips.favCol) ? "" : "none";
    buildFilters();
    render();
  }

  // liste déroulante à choix multiples : plusieurs valeurs d'un même filtre = « ou » ; filtres différents = « et »
  function multiSelect(label, values, h) {
    const wrap = document.createElement("div"); wrap.className = "ms";
    const btn = document.createElement("button"); btn.type = "button"; btn.className = "ms-btn";
    const panel = document.createElement("div"); panel.className = "ms-panel hidden";
    const sel = () => state.filters[h] = (Array.isArray(state.filters[h]) ? state.filters[h] : state.filters[h] ? [state.filters[h]] : []);
    const title = () => { const n = sel().length; btn.textContent = `${label} : ${n === 0 ? "tous" : n === 1 ? sel()[0] : n + " choix"}`; btn.classList.toggle("on", n > 0); };
    panel.innerHTML = `<input type="search" class="ms-q" placeholder="Rechercher…" autocomplete="off"><div class="ms-bar"><button type="button" class="ghost ms-clear">Tout effacer</button></div><div class="ms-list"></div>`;
    const list = panel.querySelector(".ms-list"), q = panel.querySelector(".ms-q");
    values.forEach((v) => {
      const lb = document.createElement("label"); lb.className = "ms-opt"; lb.dataset.v = norm(v);
      const cb = document.createElement("input"); cb.type = "checkbox"; cb.value = v; cb.checked = sel().includes(v);
      cb.addEventListener("change", () => { state.filters[h] = cb.checked ? [...sel(), v] : sel().filter((x) => x !== v); title(); state.page = 1; render(); });
      lb.append(cb, document.createTextNode(" " + v)); list.appendChild(lb);
    });
    q.addEventListener("input", () => { const t = norm(q.value); list.querySelectorAll(".ms-opt").forEach((o) => { o.style.display = !t || o.dataset.v.includes(t) ? "" : "none"; }); });
    panel.querySelector(".ms-clear").addEventListener("click", () => { state.filters[h] = []; list.querySelectorAll("input").forEach((c) => { c.checked = false; }); title(); state.page = 1; render(); });
    btn.addEventListener("click", () => {
      const open = panel.classList.contains("hidden");
      document.querySelectorAll(".ms-panel").forEach((p) => p.classList.add("hidden"));
      panel.classList.toggle("hidden", !open);
      if (open) { q.value = ""; q.dispatchEvent(new Event("input")); q.focus({ preventScroll: true }); }
    });
    title(); wrap.append(btn, panel); return wrap;
  }
  document.addEventListener("click", (e) => { if (!e.target.closest(".ms")) document.querySelectorAll(".ms-panel").forEach((p) => p.classList.add("hidden")); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") document.querySelectorAll(".ms-panel").forEach((p) => p.classList.add("hidden")); });

  function buildFilters() {
    const cfg = CONFIG[state.tab], { headers, rows } = state.data[state.tab];
    const box = $("#filters"); box.innerHTML = "";
    if (state.tab === "clips" && state.bandKey) {
      const b = state.bandIndex.get(state.bandKey), chip = document.createElement("span");
      chip.className = "bandchip";
      chip.innerHTML = `Groupe : ${esc(b ? bandName(b) : state.bandKey)} <button title="Voir tous les groupes" aria-label="Retirer le filtre groupe">×</button>`;
      chip.querySelector("button").onclick = () => { state.bandKey = ""; state.page = 1; buildFilters(); render(); };
      box.appendChild(chip);
    }
    for (const f of cfg.filters) {
      const h = col(headers, f.col); if (!h) continue;
      const set = new Set();
      for (const r of rows) {
        const v = clean(r[h]); if (!v) continue;
        (f.split ? v.split(f.split) : [v]).forEach((x) => { x = x.trim(); if (x) set.add(x); });
      }
      box.appendChild(multiSelect(lab(h), [...set].sort((a, b) => a.localeCompare(b)), h));
    }
  }

  // ---------- Filtrage / tri ----------
  // valeur numérique pour le tri : nombre, durée mm:ss / h:mm:ss, date "1 juil. 2026" ; sinon null
  const MONTHS = ["janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov", "déc"];
  function sortNum(v) {
    if (/^-?\d+([.,]\d+)?$/.test(v)) return parseFloat(v.replace(",", "."));
    if (/^\d{1,2}(:\d{2}){1,2}$/.test(v)) return v.split(":").reduce((a, n) => a * 60 + +n, 0);
    const m = v.match(/^(\d{1,2})\s+([^\s\d.]+)\.?\s+(\d{4})$/);
    if (m) {
      const mi = MONTHS.findIndex((x) => m[2].toLowerCase().startsWith(x));
      if (mi >= 0) return Date.UTC(+m[3], mi, +m[1]);
    }
    return null;
  }

  const nbVids = (r) => (state.clipsByBand.get(r.__k) || []).filter((c) => !c.__altOf).length;
  const nbAll = (r) => (state.clipsAllByBand.get(r.__k) || []).length;        // doublons (autres versions) compris
  const sv = (r, c) => (c === "__nv" ? String(nbAll(r)) : clean(r[c]));
  function filtered() {
    const cfg = CONFIG[state.tab], { headers } = state.data[state.tab];
    const rows = state.tab === "clips" && state.showAlts && state.data.clips.all ? state.data.clips.all : state.data[state.tab].rows;
    const q = norm(state.search);
    const favH = col(state.data.clips.headers, CONFIG.clips.favCol);
    const dateH = state.tab === "clips" ? col(headers, CONFIG.clips.dateCol) : "";
    const d1 = isoToMs(state.dateFrom), d2 = isoToMs(state.dateTo);
    let out = rows.filter((r) => {
      if (state.tab === "clips" && state.onlyFav && favH && !isFav(r)) return false;
      if (state.tab === "bands" && state.onlyMA && !/^\d+$/.test(r.__k)) return false;      // groupes qui ont une fiche Metal Archives
      if (state.tab === "clips" && state.bandKey && r.__k !== state.bandKey) return false;
      if (dateH && (d1 !== null || d2 !== null)) {
        const t = sortNum(clean(r[dateH]));
        if (t === null || (d1 !== null && t < d1) || (d2 !== null && t > d2)) return false;
      }
      for (const [h, v] of Object.entries(state.filters)) {
        const vs = Array.isArray(v) ? v : v ? [v] : [];
        if (!vs.length) continue;
        const f = cfg.filters.find((x) => norm(x.col) === norm(h));
        const cell = clean(r[h]);
        const parts = f && f.split ? cell.split(f.split).map((x) => x.trim()) : [cell];
        if (!vs.some((x) => parts.includes(x))) return false;
      }
      if (q) return headers.some((h) => norm(clean(r[h])).includes(q));
      return true;
    });
    const { col: sc, desc } = state.sort;
    if (sc) {
      out = out.slice().sort((a, b) => {
        const x = sv(a, sc), y = sv(b, sc);
        if (!x && y) return 1; if (x && !y) return -1;
        const nx = sortNum(x), ny = sortNum(y);
        const c = nx !== null && ny !== null ? nx - ny : x.localeCompare(y, undefined, { numeric: true });
        return desc ? -c : c;
      });
    }
    return out;
  }

  // ---------- Rendu ----------
  function visibleHeaders() {
    const cfg = CONFIG[state.tab];
    const hidden = new Set(cfg.hide.map(norm));
    const hs = state.data[state.tab].headers.filter((h) => !hidden.has(norm(h)) && !/^column \d+$/i.test(h) || (state.tab === "bands" && CONFIG.bands.nameCols.some((c) => norm(c) === norm(h))));
    if (state.tab === "bands" && (CONFIG.bands.social || []).length) hs.push(SOCIAL_COL);     // colonne virtuelle d'icônes
    return hs;
  }

  // ---------- Réseaux sociaux (icônes) ----------
  const SOCIAL_COL = "Réseaux";
  function socialHtml(row, withNames) {
    const bh = state.data.bands.headers, out = [];
    for (const [colName, cls, label, txt] of CONFIG.bands.social || []) {
      const h = col(bh, colName), url = h ? clean(row[h]) : "";
      if (/^https?:\/\//i.test(url)) out.push(`<a class="soc ${cls}" href="${esc(url)}" target="_blank" rel="noopener" title="${esc(label)}">${esc(txt)}${withNames ? `<span>${esc(label)}</span>` : ""}</a>`);
    }
    return out.length ? `<span class="socs${withNames ? " socs-big" : ""}">${out.join("")}</span>` : "";
  }

  function cellHTML(h, row) {
    if (state.tab === "bands" && h === SOCIAL_COL) return socialHtml(row, false);
    const v = clean(row[h]);
    const cfg = CONFIG[state.tab];
    if (state.tab === "clips" && norm(h) === norm(cfg.urlCol) && !/^https?:/i.test(v)) return searchLink(row);
    if (!v) return "";
    if (state.tab === "clips") {
      if (norm(h) === norm(cfg.urlCol) && /^https?:/i.test(v)) return `<button class="play" data-clip="${esc(v)}" title="Lire">▶</button><button class="qbtn" data-q="1" title="Ajouter à la playlist">+</button>`;
      if (norm(h) === norm(cfg.bandCol)) return row.__k ? `<button class="link-btn" data-band="${esc(row.__k)}">${esc(v)}</button>` : esc(v);
      if (norm(h) === norm(cfg.favCol)) return isFav(row) ? '<span class="star">★</span>' : "";
    }
    if (state.tab === "bands" && CONFIG.bands.nameCols.some((c) => norm(c) === norm(h))) return `<button class="link-btn" data-band="${esc(row.__k)}">${esc(v)}</button>`;
    if (/^https?:/i.test(v)) return `<a href="${esc(v)}" target="_blank" rel="noopener">lien</a>`;
    return v.split("\n").map((x) => `<span class="multi">${esc(x)}</span>`).join("");
  }

  // ---------- Vues YouTube ----------
  function fmtViews(n) {
    if (!(n >= 0)) return "";
    if (n < 1000) return String(n);
    const f = (x) => (x >= 10 ? Math.round(x) : Math.round(x * 10) / 10).toString().replace(".", ",");
    return n < 1e6 ? f(n / 1e3) + " k" : f(n / 1e6) + " M";
  }
  function agoFr(iso) {
    const t = isoToMs(iso); if (t === null) return "";
    const d = Math.max(0, Math.round((dayUTC(new Date()) - t) / 864e5));
    if (d === 0) return "aujourd'hui"; if (d === 1) return "hier";
    if (d < 14) return `il y a ${d} jours`;
    if (d < 60) return `il y a ${Math.round(d / 7)} semaines`;
    return `il y a ${Math.round(d / 30)} mois`;
  }
  const rowViews = (r) => { const h = col(state.data.clips.headers, "VIEWS"), v = h ? parseInt(clean(r[h]), 10) : NaN; return Number.isFinite(v) && v >= 0 ? v : null; };
  function viewsChip(r) {
    const n = rowViews(r); if (n === null) return "";
    const d = clean(r[col(state.data.clips.headers, "VIEWS DATE")] || ""); let tip = d ? "Mis à jour " + agoFr(d) : "";
    // prochaine mise à jour estimée : vidéo < 30 j → chaque jour, < 1 an → chaque semaine, sinon chaque mois
    const t0 = isoToMs(d), pub = sortNum(clean(r[col(state.data.clips.headers, CONFIG.clips.dateCol)] || ""));
    if (t0 !== null) {
      const age = pub !== null && pub > 1e11 ? (Date.now() - pub) / 864e5 : 9999, every = age < 30 ? 1 : age < 365 ? 7 : 30;
      const days = Math.ceil((t0 + every * 864e5 - Date.now()) / 864e5);
      tip += days <= 0 ? " · prochaine mise à jour : très bientôt" : days === 1 ? " · prochaine mise à jour : demain" : ` · prochaine mise à jour : dans ~${days} jours`;
    }
    return `<span class="cc cviews" tabindex="0" ${tip ? `title="${esc(tip)}" data-age="${esc(tip)}"` : ""}>👁 ${fmtViews(n)}</span>`;
  }

  // ---------- Clips : cartes (miniature + infos sur 2 lignes) ----------
  const SORTS = ["DATE", "VIEWS", "BAND", "SONG", "COUNTRY", "VIDEO'S TYPE", "CHANNEL", "DURATION"];
  function syncSortBar() {
    const box = $("#sortbox"); if (!box) return;
    box.style.display = state.tab === "clips" || state.tab === "bands" ? "" : "none";
    const al = $("#alts-label"); if (al) al.style.display = state.tab === "clips" && state.data.clips.alts && state.data.clips.alts.length ? "" : "none";
    if (state.tab !== "clips" && state.tab !== "bands") return;
    const sel = $("#sort-sel"), hs = state.data.clips.headers;
    if (sel.dataset.tab !== state.tab) {
      sel.dataset.tab = state.tab; sel.innerHTML = "";
      if (state.tab === "bands") {
        const bh = state.data.bands.headers;
        for (const [n, l] of [["Band", "Nom"], ["Country of origin", "Pays"], ["Formed in", "Formé en"], ["Genre", "Genre"], ["__nv", "Nombre de vidéos"]]) { const h = n === "__nv" ? n : col(bh, n); if (h) sel.add(new Option(l, h)); }
      } else for (const n of SORTS) { const h = col(hs, n); if (h) sel.add(new Option(n === "BAND" ? "Groupe" : n === "SONG" ? "Titre" : n === "DATE" ? "Date" : n === "VIEWS" ? "Vues" : n === "COUNTRY" ? "Pays" : n === "VIDEO'S TYPE" ? "Type" : n === "CHANNEL" ? "Chaîne" : "Durée", h)); }
    }
    if (!sel.onchange) {
      sel.onchange = () => { state.sort = { col: sel.value, desc: state.sort.desc }; state.page = 1; render(); };
      $("#sort-dir").onclick = () => { state.sort = { col: state.sort.col, desc: !state.sort.desc }; render(); };
    }
    if (state.sort.col) sel.value = state.sort.col;
    $("#sort-dir").textContent = state.sort.desc ? "↓ décroissant" : "↑ croissant";
  }

  function kindClass(t) {
    t = t.toLowerCase();
    return /official|clip/.test(t) ? "k-off" : /lyric/.test(t) ? "k-lyr" : /live|concert|session/.test(t) ? "k-live" : /visual|playthrough|video/.test(t) ? "k-vid" : "k-oth";
  }
  function clipCard(r, i) {
    const c = CONFIG.clips, h = state.data.clips.headers, g = (n) => { const k = col(h, n); return k ? clean(r[k]) : ""; };
    const url = g(c.urlCol), id = ytId(url), band = g(c.bandCol), feat = g("FEAT"), dur = g("DURATION").replace(/^00:/, "");
    const used = new Set([c.urlCol, c.bandCol, c.titleCol, "FEAT", "DURATION", c.favCol, "VIDEO'S TYPE", "CHANNEL", "COUNTRY", "STYLE FROM SOURCES", c.dateCol, "EXTRA INFO", "VIEWS", "VIEWS DATE", "ALT OF", "VERSIONS", ...c.hide].map(norm));
    const chip = (cls, v, pre = "") => v ? `<span class="cc ${cls}">${pre}${esc(v)}</span>` : "";
    const style = g("STYLE FROM SOURCES").split(/[\n,]+/).map((x) => x.trim()).filter(Boolean).join(" · ");
    const extra = h.filter((x) => !used.has(norm(x)) && !/^column \d+$/i.test(x) && clean(r[x])).map((x) => chip("", `${lab(x)} : ${clean(r[x])}`)).join("");
    const type = g("VIDEO'S TYPE"), country = g("COUNTRY");
    const play = /^https?:/i.test(url);
    return `<article class="cclip" data-i="${i}">
      <div class="cthumb ${play ? "" : "nolink"}" ${play ? `data-clip="1" role="button" tabindex="0" aria-label="Lire"` : ""}>${id ? window.__thumbHTML(id) : ""}${play ? '<span class="vplay">▶</span>' : ""}${dur ? `<span class="vdur">${esc(dur)}</span>` : ""}
        ${play ? `<button class="cadd" data-q="1" title="Ajouter à la playlist" aria-label="Ajouter à la playlist">＋</button>` : ""}</div>
      <div class="cbody">
        <div class="cl1"><b class="csong">${esc(g(c.titleCol))}</b>${feat ? ` <span class="cfeat">ft. ${esc(feat)}</span>` : ""}
          <span class="csep">—</span>${r.__k ? `<button class="link-btn" data-band="${esc(r.__k)}">${esc(band)}</button>` : `<span>${esc(band)}</span>`}
          ${isFav(r) ? '<span class="star">★</span>' : ""}${play ? "" : " " + searchLink(r)}</div>
        <div class="cl2">${chip("ctype " + kindClass(type), type)}${country ? `<span class="cc ccountry">${typeof flagImg === "function" ? flagImg(country) : ""}${esc(country)}</span>` : ""}${chip("cstyle", style, "🎸 ")}${chip("cchan", g("CHANNEL"), "🏷 ")}${chip("cdate", g(c.dateCol), "📅 ")}${viewsChip(r)}${extra}</div>
        ${r.__alts && !state.showAlts ? `<button class="calt-btn" data-alts="${i}">▾ ${r.__alts.length} autre${r.__alts.length > 1 ? "s" : ""} version${r.__alts.length > 1 ? "s" : ""}</button><div class="calts hidden" id="alts${i}"></div>` : ""}
        ${r.__altOf ? `<div class="cl3">Autre version de « ${esc(clean(r.__altOf[col(h, c.titleCol)]))} »</div>` : ""}
        ${g("EXTRA INFO") ? `<div class="cl3">${esc(g("EXTRA INFO"))}</div>` : ""}
      </div></article>`;
  }

  function render() {
    const asCards = state.tab === "clips", asBands = state.tab === "bands";
    $(".table-wrap").classList.toggle("hidden", asCards || asBands);
    $("#clist").classList.toggle("hidden", !asCards);
    $("#blist").classList.toggle("hidden", !asBands);
    syncSortBar();
    if (asCards) return renderCards();
    if (asBands) { syncDateBar(); return renderBandCards(); }   // la barre de dates ne sert que dans Vidéos : elle se cache ici
    const rows = filtered(), headers = visibleHeaders();
    const size = CONFIG.pageSize, pages = Math.max(1, Math.ceil(rows.length / size));
    state.page = Math.min(state.page, pages);
    const slice = rows.slice((state.page - 1) * size, state.page * size);

    syncDateBar();
    $("#status").textContent = `${rows.length} résultat${rows.length > 1 ? "s" : ""}`;
    $("#table thead").innerHTML = "<tr>" + headers.map((h) =>
      `<th data-col="${esc(h)}" class="${state.sort.col === h ? "sorted" + (state.sort.desc ? " desc" : "") : ""}">${esc(lab(h))}</th>`).join("") + "</tr>";
    $("#table tbody").innerHTML = slice.map((r, i) =>
      `<tr data-i="${rows.indexOf(r)}">` + headers.map((h) => `<td>${cellHTML(h, r)}</td>`).join("") + "</tr>").join("");

    $("#pager").innerHTML = `<button ${state.page <= 1 ? "disabled" : ""} data-p="-1">←</button><span>Page ${state.page} / ${pages}</span><button ${state.page >= pages ? "disabled" : ""} data-p="1">→</button>`;

    $("#table thead").onclick = (e) => {
      const th = e.target.closest("th"); if (!th) return;
      const c = th.dataset.col;
      state.sort = { col: c, desc: state.sort.col === c && !state.sort.desc };
      render();
    };
    $("#table tbody").onclick = (e) => {
      const play = e.target.closest("[data-clip]"), band = e.target.closest("[data-band]"), q = e.target.closest("[data-q]");
      if (q) { const tr = q.closest("tr"); if (window.PLAYER) window.PLAYER.add(rows[+tr.dataset.i]); }
      else if (play) { const tr = play.closest("tr"); openClip(rows[+tr.dataset.i]); }
      else if (band) openBand(band.dataset.band);
    };
    $("#pager").onclick = (e) => {
      const b = e.target.closest("button"); if (!b) return;
      state.page += +b.dataset.p; render(); $(".table-wrap").scrollTop = 0;
    };
  }

  function toggleAlts(btn, row) {
    const box = $("#alts" + btn.dataset.alts), open = box.classList.toggle("hidden") === false;
    btn.textContent = btn.textContent.replace(/^[▾▴]/, open ? "▴" : "▾");
    if (!open || box.dataset.done) return;
    box.dataset.done = 1;
    const h = state.data.clips.headers, g = (r, n) => { const k = col(h, n); return k ? clean(r[k]) : ""; };
    box.innerHTML = row.__alts.map((a, j) => {
      const id = ytId(g(a, CONFIG.clips.urlCol)), t = g(a, "VIDEO'S TYPE");
      return `<div class="calt"><div class="cthumb calt-th" data-altplay="${j}" role="button">${id ? window.__thumbHTML(id) : ""}<span class="vplay">▶</span></div>
        <div class="calt-body"><span class="cc ctype ${kindClass(t)}">${esc(t)}</span>${g(a, "CHANNEL") ? `<span class="cc cchan">🏷 ${esc(g(a, "CHANNEL"))}</span>` : ""}${g(a, CONFIG.clips.dateCol) ? `<span class="cc cdate">📅 ${esc(g(a, CONFIG.clips.dateCol))}</span>` : ""}${viewsChip(a)}</div>
        <button class="qbtn" data-altq="${j}" title="Ajouter à la playlist">＋</button></div>`;
    }).join("");
  }

  // ---------- Groupes : cartes ----------
  function bandCard(r, i) {
    const h = state.data.bands.headers, g = (n) => { const k = col(h, n); return k ? clean(r[k]) : ""; };
    const name = bandName(r), logo = g(CONFIG.bands.logoCol), country = g("Country of origin"), formed = g("Formed in");
    const genres = g("Genre").split(/[\/,]+/).map((x) => x.trim()).filter(Boolean), status = g("Status"), years = g("Years active");   // ville et thèmes : plus affichés sur la carte (restent dans la fiche, la recherche et les filtres)
    const nv = nbAll(r), nalt = nv - nbVids(r), sc = /active/i.test(status) && !/split|changed/i.test(status) ? "k-off" : /split/i.test(status) ? "k-live" : /on hold|unknown|changed/i.test(status) ? "k-lyr" : "k-oth";
    const chip = (cls, t, pre = "") => (t ? `<span class="cc ${cls}">${pre}${esc(t)}</span>` : "");
    return `<article class="bcard" data-i="${i}">
      <div class="blogo">${isHttp(logo) ? `<img src="${esc(logo)}" alt="" data-l="${esc(name.slice(0, 1).toUpperCase())}" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentNode.textContent=this.dataset.l">` : esc(name.slice(0, 1).toUpperCase())}</div>
      <div class="bmain">
        <h3><button class="link-btn" data-band="${esc(r.__k)}">${esc(name)}</button></h3>
        <div class="bl1">${country ? `<span class="cc ccountry">${typeof flagImg === "function" ? flagImg(country) : ""}${esc(country)}</span>` : ""}</div>
        <div class="bl2">${genres.slice(0, 4).map((x) => chip("cstyle", x)).join("")}</div>
        <div class="bl3">${chip("cdate", formed, "📅 Formé en ")}${status ? `<span class="cc ${sc}" ${years ? `title="Années d'activité : ${esc(years)}"` : ""}>${esc(status)}</span>` : ""}</div>
      </div>
      <div class="bside">${nv ? `<button class="btn-alt bvids" data-vids="${esc(r.__k)}">▶ ${nv} vidéo${nv > 1 ? "s" : ""}</button>${nalt ? `<span class="muted bnalt" title="Les autres versions d'une même chanson sont comptées">dont ${nalt} autre${nalt > 1 ? "s" : ""} version${nalt > 1 ? "s" : ""}</span>` : ""}` : `<span class="muted">Aucune vidéo</span>`}${socialHtml(r, false)}</div>
      ${maBtn(r.__k, name)}
    </article>`;
  }
  function renderBandCards() {
    const rows = filtered();
    const size = CONFIG.pageSize, pages = Math.max(1, Math.ceil(rows.length / size));
    state.page = Math.min(state.page, pages);
    const slice = rows.slice((state.page - 1) * size, state.page * size);
    $("#status").textContent = `${rows.length} résultat${rows.length > 1 ? "s" : ""}`;
    const totV = rows.reduce((n, r) => n + nbAll(r), 0);
    $("#status").textContent = `${rows.length} groupe${rows.length > 1 ? "s" : ""} · ${totV.toLocaleString("fr-FR")} vidéo${totV > 1 ? "s" : ""}` + (rows.length < state.data.bands.rows.length ? ` (sur ${state.data.bands.rows.length.toLocaleString("fr-FR")} groupes)` : "");
    $("#blist").innerHTML = slice.length ? slice.map((r) => bandCard(r, rows.indexOf(r))).join("") : `<p class="muted">Aucun groupe.</p>`;
    $("#pager").innerHTML = `<button ${state.page <= 1 ? "disabled" : ""} data-p="-1">←</button><span>Page ${state.page} / ${pages}</span><button ${state.page >= pages ? "disabled" : ""} data-p="1">→</button>`;
    $("#blist").onclick = (e) => {
      const v = e.target.closest("[data-vids]"), b = e.target.closest("[data-band]");
      if (v) gotoClips(v.dataset.vids); else if (b) openBand(b.dataset.band);
    };
    $("#pager").onclick = (e) => {
      const b = e.target.closest("button"); if (!b) return;
      state.page += +b.dataset.p; render(); window.scrollTo(0, 0);
    };
  }

  function renderCards() {
    const rows = filtered();
    const size = CONFIG.pageSize, pages = Math.max(1, Math.ceil(rows.length / size));
    state.page = Math.min(state.page, pages);
    const slice = rows.slice((state.page - 1) * size, state.page * size);
    syncDateBar();
    {
      const max = CONFIG.playlistBatch || 50, n = Math.min(max, rows.length), b = $("#plist-all");
      b.textContent = `▶ Playlist (${n})`; b.disabled = !n;
      b.title = `Ajoute à la playlist les ${n} premières vidéos de la liste, dans l'ordre affiché (${max} au maximum)`;
    }
    const totC = (state.data.clips.all || state.data.clips.rows).length;
    {
      const nf = (n) => n.toLocaleString("fr-FR"), nAlt = (state.data.clips.alts || []).length;
      let t = `${nf(rows.length)} résultat${rows.length > 1 ? "s" : ""}`;
      if (rows.length < totC || nAlt) t += ` (sur ${nf(totC)} vidéos au total)`;
      const st = $("#status"); st.textContent = t;
      if (nAlt) {
        const b = document.createElement("button");
        b.className = "link-btn status-alts"; b.dataset.toggleAlts = "1";
        b.textContent = state.showAlts ? "Cliquez ici pour regrouper les autres versions sous une seule ligne par vidéo" : "Cliquez ici pour afficher une ligne par vidéo, autres versions comprises";
        st.append(" — ", b);
      }
    }
    $("#clist").innerHTML = slice.length ? slice.map((r) => clipCard(r, rows.indexOf(r))).join("") : `<p class="muted">Aucun clip.</p>`;
    $("#pager").innerHTML = `<button ${state.page <= 1 ? "disabled" : ""} data-p="-1">←</button><span>Page ${state.page} / ${pages}</span><button ${state.page >= pages ? "disabled" : ""} data-p="1">→</button>`;
    $("#clist").onclick = (e) => {
      const card = e.target.closest(".cclip"); if (!card) return; const row = rows[+card.dataset.i];
      const q = e.target.closest("[data-q]"), band = e.target.closest("[data-band]"), play = e.target.closest("[data-clip]");
      const ab = e.target.closest("[data-alts]"), ap = e.target.closest("[data-altplay]"), aq = e.target.closest("[data-altq]");
      if (ab) { toggleAlts(ab, row); return; }
      if (ap || aq) { const a = (row.__alts || [])[+(ap || aq).dataset[ap ? "altplay" : "altq"]]; if (a) { if (ap) openClip(a); else if (window.PLAYER) window.PLAYER.add(a); } return; }
      if (q) { if (window.PLAYER) window.PLAYER.add(row); }
      else if (band) openBand(band.dataset.band);
      else if (play) openClip(row);
    };
    $("#pager").onclick = (e) => {
      const b = e.target.closest("button"); if (!b) return;
      state.page += +b.dataset.p; render(); window.scrollTo(0, 0);
    };
  }

  // ---------- Fiches détail ----------
  function dl(headers, row, skip = []) {
    const s = new Set(skip.map(norm));
    const items = headers.filter((h) => !s.has(norm(h)) && clean(row[h]) && !/^column \d+$/i.test(h))
      .map((h) => {
        const v = clean(row[h]);
        const val = /^https?:/i.test(v) ? `<a href="${esc(v)}" target="_blank" rel="noopener">${esc(v)}</a>` : esc(v).replace(/\n/g, "<br>");
        return `<dt>${esc(lab(h))}</dt><dd>${val}</dd>`;
      });
    return `<dl>${items.join("")}</dl>`;
  }

  function openModal(html) { $("#modal-content").innerHTML = html; $("#modal").classList.remove("hidden"); }
  function closeModal() { $("#modal").classList.add("hidden"); $("#modal-content").innerHTML = ""; }

  function openClip(row) {
    if (window.PLAYER && window.PLAYER.ok) window.PLAYER.open(row); else openClipModal(row);
  }
  function openClipModal(row) {
    const c = CONFIG.clips, h = state.data.clips.headers;
    const url = clean(row[col(h, c.urlCol)]);
    const id = ytId(url);
    const player = id
      ? `<iframe class="video" src="https://www.youtube-nocookie.com/embed/${id}?autoplay=1" allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>`
      : `<p><a href="${esc(url)}" target="_blank" rel="noopener">Ouvrir la vidéo ↗</a></p>`;
    const band = clean(row[col(h, c.bandCol)]);
    openModal(`<h2>${esc(band)} — ${esc(clean(row[col(h, c.titleCol)]))}</h2>${player}` +
      dl(h, row, [c.urlCol, "Colonne 1", "ACTION", "Column 1", "ID METAL ARCHIVES", "VIEWS", "VIEWS DATE", "ALT OF", "VERSIONS"]) +
      (row.__k ? `<button class="ghost" id="to-band">Voir la fiche du groupe</button>` : "") +
      (row.__k ? " " + maBtn(row.__k, band, "inline sm") : ""));
    const tb = $("#to-band"); if (tb) tb.onclick = () => openBand(row.__k);
  }

  function openBand(k) {
    const b = state.bandIndex.get(k), clips = state.clipsByBand.get(k) || [];
    const ch = state.data.clips.headers, c = CONFIG.clips;
    const name = b ? bandName(b) : k;
    // deux colonnes : infos à gauche, logo à droite (sans cadre)
    const lh = b && CONFIG.bands.logoCol && col(state.data.bands.headers, CONFIG.bands.logoCol), logo = lh ? clean(b[lh]) : "";
    const logoHtml = /^https?:\/\//i.test(logo)
      ? `<div class="band-logo"><img src="${esc(logo)}" alt="Logo ${esc(name)}" referrerpolicy="no-referrer" onerror="this.parentNode.remove()"></div>` : "";
    let info = "";
    if (b) {
      const bh = state.data.bands.headers;
      info += dl(bh, b, [...CONFIG.bands.nameCols, "BAND"].concat(CONFIG.bands.maIdCol ? [CONFIG.bands.maIdCol] : [], CONFIG.bands.logoCol ? [CONFIG.bands.logoCol] : [], (CONFIG.bands.social || []).map((x) => x[0])));
      info += socialHtml(b, true);
      const idH = col(bh, CONFIG.bands.maIdCol), id = idH && clean(b[idH]);
      if (id && /^\d+$/.test(id)) {
        info += `<p class="ma-box">${maBtn(id, name, "inline")}</p>`;
        info += `<p class="muted small">Powered by Metal Archives${typeof b.__ma === "string" ? " · infos relevées le " + esc(b.__ma) : ""}.</p>`;
      }
    } else info += "<p>Groupe absent de la table des groupes.</p>";
    let html = `<h2>${esc(name)}</h2><div class="band-top"><div class="band-info">${info}</div>${logoHtml}</div>`;
    const nAll = (state.clipsAllByBand.get(k) || []).length, nAlt = nAll - clips.length;
    html += clips.length
      ? `<div class="band-clips"><button class="btn-main" id="band-clips-btn">▶ Voir les ${nAll} vidéo${nAll > 1 ? "s" : ""}</button>` + (nAlt ? `<span class="muted small">dont ${nAlt} autre${nAlt > 1 ? "s" : ""} version${nAlt > 1 ? "s" : ""}</span>` : "") +
        (clips.length === 1 && hasUrl(clips[0]) ? `<button class="ghost" id="band-play">Lancer directement</button>` : "") + `</div>`
      : `<p class="muted">Aucune vidéo pour ce groupe.</p>`;
    openModal(html);
    const gb = $("#band-clips-btn"); if (gb) gb.onclick = () => gotoClips(k);
    const gp = $("#band-play"); if (gp) gp.onclick = () => openClip(clips[0]);
  }

  // petit "API" partagé avec views.js (accueil, carte, jeux)
  window.APP = { maBtn, fmtViews, agoFr, rowViews, viewsChip, dl, state, clean, esc, col, norm, sortNum, hasUrl, searchLink, bandName, ytId, openClip, openBand, gotoBands, gotoClips, switchTab };

  init();
})();
