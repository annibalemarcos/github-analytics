(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const csrf = ($('meta[name="csrf-token"]') || {}).content || "";
  const GA = window.GA || {};
  const PALETTE = ["#0d6efd", "#6f42c1", "#d63384", "#fd7e14", "#198754", "#20c997", "#0dcaf0", "#ffc107", "#6c757d"];
  const fmt = (n) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("pt-BR"));
  const fmtDate = (iso) => new Date(iso).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  const fmtDay = (d) => d.slice(8, 10) + "/" + d.slice(5, 7);
  const updateOperationProgress = (id, message, percent = null) => {
    const box = $("#" + id);
    if (!box) return;
    box.classList.remove("d-none");
    const label = $("[data-progress-label]", box);
    const bar = $(".progress-bar", box);
    const track = $(".progress", box);
    label.textContent = message;
    if (percent === null) {
      bar.className = "progress-bar progress-bar-striped progress-bar-animated";
      bar.style.width = "100%";
      track.removeAttribute("aria-valuenow");
      track.setAttribute("aria-valuetext", "Em andamento");
    } else {
      const value = Math.max(0, Math.min(100, Math.round(percent)));
      bar.className = "progress-bar";
      bar.style.width = value + "%";
      track.setAttribute("aria-valuenow", String(value));
      track.setAttribute("aria-valuemin", "0");
      track.setAttribute("aria-valuemax", "100");
      track.setAttribute("aria-valuetext", value + "%");
    }
  };
  const hideOperationProgress = (id) => { const box = $("#" + id); if (box) box.classList.add("d-none"); };

  // Ajuda contextual do dashboard
  const helpContent = {
    repos: ["Repositórios", "Quantidade de repositórios do usuário carregados nesta coleta. O número no cabeçalho da seção mostra quantos estão visíveis em relação ao total carregado.", "A lista inclui repositórios públicos e privados acessíveis pela conta configurada. A variação, quando disponível, compara com a coleta escolhida no topo."],
    stars: ["Stars", "Soma das estrelas recebidas pelos repositórios. Uma estrela é uma forma de alguém marcar que gostou ou quer acompanhar um projeto.", "O total vem dos dados atuais dos repositórios. A variação compara com a coleta anterior ou período selecionado."],
    forks: ["Forks", "Soma dos forks dos repositórios. Um fork é uma cópia do repositório criada no GitHub para adaptar o projeto ou contribuir.", "A variação compara com a coleta de referência selecionada."],
    watchers: ["Watchers", "Soma das pessoas inscritas para acompanhar notificações dos repositórios. No GitHub, watchers representam assinaturas de notificações.", "O dado é coletado por repositório e pode exigir chamadas adicionais à API. A variação compara com a coleta de referência."],
    views: ["Views (14d)", "Visualizações registradas pelo GitHub nos últimos 14 dias, somadas entre os repositórios.", "A API do GitHub só disponibiliza uma janela móvel de 14 dias. O app guarda os valores diários obtidos nas coletas. Views podem incluir visitas repetidas."],
    visitors: ["Visitantes (14d)", "Visitantes únicos informados pelo GitHub na janela dos últimos 14 dias, somados entre repositórios.", "O GitHub deduplica visitantes dentro da janela de cada repositório. A mesma pessoa pode aparecer em mais de um repositório, então a soma não é necessariamente de pessoas distintas."],
    clones: ["Clones (14d)", "Número de operações de clonagem registradas pelo GitHub nos últimos 14 dias, somadas entre repositórios.", "Não identifica quem clonou. O app acumula observações diárias feitas nas coletas, pois a API mantém uma janela móvel."],
    cloners: ["Clonadores (14d)", "Clonadores únicos indicados pelo GitHub na janela de 14 dias, somados entre repositórios.", "Não representa necessariamente pessoas distintas entre repositórios. O GitHub oferece valores agregados, sem identificar usuários."],
    issues: ["Issues abertas", "Quantidade de issues que estão abertas nos repositórios. Issues são usadas para acompanhar tarefas, dúvidas, sugestões e problemas.", "É uma contagem atual da coleta. Issues fechadas não entram no total."],
    releases: ["Releases", "Soma das versões publicadas como releases nos repositórios.", "Uma release pode reunir arquivos e notas de uma versão do projeto. O número representa releases encontradas na coleta."],
    commits: ["Commits", "Quantidade de commits contabilizada pelo app nos repositórios. Commits são registros de alterações no histórico do código.", "A contagem depende dos dados disponíveis na API e da coleta do app. A variação compara com a coleta de referência."],
    chart_stars: ["Top por Stars e Forks", "Compara os repositórios com mais Stars e Forks. Cada barra mostra a quantidade de cada indicador no repositório.", "A quantidade de repositórios exibida é definida nas configurações de rankings e gráficos."],
    chart_traffic: ["Top de tráfego (14d)", "Compara Views e Clones recentes por repositório. Os valores se referem ao período de 14 dias da API do GitHub.", "Views podem repetir visitantes. Clones são operações, não pessoas. O gráfico inclui os repositórios com maiores valores de tráfego."],
    chart_history: ["Histórico", "Mostra como os indicadores registrados pelo app evoluíram entre coletas.", "O histórico começa quando o app realiza a primeira coleta. Lacunas indicam dias sem registro, e não valores zero."],
    chart_languages: ["Linguagens", "Distribuição das linguagens principais detectadas nos repositórios.", "A classificação vem dos metadados do GitHub e considera uma linguagem principal por repositório."],
    chart_daily: ["Traffic diário acumulado", "Exibe os valores diários de Views e Clones que o app conseguiu guardar em suas coletas.", "O GitHub só expõe os últimos 14 dias por chamada. A cobertura anterior depende de o app ter coletado e armazenado esses dias. Dias sem coleta não são preenchidos como zero."],
    rank_stars: ["Ranking de Stars", "Lista os repositórios em ordem decrescente de Stars, indicando os que receberam mais estrelas."],
    rank_forks: ["Ranking de Forks", "Lista os repositórios em ordem decrescente de forks, indicando os que foram mais copiados."],
    rank_views: ["Ranking de Views", "Ordena os repositórios pelo número de visualizações de páginas nos últimos 14 dias."],
    rank_clones: ["Ranking de Clones", "Ordena os repositórios pelas operações de clonagem registradas nos últimos 14 dias."],
    rank_activity: ["Ranking de atividade", "Ordena os repositórios pela data da última atualização enviada ao GitHub. O tempo exibido indica quanto tempo passou desde essa atividade."]
  };
  const helpModalEl = $("#dashboardHelpModal");
  if (helpModalEl && window.bootstrap) {
    const helpModal = bootstrap.Modal.getOrCreateInstance(helpModalEl);
    $$("[data-help-key]").forEach((button) => button.addEventListener("click", () => {
      const item = helpContent[button.dataset.helpKey];
      if (!item) return;
      $("#dashboardHelpTitle").textContent = item[0];
      const body = $("#dashboardHelpBody");
      body.replaceChildren();
      item.slice(1).forEach((paragraph) => {
        const p = document.createElement("p");
        p.textContent = paragraph;
        body.appendChild(p);
      });
      helpModal.show();
    }));
  }

  // CRUD de repositórios via API autenticada do GitHub
  const uploadFilesToRepo = (repoName, files, message, onProgress = () => {}) => {
    const form = new FormData();
    form.append("message", message || "Adicionar arquivos pelo GitHub Analytics");
    files.forEach((file) => {
      const pieces = (file.webkitRelativePath || file.name).replace(/\\/g, "/").split("/");
      form.append("paths", pieces.length > 1 ? pieces.slice(1).join("/") : pieces[0]);
      form.append("files", file, file.name);
    });
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/repos/" + encodeURIComponent(repoName) + "/upload");
      xhr.setRequestHeader("X-CSRF-Token", csrf);
      xhr.upload.addEventListener("progress", (event) => {
        if (event.lengthComputable) onProgress("Transferindo arquivos", 5 + event.loaded / event.total * 85);
        else onProgress("Transferindo arquivos", null);
      });
      xhr.upload.addEventListener("load", () => onProgress("Arquivos enviados. O GitHub está criando o commit", null));
      xhr.addEventListener("load", () => {
        let result = {};
        try { result = JSON.parse(xhr.responseText); } catch (e) { /* resposta pode ser vazia em erros de tamanho */ }
        if (xhr.status < 200 || xhr.status >= 300 || !result.ok) reject(new Error(result.error || "O envio da pasta falhou. Tente novamente pelo botão Enviar pasta."));
        else resolve(result);
      });
      xhr.addEventListener("error", () => reject(new Error("Falha de conexão durante o envio da pasta.")));
      xhr.addEventListener("abort", () => reject(new Error("O envio foi cancelado.")));
      onProgress("Preparando arquivos para envio", 0);
      xhr.send(form);
    });
  };
  const repoManagerForm = $("#repoManagerForm");
  const repoDeleteForm = $("#repoDeleteForm");
  if (repoManagerForm && repoDeleteForm) {
    const managerModal = bootstrap.Modal.getOrCreateInstance($("#repoManagerModal"));
    const deleteModal = bootstrap.Modal.getOrCreateInstance($("#repoDeleteModal"));
    let repoMode = "create";
    let originalRepoName = "";
    const managerAlert = $("#repoManagerAlert");
    const deleteAlert = $("#repoDeleteAlert");
    const showRepoAlert = (element, message) => { element.textContent = message; element.className = "alert alert-danger"; };
    const sendRepoRequest = async (url, method, payload) => {
      const response = await fetch(url, { method, headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(payload) });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || "A operação não foi concluída.");
      return result;
    };
    $("#repoManagerFolder").addEventListener("change", (event) => {
      const files = Array.from(event.target.files || []);
      const bytes = files.reduce((sum, file) => sum + file.size, 0);
      $("#repoManagerFolderSummary").textContent = files.length
        ? `${files.length} arquivo(s) selecionado(s), ${(bytes / (1024 * 1024)).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB. O conteúdo vai para a raiz do repositório, mantendo subpastas.`
        : "Você pode escolher uma pasta para enviar ao novo repositório assim que ele for criado. Arquivos existentes fora da pasta serão mantidos. Até 200 arquivos, 20 MB por arquivo e 25 MB no total.";
    });
    $$("[data-repo-action]").forEach((button) => button.addEventListener("click", (event) => {
      event.preventDefault(); event.stopPropagation();
      const action = button.dataset.repoAction;
      if (action === "delete") {
        originalRepoName = button.dataset.repoName;
        $("#repoDeleteExpected").textContent = originalRepoName;
        $("#repoDeleteName").value = "";
        $("#repoDeleteSubmit").disabled = true;
        hideOperationProgress("repoDeleteProgress");
        deleteAlert.className = "alert d-none";
        deleteModal.show();
        return;
      }
      if (action === "upload") {
        $("#repoUploadTarget").value = button.dataset.repoName;
        $("#repoUploadFiles").value = "";
        $("#repoUploadSummary").textContent = "Os arquivos serão enviados à raiz do repositório, preservando as subpastas. Arquivos existentes fora da pasta escolhida serão mantidos.";
        $("#repoUploadAlert").className = "alert d-none";
        bootstrap.Modal.getOrCreateInstance($("#repoUploadModal")).show();
        return;
      }
      repoMode = action;
      hideOperationProgress("repoManagerProgress");
      originalRepoName = button.dataset.repoName || "";
      $("#repoManagerTitle").textContent = action === "edit" ? "Editar repositório" : "Novo repositório";
      $("#repoManagerSubmit").textContent = action === "edit" ? "Salvar alterações" : "Criar";
      $("#repoManagerName").value = originalRepoName;
      $("#repoManagerDescription").value = button.dataset.repoDescription || "";
      $("#repoManagerPrivate").checked = button.dataset.repoPrivate === "true";
      $("#repoManagerName").readOnly = false;
      $("#repoManagerInitWrap").classList.toggle("d-none", action === "edit");
      $("#repoManagerFolderWrap").classList.toggle("d-none", action === "edit");
      $("#repoManagerFolder").value = "";
      $("#repoManagerFolderSummary").textContent = "Você pode escolher uma pasta para enviar ao novo repositório assim que ele for criado. Arquivos existentes fora da pasta serão mantidos. Até 200 arquivos, 20 MB por arquivo e 25 MB no total.";
      $("#repoManagerInit").checked = true;
      managerAlert.className = "alert d-none";
      managerModal.show();
    }));
    $("#repoDeleteName").addEventListener("input", (event) => { $("#repoDeleteSubmit").disabled = event.target.value !== originalRepoName; });
    repoDeleteForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = $("#repoDeleteSubmit"); submit.disabled = true; submit.textContent = "Excluindo…";
      updateOperationProgress("repoDeleteProgress", "Enviando solicitação de exclusão ao GitHub");
      try { await sendRepoRequest("/api/repos/" + encodeURIComponent(originalRepoName), "DELETE", { confirm_name: $("#repoDeleteName").value }); location.reload(); }
      catch (error) { hideOperationProgress("repoDeleteProgress"); showRepoAlert(deleteAlert, error.message); submit.disabled = false; submit.textContent = "Excluir permanentemente"; }
    });
    repoManagerForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const submit = $("#repoManagerSubmit"); submit.disabled = true; submit.textContent = "Salvando…";
      if (repoMode === "upload_retry") {
        try { await uploadFilesToRepo(originalRepoName, Array.from($("#repoManagerFolder").files || []), "Adicionar arquivos pelo GitHub Analytics", (label, percent) => updateOperationProgress("repoManagerProgress", label, percent)); location.reload(); }
        catch (error) { hideOperationProgress("repoManagerProgress"); showRepoAlert(managerAlert, `O repositório ${originalRepoName} já foi criado. O envio falhou: ${error.message}`); submit.disabled = false; submit.textContent = "Tentar envio novamente"; }
        return;
      }
      const payload = { name: $("#repoManagerName").value.trim(), description: $("#repoManagerDescription").value.trim(), private: $("#repoManagerPrivate").checked,
        auto_init: $("#repoManagerInit").checked };
      const url = repoMode === "edit" ? "/api/repos/" + encodeURIComponent(originalRepoName) : "/api/repos";
      try {
        updateOperationProgress("repoManagerProgress", repoMode === "edit" ? "Salvando alterações no GitHub" : "Criando repositório no GitHub");
        const result = await sendRepoRequest(url, repoMode === "edit" ? "PATCH" : "POST", payload);
        const selectedFiles = Array.from($("#repoManagerFolder").files || []);
        if (repoMode === "create" && selectedFiles.length) {
          originalRepoName = result.name || payload.name;
          submit.textContent = `Enviando ${selectedFiles.length} arquivo(s)…`;
          try { await uploadFilesToRepo(originalRepoName, selectedFiles, "Adicionar arquivos iniciais pelo GitHub Analytics", (label, percent) => updateOperationProgress("repoManagerProgress", label, percent)); }
          catch (uploadError) {
            hideOperationProgress("repoManagerProgress");
            repoMode = "upload_retry";
            $("#repoManagerTitle").textContent = "Repositório criado, envio pendente";
            $("#repoManagerName").value = originalRepoName;
            $("#repoManagerName").readOnly = true;
            showRepoAlert(managerAlert, `O repositório ${originalRepoName} foi criado, mas o envio da pasta falhou: ${uploadError.message}`);
            submit.disabled = false;
            submit.textContent = "Tentar envio novamente";
            return;
          }
        }
        location.reload();
      }
      catch (error) { hideOperationProgress("repoManagerProgress"); showRepoAlert(managerAlert, error.message); submit.disabled = false; submit.textContent = repoMode === "edit" ? "Salvar alterações" : "Criar"; }
    });
  }

  const repoUploadForm = $("#repoUploadForm");
  if (repoUploadForm) {
    const uploadInput = $("#repoUploadFiles");
    const uploadSummary = $("#repoUploadSummary");
    const uploadAlert = $("#repoUploadAlert");
    const uploadButton = $("#repoUploadSubmit");
    $("#repoUploadModal").addEventListener("show.bs.modal", () => { hideOperationProgress("repoUploadProgress"); uploadAlert.className = "alert d-none"; });
    uploadInput.addEventListener("change", () => {
      const files = Array.from(uploadInput.files || []);
      const bytes = files.reduce((sum, file) => sum + file.size, 0);
      uploadSummary.textContent = files.length
        ? `${files.length} arquivo(s) selecionado(s), ${(bytes / (1024 * 1024)).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB. Serão enviados à raiz, preservando as subpastas internas.`
        : "Os arquivos serão enviados à raiz do repositório, preservando as subpastas.";
    });
    repoUploadForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const files = Array.from(uploadInput.files || []);
      if (!files.length) return;
      uploadAlert.className = "alert d-none";
      uploadButton.disabled = true;
      uploadButton.textContent = `Enviando ${files.length} arquivo(s)…`;
      try {
        const result = await uploadFilesToRepo($("#repoUploadTarget").value, files, $("#repoUploadMessage").value.trim(), (label, percent) => updateOperationProgress("repoUploadProgress", label, percent));
        if (result.commit) window.open(result.commit, "_blank", "noopener");
        location.reload();
      } catch (error) {
        hideOperationProgress("repoUploadProgress");
        uploadAlert.textContent = error.message;
        uploadAlert.className = "alert alert-danger";
        uploadButton.disabled = false;
        uploadButton.innerHTML = '<i class="bi bi-upload"></i> Enviar e criar commit';
      }
    });
  }

  if (GA.page === "repo_files") {
    const repoName = GA.repoName;
    const branchSelect = $("#repoFileBranch");
    const fileList = $("#repoFileList");
    const historyList = $("#repoFileHistory");
    const pathInput = $("#repoEditorPath");
    const contentInput = $("#repoEditorContent");
    const diffBox = $("#repoDiff");
    const diffStatus = $("#repoDiffStatus");
    const saveButton = $("#repoCommitButton");
    const deleteButton = $("#repoFileDelete");
    const alertBox = $("#repoFilesAlert");
    const state = { headSha: "", files: [], path: "", original: "", mode: "", deleted: false, timer: null };
    const repoApi = async (endpoint, options = {}) => {
      const response = await fetch(`/api/repos/${encodeURIComponent(repoName)}/${endpoint}`, options);
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || "A operação falhou.");
      return result;
    };
    const showRepoFilesError = (message) => { alertBox.textContent = message; alertBox.className = "alert alert-danger"; };
    const clearRepoFilesError = () => { alertBox.className = "alert d-none"; };
    const hasEditorChanges = () => state.deleted || (state.mode === "new" && (pathInput.value.trim() || contentInput.value)) || (state.mode === "edit" && contentInput.value !== state.original);
    const resetEditor = () => {
      state.path = ""; state.original = ""; state.mode = ""; state.deleted = false;
      pathInput.value = ""; pathInput.disabled = true; contentInput.value = ""; contentInput.disabled = true;
      deleteButton.classList.add("d-none");
      $("#repoEditorHeading").textContent = "Selecione um arquivo ou crie um novo";
      diffBox.replaceChildren(); const note = document.createElement("span"); note.className = "text-body-secondary"; note.textContent = "A comparação aparecerá aqui."; diffBox.appendChild(note);
      diffStatus.textContent = "Sem alterações pendentes"; saveButton.disabled = true;
    };
    const renderDiff = (diff) => {
      diffBox.replaceChildren();
      if (!diff) {
        const note = document.createElement("span"); note.className = "text-body-secondary"; note.textContent = "Sem alterações pendentes."; diffBox.appendChild(note);
        diffStatus.textContent = "Sem alterações pendentes"; saveButton.disabled = true; return;
      }
      diff.split("\n").forEach((line, index, lines) => {
        if (index === lines.length - 1 && line === "") return;
        const span = document.createElement("span"); span.className = "repo-diff-line";
        if (line.startsWith("+") && !line.startsWith("+++")) span.classList.add("repo-diff-add");
        else if (line.startsWith("-") && !line.startsWith("---")) span.classList.add("repo-diff-remove");
        else if (line.startsWith("@@") || line.startsWith("---") || line.startsWith("+++")) span.classList.add("repo-diff-meta");
        span.textContent = line || " "; diffBox.appendChild(span);
      });
      diffStatus.textContent = "Alterações pendentes"; saveButton.disabled = false;
    };
    const updateDiff = async () => {
      if (state.mode === "new") state.path = pathInput.value.trim();
      if (!state.path || state.deleted) {
        if (state.deleted) {
          const removed = state.original.split("\n").map((line) => "-" + line).join("\n");
          renderDiff(`--- a/${state.path}\n+++ /dev/null\n${removed}`);
        } else renderDiff("");
        return;
      }
      if (state.mode === "new" && !contentInput.value) {
        renderDiff(`--- /dev/null\n+++ b/${state.path}\n@@ -0,0 +0,0 @@`); return;
      }
      try {
        const result = await repoApi("diff", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({ path: state.path, old: state.original, new: contentInput.value }) });
        renderDiff(result.diff);
      } catch (error) { showRepoFilesError(error.message); }
    };
    const scheduleDiff = () => { clearTimeout(state.timer); state.timer = setTimeout(updateDiff, 250); };
    const renderFileList = () => {
      const filter = $("#repoFileSearch").value.trim().toLowerCase();
      fileList.replaceChildren();
      const matches = state.files.filter((file) => file.path.toLowerCase().includes(filter));
      if (!matches.length) { const empty = document.createElement("div"); empty.className = "small text-body-secondary p-2"; empty.textContent = filter ? "Nenhum caminho corresponde à busca." : "Esta branch não tem arquivos."; fileList.appendChild(empty); return; }
      matches.forEach((file) => {
        const button = document.createElement("button"); button.type = "button"; button.className = "repo-file-link" + (file.path === state.path ? " active" : "");
        button.textContent = file.path; button.title = `${file.path} · ${Number(file.size || 0).toLocaleString("pt-BR")} bytes`;
        button.addEventListener("click", () => openFile(file.path)); fileList.appendChild(button);
      });
    };
    const openFile = async (path) => {
      if (hasEditorChanges() && path !== state.path && !confirm("Descartar as alterações locais não commitadas e abrir outro arquivo?")) return;
      clearRepoFilesError(); resetEditor();
      try {
        const result = await repoApi(`file?branch=${encodeURIComponent(branchSelect.value)}&path=${encodeURIComponent(path)}`);
        state.path = path; state.original = result.content; state.mode = "edit";
        pathInput.disabled = false; pathInput.readOnly = true; pathInput.value = path;
        contentInput.disabled = false; contentInput.value = result.content;
        deleteButton.classList.remove("d-none");
        $("#repoEditorHeading").textContent = path;
        renderFileList(); renderDiff("");
      } catch (error) { showRepoFilesError(error.message); }
    };
    const loadTreeAndHistory = async () => {
      clearRepoFilesError(); resetEditor();
      fileList.innerHTML = '<div class="small text-body-secondary p-2">Carregando arquivos…</div>';
      historyList.innerHTML = '<div class="small text-body-secondary p-3">Carregando commits…</div>';
      try {
        const [tree, history] = await Promise.all([
          repoApi(`tree?branch=${encodeURIComponent(branchSelect.value)}`),
          repoApi(`history?branch=${encodeURIComponent(branchSelect.value)}`)
        ]);
        state.headSha = tree.head_sha; state.files = tree.files;
        renderFileList();
        if (tree.truncated) showRepoFilesError("A API limitou a árvore de arquivos retornada. Use a busca para localizar entre os caminhos carregados.");
        historyList.replaceChildren();
        if (!history.commits.length) { const empty = document.createElement("div"); empty.className = "small text-body-secondary p-3"; empty.textContent = "Nenhum commit nesta branch."; historyList.appendChild(empty); }
        history.commits.forEach((commit) => {
          const link = document.createElement("a"); link.className = "list-group-item list-group-item-action py-2"; link.href = commit.url || "#"; link.target = "_blank"; link.rel = "noopener noreferrer";
          const message = document.createElement("div"); message.className = "repo-history-message small fw-semibold"; message.textContent = commit.message;
          const meta = document.createElement("div"); meta.className = "small text-body-secondary";
          const date = commit.date ? new Date(commit.date).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "";
          meta.textContent = `${commit.author} · ${date} · ${commit.sha.slice(0, 7)}`;
          link.append(message, meta); historyList.appendChild(link);
        });
      } catch (error) { fileList.replaceChildren(); historyList.replaceChildren(); showRepoFilesError(error.message); }
    };
    const loadBranches = async () => {
      try {
        const result = await repoApi("branches");
        branchSelect.replaceChildren();
        result.branches.forEach((branch) => {
          const option = document.createElement("option"); option.value = branch.name; option.textContent = branch.name + (branch.protected ? " 🔒" : ""); option.dataset.sha = branch.sha;
          branchSelect.appendChild(option);
        });
        if (!result.branches.length) throw new Error("Este repositório ainda não tem branches.");
        branchSelect.value = result.default || result.branches[0].name;
        await loadTreeAndHistory();
      } catch (error) { showRepoFilesError(error.message); }
    };
    $("#repoFileSearch").addEventListener("input", renderFileList);
    $("#repoFilesReload").addEventListener("click", () => {
      if (!hasEditorChanges() || confirm("Descartar as alterações locais não commitadas e recarregar a branch?")) loadTreeAndHistory();
    });
    branchSelect.addEventListener("change", () => {
      if (!hasEditorChanges() || confirm("Descartar as alterações locais não commitadas e trocar de branch?")) loadTreeAndHistory();
    });
    $("#repoFileNew").addEventListener("click", () => {
      if (hasEditorChanges() && !confirm("Descartar as alterações locais não commitadas e iniciar outro arquivo?")) return;
      resetEditor(); state.mode = "new"; pathInput.disabled = false; pathInput.readOnly = false; contentInput.disabled = false;
      pathInput.focus(); $("#repoEditorHeading").textContent = "Novo arquivo"; deleteButton.classList.add("d-none");
      contentInput.value = ""; scheduleDiff();
    });
    pathInput.addEventListener("input", scheduleDiff);
    contentInput.addEventListener("input", scheduleDiff);
    contentInput.addEventListener("keydown", (event) => {
      if (event.key === "Tab" && !contentInput.disabled) {
        event.preventDefault(); const start = contentInput.selectionStart; const end = contentInput.selectionEnd;
        contentInput.setRangeText("    ", start, end, "end"); scheduleDiff();
      }
    });
    deleteButton.addEventListener("click", () => {
      if (state.mode === "new") return;
      if (state.deleted) { state.deleted = false; deleteButton.innerHTML = '<i class="bi bi-trash"></i> Marcar para exclusão'; }
      else if (confirm(`Marcar ${state.path} para exclusão neste commit?`)) { state.deleted = true; deleteButton.innerHTML = '<i class="bi bi-arrow-counterclockwise"></i> Cancelar exclusão'; }
      updateDiff();
    });
    saveButton.addEventListener("click", async () => {
      const path = pathInput.value.trim();
      const message = $("#repoCommitMessage").value.trim();
      if (!path || !message) { showRepoFilesError("Informe o caminho do arquivo e a mensagem do commit."); return; }
      const change = state.deleted ? { path, action: "delete" } : { path, action: "upsert", content: contentInput.value };
      saveButton.disabled = true; clearRepoFilesError();
      updateOperationProgress("repoEditorProgress", "Criando blobs, árvore e commit no GitHub");
      try {
        await repoApi("commit", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({ branch: branchSelect.value, expected_sha: state.headSha, message, changes: [change] }) });
        hideOperationProgress("repoEditorProgress");
        $("#repoCommitMessage").value = "Atualizar arquivos pelo GitHub Analytics";
        await loadTreeAndHistory();
        if (!state.deleted && state.files.some((file) => file.path === path)) await openFile(path);
      } catch (error) { hideOperationProgress("repoEditorProgress"); showRepoFilesError(error.message); saveButton.disabled = false; }
    });
    loadBranches();
  }

  // ---------------------------------------------------------------- tema
  const themeBtn = $("#themeToggle");
  if (themeBtn) {
    themeBtn.addEventListener("click", async () => {
      const next = themeBtn.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-bs-theme", next);
      try {
        await fetch("/api/theme", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify({ theme: next }) });
      } catch (e) { /* o tema ja mudou na tela */ }
      location.reload();
    });
  }

  // ------------------------------------------------------------- graficos
  const hasChart = typeof Chart !== "undefined";
  if (hasChart) {
    const dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
    Chart.defaults.color = getComputedStyle(document.body).color;
    Chart.defaults.borderColor = dark ? "rgba(255,255,255,.12)" : "rgba(0,0,0,.08)";
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  }
  const baseOpts = (extra) => Object.assign({ responsive: true, maintainAspectRatio: false, plugins: { legend: { labels: { boxWidth: 12 } } } }, extra || {});

  function emptyBox(canvas, msg) {
    const box = canvas.parentElement;
    box.innerHTML = "";
    const d = document.createElement("div");
    d.className = "chart-empty";
    d.textContent = msg;
    box.appendChild(d);
  }

  function initDashboardCharts() {
    const holder = $("#chart-data");
    if (!holder || !hasChart) return;
    const d = JSON.parse(holder.textContent);
    const hbar = (id, labels, sets) => {
      const el = document.getElementById(id);
      if (!el) return;
      if (!labels.length) return emptyBox(el, "📭 Sem dados ainda");
      new Chart(el, { type: "bar", data: { labels, datasets: sets }, options: baseOpts({ indexAxis: "y", scales: { x: { beginAtZero: true, ticks: { precision: 0 } } } }) });
    };
    hbar("chart-stars", d.stars.labels, [
      { label: "⭐ Stars", data: d.stars.stars, backgroundColor: "#ffc107" },
      { label: "🍴 Forks", data: d.stars.forks, backgroundColor: "#0d6efd" }]);
    hbar("chart-traffic", d.traffic.labels, [
      { label: "👁️ Views", data: d.traffic.views, backgroundColor: "#6f42c1" },
      { label: "📥 Clones", data: d.traffic.clones, backgroundColor: "#20c997" }]);

    const lang = document.getElementById("chart-lang");
    if (lang) {
      if (!d.languages.labels.length) emptyBox(lang, "📭 Sem dados ainda");
      else {
        const total = d.languages.values.reduce((a, b) => a + b, 0) || 1;
        new Chart(lang, {
          type: "doughnut",
          data: { labels: d.languages.labels, datasets: [{ data: d.languages.values, backgroundColor: PALETTE, borderWidth: 0 }] },
          options: baseOpts({ plugins: { legend: { position: "bottom", labels: { boxWidth: 12 } },
            tooltip: { callbacks: { label: (c) => " " + c.label + ": " + (c.parsed / total * 100).toFixed(1).replace(".", ",") + "% (" + fmt(c.parsed) + (d.languages.unit === "bytes" ? " bytes" : " repos") + ")" } } } })
        });
      }
    }

    const hist = document.getElementById("chart-history");
    if (hist) {
      if (d.history.length < 2) emptyBox(hist, "🕒 O histórico aparece após a segunda coleta");
      else new Chart(hist, {
        type: "line",
        data: { labels: d.history.map((h) => fmtDate(h.t)), datasets: [
          { label: "⭐ Stars", data: d.history.map((h) => h.stars), borderColor: "#ffc107", backgroundColor: "#ffc107", yAxisID: "y", tension: .25 },
          { label: "🍴 Forks", data: d.history.map((h) => h.forks), borderColor: "#0d6efd", backgroundColor: "#0d6efd", yAxisID: "y", tension: .25 },
          { label: "👁️ Views 14d", data: d.history.map((h) => h.views), borderColor: "#6f42c1", backgroundColor: "#6f42c1", yAxisID: "y1", borderDash: [5, 4], tension: .25 },
          { label: "📥 Clones 14d", data: d.history.map((h) => h.clones), borderColor: "#20c997", backgroundColor: "#20c997", yAxisID: "y1", borderDash: [5, 4], tension: .25 }] },
        options: baseOpts({ interaction: { mode: "index", intersect: false }, scales: { y: { beginAtZero: false, position: "left" }, y1: { beginAtZero: true, position: "right", grid: { drawOnChartArea: false } } } })
      });
    }

    const daily = document.getElementById("chart-daily");
    if (daily) {
      if (!d.daily.length) emptyBox(daily, "📅 Sem Traffic acumulado. Requer token com permissão nos repositórios.");
      else new Chart(daily, {
        type: "bar",
        data: { labels: d.daily.map((x) => fmtDay(x.day)), datasets: [
          { label: "👁️ Views", data: d.daily.map((x) => x.views), backgroundColor: "#6f42c1" },
          { label: "📥 Clones", data: d.daily.map((x) => x.clones), backgroundColor: "#20c997" }] },
        options: baseOpts({ scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } })
      });
    }
  }

  async function loadRepoCharts(box) {
    if (!hasChart || box.dataset.loaded) return;
    box.dataset.loaded = "1";
    const snapEl = $('canvas[data-kind="snap"]', box);
    const dailyEl = $('canvas[data-kind="daily"]', box);
    let data;
    try {
      const r = await fetch("/api/history/" + encodeURIComponent(box.dataset.repo), { headers: { Accept: "application/json" } });
      data = await r.json();
      if (!data.ok) throw new Error(data.error || "erro");
    } catch (e) {
      emptyBox(snapEl, "⚠️ Não foi possível carregar o histórico");
      emptyBox(dailyEl, "⚠️ Não foi possível carregar o histórico");
      return;
    }
    if (data.snapshots.length < 2) emptyBox(snapEl, "🕒 Aparece após a segunda coleta");
    else new Chart(snapEl, {
      type: "line",
      data: { labels: data.snapshots.map((s) => fmtDate(s.t)), datasets: [
        { label: "⭐", data: data.snapshots.map((s) => s.stars), borderColor: "#ffc107", backgroundColor: "#ffc107", tension: .25 },
        { label: "🍴", data: data.snapshots.map((s) => s.forks), borderColor: "#0d6efd", backgroundColor: "#0d6efd", tension: .25 }] },
      options: baseOpts({ scales: { y: { ticks: { precision: 0 } } } })
    });
    if (!data.daily.length) emptyBox(dailyEl, "📅 Sem Traffic acumulado");
    else new Chart(dailyEl, {
      type: "bar",
      data: { labels: data.daily.map((x) => fmtDay(x.day)), datasets: [
        { label: "👁️", data: data.daily.map((x) => x.views), backgroundColor: "#6f42c1" },
        { label: "📥", data: data.daily.map((x) => x.clones), backgroundColor: "#20c997" }] },
      options: baseOpts({ scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } })
    });
  }

  // ---------------------------------------------------------- Traffic Explorer
  const TX_STAT_DEC = { views_avg: 2, clones_avg: 2 };
  const fmtYmd = (d) => (d ? d.slice(8, 10) + "/" + d.slice(5, 7) + "/" + d.slice(0, 4) : "—");
  const fmtDec = (n, dec) => (n === null || n === undefined ? "—" : Number(n).toLocaleString("pt-BR", { minimumFractionDigits: dec, maximumFractionDigits: dec }));

  function txDelta(d, dec) {
    const span = document.createElement("span");
    if (!d) return span;
    const pct = d.pct === null || d.pct === undefined ? "" : " (" + d.pct.toFixed(1).replace(".", ",") + "%)";
    if (d.diff > 0) { span.className = "delta up"; span.textContent = "▲ +" + fmtDec(d.diff, dec) + pct; }
    else if (d.diff < 0) { span.className = "delta down"; span.textContent = "▼ " + fmtDec(d.diff, dec) + pct; }
    else { span.className = "delta flat"; span.textContent = "＝ 0"; }
    span.title = "período anterior: " + fmtDec(d.old, dec);
    return span;
  }

  function txRank(table, data, kind) {
    const tb = $("tbody", table);
    tb.textContent = "";
    table.classList.toggle("tx-nopeak", data.snapshots < 2);
    if (!data.items.length) {
      const tr = document.createElement("tr"), td = document.createElement("td");
      td.colSpan = 5; td.className = "text-body-secondary"; td.textContent = "Sem dados no período.";
      tr.appendChild(td); tb.appendChild(tr);
      return;
    }
    const val = (i) => (i.views === null ? i.peak_views : i.views);
    const top = Math.max(1, ...data.items.map(val));
    data.items.forEach((it, idx) => {
      // textos vindos do GitHub entram sempre via textContent (nunca innerHTML)
      const tr = document.createElement("tr");
      const cell = (txt, cls) => { const td = document.createElement("td"); if (cls) td.className = cls; td.textContent = txt; tr.appendChild(td); };
      cell(String(idx + 1), "text-body-secondary");
      const name = document.createElement("td");
      name.className = "tx-name";
      const main = document.createElement("div");
      main.className = "text-truncate";
      main.textContent = kind === "paths" && it.title ? it.title : it.name;
      main.title = main.textContent;
      name.appendChild(main);
      if (kind === "paths" && it.title) {
        const sub = document.createElement("div");
        sub.className = "text-truncate small text-body-secondary";
        sub.textContent = it.name; sub.title = it.name;
        name.appendChild(sub);
      }
      const bar = document.createElement("div"), fill = document.createElement("span");
      bar.className = "rank-bar"; fill.style.width = Math.round((val(it) / top) * 100) + "%";
      bar.appendChild(fill); name.appendChild(bar);
      tr.appendChild(name);
      cell(fmt(it.views), "text-end"); cell(fmt(it.uniques), "text-end"); cell(fmt(it.peak_views), "text-end tx-peak");
      if (it.views === null) { tr.className = "text-body-secondary"; tr.title = "Fora da última coleta; visto por último em " + fmtYmd(it.last_seen); }
      tb.appendChild(tr);
    });
  }

  function txChart(box, key, type, labels, sets, titleFn, small) {
    const el = $('canvas[data-tx="' + key + '"]', box);
    if (!el || !hasChart) return;
    if (box._charts[key]) box._charts[key].destroy();
    box._charts[key] = new Chart(el, {
      type, data: { labels, datasets: sets },
      options: baseOpts({
        interaction: { mode: "index", intersect: false },
        scales: { y: { beginAtZero: true, ticks: { precision: 0 } }, x: { ticks: { maxRotation: 0, autoSkip: true } } },
        plugins: { legend: { display: sets.length > 1, labels: { boxWidth: 12 } }, tooltip: { callbacks: { title: titleFn } } },
        elements: { point: { radius: small ? 0 : 3 } }
      })
    });
  }

  function txMessage(box, msg, keepBody) {
    const e = $(".tx-empty", box);
    e.textContent = msg;
    e.classList.toggle("d-none", !msg);
    if (!keepBody) $(".tx-body", box).classList.add("d-none");
  }

  function txRender(box, j) {
    const rep = j.report;
    $(".tx-updated", box).textContent = j.last_update ? new Date(j.last_update).toLocaleString("pt-BR") : "sem coleta ainda";
    const okState = !j.state || j.state === "ok";
    if (rep.empty) {
      txMessage(box, "📭 Ainda sem histórico de Traffic guardado." + (okState ? " Ele é gravado a cada coleta (botão Atualizar)." : " A coleta atual está indisponível (veja o aviso acima)."));
      return;
    }
    txMessage(box, okState ? "" : "ℹ️ A coleta atual do Traffic está indisponível; mostrando o histórico já guardado.", true);
    $(".tx-body", box).classList.remove("d-none");

    const notes = [];
    if (rep.partial) notes.push("Histórico próprio desde " + fmtYmd(rep.first_day) + " (o GitHub entrega só ~14 dias por coleta).");
    if (rep.gaps) notes.push(rep.gaps + " dia(s) sem coleta aparecem como lacuna, não como zero.");
    notes.push(rep.previous
      ? "Variação vs " + fmtYmd(rep.previous.from) + " – " + fmtYmd(rep.previous.to) + " (o dia de hoje ainda é parcial)."
      : rep.delta_reason);
    $(".tx-note", box).textContent = notes.join(" ");

    $$("[data-tx-stat]", box).forEach((el) => {
      const k = el.dataset.txStat, dec = TX_STAT_DEC[k] || 0;
      $(".stat-value", el).textContent = fmtDec(rep.totals[k], dec);
      const slot = $(".stat-delta", el);
      slot.textContent = "";
      if (rep.delta) slot.appendChild(txDelta(rep.delta[k], dec));
    });

    const s = rep.series, labels = s.days.map(fmtDay), small = s.days.length > 45;
    const title = (items) => (items.length ? fmtYmd(s.days[items[0].dataIndex]) : "");
    const set = (label, data, color) => ({ label, data, backgroundColor: color, borderColor: color, tension: .25, spanGaps: false });
    txChart(box, "views", "bar", labels, [set("👁️ Views", s.views, "#6f42c1")], title, small);
    txChart(box, "view_uniques", "line", labels, [set("👤 Visitantes únicos", s.view_uniques, "#d63384")], title, small);
    txChart(box, "clones", "bar", labels, [set("📥 Clones", s.clones, "#20c997")], title, small);
    txChart(box, "clone_uniques", "line", labels, [set("👥 Clonadores únicos", s.clone_uniques, "#0dcaf0")], title, small);
    txChart(box, "cmp_views", "bar", labels, [set("👁️ Views", s.views, "#6f42c1"), set("👤 Visitantes", s.view_uniques, "#d63384")], title, small);
    txChart(box, "cmp_clones", "bar", labels, [set("📥 Clones", s.clones, "#20c997"), set("👥 Clonadores", s.clone_uniques, "#0dcaf0")], title, small);

    txRank($('[data-tx-table="referrers"]', box), j.referrers, "referrers");
    txRank($('[data-tx-table="paths"]', box), j.paths, "paths");
    const meta = (d) => (d.latest ? "· janela de 14 dias coletada em " + fmtYmd(d.latest) : "");
    $(".tx-ref-meta", box).textContent = meta(j.referrers);
    $(".tx-path-meta", box).textContent = meta(j.paths);

    const dtb = $(".tx-daily-body", box);
    if (dtb) {
      dtb.textContent = "";
      for (let i = s.days.length - 1; i >= 0; i--) {
        const tr = document.createElement("tr");
        [fmtYmd(s.days[i]), fmt(s.views[i]), fmt(s.view_uniques[i]), fmt(s.clones[i]), fmt(s.clone_uniques[i])].forEach((t, c) => {
          const td = document.createElement("td"); td.textContent = t; if (c) td.className = "text-end"; tr.appendChild(td);
        });
        if (s.views[i] === null) { tr.className = "text-body-secondary"; tr.title = "Sem coleta neste dia"; }
        dtb.appendChild(tr);
      }
    }
  }

  async function txLoad(box, period) {
    const seq = (box._seq = (box._seq || 0) + 1);
    $$("[data-period]", box).forEach((b) => b.classList.toggle("active", Number(b.dataset.period) === period));
    let j;
    try {
      const url = "/api/traffic/" + encodeURIComponent(box.dataset.repo) + "?period=" + period + "&limit=" + (box.dataset.limit || 5);
      const r = await fetch(url, { headers: { Accept: "application/json" } });
      j = await r.json();
      if (!j.ok) throw new Error(j.error || "erro");
    } catch (e) {
      if (seq === box._seq) txMessage(box, "⚠️ Não foi possível carregar o Traffic guardado. O app local está rodando?");
      return;
    }
    if (seq === box._seq) txRender(box, j);
  }

  function txInit(box) {
    if (box.dataset.ready) return;
    box.dataset.ready = "1";
    box._charts = {};
    $$("[data-period]", box).forEach((b) => b.addEventListener("click", () => txLoad(box, Number(b.dataset.period))));
    txLoad(box, Number(box.dataset.default) || 14);
  }

  // ------------------------------------------------------------ accordion
  const acc = $("#repoAccordion");
  if (acc) {
    const items = () => $$(".repo-item", acc);
    const search = $("#repoSearch");
    const count = $("#repoCount");
    const none = $("#noRepoMatch");

    function applyFilter() {
      const q = search.value.trim().toLowerCase();
      let n = 0;
      items().forEach((it) => {
        const hit = !q || it.dataset.search.includes(q);
        it.classList.toggle("d-none", !hit);
        if (hit) n++;
      });
      count.textContent = n + "/" + items().length;
      none.classList.toggle("d-none", n > 0);
    }
    search.addEventListener("input", applyFilter);

    function sortBy(key) {
      const num = (el, k) => Number(el.dataset[k]) || 0;
      const list = items().sort((a, b) => {
        if (key === "name") return a.dataset.name.localeCompare(b.dataset.name, "pt-BR", { sensitivity: "base" });
        if (key === "activity") return (b.dataset.activity || "").localeCompare(a.dataset.activity || "");
        return num(b, key) - num(a, key) || num(b, "stars") - num(a, "stars");
      });
      list.forEach((it) => acc.appendChild(it));
      $$("[data-sort]").forEach((b) => b.classList.toggle("active", b.dataset.sort === key));
    }
    $$("[data-sort]").forEach((b) => b.addEventListener("click", () => sortBy(b.dataset.sort)));

    const collapseOf = (it) => $(".accordion-collapse", it);
    $("#expandAll").addEventListener("click", () => items().filter((i) => !i.classList.contains("d-none")).forEach((it) => bootstrap.Collapse.getOrCreateInstance(collapseOf(it), { toggle: false }).show()));
    $("#collapseAll").addEventListener("click", () => items().forEach((it) => { const c = collapseOf(it); if (c.classList.contains("show")) bootstrap.Collapse.getOrCreateInstance(c, { toggle: false }).hide(); }));

    acc.addEventListener("shown.bs.collapse", (ev) => { const box = $(".repo-charts", ev.target); if (box) loadRepoCharts(box); const tx = $(".traffic-explorer", ev.target); if (tx) txInit(tx); });
    $$(".accordion-collapse.show", acc).forEach((c) => { const box = $(".repo-charts", c); if (box) loadRepoCharts(box); const tx = $(".traffic-explorer", c); if (tx) txInit(tx); });

    $$("[data-open-repo]").forEach((a) => a.addEventListener("click", (ev) => {
      ev.preventDefault();
      search.value = "";
      applyFilter();
      const it = items().find((i) => i.dataset.name === a.dataset.openRepo);
      if (!it) return;
      bootstrap.Collapse.getOrCreateInstance(collapseOf(it), { toggle: false }).show();
      it.scrollIntoView({ behavior: "smooth", block: "start" });
    }));
  }

  initDashboardCharts();
  $$('.repo-charts[data-autoload="1"]').forEach(loadRepoCharts);
  $$('.traffic-explorer[data-autoload="1"]').forEach(txInit);

  // --------------------------------------------------------------- atualizar
  const refreshForm = $("#refreshForm");
  if (refreshForm) refreshForm.addEventListener("submit", () => {
    const b = $("#refreshBtn");
    b.disabled = true;
    b.innerHTML = '<i class="bi bi-arrow-repeat spin"></i> <span class="d-none d-sm-inline">Atualizando…</span>';
  });

  if (GA.page === "dashboard" && GA.autoRefresh > 0) {
    const wait = GA.autoRefresh * 60000 + 5000;
    const tick = () => {
      // nao recarrega enquanto ha repositorios abertos ou busca em andamento
      const busy = $$(".accordion-collapse.show").length > 0 || ($("#repoSearch") && $("#repoSearch").value);
      if (busy) setTimeout(tick, 60000); else location.reload();
    };
    setTimeout(tick, wait);
  }

  // ------------------------------------------------------------ configuracoes
  $$("form[data-confirm]").forEach((f) => f.addEventListener("submit", (ev) => { if (!confirm(f.dataset.confirm)) ev.preventDefault(); }));

  const toggle = $("#toggleToken");
  if (toggle) toggle.addEventListener("click", () => {
    const inp = $("#github_token");
    inp.type = inp.type === "password" ? "text" : "password";
    toggle.firstElementChild.className = "bi " + (inp.type === "password" ? "bi-eye" : "bi-eye-slash");
  });

  async function testConnection() {
    const out = $("#testResult");
    out.className = "alert alert-info mt-3";
    out.textContent = "⏳ Testando conexão…";
    out.classList.remove("d-none");
    try {
      const r = await fetch("/api/test-connection", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ user: $("#github_user").value, token: $("#github_token").value }) });
      const j = await r.json();
      out.innerHTML = "";
      const line = (t) => { const d = document.createElement("div"); d.textContent = t; out.appendChild(d); };
      if (!j.ok) { out.className = "alert alert-danger mt-3"; line("❌ " + (j.error || "Falha na conexão.")); return; }
      out.className = "alert alert-success mt-3";
      line("✅ Conexão OK. Usuário encontrado" + (j.public_repos !== null ? " (" + j.public_repos + " repositórios públicos)." : "."));
      line(j.authenticated ? "🔑 Token válido" + (j.login ? " — autenticado como " + j.login + "." : ".") : "🔓 Sem token (modo público).");
      if (j.rate && j.rate.limit !== null) line("🔌 Limite da API: " + j.rate.remaining + "/" + j.rate.limit + " restantes" + (j.rate.reset_text ? " (renova em " + j.rate.reset_text + ")." : "."));
      (j.notes || []).forEach((n) => line("ℹ️ " + n));
    } catch (e) {
      out.className = "alert alert-danger mt-3";
      out.textContent = "❌ Não foi possível testar. O app local está rodando?";
    }
  }
  ["#btnTest", "#btnTest2"].forEach((id) => { const b = $(id); if (b) b.addEventListener("click", testConnection); });
})();
