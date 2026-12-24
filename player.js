/* Lecteur latéral + file d'attente.
   - clic sur un clip : il s'affiche dans la colonne de droite (on peut continuer à naviguer)
   - si un clip est en lecture : on demande « lancer à la place » ou « mettre en file d'attente »
   - la file est sauvegardée dans le navigateur */
(() => {
  "use strict";
  const A = () => window.APP;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const KEY = "mc_player_v1", MAXQ = 200;

  const P = {
    ok: true, cur: null, queue: [], yt: null, ytReady: false, plain: false, pending: null, collapsed: false, dragFrom: -1,

    // ---------- éléments ----------
    build() {
      document.body.insertAdjacentHTML("beforeend", `
        <aside id="pl" class="pl hidden" aria-label="Lecteur"><div class="pl-grip" id="pl-grip" title="Glisser pour élargir / réduire"></div>
          <div class="pl-head"><strong>▶ Lecteur</strong>
            <span class="pl-head-title" id="pl-mini"></span>
            <button class="pl-ico" id="pl-fold" title="Réduire / agrandir">▾</button>
            <button class="pl-ico" id="pl-close" title="Fermer le lecteur">×</button></div>
          <div class="pl-body">
            <div class="pl-stage"><div id="pl-yt"></div></div>
            <div class="pl-now" id="pl-now"></div>
            <div class="pl-qhead"><h3>Playlist <span class="badge" id="pl-qn">0</span></h3>
              <span><button class="ghost sm" id="pl-next" title="Vidéo suivante">⏭ Suivant</button>
              <button class="ghost sm" id="pl-shuf" title="Mélanger la playlist">🔀</button>
              <button class="ghost sm" id="pl-clear" title="Vider la playlist">Vider</button></span></div>
            <ol class="pl-queue" id="pl-queue"></ol>
          </div>
        </aside>
        <div id="pl-ask" class="modal hidden"><div class="modal-box pl-askbox">
          <h3>Une vidéo est en cours de lecture</h3>
          <p class="muted" id="pl-ask-txt"></p>
          <div class="pl-askbtn"><button class="btn-main" id="pl-ask-now">Lancer à la place</button>
            <button class="ghost" id="pl-ask-q">Ajouter à la playlist</button>
            <button class="ghost" id="pl-ask-no">Annuler</button></div></div></div>
        <div id="pl-toast" class="pl-toast hidden"></div>`);
      $("#pl-close").onclick = () => this.close();
      try { const w = +localStorage.getItem(KEY + "_w"); if (w >= 360) this.setW(w); } catch (e) {}
      $("#pl-grip").addEventListener("pointerdown", (e) => {
        e.preventDefault(); const g = $("#pl-grip"); g.setPointerCapture(e.pointerId); document.body.classList.add("pl-drag");
        const mv = (ev) => this.setW(window.innerWidth - ev.clientX);
        const up = () => { g.removeEventListener("pointermove", mv); g.removeEventListener("pointerup", up); document.body.classList.remove("pl-drag");
          try { localStorage.setItem(KEY + "_w", String(this.w)); } catch (e) {} window.dispatchEvent(new Event("resize")); };
        g.addEventListener("pointermove", mv); g.addEventListener("pointerup", up);
      });
      $("#pl-fold").onclick = () => { this.collapsed = !this.collapsed; this.layout(); };
      $("#pl-next").onclick = () => this.next();
      $("#pl-clear").onclick = () => { this.queue = []; this.save(); this.renderQueue(); };
      $("#pl-shuf").onclick = () => { for (let i = this.queue.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [this.queue[i], this.queue[j]] = [this.queue[j], this.queue[i]]; } this.save(); this.renderQueue(); };
      $("#pl-ask-no").onclick = () => this.ask(false);
      $("#pl-ask").addEventListener("click", (e) => { if (e.target.id === "pl-ask") this.ask(false); });
      $("#pl-ask-now").onclick = () => { const it = this.pending; this.ask(false); if (it) this.play(it); };
      $("#pl-ask-q").onclick = () => { const it = this.pending; this.ask(false); if (it) this.add(it, true); };
      $("#pl-queue").addEventListener("click", (e) => {
        const li = e.target.closest("li[data-i]"); if (!li) return; const i = +li.dataset.i, b = e.target.closest("[data-act]");
        if (!b) return;
        const a = b.dataset.act;
        if (a === "play") { const [it] = this.queue.splice(i, 1); this.save(); this.renderQueue(); this.play(it); }
        else if (a === "rm") { this.queue.splice(i, 1); this.save(); this.renderQueue(); }
        else if (a === "up" && i > 0) { [this.queue[i - 1], this.queue[i]] = [this.queue[i], this.queue[i - 1]]; this.save(); this.renderQueue(); }
        else if (a === "down" && i < this.queue.length - 1) { [this.queue[i + 1], this.queue[i]] = [this.queue[i], this.queue[i + 1]]; this.save(); this.renderQueue(); }
      });
      const q = $("#pl-queue");       // glisser-déposer
      q.addEventListener("dragstart", (e) => { const li = e.target.closest("li[data-i]"); if (li) { this.dragFrom = +li.dataset.i; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", "q"); } });
      q.addEventListener("dragover", (e) => { if (this.dragFrom >= 0) e.preventDefault(); });
      q.addEventListener("drop", (e) => {
        const li = e.target.closest("li[data-i]"); if (!li || this.dragFrom < 0) return; e.preventDefault();
        const to = +li.dataset.i, [it] = this.queue.splice(this.dragFrom, 1); this.queue.splice(to, 0, it); this.dragFrom = -1; this.save(); this.renderQueue();
      });
      q.addEventListener("dragend", () => { this.dragFrom = -1; });
      // les boutons « + file » et « Voir la fiche » du bloc "en cours"
      $("#pl-now").addEventListener("click", (e) => {
        const b = e.target.closest("[data-band]"), g = e.target.closest("[data-clips]");
        if (b) A().openBand(b.dataset.band); else if (g) A().gotoClips(g.dataset.clips);
      });
    },

    setW(w) { this.w = Math.max(360, Math.min(w, Math.round(window.innerWidth * 0.6))); document.documentElement.style.setProperty("--plw", this.w + "px"); },

    // ---------- API YouTube ----------
    loadApi() {
      if (window.YT && YT.Player) return this.apiOk();
      window.onYouTubeIframeAPIReady = () => this.apiOk();
      const s = document.createElement("script"); s.src = "https://www.youtube.com/iframe_api"; s.onerror = () => { this.plain = true; };
      document.head.appendChild(s);
      setTimeout(() => { if (!this.ytReady) this.plain = true; }, 8000);
    },
    apiOk() { this.ytReady = true; this.plain = false; if (this.todo) { const f = this.todo; this.todo = null; f(); } },
    whenReady(fn) { if (this.ytReady || this.plain) fn(); else this.todo = fn; },
    state() { try { return this.yt && this.yt.getPlayerState ? this.yt.getPlayerState() : -1; } catch (e) { return -1; } },
    isPlaying() { const s = this.state(); return s === 1 || s === 3; },

    mount(id, autoplay) {
      const stage = $(".pl-stage");
      if (this.plain) {
        stage.innerHTML = `<iframe class="pl-if" src="https://www.youtube-nocookie.com/embed/${id}?autoplay=${autoplay ? 1 : 0}&rel=0" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>`;
        return;
      }
      if (this.yt) { try { autoplay ? this.yt.loadVideoById(id) : this.yt.cueVideoById(id); } catch (e) {} return; }
      stage.innerHTML = `<div id="pl-yt"></div>`;
      this.yt = new YT.Player("pl-yt", {
        videoId: id, host: "https://www.youtube-nocookie.com",
        playerVars: { autoplay: autoplay ? 1 : 0, rel: 0, playsinline: 1, origin: location.origin },
        events: { onStateChange: (e) => { if (e.data === 0) this.next(); },
                  onError: () => { setTimeout(() => this.next(), 800); } },
      });
    },

    // ---------- éléments de la file ----------
    item(row) {
      const a = A(), c = CONFIG.clips, h = a.state.data.clips.headers, col = a.col, clean = a.clean;
      const url = clean(row[col(h, c.urlCol)]), id = a.ytId(url);
      return { id, url, band: clean(row[col(h, c.bandCol)]), title: clean(row[col(h, c.titleCol)]), k: row.__k || "", row: this.slim(row) };
    },
    slim(row) { const o = {}; for (const k in row) if (typeof row[k] === "string" || k === "__k") o[k] = row[k]; return o; },

    // ---------- actions publiques ----------
    open(row) {
      const it = this.item(row);
      if (!it.id) { window.open(it.url, "_blank", "noopener"); return; }
      if (this.cur && this.cur.id === it.id) { this.show(); return; }
      this.whenReady(() => {
        if (this.cur && this.isPlaying()) this.ask(true, it); else this.play(it);
      });
    },
    add(rowOrItem, isItem) {
      const it = isItem ? rowOrItem : this.item(rowOrItem);
      if (!it.id) return;
      if (!this.cur) { this.whenReady(() => this.play(it)); return; }
      if (this.queue.length >= MAXQ) { this.toast("Playlist pleine (200 vidéos)"); return; }
      this.queue.push(it); this.save(); this.show(); this.renderQueue();
      this.toast(`Ajouté à la playlist (${this.queue.length})`);
    },
    // ajoute à la suite les vidéos d'une liste (dans l'ordre), au plus `max` ; lance la première si rien ne joue
    addMany(rows, max) {
      const seen = new Set([this.cur && this.cur.id, ...this.queue.map((x) => x.id)]);
      const items = [];
      for (const r of rows) {
        const it = this.item(r);
        if (!it.id || seen.has(it.id)) continue;
        seen.add(it.id); items.push(it);
        if (items.length >= max) break;
      }
      if (!items.length) { this.toast("Rien à ajouter : ces vidéos sont déjà dans la playlist"); return 0; }
      this.whenReady(() => {
        const list = items.slice();
        if (!this.cur) this.play(list.shift());
        const room = MAXQ - this.queue.length, add = list.slice(0, Math.max(0, room));
        this.queue.push(...add); this.save(); this.show(); this.renderQueue();
        const n = add.length + (items.length - list.length);
        this.toast(`${n} vidéo${n > 1 ? "s" : ""} ajoutée${n > 1 ? "s" : ""} à la playlist` + (rows.length > items.length ? ` (les premières sur ${rows.length.toLocaleString("fr-FR")} résultats)` : "") + (add.length < list.length ? " · playlist pleine" : ""));
      });
      return items.length;
    },
    ask(on, it) {
      this.pending = on ? it : null;
      $("#pl-ask").classList.toggle("hidden", !on);
      if (on) $("#pl-ask-txt").innerHTML = `En cours : <b>${esc(this.cur.band)} — ${esc(this.cur.title)}</b><br>Nouveau : <b>${esc(it.band)} — ${esc(it.title)}</b>`;
    },
    play(it, autoplay = true) {
      this.cur = it; this.show(); this.mount(it.id, autoplay); this.renderNow(); this.renderQueue(); this.save();
    },
    next() {
      const it = this.queue.shift(); this.save();
      if (it) this.play(it); else { this.renderQueue(); }
    },
    close() {
      try { this.yt && this.yt.stopVideo && this.yt.stopVideo(); } catch (e) {}
      if (this.plain) $(".pl-stage").innerHTML = "";
      this.cur = null; this.ask(false);
      $("#pl").classList.add("hidden"); document.body.classList.remove("has-player", "pl-fold");
      this.save(); window.dispatchEvent(new Event("resize"));
    },

    // ---------- affichage ----------
    show() { $("#pl").classList.remove("hidden"); document.body.classList.add("has-player"); this.layout(); },
    layout() {
      document.body.classList.toggle("pl-fold", this.collapsed);
      $("#pl-fold").textContent = this.collapsed ? "▴" : "▾";
      window.dispatchEvent(new Event("resize"));
    },
    renderNow() {
      const a = A(), c = this.cur; if (!c) return;
      const h = a.state.data.clips.headers, cc = CONFIG.clips;
      $("#pl-mini").textContent = `${c.band} — ${c.title}`;
      const info = a.dl(h, c.row, [cc.urlCol, cc.titleCol, cc.bandCol, "Colonne 1", "ACTION", "Column 1", "ID METAL ARCHIVES", "VIEWS", "VIEWS DATE", "ALT OF", "VERSIONS"]);
      $("#pl-now").innerHTML = `<div class="pl-top">
          <div class="pl-tt"><h2>${esc(c.title)}</h2>
            <div class="pl-band">${c.k ? `<button class="link-btn" data-band="${esc(c.k)}">${esc(c.band)}</button>` : esc(c.band)}</div></div>
          <div class="pl-links">${c.k ? `<button class="ghost sm" data-band="${esc(c.k)}">Fiche du groupe</button><button class="ghost sm" data-clips="${esc(c.k)}">Toutes ses vidéos</button>` : ""}
            <a class="ghost sm" href="${esc(c.url)}" target="_blank" rel="noopener">YouTube ↗</a>${c.k ? a.maBtn(c.k, c.band, "inline sm") : ""}</div></div>
        <div class="pl-info">${info}</div>`;
    },
    renderQueue() {
      $("#pl-qn").textContent = this.queue.length;
      $("#pl-queue").innerHTML = this.queue.length
        ? this.queue.map((x, i) => `<li data-i="${i}" draggable="true">
            <img src="https://i.ytimg.com/vi/${x.id}/mqdefault.jpg" alt="" loading="lazy" referrerpolicy="no-referrer">
            <div class="pl-qt"><b>${esc(x.title)}</b><span>${esc(x.band)}</span></div>
            <div class="pl-qb"><button data-act="play" title="Lancer maintenant">▶</button><button data-act="up" title="Monter">↑</button><button data-act="down" title="Descendre">↓</button><button data-act="rm" title="Retirer">✕</button></div></li>`).join("")
        : `<li class="pl-empty">Vide. Utilise le bouton <b>＋</b> d'une vidéo pour construire ta playlist.</li>`;
    },
    toast(t) {
      const el = $("#pl-toast"); el.textContent = t; el.classList.remove("hidden");
      clearTimeout(this._t); this._t = setTimeout(() => el.classList.add("hidden"), 1800);
    },

    // ---------- sauvegarde ----------
    save() { try { localStorage.setItem(KEY, JSON.stringify({ cur: this.cur, queue: this.queue })); } catch (e) {} },
    restore() {
      try {
        const s = JSON.parse(localStorage.getItem(KEY) || "null"); if (!s) return;
        this.queue = (s.queue || []).filter((x) => x && x.id).slice(0, MAXQ);
        if (s.cur && s.cur.id) this.whenReady(() => this.play(s.cur, false));   // rechargé sans lancer
        else if (this.queue.length) this.whenReady(() => { const it = this.queue.shift(); this.play(it, false); });
      } catch (e) {}
    },
    init() { this.build(); this.renderQueue(); this.loadApi(); this.restore(); },
  };

  window.PLAYER = P;
  // un seul son à la fois : si un Short démarre, on met le lecteur en pause
  window.PLAYER_PAUSE = () => { try { P.yt && P.yt.pauseVideo && P.yt.pauseVideo(); } catch (e) {} };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => P.init()); else P.init();
})();
