#!/usr/bin/env python3
"""
monitor.py - Monitor de sistema para a equipe da distro.

Mostra: temperatura da CPU, uso de RAM e relatório de problemas
(erros do kernel, serviços systemd com falha, logs de erro recentes).

Só usa a biblioteca padrão do Python 3 (sem pip).

Uso:
  python3 monitor.py                 # painel web em http://0.0.0.0:8080
  python3 monitor.py --port 9000     # outra porta
  python3 monitor.py --cli           # mostra no terminal, atualizando
  python3 monitor.py --report        # imprime o relatório uma vez e sai
  python3 monitor.py --report --json # mesmo relatório em JSON
"""
import argparse
import glob
import json
import os
import platform
import shutil
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# Limites de alerta (ajuste para a realidade do hardware de vocês)
TEMP_AVISO = 70.0   # °C
TEMP_CRITICA = 85.0  # °C
RAM_AVISO = 80.0    # %
RAM_CRITICA = 92.0  # %


# ---------------------------------------------------------------- coleta
def _ler(caminho):
    try:
        with open(caminho) as f:
            return f.read().strip()
    except OSError:
        return None


def temperatura_cpu():
    """Retorna dict com a temperatura (°C) ou None se não houver sensor."""
    candidatos = []

    # 1) hwmon (coretemp, k10temp, zenpower, cpu_thermal...)
    for hw in glob.glob("/sys/class/hwmon/hwmon*"):
        nome = _ler(os.path.join(hw, "name")) or hw
        if nome not in ("coretemp", "k10temp", "zenpower", "cpu_thermal",
                        "cpu-thermal", "soc_thermal", "acpitz"):
            continue
        for arq in glob.glob(os.path.join(hw, "temp*_input")):
            valor = _ler(arq)
            if valor and valor.lstrip("-").isdigit():
                rotulo = _ler(arq.replace("_input", "_label")) or os.path.basename(arq)
                candidatos.append((nome, rotulo, int(valor) / 1000.0))

    # 2) thermal_zone (comum em ARM e celulares)
    if not candidatos:
        for zona in glob.glob("/sys/class/thermal/thermal_zone*"):
            tipo = _ler(os.path.join(zona, "type")) or zona
            valor = _ler(os.path.join(zona, "temp"))
            if valor and valor.lstrip("-").isdigit():
                candidatos.append(("thermal", tipo, int(valor) / 1000.0))

    if not candidatos:
        return None

    maxima = max(c[2] for c in candidatos)
    return {
        "atual": round(maxima, 1),
        "sensores": [
            {"chip": c[0], "nome": c[1], "temp": round(c[2], 1)} for c in candidatos
        ],
    }


def memoria():
    info = {}
    texto = _ler("/proc/meminfo")
    if not texto:
        return None
    for linha in texto.splitlines():
        chave, _, resto = linha.partition(":")
        partes = resto.split()
        if partes:
            info[chave] = int(partes[0])  # kB
    total = info.get("MemTotal", 0)
    disp = info.get("MemAvailable", info.get("MemFree", 0))
    usada = total - disp
    swap_total = info.get("SwapTotal", 0)
    swap_usada = swap_total - info.get("SwapFree", 0)
    mb = lambda kb: round(kb / 1024, 1)
    return {
        "total_mb": mb(total),
        "usada_mb": mb(usada),
        "disponivel_mb": mb(disp),
        "percentual": round(usada * 100 / total, 1) if total else 0.0,
        "swap_total_mb": mb(swap_total),
        "swap_usada_mb": mb(swap_usada),
    }


def top_processos(n=5):
    """Processos que mais consomem RAM (via ps, se existir)."""
    if not shutil.which("ps"):
        return []
    try:
        saida = subprocess.run(
            ["ps", "-eo", "pid,rss,comm", "--sort=-rss"],
            capture_output=True, text=True, timeout=5,
        ).stdout.splitlines()[1: n + 1]
    except Exception:
        return []
    procs = []
    for linha in saida:
        partes = linha.split(None, 2)
        if len(partes) == 3 and partes[1].isdigit():
            procs.append({"pid": int(partes[0]),
                          "ram_mb": round(int(partes[1]) / 1024, 1),
                          "nome": partes[2]})
    return procs


def carga_cpu():
    texto = _ler("/proc/loadavg")
    if not texto:
        return None
    a, b, c = texto.split()[:3]
    return {"1min": float(a), "5min": float(b), "15min": float(c),
            "nucleos": os.cpu_count()}


def _rodar(cmd, timeout=10):
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip()
    except Exception:
        return None


