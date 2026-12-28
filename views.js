// ============================================================
//  Pages « Accueil », « Carte » et « Jeux »
//  (utilise les données déjà chargées par app.js via window.APP)
// ============================================================
(() => {
  const $ = (s) => document.querySelector(s);
  const A = () => window.APP;
  const isHttp = (u) => /^https?:\/\//i.test(u || "");
  const validCountry = (c) => !!c && c !== "?";
  const shuffle = (arr) => {
    const a = arr.slice();
    for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
    return a;
  };


  // ---------- ressemblance entre noms de groupes (jeu des logos) ----------
  // Les mauvaises réponses sont choisies parmi les noms les plus proches de la bonne : même première lettre,
  // mêmes premières lettres de chaque mot, même nombre de mots, même fin du dernier mot, longueur voisine.
  const nameKey = (s) => String(s).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/&/g, " and ")
    .replace(/[^a-z0-9\u0400-\u04ff\u0370-\u03ff\u3040-\u30ff\u4e00-\u9fff\s]+/g, " ").replace(/\s+/g, " ").trim();
  const words = (s) => { const k = nameKey(s); return k ? k.split(" ") : []; };
  const commonPrefix = (a, b) => { let i = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++; return i; };
  const commonSuffix = (a, b) => { let i = 0; while (i < a.length && i < b.length && a[a.length - 1 - i] === b[b.length - 1 - i]) i++; return i; };
  function similarity(a, b) {
    const wa = words(a), wb = words(b);
    if (!wa.length || !wb.length) return 0;
    let sc = 0;
    // même nombre de mots
    sc += wa.length === wb.length ? 6 : -2 * Math.min(3, Math.abs(wa.length - wb.length));
    // premier mot : même première lettre, puis les premières lettres communes (jusqu'à 4)
    if (wa[0][0] === wb[0][0]) sc += 5;
    sc += 1.5 * Math.min(4, commonPrefix(wa[0], wb[0]));
    if (wa[0] === wb[0] && wa.length > 1) sc += 4;   // même premier mot (« Black … »)
    // chaque mot, à la même place : début identique
    const n = Math.min(wa.length, wb.length);
    for (let i = 1; i < n; i++) {
      if (wa[i][0] === wb[i][0]) sc += 2;
      sc += 0.8 * Math.min(3, commonPrefix(wa[i], wb[i]));
    }
    // dernier mot : même fin (jusqu'à 4 lettres)
    const la = wa[wa.length - 1], lb = wb[wb.length - 1];
    sc += 1.5 * Math.min(4, commonSuffix(la, lb));
    if (la === lb && wa.length > 1) sc += 2;
    // longueur voisine (premier mot, dernier mot, ensemble)
    sc -= 0.4 * Math.abs(wa[0].length - wb[0].length) + 0.4 * Math.abs(la.length - lb.length)
        + 0.15 * Math.abs(nameKey(a).length - nameKey(b).length);
    return sc;
  }
  // 3 noms proches de `correct`, tirés au sort parmi les plus ressemblants (un peu de hasard pour varier les parties)
  function closeNames(correct, names, count = 3) {
    const ck = nameKey(correct), seen = new Set([ck]);
    const scored = [];
    for (const n of names) {
      const k = nameKey(n);
      if (!k || seen.has(k)) continue;
      seen.add(k);
      scored.push({ n, s: similarity(correct, n) + Math.random() * 1.5 });
    }
    scored.sort((x, y) => y.s - x.s);
    return scored.slice(0, count).map((x) => x.n);
  }
  window.__closeNames = closeNames;

  // liste des groupes avec les infos utiles aux trois pages
  function bands() {
    const { state, clean, col, bandName } = A();
    const bh = state.data.bands.headers;
    const cH = col(bh, CONFIG.bands.countryCol);
    const lH = CONFIG.bands.logoCol && col(bh, CONFIG.bands.logoCol);
    const locH = CONFIG.bands.locationCol && col(bh, CONFIG.bands.locationCol), gH = CONFIG.bands.genreCol && col(bh, CONFIG.bands.genreCol);
    return state.data.bands.rows
      .map((r) => ({ k: r.__k, name: bandName(r), country: cH ? clean(r[cH]) : "", logo: lH ? clean(r[lH]) : "",
        location: locH ? clean(r[locH]) : "", genre: gH ? clean(r[gH]) : "" }))
      .filter((b) => b.name);
  }

  // ================= ACCUEIL =================
  // En-tête, fil de Shorts (façon YouTube : on fait défiler, on clique sur ▶), derniers clips, groupes à découvrir.
  const ytThumb = (id, q = "mqdefault") => `https://i.ytimg.com/vi/${id}/${q}.jpg`;
  // vignettes nettes : on tente la plus grande (1280×720), puis la suivante si YouTube ne l'a pas (erreur 404 ou image de 120 px)
  const THUMB_Q = ["maxresdefault", "sddefault", "hqdefault"];
  window.__thumbNext = (img) => { const n = +img.dataset.q + 1; if (n < THUMB_Q.length) { img.dataset.q = n; img.src = ytThumb(img.dataset.id, THUMB_Q[n]); } };
  window.__thumbLoad = (img) => { if (img.naturalWidth && img.naturalWidth <= 120) window.__thumbNext(img); };
  const thumbImg = (id, cls = "") => `<img class="${cls}" loading="lazy" data-id="${id}" data-q="0" src="${ytThumb(id, THUMB_Q[0])}" alt="" referrerpolicy="no-referrer" onload="__thumbLoad(this)" onerror="__thumbNext(this)">`;
  window.__thumbHTML = (id, cls = "") => thumbImg(id, cls);
  const fmtN = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");

  const SHORTS = {
    items: [], idx: 0, autoplay: false, io: null,
    list() {
      const { state, clean, col, sortNum } = A(), S = CONFIG.shorts, sh = state.data.shorts;
      if (!S || !sh || !sh.rows.length) return [];
      const g = (r, n) => clean(r[col(sh.headers, S[n])] || "");
      return sh.rows.map((r) => ({ url: g(r, "urlCol"), title: g(r, "titleCol"), channel: g(r, "channelCol"), band: g(r, "bandCol"),
        date: g(r, "dateCol"), t: sortNum(g(r, "dateCol")) || 0, k: r.__k }))
        .map((x) => ({ ...x, id: (x.url.match(/shorts\/([\w-]{11})/) || x.url.match(/v=([\w-]{11})/) || [])[1] }))
        .filter((x) => x.id)
        .filter((x) => { const d = new Date(); return !S.maxDays || x.t >= Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) - S.maxDays * 86400000; })
        .sort((a, b) => b.t - a.t);
    },
    open(i) {
      const { esc } = A();
      this.close();
      this.idx = i; this.autoplay = false;
      const el = document.createElement("div");
      el.id = "shorts-viewer"; el.className = "sv";
      el.innerHTML = `<button class="sv-x" aria-label="Fermer">×</button>
        <div class="sv-nav"><button data-d="-1" aria-label="Précédent">▲</button><button data-d="1" aria-label="Suivant">▼</button></div>
        <div class="sv-col" tabindex="0">${this.items.map((x, n) => `<section class="sv-slide" data-n="${n}">
          <div class="sv-info"><div class="sv-title">${esc(x.title)}</div>
            <div class="sv-meta">${x.k ? `<button class="link-btn" data-band="${esc(x.k)}">${esc(x.band)}</button>` : esc(x.band || x.channel)}
            <span class="muted"> · ${esc(x.channel)} · ${esc(x.date)}</span></div></div>
          <div class="sv-stage" data-id="${x.id}"><img loading="lazy" src="${ytThumb(x.id, "hqdefault")}" alt="" referrerpolicy="no-referrer">
            <button class="sv-play" aria-label="Lire">▶</button></div></section>`).join("")}</div>`;
      document.body.appendChild(el);
      document.body.classList.add("noscroll");
      this.el = el; this.col = el.querySelector(".sv-col");
      el.onclick = (e) => {
        const play = e.target.closest(".sv-play"), x = e.target.closest(".sv-x"), nav = e.target.closest("[data-d]"), band = e.target.closest("[data-band]");
        if (x || e.target === el) this.close();
        else if (nav) this.go(this.idx + +nav.dataset.d);
        else if (play) { this.autoplay = true; this.play(this.idx); }
        else if (band) { const k = band.dataset.band; this.close(); A().openBand(k); }
      };
      this.keys = (e) => {
        if (e.key === "Escape") this.close();
        else if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); this.go(this.idx + 1); }
        else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); this.go(this.idx - 1); }
      };
      document.addEventListener("keydown", this.keys);
      // la vidéo active change quand on fait défiler : l'ancienne est coupée, la nouvelle est lancée si on a déjà appuyé sur ▶
      this.io = new IntersectionObserver((entries) => {
        for (const en of entries) if (en.isIntersecting && en.intersectionRatio > 0.6) {
          const n = +en.target.dataset.n;
          if (n !== this.idx || !this.started) { this.stopAll(); this.idx = n; this.started = true; if (this.autoplay) this.play(n); }
        }
      }, { root: this.col, threshold: [0.6] });
      el.querySelectorAll(".sv-slide").forEach((s) => this.io.observe(s));
      this.started = false;
      requestAnimationFrame(() => { const t = el.querySelector(`.sv-slide[data-n="${i}"]`); if (t) t.scrollIntoView({ block: "start" }); this.col.focus({ preventScroll: true }); });
    },
    go(n) {
      n = Math.max(0, Math.min(this.items.length - 1, n));
      const t = this.el && this.el.querySelector(`.sv-slide[data-n="${n}"]`);
      if (t) t.scrollIntoView({ behavior: "smooth", block: "start" });
    },
    play(n) {
      const st = this.el && this.el.querySelector(`.sv-slide[data-n="${n}"] .sv-stage`);
      if (!st || st.querySelector("iframe")) return;
      const id = st.dataset.id;
      if (window.PLAYER_PAUSE) window.PLAYER_PAUSE();
      st.insertAdjacentHTML("beforeend", `<iframe src="https://www.youtube-nocookie.com/embed/${id}?autoplay=1&playsinline=1&rel=0&loop=1&playlist=${id}"
        allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen></iframe>`);
      st.classList.add("playing");
    },
    stopAll() {
      if (!this.el) return;
      this.el.querySelectorAll(".sv-stage iframe").forEach((f) => f.remove());
      this.el.querySelectorAll(".sv-stage.playing").forEach((s) => s.classList.remove("playing"));
    },
    close() {
      if (!this.el) return;
      if (this.io) this.io.disconnect();
      document.removeEventListener("keydown", this.keys);
      this.el.remove(); this.el = null;
      document.body.classList.remove("noscroll");
    },
    hide() { this.close(); },
  };

  const HOME = {
    hide() { SHORTS.close(); },
    show() {
      const { state, clean, esc, col, sortNum, hasUrl, searchLink, ytId } = A();
      const ch = state.data.clips.headers, c = CONFIG.clips;
      const H = (n) => col(ch, n);
      const dH = H(c.dateCol), tH = H(c.titleCol), bH = H(c.bandCol), uH = H(c.urlCol);
      const all = bands();
      const byK = new Map(all.map((b) => [b.k, b]));
      const countries = new Set(all.map((b) => b.country).filter(validCountry));

      // les N clips les plus récents (ceux qui ont une vraie date)
      const items = (dH ? state.data.clips.rows : [])
        .map((r) => ({ r, t: sortNum(clean(r[dH])) }))
        .filter((x) => x.t !== null && x.t > 1e11)
        .sort((a, b) => b.t - a.t)
        .slice(0, CONFIG.homeMax || 60);
      const shownAtStart = CONFIG.homeCount || 12, durH = H(CONFIG.ytDurationCol || "DURATION");

      // les plus vues parmi les vidéos publiées ces N derniers jours (nécessite data/views.json : tools/update_views.py)
      const topMs = Date.now() - (CONFIG.topDays || 30) * 864e5;
      const topItems = (dH ? state.data.clips.rows : []).map((r) => ({ r, t: sortNum(clean(r[dH])), v: A().rowViews(r) }))
        .filter((x) => x.v !== null && x.t !== null && x.t >= topMs).sort((a, b) => b.v - a.v).slice(0, CONFIG.topCount || 9).map((x) => x.r);
      // les plus vues de tous les temps
      const topAll = (dH ? state.data.clips.rows : []).map((r) => ({ r, v: A().rowViews(r) })).filter((x) => x.v !== null)
        .sort((a, b) => b.v - a.v).slice(0, CONFIG.topCount || 9).map((x) => x.r);
      // même chose sur les 7 derniers jours
      const weekMs = Date.now() - (CONFIG.topDaysShort || 7) * 864e5;
      const topWeek = (dH ? state.data.clips.rows : []).map((r) => ({ r, t: sortNum(clean(r[dH])), v: A().rowViews(r) }))
        .filter((x) => x.v !== null && x.t !== null && x.t >= weekMs).sort((a, b) => b.v - a.v).slice(0, CONFIG.topCount || 10).map((x) => x.r);
      const refs = { L: items.map((x) => x.r), T: topItems, A: topAll, W: topWeek };
      const card = (r, ref, cls = "") => {
        const url = uH ? clean(r[uH]) : "", id = ytId(url), band = clean(r[bH]);
        const kind = clean(r[H("VIDEO'S TYPE")] || ""), dur = durH ? clean(r[durH]) : "";
        return `<article class="vcard${cls}">
          <button class="vthumb" ${hasUrl(r) ? `data-play="${ref}"` : ""} aria-label="Lire">${id ? thumbImg(id) : ""}
            <span class="vplay">▶</span>${kind ? `<span class="vkind">${esc(kind)}</span>` : ""}${dur ? `<span class="vdur">${esc(dur.replace(/^00:/, ""))}</span>` : ""}</button>
          <div class="vbody"><h3 class="vsong">${esc(clean(r[tH]))}</h3>
            ${r.__k ? `<button class="link-btn card-band" data-band="${esc(r.__k)}">${esc(band)}</button>` : `<span class="card-band">${esc(band)}</span>`}
            <div class="vdate">${esc(clean(r[dH]))} ${A().viewsChip(r)}${hasUrl(r) ? `<button class="vq" data-qadd="${ref}" title="Ajouter à la playlist">＋ Playlist</button>` : ""}</div></div></article>`;
      };
      // classement : une ligne par vidéo (rang, miniature, titre/groupe, vues)
      const rankRow = (r, ref, n) => {
        const url = uH ? clean(r[uH]) : "", id = ytId(url), band = clean(r[bH]);
        const kind = clean(r[H("VIDEO'S TYPE")] || ""), dur = durH ? clean(r[durH]) : "";
        return `<article class="rrow">
          <span class="rnum${n <= 3 ? " r" + n : ""}">${n}</span>
          <button class="rthumb" ${hasUrl(r) ? `data-play="${ref}"` : ""} aria-label="Lire">${id ? thumbImg(id) : ""}<span class="vplay">▶</span>${dur ? `<span class="vdur">${esc(dur.replace(/^00:/, ""))}</span>` : ""}</button>
          <div class="rbody"><h3 class="vsong">${esc(clean(r[tH]))}</h3>
            ${r.__k ? `<button class="link-btn card-band" data-band="${esc(r.__k)}">${esc(band)}</button>` : `<span class="card-band">${esc(band)}</span>`}
            <div class="vdate">${kind ? `<span class="rkind">${esc(kind)}</span>` : ""}${esc(clean(r[dH]))}</div></div>
          <div class="rviews">${A().viewsChip(r)}${hasUrl(r) ? `<button class="vq" data-qadd="${ref}" title="Ajouter à la playlist">＋</button>` : ""}</div></article>`;
      };
      const topCards = topItems.map((r, i) => rankRow(r, "T" + i, i + 1)).join("");
      const allCards = topAll.map((r, i) => rankRow(r, "A" + i, i + 1)).join("");
      const weekCards = topWeek.map((r, i) => rankRow(r, "W" + i, i + 1)).join("");

      const clipCards = items.map(({ r }, i) => card(r, "L" + i, i >= shownAtStart ? " vmore" : "")).join("");
      

      // 3 vignettes inclinées à droite de l'en-tête (les clips les plus récents)
      const heroThumbs = items.slice(0, 3).map(({ r }) => ytId(uH ? clean(r[uH]) : "")).filter(Boolean)
        .map((id, n) => thumbImg(id, `ht ht${n}`)).join("");

      SHORTS.items = SHORTS.list();
      const shortCards = SHORTS.items.slice(0, (CONFIG.shorts && CONFIG.shorts.railCount) || 24).map((x, i) => `<button class="scard" data-short="${i}" aria-label="Lire ${esc(x.title)}">
          <img loading="lazy" src="${ytThumb(x.id, "hqdefault")}" alt="" referrerpolicy="no-referrer"><span class="splay">▶</span>
          <span class="scap"><b>${esc(x.band || x.channel)}</b>${esc(x.title)}</span></button>`).join("");

      // ----- colonne « Mes favoris » (seulement si un profil est choisi dans l'en-tête) -----
      const prof = state.profile;
      const FAVN = CONFIG.favCount || 10;
      let favAside = "";
      if (prof) {
        const fw = (x) => new Set(String(x || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().split(/[^a-z0-9]+/).filter(Boolean));
        const gH = col(state.data.bands.headers, CONFIG.bands.genreCol), cH = H("COUNTRY"), sH = H("STYLE FROM SOURCES");
        const favBands = new Set((prof.bands || []).map(String));
        const favStyles = (prof.styles || []).map((x) => [...fw([x.genre, ...(x.keywords || [])].join(" "))]).filter((w) => w.length);
        const favCountries = new Set((prof.countries || []).map((x) => String(x).trim().toLowerCase()));
        const gcache = new Map();
        const genreWords = (r) => {
          const k = r.__k || "";
          if (k && gcache.has(k)) return gcache.get(k);
          const b = k ? state.bandIndex.get(k) : null;
          const w = fw((b && gH && b[gH]) || (sH && r[sH]) || "");
          if (k) gcache.set(k, w);
          return w;
        };
        const lists = { b: [], s: [], c: [] };
        for (const r of (dH ? state.data.clips.rows : [])) {
          const t = sortNum(clean(r[dH]));
          if (t === null || t <= 1e11) continue;
          if (r.__k && favBands.has(r.__k)) lists.b.push({ r, t });
          if (favStyles.length) { const gw = genreWords(r); if (favStyles.some((w) => w.every((x) => gw.has(x)))) lists.s.push({ r, t }); }
          if (favCountries.size && cH && favCountries.has(clean(r[cH]).toLowerCase())) lists.c.push({ r, t });
        }
        for (const k of Object.keys(lists)) lists[k] = lists[k].sort((a, b) => b.t - a.t).slice(0, FAVN).map((x) => x.r);
        refs.F = [...lists.b, ...lists.s, ...lists.c];
        const off = { b: 0, s: lists.b.length, c: lists.b.length + lists.s.length };
        const favRow = (r, ref) => {
          const url = uH ? clean(r[uH]) : "", id = ytId(url), band = clean(r[bH]), dur = durH ? clean(r[durH]) : "";
          return `<article class="rrow frow">
            <button class="rthumb" ${hasUrl(r) ? `data-play="${ref}"` : ""} aria-label="Lire">${id ? thumbImg(id) : ""}<span class="vplay">▶</span>${dur ? `<span class="vdur">${esc(dur.replace(/^00:/, ""))}</span>` : ""}</button>
            <div class="rbody"><h3 class="vsong">${esc(clean(r[tH]))}</h3>
              ${r.__k ? `<button class="link-btn card-band" data-band="${esc(r.__k)}">${esc(band)}</button>` : `<span class="card-band">${esc(band)}</span>`}
              <div class="vdate">${esc(clean(r[dH]))}</div></div>
            ${hasUrl(r) ? `<div class="rviews"><button class="vq" data-qadd="${ref}" title="Ajouter à la playlist">＋</button></div>` : ""}</article>`;
        };
        const styleTxt = (prof.styles || []).map((x) => [x.genre, ...(x.keywords || [])].filter(Boolean).join(" + ")).join(" · ");
        const def = [["b", "Groupes", (prof.bands || []).length ? "" : "Aucun groupe favori."],
                     ["s", "Styles", favStyles.length ? "" : "Aucun style favori."],
                     ["c", "Pays", favCountries.size ? "" : "Aucun pays favori."]];
        const first = def.find(([k]) => lists[k].length) || def[0];
        const hint = { b: "", s: styleTxt ? `<p class="muted fav-hint">${esc(styleTxt)}</p>` : "", c: favCountries.size ? `<p class="muted fav-hint">${esc((prof.countries || []).join(" · "))}</p>` : "" };
        favAside = `<aside class="fav-col" aria-label="Favoris de ${esc(prof.pseudo)}">
          <div class="rail-head"><h2 class="section-title">⭐ ${esc(prof.pseudo)}</h2></div>
          <div class="toptabs" role="tablist">${def.map(([k, l]) => `<button data-favtab="${k}" class="${k === first[0] ? "on" : ""}" role="tab">${l} <span class="badge">${lists[k].length}</span></button>`).join("")}</div>
          ${def.map(([k, l, none]) => `<div class="toplist fav-list${k === first[0] ? "" : " hidden"}" id="fav-${k}">${hint[k]}${lists[k].length ? lists[k].map((r, i) => favRow(r, "F" + (off[k] + i))).join("") : `<p class="muted">${none || "Aucune sortie pour l'instant."}</p>`}</div>`).join("")}
        </aside>`;
      }
      const el = $("#view-home");
      el.classList.toggle("with-fav", !!favAside);
      el.innerHTML = `<div class="home-main">
        <section class="hero">
          <div class="hero-glow"></div>
          ${heroThumbs ? `<div class="hero-visual" aria-hidden="true">${heroThumbs}</div>` : ""}
          <h2 class="hero-title">Des vidéos <em>metal</em>, tous les jours.</h2>
          <p class="hero-sub">Chaque matin, les nouvelles vidéos de tes labels et chaînes préférés, classés par groupe.</p>
          <div class="hero-stats">
            <span><b data-count="${(state.data.clips.all || state.data.clips.rows).length}">0</b> vidéos</span>
            <span><b data-count="${state.data.bands.rows.length}">0</b> groupes</span>
            <span><b data-count="${countries.size}">0</b> pays</span>
          </div>
          <div class="hero-actions">
            <button class="btn-main" data-go="clips">▶ Explorer les vidéos</button>
            <button class="btn-alt" data-go="games">🎮 Jouer</button>
            <button class="btn-alt" data-go="map">🗺 Carte</button>
          </div>
        </section>

        ${`<div class="rail-head"><h2 class="section-title">🏆 Les plus vues</h2>
          <div class="toptabs" role="tablist"><button data-toptab="7" role="tab">Sorties : ${CONFIG.topDaysShort || 7} jours</button><button class="on" data-toptab="30" role="tab">Sorties : ${CONFIG.topDays || 30} jours</button><button data-toptab="all" role="tab">De tous les temps</button></div></div>
          <div class="toplist hidden" id="top7">${weekCards || '<p class="muted">Aucune vidéo sortie ces derniers jours avec des vues récupérées (lance update_all, ou update_views.py).</p>'}</div>
          <div class="toplist" id="top30">${topCards || '<p class="muted">Aucune vidéo sortie ces derniers jours avec des vues récupérées (lance update_all, ou update_views.py).</p>'}</div>
          <div class="toplist hidden" id="topall">${allCards || '<p class="muted">Pas encore de vues récupérées (lance update_all, ou update_views.py).</p>'}</div>`}

        ${shortCards ? `<div class="rail-head"><h2 class="section-title">⚡ Shorts</h2><button class="ghost" data-short="0">Ouvrir le fil plein écran</button></div>
          <div class="rail-wrap"><button class="rail-btn l" data-rail="-1" aria-label="Précédent">‹</button><div class="rail shorts-rail">${shortCards}</div><button class="rail-btn r" data-rail="1" aria-label="Suivant">›</button></div>` : ""}

        <div class="rail-head"><h2 class="section-title">🔥 Dernières vidéos</h2><button class="ghost" data-go="clips">Tout voir →</button></div>
        ${items.length ? `<div class="vgrid" id="vgrid">${clipCards}</div>
          ${items.length > shownAtStart ? `<div class="vmore-row"><button class="btn-alt" data-more>Voir plus</button></div>` : ""}`
          : `<p class="muted">Aucune vidéo avec une date pour le moment.</p>`}

        <div id="discover"></div>

        <section class="gamebar">
          <div><h2 class="section-title" style="margin:0">Tu connais ton metal ?</h2><span class="muted">Devine le groupe sur son logo, son pays ou un extrait de vidéo.</span></div>
          <button class="btn-main" data-go="games">🎮 Lancer un jeu</button>
        </section></div>${favAside}`;

      // groupes à découvrir (avec logo), tirés au hasard
      const withLogo = all.filter((b) => isHttp(b.logo) && b.k);
      const drawDiscover = () => {
        const box = $("#discover"); if (!box) return;
        if (withLogo.length < 4) { box.innerHTML = ""; return; }
        box.innerHTML = `<div class="rail-head"><h2 class="section-title">🎲 À découvrir</h2><button class="ghost" data-shuffle>Autres groupes ↻</button></div>
          <div class="tiles">${shuffle(withLogo).slice(0, CONFIG.discoverCount || 8).map((b) => `<button class="tile" data-band="${esc(b.k)}">
            <span class="tile-logo"><img src="${esc(b.logo)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentNode.remove()"></span>
            <b>${esc(b.name)}</b><span class="muted">${esc([b.country, b.genre.split(/[\/,]/)[0]].filter(Boolean).join(" · "))}</span></button>`).join("")}</div>`;
      };
      drawDiscover();

      // compteurs animés
      el.querySelectorAll("[data-count]").forEach((n) => {
        const to = +n.dataset.count, t0 = performance.now(), dur = 900;
        const step = (t) => { const p = Math.min(1, (t - t0) / dur); n.textContent = fmtN(Math.round(to * (1 - Math.pow(1 - p, 3)))); if (p < 1 && n.isConnected) requestAnimationFrame(step); };
        requestAnimationFrame(step);
      });

      el.onclick = (e) => {
        const qa = e.target.closest("[data-qadd]");
        const tt = e.target.closest("[data-toptab]");
        const ft = e.target.closest("[data-favtab]");
        if (ft) {
          el.querySelectorAll("[data-favtab]").forEach((x) => x.classList.toggle("on", x === ft));
          el.querySelectorAll(".fav-list").forEach((x) => x.classList.toggle("hidden", x.id !== "fav-" + ft.dataset.favtab));
          return;
        }
        if (tt) {
          el.querySelectorAll("[data-toptab]").forEach((x) => x.classList.toggle("on", x === tt));
          $("#top7").classList.toggle("hidden", tt.dataset.toptab !== "7");
          $("#top30").classList.toggle("hidden", tt.dataset.toptab !== "30");
          $("#topall").classList.toggle("hidden", tt.dataset.toptab !== "all");
          return;
        }
        const pick = (ref) => refs[ref[0]][+ref.slice(1)];
        if (qa) { if (window.PLAYER) window.PLAYER.add(pick(qa.dataset.qadd)); return; }
        const p = e.target.closest("[data-play]"), b = e.target.closest("[data-band]"), g = e.target.closest("[data-go]"),
          s = e.target.closest("[data-short]"), r = e.target.closest("[data-rail]"), sh = e.target.closest("[data-shuffle]"), mo = e.target.closest("[data-more]");
        if (p) A().openClip(pick(p.dataset.play));
        else if (s) SHORTS.open(+s.dataset.short);
        else if (r) { const rail = r.parentElement.querySelector(".rail"); rail.scrollBy({ left: +r.dataset.rail * rail.clientWidth * 0.85, behavior: "smooth" }); }
        else if (sh) drawDiscover();
        else if (mo) {                                   // « Voir plus » : on dévoile les clips suivants
          const hid = [...el.querySelectorAll(".vcard.vmore")];
          hid.slice(0, CONFIG.homeMore || 9).forEach((x) => x.classList.remove("vmore"));
          if (hid.length <= (CONFIG.homeMore || 9)) mo.remove();
        }
        else if (b) A().openBand(b.dataset.band);
        else if (g) A().switchTab(g.dataset.go);
      };
    },
  };

  // ================= CARTE =================
  // Chaque groupe est placé dans sa ville (colonne Location) ; si la ville est inconnue,
  // il est placé au centre de son pays (marqueur creux). Les groupes proches se regroupent
  // en bulles qui se séparent quand on zoome.
  const MAP = {
    map: null,
    show() {
      const note = $("#map-note");
      if (!window.L) { note.textContent = "La carte n'a pas pu être chargée (bibliothèque Leaflet injoignable)."; return; }
      if (!this.map) this.build();
      setTimeout(() => this.map.invalidateSize(), 50);
    },
    build() {
      this.map = L.map("map", { worldCopyJump: true, minZoom: 2, maxZoom: 14, zoomSnap: 0.5 }).setView([30, 10], 2);
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
      }).addTo(this.map);
      $("#map-note").textContent = "Chargement des villes…";
      // le fichier des villes est chargé une seule fois, puis mis en cache par le navigateur
      fetch(CONFIG.citiesFile).then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
        .then((j) => { window.CITY_INDEX = j; }).catch((e) => console.warn("cities.json indisponible : positions au niveau des pays", e))
        .finally(() => this.draw());
    },
    draw() {
      const dot = (cls) => L.divIcon({ className: "band-dot-wrap", html: `<div class="band-dot ${cls}"></div>`, iconSize: [14, 14] });
      const iconExact = dot(""), iconApprox = dot("approx");
      const layer = L.markerClusterGroup
        ? L.markerClusterGroup({
            showCoverageOnHover: false, maxClusterRadius: 45, spiderfyOnMaxZoom: true, chunkedLoading: true,
            iconCreateFunction: (c) => {
              const n = c.getChildCount(), d = Math.round(Math.min(62, 26 + Math.sqrt(n) * 3));
              return L.divIcon({ className: "country-bubble-wrap", iconSize: [d, d], html: `<div class="country-bubble" style="width:${d}px;height:${d}px">${n}</div>` });
            },
          })
        : L.layerGroup();
      let exact = 0, approx = 0; const missing = new Map();
      for (const b of bands()) {
        if (!validCountry(b.country)) continue;
        let pos = cityCoord(b.location, b.country), isExact = !!pos;
        if (!pos) pos = countryCoord(b.country);
        if (!pos) { missing.set(b.country, (missing.get(b.country) || 0) + 1); continue; }
        isExact ? exact++ : approx++;
        const m = L.marker(pos, { icon: isExact ? iconExact : iconApprox, title: b.name });
        m.bindTooltip(A().esc(b.name));
        m.bindPopup(() => this.popup(b, isExact), { maxWidth: 300 });
        layer.addLayer(m);
      }
      layer.addTo(this.map);
      let msg = `${exact + approx} groupes sur la carte : ${exact} placés dans leur ville`;
      if (approx) msg += `, ${approx} au centre de leur pays (cercle creux : ville inconnue ou absente de la colonne Location)`;
      msg += ". Zoome pour séparer les bulles.";
      if (missing.size) msg += ` Pays absents de la carte (à ajouter dans countries.js) : ${[...missing].map(([k, v]) => `${k} (${v})`).join(", ")}.`;
      $("#map-note").textContent = msg;
    },
    popup(b, isExact) {
      const { esc, openBand } = A();
      const el = document.createElement("div");
      el.className = "map-pop";
      const place = [b.location, b.country].filter(Boolean).join(" — ");
      el.innerHTML = `<h3>${esc(b.name)}</h3>` +
        (place ? `<p class="muted">${esc(place)}</p>` : "") +
        (b.genre ? `<p>${esc(b.genre)}</p>` : "") +
        (isExact ? "" : `<p class="muted">Position approximative (centre du pays).</p>`) +
        `<button class="ghost" data-band="${esc(b.k)}">Voir la fiche →</button>`;
      el.onclick = (e) => { const x = e.target.closest("[data-band]"); if (x) openBand(x.dataset.band); };
      return el;
    },
  };

  // ================= JEUX =================
  const ROUND_LEN = 10, TIME_LIMIT = 5000, BONUS_MAX = 50;   // 100 points par bonne réponse + jusqu'à 50 selon la rapidité
  const store = {
    get(k) { try { return +localStorage.getItem(k) || 0; } catch (e) { return 0; } },
    set(k, v) { try { localStorage.setItem(k, String(v)); } catch (e) { /* stockage indisponible : sans importance */ } },
  };
  const GAMES = {
    mode: "logo", pool: [], deck: [], names: [], countries: [],
    score: 0, played: 0, streak: 0, best: 0,
    cur: null, correct: "", options: [], answered: false, inited: false,
    // mode chrono : ROUND_LEN questions, TIME_LIMIT ms par question, passage automatique à la suivante
    timed: false, points: 0, finished: false, tick: null, auto: null, deadline: 0,

    stopTimers() { clearInterval(this.tick); clearTimeout(this.auto); this.tick = this.auto = null; },

    show() {
      if (this.inited) {
        // retour sur la page pendant une question chronométrée : on repart de zéro sur cette question
        if (this.timed && !this.answered && !this.finished && this.cur) this.render();
        return;
      }
      this.inited = true;
      $("#game-modes").onclick = (e) => {
        if (e.target.closest("[data-timer]")) { this.timed = !this.timed; this.start(this.mode); return; }
        const b = e.target.closest("[data-game]"); if (b) this.start(b.dataset.game);
      };
      $("#game-box").addEventListener("click", (e) => { if (e.target.closest("#game-replay")) this.start(this.mode); });
      $("#game-box").onclick = (e) => {
        const ch = e.target.closest(".choice"), bb = e.target.closest("[data-band]");
        if (ch) this.answer(ch);
        else if (e.target.closest("#game-next")) this.next();
        else if (bb) A().openBand(bb.dataset.band);
      };
      // clavier : 1-4 pour répondre, Entrée / espace / → pour passer à la suite
      document.addEventListener("keydown", (e) => {
        if (A().state.tab !== "games" || !$("#modal").classList.contains("hidden")) return;
        if (e.target.closest("input,textarea,select,button")) return;
        if (/^[1-4]$/.test(e.key) && !this.answered) {
          const btn = document.querySelectorAll("#game-box .choice")[+e.key - 1];
          if (btn) this.answer(btn);
        } else if (this.answered && (e.key === "Enter" || e.key === " " || e.key === "ArrowRight")) { e.preventDefault(); this.next(); }
      });
      this.start(this.mode);
    },

    start(mode) {
      this.stopTimers();
      this.mode = mode; this.points = 0; this.finished = false;
      const tt = document.querySelector("#game-modes [data-timer]");
      if (tt) tt.classList.toggle("active", this.timed);
      document.querySelectorAll("#game-modes [data-game]").forEach((b) => b.classList.toggle("active", b.dataset.game === mode));
      const all = bands();
      this.pool = mode === "logo" ? all.filter((b) => isHttp(b.logo)) : all.filter((b) => validCountry(b.country));
      // noms uniques (sans tenir compte de la casse ni des accents) : deux groupes homonymes comptent pour un seul nom
      const byKey = new Map();
      for (const b of all) if (!byKey.has(nameKey(b.name))) byKey.set(nameKey(b.name), b.name);
      this.names = [...byKey.values()];
      this.countries = [...new Set(all.map((b) => b.country).filter(validCountry))];
      this.score = this.played = this.streak = 0;
      this.deck = [];
      this.next();
    },

    next() {
      this.stopTimers();
      if (this.finished) { this.start(this.mode); return; }   // manche finie : Entrée relance
      if (this.timed && this.played >= ROUND_LEN) { this.end(); return; }
      const box = $("#game-box"), source = this.mode === "logo" ? this.names : this.countries;
      if (!this.pool.length || source.length < 4) {
        box.innerHTML = `<p class="muted">${this.mode === "logo"
          ? "Pas assez de logos pour jouer (colonne « URL Logo » vide, ou images inaccessibles)."
          : "Pas assez de groupes avec un pays pour jouer."}</p>`;
        return;
      }
      if (!this.deck.length) this.deck = shuffle(this.pool);   // on ne repose pas deux fois la même question avant d'avoir fait le tour
      const item = this.deck.pop();
      this.cur = item; this.answered = false;
      this.correct = this.mode === "logo" ? item.name : item.country;
      const lc = (s) => s.toLowerCase();
      const wrong = this.mode === "logo"
        ? closeNames(this.correct, this.names)   // noms proches de la bonne réponse
        : shuffle(source.filter((x) => lc(x) !== lc(this.correct))).slice(0, 3);
      this.options = shuffle([this.correct, ...wrong]);
      this.render();
    },

    scoreLine() {
      if (this.timed) return `Question <b>${Math.min(this.played + (this.answered ? 0 : 1), ROUND_LEN)}</b> / ${ROUND_LEN} &nbsp;·&nbsp; Points : <b>${this.points}</b> &nbsp;·&nbsp; Bonnes réponses : <b>${this.score}</b>`;
      return `Score : <b>${this.score}</b> / ${this.played} &nbsp;·&nbsp; Série : <b>${this.streak}</b> &nbsp;·&nbsp; Record : ${this.best}`;
    },

    render() {
      const { esc } = A(), item = this.cur;
      const visual = this.mode === "logo"
        ? `<div class="game-visual game-logo"><img src="${esc(item.logo)}" alt="Logo d'un groupe" referrerpolicy="no-referrer"></div><p class="game-prompt">Quel est ce groupe ?</p>`
        : `<div class="game-visual"><div class="game-band">${esc(item.name)}</div></div><p class="game-prompt">De quel pays vient ce groupe ?</p>`;
      this.stopTimers();
      $("#game-box").innerHTML = `<div class="game-score" id="game-score">${this.scoreLine()}</div>` +
        (this.timed ? `<div class="timer" id="game-timer"><i></i></div>` : "") + visual +
        `<div class="choices">${this.options.map((o, i) => `<button class="choice" data-v="${esc(o)}"><span class="k">${i + 1}</span>${esc(o)}</button>`).join("")}</div>` +
        `<div class="game-foot" id="game-foot"></div>`;
      const img = $("#game-box .game-logo img");
      // logo inaccessible : on l'écarte et on passe à la question suivante
      if (img) img.addEventListener("error", () => {
        this.pool = this.pool.filter((b) => b !== item); this.deck = this.deck.filter((b) => b !== item); this.next();
      });
      // le chrono ne démarre qu'une fois le logo affiché (une image lente ne doit pas faire perdre de temps)
      if (this.timed) {
        if (img && !(img.complete && img.naturalWidth)) img.addEventListener("load", () => this.startTimer(item), { once: true });
        else this.startTimer(item);
      }
    },

    startTimer(item) {
      if (this.cur !== item || this.answered) return;
      this.stopTimers();
      this.deadline = Date.now() + TIME_LIMIT;
      const bar = $("#game-timer"), fill = bar && bar.firstElementChild;
      this.tick = setInterval(() => {
        const left = this.deadline - Date.now();
        if (A().state.tab !== "games") { this.stopTimers(); return; }   // on a quitté la page : le chrono s'arrête
        if (fill) fill.style.width = Math.max(0, (left / TIME_LIMIT) * 100) + "%";
        if (bar) bar.classList.toggle("low", left < TIME_LIMIT * 0.3);
        if (left <= 0) this.timeout();
      }, 50);
    },

    timeout() {
      if (this.answered) return;
      this.stopTimers();
      this.answered = true; this.played++; this.streak = 0;
      const { esc } = A();
      document.querySelectorAll("#game-box .choice").forEach((b) => {
        b.disabled = true;
        b.classList.add(nameKey(b.dataset.v) === nameKey(this.correct) ? "ok" : "dim");
      });
      $("#game-score").innerHTML = this.scoreLine();
      $("#game-foot").innerHTML = `<span class="verdict ko">⏱ Temps écoulé ! C'était : ${esc(this.correct)}</span>`;
      this.auto = setTimeout(() => this.next(), 1800);
    },

    end() {
      this.finished = true;
      const key = "metalclips-best-" + this.mode, prev = store.get(key), record = this.points > prev;
      if (record) store.set(key, this.points);
      $("#game-box").innerHTML = `<div class="game-end"><p class="muted">Manche terminée</p><div class="big">${this.points} pts</div>` +
        `<p>${this.score} bonne${this.score > 1 ? "s" : ""} réponse${this.score > 1 ? "s" : ""} sur ${ROUND_LEN}</p>` +
        `<p class="muted">${record ? "🏆 Nouveau record !" : "Record : " + prev + " pts"}</p>` +
        `<button id="game-replay" class="play">Rejouer</button></div>`;
    },

    answer(btn) {
      if (this.answered) return;
      this.stopTimers();
      const left = Math.max(0, this.deadline - Date.now());
      this.answered = true; this.played++;
      const { esc } = A(), ok = nameKey(btn.dataset.v) === nameKey(this.correct);
      if (ok) {
        this.score++; this.streak++; this.best = Math.max(this.best, this.streak);
        if (this.timed) this.points += 100 + Math.round(BONUS_MAX * left / TIME_LIMIT);
      } else this.streak = 0;
      document.querySelectorAll("#game-box .choice").forEach((b) => {
        b.disabled = true;
        if (nameKey(b.dataset.v) === nameKey(this.correct)) b.classList.add("ok");
        else if (b === btn) b.classList.add("ko");
        else b.classList.add("dim");
      });
      $("#game-score").innerHTML = this.scoreLine();
      if (this.timed) {
        $("#game-foot").innerHTML = `<span class="verdict ${ok ? "ok" : "ko"}">${ok ? "✔ Bonne réponse !" : "✘ C'était : " + esc(this.correct)}</span>`;
        this.auto = setTimeout(() => this.next(), ok ? 900 : 1800);   // passage automatique à la suite
        return;
      }
      $("#game-foot").innerHTML =
        `<span class="verdict ${ok ? "ok" : "ko"}">${ok ? "✔ Bonne réponse !" : "✘ C'était : " + esc(this.correct)}</span>` +
        `<button class="link-btn" data-band="${esc(this.cur.k)}">Fiche de ${esc(this.cur.name)} ↗</button>` +
        `<button id="game-next" class="play">Suivant →</button>`;
    },
  };

  window.VIEWS = { home: HOME, map: MAP, games: GAMES };
})();
