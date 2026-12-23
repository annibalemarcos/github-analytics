# GitHub Analytics

Dashboard local em Flask para as métricas dos seus repositórios do GitHub (API oficial).

## Como usar (Windows 10/11)
1. Instale o Python 3.11+ (marque "Add python.exe to PATH").
2. Execute `install.bat` (cria o ambiente virtual, instala dependências e cria o `.env`).
3. Execute `run.bat` e acesse http://localhost:5551
4. No primeiro acesso, crie a senha local. Depois, em Configurações, cole o token e clique em Testar conexão.

## Notas
- Funciona offline: Bootstrap 5, Bootstrap Icons e Chart.js estão em `static/vendor/` (licenças MIT incluídas). Só a coleta de dados precisa de internet.
- Sem token: 60 requisições/hora e sem Traffic. Com token: 5.000/hora.
- O GitHub só expõe 14 dias de Traffic; o app acumula cada dia a cada coleta em `data/github_analytics.db`.
- O token fica salvo em texto no SQLite local (`data/`). Não compartilhe nem versione essa pasta.
- Para parar: Ctrl+C na janela do terminal.
- **Traffic Explorer** (accordion e `/repo/<nome>`): views, visitantes, clones, clonadores, origens e páginas populares com filtros de período e variação. Lê só do SQLite (`/api/traffic/<repo>`); referrers e páginas também ficam guardados a cada coleta. A API não informa quem visitou/clonou, IPs, localização nem dispositivo.
