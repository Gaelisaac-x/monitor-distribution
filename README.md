<h1 align="center">Monitor da Distro</h1>

<p align="center">
  <img src="https://img.shields.io/badge/License-MIT-green?style=flat-square" alt="Licença MIT">
  <img src="https://img.shields.io/badge/Platform-Linux-FCC624?style=flat-square&logo=linux&logoColor=black" alt="Plataforma Linux">
  <img src="https://img.shields.io/badge/GUI-Tkinter-blue?style=flat-square" alt="Interface Tkinter">
  <img src="https://img.shields.io/badge/Dependencies-None-brightgreen?style=flat-square" alt="Sem dependências">
  <img src="https://img.shields.io/badge/Type-Open%20Source-orange?style=flat-square" alt="Open Source">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/PYTHON-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/SHELL-4EAA25?style=for-the-badge&logo=gnubash&logoColor=white" alt="Shell">
</p>

---

Monitor gráfico de **temperatura da CPU**, **uso de memória RAM** e **relatório de problemas** para Linux. Criado para a equipe da nossa distro, funciona em qualquer sistema com Python 3 e Tkinter, sem instalar bibliotecas extras.

<p align="center">
  <img src="docs/captura.png" alt="Captura de tela do Monitor da Distro" width="720">
</p>

## Recursos

- Temperatura da CPU em tempo real, com cores de aviso e de nível crítico
- Uso de RAM e swap, com barra de progresso e os processos que mais consomem
- Carga do processador (1, 5 e 15 minutos)
- Gráficos dos últimos 3 minutos
- Relatório de problemas: serviços com falha, erros do kernel, erros de log, disco quase cheio
- Salvar o relatório em `.txt` ou `.json`, ou copiar para colar em uma issue
- Modo terminal e painel web, para quando não há ambiente gráfico

## Requisitos

- Linux com ambiente gráfico
- Python 3
- Tkinter

| Distribuição | Instalar o Tkinter |
|---|---|
| Debian, Ubuntu, Mint | `sudo apt install python3-tk` |
| Fedora | `sudo dnf install python3-tkinter` |
| Arch, Manjaro | `sudo pacman -S tk` |
| openSUSE | `sudo zypper install python3-tk` |
| Alpine | `sudo apk add py3-tkinter` |

## Instalação

```bash
git clone https://github.com/USUARIO/NOME-DO-REPO.git
cd NOME-DO-REPO
bash instalar.sh
```

Para abrir junto com a sessão: `bash instalar.sh --autostart`.
Depois é só abrir **Monitor da Distro** no menu de aplicativos ou rodar `monitor-distro`.

Para remover: `bash desinstalar.sh`.

## Uso sem instalar

```bash
python3 monitor_gui.py            # janela gráfica
python3 monitor.py --cli          # painel no terminal
python3 monitor.py --report       # relatório único
python3 monitor.py --report --json
python3 monitor.py                # painel web em http://localhost:8080
```

## Configuração

Os limites de alerta ficam no início do `monitor.py`:

```python
TEMP_AVISO = 70.0    # °C
TEMP_CRITICA = 85.0  # °C
RAM_AVISO = 80.0     # %
RAM_CRITICA = 92.0   # %
```

## Problemas comuns

- **`No module named tkinter`**: instale o Tkinter conforme a tabela acima.
- **Temperatura "sem sensor"**: instale o `lm-sensors` e rode `sudo sensors-detect`. Máquinas virtuais não têm sensor de temperatura.
- **Sem ambiente gráfico (SSH ou terminal puro)**: use `python3 monitor.py --cli`.

## Contribuindo

Sugestões e correções são bem-vindas: abra uma issue ou envie um pull request.

## Licença

Distribuído sob a licença MIT. Veja o arquivo `LICENSE`.
