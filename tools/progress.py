"""
Affichage propre dans le terminal pour les longues boucles (une chaîne après l'autre) :

    Chaînes de labels   [██████████░░░░░░░░░░]  52 %  (104/200)
    En cours : Season of Mist
    Dernières nouveautés :
      + Sumerian Records : 2 vidéos

 - Dans un vrai terminal (VS Code, cmd, PowerShell) : l'affichage est mis à jour sur place.
 - Sinon (sortie redirigée vers un fichier…) : lignes simples, seulement pour les chaînes avec du neuf, et un point d'étape tous les 10 %.
 - Les erreurs et les alertes passent par .log() : elles restent toujours visibles (jamais écrasées par la barre).
"""
import os
import shutil
import sys

KEEP = 5
BAR = 24


def _enable_ansi():
    if os.name == "nt":
        os.system("")          # active les séquences ANSI de la console Windows 10+


class _Tee:
    """Enveloppe de sys.stdout / sys.stderr : tout texte écrit pendant que la barre est affichée
    efface d'abord le bloc, s'écrit, puis le bloc est redessiné en dessous (rien ne s'empile)."""

    def __init__(self, prog, real):
        self._prog, self._real = prog, real

    def write(self, s):
        if not s:
            return 0
        self._prog.clear()
        n = self._real.write(s)
        if s.endswith("\n"):
            self._prog.draw()
        return n

    def flush(self):
        self._real.flush()

    def __getattr__(self, name):
        return getattr(self._real, name)


class Progress:
    def __init__(self, label, total, keep=KEEP, stream=None):
        self.label, self.total, self.keep = label, max(0, total), keep
        self.out = stream or sys.stdout
        self.done, self.current, self.recent, self.drawn = 0, "", [], 0
        self.live = bool(getattr(self.out, "isatty", lambda: False)()) and os.environ.get("TERM") != "dumb"
        self._next_mark = 10
        self._saved = None
        if self.live:
            _enable_ansi()
            if stream is None:
                self._saved = (sys.stdout, sys.stderr)
                sys.stdout, sys.stderr = _Tee(self, sys.stdout), _Tee(self, sys.stderr)
        self.draw()

    # ---- rendu
    def _width(self):
        return max(40, shutil.get_terminal_size((100, 20)).columns - 1)

    def _lines(self):
        w = self._width()
        pct = int(100 * self.done / self.total) if self.total else 100
        fill = int(BAR * self.done / self.total) if self.total else BAR
        lines = [f"{self.label}   [{'█' * fill}{'░' * (BAR - fill)}] {pct:3d} %  ({self.done}/{self.total})"]
        if self.current:
            lines.append(f"En cours : {self.current}")
        if self.recent:
            lines.append("Dernières nouveautés :")
            lines += [f"  + {t}" for t in self.recent[-self.keep:]]
        return [ln[:w] for ln in lines]

    def draw(self):
        if not self.live:
            return
        self.clear()
        lines = self._lines()
        self.out.write("\n".join(lines) + "\n")
        self.out.flush()
        self.drawn = len(lines)

    def clear(self):
        if self.live and self.drawn:
            self.out.write(f"\x1b[{self.drawn}A\r\x1b[J")      # remonte au début du bloc et l'efface
            self.drawn = 0

    # ---- événements
    def start(self, name):
        self.current = name
        self.draw()

    def finish_item(self, name, news=0, news_label="vidéo"):
        """Une chaîne terminée. news > 0 : elle apparaît dans « Dernières nouveautés »."""
        self.done += 1
        self.current = ""
        if news:
            txt = f"{name} : {news} {news_label}{'s' if news > 1 else ''}"
            self.recent.append(txt)
            self.recent = self.recent[-self.keep:]
            if not self.live:
                print(f"  + {txt}", file=self.out, flush=True)
        if not self.live and self.total:
            pct = 100 * self.done / self.total
            if pct >= self._next_mark:
                print(f"{self.label} : {self.done}/{self.total} ({int(pct)} %)", file=self.out, flush=True)
                while self._next_mark <= pct:
                    self._next_mark += 10
        self.draw()

    def log(self, msg, err=False):
        """Message à toujours garder visible (erreur, alerte)."""
        print(msg, file=sys.stderr if err else sys.stdout, flush=True)

    def close(self, summary=""):
        self.clear()
        if self._saved:
            sys.stdout, sys.stderr = self._saved
            self._saved = None
        if self.live:
            self.current = ""
            self.out.write("\n".join(self._lines()[:1]) + "\n")
        if summary:
            print(summary, file=self.out, flush=True)