def problemas():
    """Junta problemas encontrados no sistema. Cada item: severidade, origem, texto."""
    itens = []

    # Serviços systemd com falha
    falhos = _rodar(["systemctl", "--failed", "--no-legend", "--plain"])
    if falhos:
        for linha in falhos.splitlines():
            itens.append({"severidade": "alta", "origem": "systemd",
                          "mensagem": "Serviço com falha: " + " ".join(linha.split()[:1])})

    # Erros do kernel (dmesg pode exigir root; journalctl -k costuma funcionar)
    kernel = _rodar(["journalctl", "-k", "-p", "err", "-n", "15", "--no-pager", "-q"])
    if not kernel:
        kernel = _rodar(["dmesg", "--level=err,crit,alert,emerg"])
        if kernel:
            kernel = "\n".join(kernel.splitlines()[-15:])
    if kernel:
        for linha in kernel.splitlines():
            itens.append({"severidade": "alta", "origem": "kernel", "mensagem": linha[:300]})

    # Erros recentes do sistema (última hora)
    erros = _rodar(["journalctl", "-p", "err", "--since", "-1h", "-n", "20",
                    "--no-pager", "-q"])
    if erros:
        for linha in erros.splitlines():
            itens.append({"severidade": "media", "origem": "journal", "mensagem": linha[:300]})

    # Disco quase cheio
    try:
        uso = shutil.disk_usage("/")
        pct = uso.used * 100 / uso.total
        if pct >= 90:
            itens.append({"severidade": "alta", "origem": "disco",
                          "mensagem": f"Partição / com {pct:.0f}% de uso"})
        elif pct >= 80:
            itens.append({"severidade": "media", "origem": "disco",
                          "mensagem": f"Partição / com {pct:.0f}% de uso"})
    except OSError:
        pass

    # Alertas de temperatura e RAM
    t = temperatura_cpu()
    if t:
        if t["atual"] >= TEMP_CRITICA:
            itens.append({"severidade": "alta", "origem": "cpu",
                          "mensagem": f"Temperatura crítica: {t['atual']} °C"})
        elif t["atual"] >= TEMP_AVISO:
            itens.append({"severidade": "media", "origem": "cpu",
                          "mensagem": f"Temperatura elevada: {t['atual']} °C"})
    m = memoria()
    if m:
        if m["percentual"] >= RAM_CRITICA:
            itens.append({"severidade": "alta", "origem": "ram",
                          "mensagem": f"RAM quase esgotada: {m['percentual']}%"})
        elif m["percentual"] >= RAM_AVISO:
            itens.append({"severidade": "media", "origem": "ram",
                          "mensagem": f"Uso alto de RAM: {m['percentual']}%"})

    ordem = {"alta": 0, "media": 1, "baixa": 2}
    itens.sort(key=lambda i: ordem.get(i["severidade"], 9))
    return itens


def coletar():
    return {
        "hora": time.strftime("%Y-%m-%d %H:%M:%S"),
        "host": platform.node(),
        "kernel": platform.release(),
        "uptime_s": int(float((_ler("/proc/uptime") or "0 0").split()[0])),
        "temperatura": temperatura_cpu(),
        "memoria": memoria(),
        "carga": carga_cpu(),
        "top_ram": top_processos(),
        "problemas": problemas(),
    }


# ---------------------------------------------------------------- texto
def formatar_texto(d):
    L = []
    L.append(f"=== Relatório {d['host']} — {d['hora']} ===")
    L.append(f"Kernel: {d['kernel']}   Uptime: {d['uptime_s'] // 3600}h{(d['uptime_s'] % 3600) // 60:02d}m")
    t = d["temperatura"]
    L.append(f"CPU temp: {t['atual']} °C" if t else "CPU temp: sensor não encontrado")
    if t:
        for s in t["sensores"]:
            L.append(f"   - {s['chip']}/{s['nome']}: {s['temp']} °C")
    c = d["carga"]
    if c:
        L.append(f"Carga: {c['1min']} / {c['5min']} / {c['15min']}  ({c['nucleos']} núcleos)")
    m = d["memoria"]
    if m:
        L.append(f"RAM: {m['usada_mb']} / {m['total_mb']} MB ({m['percentual']}%)  "
                 f"Swap: {m['swap_usada_mb']} / {m['swap_total_mb']} MB")
    if d["top_ram"]:
        L.append("Top RAM:")
        for p in d["top_ram"]:
            L.append(f"   - {p['nome']} (pid {p['pid']}): {p['ram_mb']} MB")
    L.append(f"Problemas ({len(d['problemas'])}):")
    if not d["problemas"]:
        L.append("   nenhum problema encontrado")
    for p in d["problemas"]:
        L.append(f"   [{p['severidade'].upper()}] {p['origem']}: {p['mensagem']}")
    return "\n".join(L)


