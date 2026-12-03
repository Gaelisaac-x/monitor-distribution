#!/usr/bin/env python3
"""
monitor_gui.py - Monitor gráfico (janela desktop) para a equipe da distro.

Mostra temperatura da CPU, uso de RAM, carga, gráficos dos últimos minutos
e o relatório de problemas. Usa Tkinter (vem com o Python) e a coleta do
monitor.py, que precisa estar na mesma pasta.

Uso:  python3 monitor_gui.py

Se aparecer "No module named tkinter", instale o pacote do Tk da sua distro
(ex.: python3-tk no Debian/Ubuntu, tk no Arch, python3-tkinter no Fedora).
"""
import json
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import monitor

INTERVALO_MS = 3000   # atualização automática
HIST = 60             # pontos nos gráficos (60 x 3s = 3 minutos)

BG, CARD, FG, MUTED = "#111418", "#1b2027", "#e6e6e6", "#8a93a0"
OK, MED, ALTA, AZUL = "#4ade80", "#fbbf24", "#f87171", "#60a5fa"


def cor_nivel(valor, aviso, critico):
    return ALTA if valor >= critico else MED if valor >= aviso else OK


class Grafico(tk.Canvas):
    """Gráfico de linha simples com histórico recente."""

    def __init__(self, master, titulo, maximo, unidade, cor):
        super().__init__(master, bg=CARD, highlightthickness=0, height=120)
        self.titulo, self.maximo, self.unidade, self.cor = titulo, maximo, unidade, cor
        self.dados = []
        self.bind("<Configure>", lambda _e: self.redesenhar())

    def adicionar(self, valor):
        if valor is None:
            return
        self.dados = (self.dados + [valor])[-HIST:]
        self.redesenhar()

    def redesenhar(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        self.create_text(10, 8, anchor="nw", text=self.titulo, fill=MUTED)
        if not self.dados or w < 40:
            return
        self.create_text(w - 10, 8, anchor="ne", fill=FG,
                         text=f"{self.dados[-1]:.1f} {self.unidade}")
        topo = max(self.maximo, max(self.dados))
        passo = (w - 20) / (HIST - 1)
        base, area = h - 10, h - 40
        pontos = []
        n = len(self.dados)
        for i, v in enumerate(self.dados):
            pontos += [w - 10 - (n - 1 - i) * passo, base - (v / topo) * area]
        self.create_line(10, base, w - 10, base, fill="#2a313b")
        if n >= 2:
            self.create_line(*pontos, fill=self.cor, width=2)


class App:
    def __init__(self, root):
        self.root = root
        root.title("Monitor da Distro")
        root.geometry("940x760")
        root.minsize(760, 600)
        root.configure(bg=BG)
        self.fila = queue.Queue()
        self.coletando = False
        self.timer = None
        self.ultimo = None
        self._estilo()
        self._montar()
        self.atualizar()

    # ------------------------------------------------------------ visual
    def _estilo(self):
        s = ttk.Style()
        try:
            s.theme_use("clam")
        except tk.TclError:
            pass
        s.configure("Treeview", background=CARD, fieldbackground=CARD,
                    foreground=FG, rowheight=24, borderwidth=0)
        s.configure("Treeview.Heading", background="#2a313b", foreground=FG,
                    relief="flat")
        s.map("Treeview", background=[("selected", "#2d6cdf")])
        s.configure("Horizontal.TProgressbar", troughcolor="#2a313b",
                    background=OK, borderwidth=0)
        s.configure("TButton", padding=6)

    def _card(self, pai, coluna, titulo):
        f = tk.Frame(pai, bg=CARD, padx=14, pady=10)
        f.grid(row=0, column=coluna, sticky="nsew", padx=4)
        tk.Label(f, text=titulo, bg=CARD, fg=MUTED).pack(anchor="w")
        valor = tk.Label(f, text="-", bg=CARD, fg=FG, font=("TkDefaultFont", 26, "bold"))
        valor.pack(anchor="w")
        detalhe = tk.Label(f, text="", bg=CARD, fg=MUTED, justify="left", wraplength=250)
        detalhe.pack(anchor="w")
        return f, valor, detalhe

    def _montar(self):
        r = self.root
        self.cab = tk.Label(r, text="carregando...", bg=BG, fg=MUTED, anchor="w")
        self.cab.pack(fill="x", padx=12, pady=(10, 6))

        cards = tk.Frame(r, bg=BG)
        cards.pack(fill="x", padx=8)
        for c in range(3):
            cards.columnconfigure(c, weight=1, uniform="c")
        _, self.v_temp, self.d_temp = self._card(cards, 0, "Temperatura da CPU")
        fram, self.v_ram, self.d_ram = self._card(cards, 1, "Memória RAM")
        self.barra = ttk.Progressbar(fram, maximum=100, mode="determinate")
        self.barra.pack(fill="x", pady=(4, 2))
        _, self.v_carga, self.d_carga = self._card(cards, 2, "Carga da CPU")

        graficos = tk.Frame(r, bg=BG)
        graficos.pack(fill="x", padx=8, pady=8)
        graficos.columnconfigure(0, weight=1, uniform="g")
        graficos.columnconfigure(1, weight=1, uniform="g")
        self.g_temp = Grafico(graficos, "Temperatura (°C)", 100, "°C", MED)
        self.g_temp.grid(row=0, column=0, sticky="ew", padx=4)
        self.g_ram = Grafico(graficos, "RAM em uso (%)", 100, "%", AZUL)
        self.g_ram.grid(row=0, column=1, sticky="ew", padx=4)

        meio = tk.Frame(r, bg=BG)
        meio.pack(fill="both", expand=True, padx=8)
        meio.columnconfigure(0, weight=2, uniform="m")
        meio.columnconfigure(1, weight=3, uniform="m")
        meio.rowconfigure(1, weight=1)

        tk.Label(meio, text="Mais RAM", bg=BG, fg=FG).grid(row=0, column=0, sticky="w", padx=4)
        self.t_top = ttk.Treeview(meio, columns=("nome", "pid", "ram"),
                                  show="headings", height=6)
        for col, txt, larg in (("nome", "Processo", 130), ("pid", "PID", 55), ("ram", "RAM (MB)", 80)):
            self.t_top.heading(col, text=txt)
            self.t_top.column(col, width=larg, anchor="w")
        self.t_top.grid(row=1, column=0, sticky="nsew", padx=4)

        self.l_prob = tk.Label(meio, text="Problemas", bg=BG, fg=FG)
        self.l_prob.grid(row=0, column=1, sticky="w", padx=4)
        quadro = tk.Frame(meio, bg=BG)
        quadro.grid(row=1, column=1, sticky="nsew", padx=4)
        quadro.rowconfigure(0, weight=1)
        quadro.columnconfigure(0, weight=1)
        self.t_prob = ttk.Treeview(quadro, columns=("sev", "origem", "msg"),
                                   show="headings", height=6)
        for col, txt, larg in (("sev", "Severidade", 80), ("origem", "Origem", 70), ("msg", "Mensagem", 420)):
            self.t_prob.heading(col, text=txt)
            self.t_prob.column(col, width=larg, anchor="w", stretch=(col == "msg"))
        self.t_prob.tag_configure("alta", foreground=ALTA)
        self.t_prob.tag_configure("media", foreground=MED)
        rolagem = ttk.Scrollbar(quadro, orient="vertical", command=self.t_prob.yview)
        self.t_prob.configure(yscrollcommand=rolagem.set)
        self.t_prob.grid(row=0, column=0, sticky="nsew")
        rolagem.grid(row=0, column=1, sticky="ns")
        self.t_prob.bind("<Double-1>", self._detalhe_problema)

        barra = tk.Frame(r, bg=BG)
        barra.pack(fill="x", padx=8, pady=8)
        ttk.Button(barra, text="Atualizar agora", command=self.atualizar).pack(side="left", padx=4)
        ttk.Button(barra, text="Salvar relatório...", command=self.salvar).pack(side="left", padx=4)
        ttk.Button(barra, text="Copiar relatório", command=self.copiar).pack(side="left", padx=4)
        self.status = tk.Label(barra, text="", bg=BG, fg=MUTED)
        self.status.pack(side="right", padx=4)

    # ------------------------------------------------------------ coleta
    def atualizar(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if not self.coletando:
            self.coletando = True
            self.status.config(text="coletando...")
            threading.Thread(target=self._coletar, daemon=True).start()
            self.root.after(100, self._checar)

    def _coletar(self):  # roda em thread: não trava a janela
        try:
            self.fila.put(("ok", monitor.coletar()))
        except Exception as e:  # noqa: BLE001
            self.fila.put(("erro", str(e)))

    def _checar(self):
        try:
            tipo, dado = self.fila.get_nowait()
        except queue.Empty:
            self.root.after(100, self._checar)
            return
        self.coletando = False
        if tipo == "ok":
            self._mostrar(dado)
        else:
            self.status.config(text="erro: " + dado)
        self.timer = self.root.after(INTERVALO_MS, self.atualizar)

    # ------------------------------------------------------------ exibição
    def _mostrar(self, d):
        self.ultimo = d
        h, m = divmod(d["uptime_s"] // 60, 60)
        self.cab.config(text=f"{d['host']}  ·  kernel {d['kernel']}  ·  uptime {h}h{m:02d}m")

        t = d["temperatura"]
        if t:
            self.v_temp.config(text=f"{t['atual']:.1f} °C",
                               fg=cor_nivel(t["atual"], monitor.TEMP_AVISO, monitor.TEMP_CRITICA))
            self.d_temp.config(text=" · ".join(f"{s['nome']}: {s['temp']:.0f}°" for s in t["sensores"][:6]))
            self.g_temp.adicionar(t["atual"])
        else:
            self.v_temp.config(text="sem sensor", fg=MUTED)
            self.d_temp.config(text="Nenhum sensor em /sys/class/hwmon ou thermal")

        mem = d["memoria"]
        if mem:
            self.v_ram.config(text=f"{mem['percentual']:.1f}%",
                              fg=cor_nivel(mem["percentual"], monitor.RAM_AVISO, monitor.RAM_CRITICA))
            self.barra["value"] = mem["percentual"]
            self.d_ram.config(text=f"{mem['usada_mb']:.0f} / {mem['total_mb']:.0f} MB · swap {mem['swap_usada_mb']:.0f} MB")
            self.g_ram.adicionar(mem["percentual"])

        c = d["carga"]
        if c:
            self.v_carga.config(text=f"{c['1min']:.2f}")
            self.d_carga.config(text=f"5min {c['5min']} · 15min {c['15min']} · {c['nucleos']} núcleos")

        for i in self.t_top.get_children():
            self.t_top.delete(i)
        for p in d["top_ram"]:
            self.t_top.insert("", "end", values=(p["nome"], p["pid"], p["ram_mb"]))

        for i in self.t_prob.get_children():
            self.t_prob.delete(i)
        self.l_prob.config(text=f"Problemas ({len(d['problemas'])})")
        if not d["problemas"]:
            self.t_prob.insert("", "end", values=("", "", "Nenhum problema encontrado"))
        for p in d["problemas"]:
            self.t_prob.insert("", "end", tags=(p["severidade"],),
                               values=(p["severidade"], p["origem"], p["mensagem"]))
        self.status.config(text="atualizado às " + time.strftime("%H:%M:%S"))

    def _detalhe_problema(self, _evento):
        sel = self.t_prob.selection()
        if sel:
            sev, origem, msg = self.t_prob.item(sel[0], "values")
            if msg:
                messagebox.showinfo(f"{origem} ({sev})", msg)

    # ------------------------------------------------------------ ações
    def salvar(self):
        if not self.ultimo:
            return
        caminho = filedialog.asksaveasfilename(
            defaultextension=".txt",
            initialfile=time.strftime(f"relatorio-{self.ultimo['host']}-%Y%m%d-%H%M.txt"),
            filetypes=[("Texto", "*.txt"), ("JSON", "*.json")])
        if not caminho:
            return
        try:
            with open(caminho, "w", encoding="utf-8") as f:
                if caminho.endswith(".json"):
                    json.dump(self.ultimo, f, ensure_ascii=False, indent=2)
                else:
                    f.write(monitor.formatar_texto(self.ultimo) + "\n")
            self.status.config(text="relatório salvo")
        except OSError as e:
            messagebox.showerror("Erro ao salvar", str(e))

    def copiar(self):
        if self.ultimo:
            self.root.clipboard_clear()
            self.root.clipboard_append(monitor.formatar_texto(self.ultimo))
            self.status.config(text="relatório copiado")


def main():
    try:
        root = tk.Tk()
    except tk.TclError as e:
        raise SystemExit(f"Não foi possível abrir a janela (sem ambiente gráfico?): {e}")
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
