// Aplica o padrão visual do protótipo em todas as telas, para qualquer perfil.
(function () {
  var main = document.querySelector(".ml-conteudo");
  if (!main) return;
  function el(tag, cls, html) { var e = document.createElement(tag); e.className = cls; if (html) e.innerHTML = html; return e; }
  function txt(e) { return e.textContent.trim(); }

  var sub = {
    "Encontros": "Histórico de atendimentos individuais e acompanhamento contínuo.",
    "Turmas": "Enturmação por ano letivo, capacidade e organização de séries.",
    "Usuários": "Controle de acesso, perfis pedagógicos e permissões de colaboradores.",
    "Auditoria": "Rastreabilidade completa de ações administrativas, senhas e criações de conta.",
    "Minhas intervenções": "Planos de ação pedagógica autorizados e registros de aplicação.",
    "Intervenções": "Propostas, autorizações e aplicação das ações pedagógicas."
  };
  var h1 = main.querySelector("h1");
  if (h1 && sub[txt(h1)]) {
    var bloco = el("div", ""); h1.replaceWith(bloco); bloco.appendChild(h1);
    bloco.appendChild(el("p", "ml-sub", sub[txt(bloco)]));
  }

  var icones = [[/^importar/i, "upload"], [/^exportar/i, "download"], [/^(nov[oa]|propor|registrar)/i, "plus"],
    [/^histórico/i, "history"], [/^voltar/i, "arrow-left"], [/^editar/i, "pencil"], [/^excluir/i, "trash-2"],
    [/^salvar/i, "check"], [/^filtrar/i, "filter"], [/^buscar/i, "search"]];
  var situacoes = { "Aplicada": "ok", "Sucesso": "ok", "Ativa": "ok", "Ativo": "ok", "Autorizada": "info", "Proposta": "alerta",
    "Devolvida": "erro", "Falha": "erro", "Inativa": "neutro", "Inativo": "neutro" };

  function melhorar() {
    main.querySelectorAll("table:not([data-ml])").forEach(function (t) {
      if (t.closest(".ini")) return;
      t.dataset.ml = 1;
      var caixa = t.closest(".table-responsive");
      if (!caixa) { caixa = el("div", "table-responsive"); t.replaceWith(caixa); caixa.appendChild(t); }
      if (!caixa.closest(".card, .ml-tabela")) caixa.classList.add("ml-tabela");
      var cab = Array.prototype.map.call(t.querySelectorAll("thead th"), txt);
      t.querySelectorAll("tbody tr").forEach(function (tr) {
        Array.prototype.forEach.call(tr.cells, function (td, i) {
          if (td.children.length || td.colSpan > 1) return;
          if (/^turma$/i.test(cab[i]) && cab.indexOf("Unidade") >= 0) {
            var c = el("span", /^sem turma/i.test(txt(td)) ? "sem-turma" : "fw-bold");
            c.textContent = txt(td);
            if (c.className === "sem-turma") c.insertAdjacentHTML("afterbegin", '<i data-lucide="triangle-alert"></i> ');
            td.textContent = ""; td.appendChild(c); return;
          }
          var v = txt(td), m;
          if (situacoes[v]) td.innerHTML = '<span class="sit sit-' + situacoes[v] + '">' + v + "</span>";
          else if (/^(aluno|estudante)$/i.test(cab[i]) && v) {
            var p = el("div", "pessoa"), a = el("span", "iniciais"), n = el("strong", "");
            a.textContent = v.slice(0, 2).toUpperCase(); a.setAttribute("aria-hidden", "true"); n.textContent = v;
            p.append(a, n); td.textContent = ""; td.appendChild(p);
          } else if (/^encontros$/i.test(cab[i]) && /^\d+$/.test(v)) td.innerHTML = '<span class="sit sit-info">' + v + "</span>";
          else if (/ocupa|vagas/i.test(cab[i]) && (m = v.match(/^(\d+)\s*\/\s*(\d+)$/)) && +m[2])
            td.innerHTML = '<span class="ocupacao"><i style="width:' + Math.min(100, 100 * m[1] / m[2]) + '%"></i></span> ' + v;
        });
      });
    });
    main.querySelectorAll("form[method=get]:not(.ml-filtros):not(.tw form)").forEach(function (f) {
      if (!f.closest(".card, .tw")) f.classList.add("ml-filtros");
    });
    main.querySelectorAll(".btn:not([data-ml])").forEach(function (b) {
      b.dataset.ml = 1;
      if (b.querySelector("svg, i")) return;
      var r = icones.find(function (x) { return x[0].test(txt(b)); });
      if (r) b.insertAdjacentHTML("afterbegin", '<i data-lucide="' + r[1] + '"></i> ');
    });
    if (window.lucide && main.querySelector("i[data-lucide]")) lucide.createIcons();
  }

  var hero = main.querySelector(".ini-hero");
  if (hero) {
    var hoje = new Date().toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    hero.prepend(el("span", "ini-data", '<i data-lucide="calendar"></i> ' + hoje));
    main.querySelectorAll(".ini-lista li").forEach(function (li) { li.prepend(el("b", "ini-ic", '<i data-lucide="file-spreadsheet"></i>')); });
    main.querySelectorAll(".ini-aniv").forEach(function (c) {
      var nome = c.querySelector("strong");
      var a = el("span", "iniciais"); a.textContent = txt(nome).slice(0, 2).toUpperCase(); c.prepend(a);
    });
    if (window.lucide) lucide.createIcons();
  }
  melhorar();
  new MutationObserver(melhorar).observe(main, { childList: true, subtree: true });
})();