# ---------------------------------------------------------------- web
PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Monitor da Distro</title>
<style>
 body{font-family:system-ui,sans-serif;background:#111418;color:#e6e6e6;margin:0;padding:16px}
 h1{font-size:20px;margin:0 0 4px} .sub{color:#8a93a0;font-size:13px;margin-bottom:16px}
 .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
 .card{background:#1b2027;border-radius:10px;padding:14px}
 .big{font-size:34px;font-weight:600} .ok{color:#4ade80}.med{color:#fbbf24}.alta{color:#f87171}
 .bar{height:8px;background:#2a313b;border-radius:4px;overflow:hidden;margin:8px 0}
 .bar>div{height:100%;background:#4ade80}
 table{width:100%;border-collapse:collapse;font-size:13px} td{padding:4px 6px;border-top:1px solid #2a313b;vertical-align:top}
 .tag{padding:1px 6px;border-radius:4px;font-size:11px;font-weight:600}
 .tag.alta{background:#4c1d1d}.tag.media{background:#4a3a10;color:#fbbf24}
 button{background:#2d6cdf;color:#fff;border:0;border-radius:6px;padding:8px 12px;cursor:pointer}
</style></head><body>
<h1>Monitor da Distro</h1><div class="sub" id="sub">carregando...</div>
<div class="grid">
 <div class="card"><div>Temperatura da CPU</div><div class="big" id="temp">-</div><div id="sensores" class="sub"></div></div>
 <div class="card"><div>Memória RAM</div><div class="big" id="ram">-</div>
  <div class="bar"><div id="rambar" style="width:0"></div></div><div id="ramdet" class="sub"></div></div>
 <div class="card"><div>Carga da CPU</div><div class="big" id="carga">-</div><div class="sub" id="nuc"></div></div>
</div>
<div class="grid" style="margin-top:12px">
 <div class="card"><div style="margin-bottom:6px">Processos que mais usam RAM</div><table id="top"></table></div>
 <div class="card" style="grid-column:span 2"><div style="margin-bottom:6px;display:flex;justify-content:space-between">
  <span>Relatório de problemas</span><button onclick="baixar()">Baixar relatório</button></div>
  <table id="probs"></table></div>
</div>
<script>
let ultimo=null;
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
function cor(v,a,c){return v>=c?'alta':v>=a?'med':'ok'}
async function atualizar(){
 try{
  const d=await (await fetch('/api/status')).json(); ultimo=d;
  document.getElementById('sub').textContent=d.host+' · kernel '+d.kernel+' · '+d.hora;
  const t=d.temperatura, te=document.getElementById('temp');
  if(t){te.textContent=t.atual+' °C';te.className='big '+cor(t.atual,__TA__,__TC__);
   document.getElementById('sensores').textContent=t.sensores.map(s=>s.nome+': '+s.temp+'°').join(' · ')}
  else{te.textContent='sem sensor';te.className='big'}
  const m=d.memoria;
  if(m){const r=document.getElementById('ram');r.textContent=m.percentual+'%';r.className='big '+cor(m.percentual,__RA__,__RC__);
   const b=document.getElementById('rambar');b.style.width=m.percentual+'%';
   document.getElementById('ramdet').textContent=m.usada_mb+' / '+m.total_mb+' MB · swap '+m.swap_usada_mb+' MB'}
  if(d.carga){document.getElementById('carga').textContent=d.carga['1min'];
   document.getElementById('nuc').textContent='5min '+d.carga['5min']+' · 15min '+d.carga['15min']+' · '+d.carga.nucleos+' núcleos'}
  document.getElementById('top').innerHTML=d.top_ram.map(p=>'<tr><td>'+esc(p.nome)+'</td><td>'+p.ram_mb+' MB</td></tr>').join('');
  document.getElementById('probs').innerHTML=d.problemas.length?d.problemas.map(p=>
   '<tr><td><span class="tag '+p.severidade+'">'+p.severidade+'</span></td><td>'+esc(p.origem)+'</td><td>'+esc(p.mensagem)+'</td></tr>').join('')
   :'<tr><td class="ok">Nenhum problema encontrado</td></tr>';
 }catch(e){document.getElementById('sub').textContent='erro ao buscar dados'}
}
function baixar(){window.location='/report.txt'}
atualizar();setInterval(atualizar,3000);
</script></body></html>"""
PAGINA = (PAGINA.replace("__TA__", str(TEMP_AVISO)).replace("__TC__", str(TEMP_CRITICA))
          .replace("__RA__", str(RAM_AVISO)).replace("__RC__", str(RAM_CRITICA)))


class Handler(BaseHTTPRequestHandler):
    def _enviar(self, corpo, tipo, extra=None):
        dados = corpo.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._enviar(PAGINA, "text/html; charset=utf-8")
        elif self.path == "/api/status":
            self._enviar(json.dumps(coletar(), ensure_ascii=False), "application/json")
        elif self.path == "/report.txt":
            self._enviar(formatar_texto(coletar()), "text/plain; charset=utf-8",
                         {"Content-Disposition": 'attachment; filename="relatorio.txt"'})
        else:
            self.send_error(404)

    def log_message(self, *a):
        pass


def main():
    ap = argparse.ArgumentParser(description="Monitor de sistema da distro")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--cli", action="store_true", help="modo terminal com atualização")
    ap.add_argument("--report", action="store_true", help="imprime o relatório e sai")
    ap.add_argument("--json", action="store_true", help="com --report, saída em JSON")
    a = ap.parse_args()

    if a.report:
        d = coletar()
        print(json.dumps(d, ensure_ascii=False, indent=2) if a.json else formatar_texto(d))
        return
    if a.cli:
        try:
            while True:
                print("\033[2J\033[H" + formatar_texto(coletar()))
                time.sleep(2)
        except KeyboardInterrupt:
            return
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"Painel em http://{a.host}:{a.port}  (Ctrl+C para sair)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
