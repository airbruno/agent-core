"""Classificação de risco e gates do merge automático do PR final (agent-core).

Função pura, sem rede e sem disco: recebe os dados que o chamador leu do GitHub e o texto do
config.md da branch principal, e devolve o nível de risco (baixo, médio ou alto) e os gates que
falham. As regras estão em docs/CONTRATO.md, seção "Merge automático". Tudo é fechado por padrão:
erro, campo ausente ou dado ilegível dão alto, e o gate correspondente falha.

Uso:
  from risco import avaliar
  resultado = avaliar(dados)
  resultado["nivel"]            # "baixo", "médio" ou "alto"
  resultado["motivos"]          # por que o nível é esse (alto e médio)
  resultado["gates"]            # {número do gate: [motivos]}, só os que falham
  resultado["pode_mesclar"]     # True só com todos os gates verdes

`dados` é um dicionário com:
  repositorio            "dono/nome" do PR.
  config_principal       texto do config.md da branch principal, no remoto.
  pr                     {"base", "head", "repo_da_head", "sha", "total_arquivos"} (total = changed_files).
  arquivos               itens de GET /pulls/{n}/files ("filename", "status", "previous_filename",
                         "patch"), cada um com "modo_antigo" e "modo_novo" (modo do git: "100644",
                         "100755", "120000", "160000"; None do lado que não existe).
  issue_mae              {"versoes": [corpo de cada versão, a atual por último],
                          "editada_apos_aprovacao": bool (a linha Risco: mudou depois da aprovação do dono)}.
  comentarios_pr_final   [{"autor", "corpo", "editado"}] do PR final.
  comentarios_tarefas    [{"autor", "corpo"}] dos PRs de tarefa da feature.
  sub_issues             [corpo] das sub-issues da feature.
  checks                 [{"nome", "app", "sha", "conclusao"}] do PR final, todos os check runs do commit atual
                         (GET /commits/{sha}/check-runs, paginado inteiro): nome = name, app = app.slug,
                         conclusao = conclusion (None na fila ou em andamento).
  etiquetas              {"pr": [nome], "issue_mae": [nome]}.
  eventos_de_etiqueta    [{"acao": "labeled"|"unlabeled", "etiqueta", "ator"}] do PR final e da issue mãe.
  conta_dos_agentes      login da conta com que os agentes publicam.
  dono                   login do dono do projeto.
  merges_automaticos     [datetime com fuso] dos merges automáticos do projeto e do mesmo pedido.
  agora                  datetime com fuso.

Só usa a biblioteca padrão. A leitura do config.md, a lista fixa e a normalização são as do gerar.py.
"""

import importlib.util
import re
import unicodedata
from datetime import timedelta, timezone
from pathlib import Path

# No agent-core, gerar.py fica ao lado; no projeto, o gerador copia os dois para .claude/hooks/ com o prefixo
# agent-core- (agent-core-risco.py e agent-core-gerar.py), junto do gancho.
_PASTA = Path(__file__).resolve().parent
_GERAR = next((_PASTA / n for n in ("gerar.py", "agent-core-gerar.py") if (_PASTA / n).is_file()), _PASTA / "gerar.py")
_spec = importlib.util.spec_from_file_location("agent_core_gerar", _GERAR)
gerar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gerar)

BAIXO, MEDIO, ALTO = "baixo", "médio", "alto"
_ORDEM = {BAIXO: 0, MEDIO: 1, ALTO: 2}
# Teto de merges automáticos por dia, contando junto as features do mesmo pedido (decisão do dono, issue #9).
TETO_DIARIO = 100
# A API do GitHub devolve no máximo 3000 arquivos de um PR.
LIMITE_DE_ARQUIVOS = 3000
# Todo PR no agent-core e no repositório de teste é de alto risco.
REPOSITORIOS_SEMPRE_ALTO = {"agent-core", "agent-core-teste"}
# Agregador de CI que todo projeto precisa ter para o merge automático (contrato, gate 4).
CHECK_CI_OK = "CI ok"
APP_CI_OK = "github-actions"
# Conclusões dos outros checks do commit atual que não seguram o gate 4 (por exemplo, job pulado por filtro de
# caminho). Qualquer outra (failure, cancelled, timed_out, action_required, stale, na fila, em andamento) segura.
CONCLUSOES_QUE_NAO_SEGURAM = {"success", "skipped", "neutral"}
# Etiquetas que seguram o merge automático: a mesma regra ampla do gancho (de_risco), nome com "risco" ou "segurar".
PALAVRAS_QUE_SEGURAM = ("risco", "segurar")
EXTENSOES_BAIXO = (".md", ".txt")
MODOS = {"100644", "100755", "120000", "160000"}
MODOS_ALTO = {"120000": "link simbólico", "160000": "submódulo"}
STATUS = {"added", "removed", "modified", "renamed", "copied", "changed", "unchanged"}
TIPOS_DE_VEREDITO = {
    "Revisão do PR final": "revisor",
    "Jurídico — Revisão do PR final": "juridico",
    "Segurança — Revisão do PR final": "seguranca",
}


class DadoIlegivel(Exception):
    pass


def _nfc(texto):
    return unicodedata.normalize("NFC", texto)


def _sem_invisiveis(texto):
    """Tira os caracteres de formatação invisíveis (categoria Cf, como o U+200C), que o HFS+ ignorava."""
    return "".join(c for c in texto if unicodedata.category(c) != "Cf")


def _alto_sem_caixa(texto):
    """Forma de comparar com as listas de alto risco: sem invisíveis, NFC e sem diferenciar maiúsculas."""
    return gerar._sem_caixa(_sem_invisiveis(texto))


def etiqueta_que_segura(nome):
    nome = _alto_sem_caixa(nome)
    return any(p in nome for p in PALAVRAS_QUE_SEGURAM)


def _texto(valor, nome):
    if not isinstance(valor, str) or not valor:
        raise DadoIlegivel(f"{nome} ausente ou ilegível")
    return valor


def _lista(valor, nome):
    if not isinstance(valor, list):
        raise DadoIlegivel(f"{nome} ausente ou ilegível")
    return valor


def _mais_alto(*niveis):
    return max(niveis, key=_ORDEM.__getitem__)


# Caminhos ------------------------------------------------------------------------


def _segmentos_do_arquivo(caminho):
    """Pastas de um caminho de arquivo do PR. Caminho absoluto, com '\\', '.', '..' ou pasta vazia é ilegível."""
    caminho = _texto(caminho, "caminho de arquivo")
    segs = caminho.split("/")
    if "\\" in caminho or any(s in ("", ".", "..") for s in segs):
        raise DadoIlegivel(f"caminho ilegível: {caminho!r}")
    return segs


def _casa_segmentos(padrao, caminho):
    if not padrao:
        return not caminho
    if padrao[0] == "**":
        return any(_casa_segmentos(padrao[1:], caminho[i:]) for i in range(len(caminho) + 1))
    if not caminho:
        return False
    # O padrão só tem '*' como curinga (o gerador recusa os outros): escapa o resto antes do fnmatch.
    regex = ".*".join(re.escape(parte) for parte in padrao[0].split("*"))
    return re.fullmatch(regex, caminho[0], re.S) is not None and _casa_segmentos(padrao[1:], caminho[1:])


def casa_caminho(padrao, caminho, sem_caixa, pasta_inteira):
    """Diz se o caminho de arquivo casa com o padrão da sintaxe do contrato.

    sem_caixa: compara sem diferenciar maiúsculas, depois de NFC (lista fixa, risco-alto-caminhos e
    arquivos-de-risco), sem os caracteres invisíveis; sem ele, compara o texto como veio
    (risco-baixo-caminhos e pastas-sem-build).
    pasta_inteira: o padrão casa também com uma pasta acima do arquivo. O contrato garante isso para o
    padrão sem curinga; nas listas de alto risco vale também com curinga, porque casar mais é mais restritivo.
    """
    segs_padrao = gerar._segmentos_do_caminho("caminho de risco", padrao)
    segs_caminho = _segmentos_do_arquivo(caminho)
    if sem_caixa:
        segs_padrao = [_alto_sem_caixa(s) for s in segs_padrao]
        segs_caminho = [_alto_sem_caixa(s) for s in segs_caminho]
    if pasta_inteira:
        return any(_casa_segmentos(segs_padrao, segs_caminho[:k]) for k in range(1, len(segs_caminho) + 1))
    return _casa_segmentos(segs_padrao, segs_caminho)


def nivel_do_caminho(caminho, cfg):
    """Nível de um caminho de arquivo pela lista fixa e pelas listas do config.md."""
    segs = _segmentos_do_arquivo(caminho)
    if gerar.na_lista_fixa([_sem_invisiveis(s) for s in segs]):
        return ALTO, f"{caminho}: lista fixa de alto risco"
    for campo in ("risco-alto-caminhos", "arquivos-de-risco"):
        for padrao in cfg.get(campo, []):
            if casa_caminho(padrao, caminho, sem_caixa=True, pasta_inteira=True):
                return ALTO, f"{caminho}: {campo} ({padrao})"
    baixo = (caminho.endswith(EXTENSOES_BAIXO) and _sem_invisiveis(caminho) == caminho
             and not gerar.e_manifesto_txt(segs[-1])
             and any(casa_caminho(p, caminho, sem_caixa=False, pasta_inteira="*" not in p)
                     for p in cfg.get("risco-baixo-caminhos", [])))
    return (BAIXO, None) if baixo else (MEDIO, f"{caminho}: fora de risco-baixo-caminhos ou não é .md/.txt")


def nivel_do_arquivo(arquivo, cfg):
    """Nível de um item da lista de arquivos do PR, no caminho novo e, se houver, no antigo."""
    if not isinstance(arquivo, dict):
        raise DadoIlegivel("item da lista de arquivos ilegível")
    nome = _texto(arquivo.get("filename"), "filename")
    status = arquivo.get("status")
    if status not in STATUS:
        raise DadoIlegivel(f"{nome}: status ilegível ({status!r})")
    if status == "changed":
        return ALTO, f"{nome}: mudança de modo ou de tipo"
    caminhos = [nome]
    anterior = arquivo.get("previous_filename")
    if status in ("renamed", "copied") or anterior is not None:
        caminhos.append(_texto(anterior, f"{nome}: previous_filename"))
    lados = {"added": ["modo_novo"], "removed": ["modo_antigo"]}.get(status, ["modo_antigo", "modo_novo"])
    modos = []
    for lado in lados:
        modo = arquivo.get(lado)
        if modo not in MODOS:
            raise DadoIlegivel(f"{nome}: {lado} ilegível ({modo!r})")
        if modo in MODOS_ALTO:
            return ALTO, f"{nome}: {MODOS_ALTO[modo]}"
        modos.append(modo)
    if len(set(modos)) > 1:
        return ALTO, f"{nome}: mudança de modo"
    if not isinstance(arquivo.get("patch"), str):
        return ALTO, f"{nome}: sem diff legível (binário, grande demais ou sem conteúdo)"
    nivel, motivo = BAIXO, None
    for caminho in caminhos:
        n, m = nivel_do_caminho(caminho, cfg)
        if _ORDEM[n] > _ORDEM[nivel]:
            nivel, motivo = n, m
    return nivel, motivo


# Textos do plano e dos vereditos ---------------------------------------------------


def _linhas(corpo, campo):
    """Valores das linhas que começam com 'campo:'."""
    return [m.group(1).strip() for m in re.finditer(rf"^[ \t]*{re.escape(campo)}:(.*)$", _nfc(corpo), re.M)]


def nivel_do_texto(valor):
    """Nível de um valor de 'Risco:'. Começa com o nível; outro nível citado depois também vale."""
    valor = _nfc(valor).strip().lower()
    if not re.match(r"(baixo|médio|alto)\b", valor):
        raise DadoIlegivel(f"Risco: ilegível ({valor!r})")
    return _mais_alto(*re.findall(r"\b(baixo|médio|alto)\b", valor))


def _um_campo(corpo, campo):
    valores = _linhas(corpo, campo)
    if len(valores) != 1:
        raise DadoIlegivel(f"linha {campo}: ausente ou repetida")
    return valores[0]


def ler_veredito(comentario):
    """Veredito do PR final num comentário, ou None se o comentário não é um veredito."""
    corpo = comentario.get("corpo")
    if not isinstance(corpo, str):
        raise DadoIlegivel("comentário do PR final ilegível")
    primeira = next((l.strip() for l in _nfc(corpo).split("\n") if l.strip()), "")
    tipo = TIPOS_DE_VEREDITO.get(primeira)
    if tipo is None:
        return None
    veredito = {"tipo": tipo, "editado": comentario.get("editado") is not False}
    try:
        veredito["commit"] = _um_campo(corpo, "Commit").lower()
        veredito["risco"] = nivel_do_texto(_um_campo(corpo, "Risco"))
        veredito["veredito"] = _um_campo(corpo, "Veredito")
    except DadoIlegivel as erro:
        veredito["ilegivel"] = str(erro)
    juridico = _linhas(corpo, "Jurídico")
    veredito["juridico"] = juridico[0].lower() if len(juridico) == 1 else None
    return veredito


def _primeira_linha(corpo):
    return next((l.strip() for l in _nfc(corpo).split("\n") if l.strip()), "")


# Avaliação -------------------------------------------------------------------------


class _Avaliacao:
    def __init__(self, dados):
        self.d = dados
        self.nivel = BAIXO
        self.motivos = []
        self.gates = {}

    def subir(self, nivel, motivo):
        if _ORDEM[nivel] > _ORDEM[self.nivel]:
            self.nivel = nivel
        if nivel != BAIXO and motivo:
            self.motivos.append(f"{nivel}: {motivo}")

    def falha(self, gate, motivo):
        self.gates.setdefault(gate, []).append(motivo)

    def etapa(self, funcao, gate=None):
        """Roda uma etapa; erro ou dado ilegível dá alto e faz o gate dela falhar."""
        try:
            funcao()
        except Exception as erro:  # fechado por padrão: qualquer erro vale alto
            motivo = f"{type(erro).__name__}: {erro}" if not isinstance(erro, DadoIlegivel) else str(erro)
            self.subir(ALTO, motivo)
            if gate is not None:
                self.falha(gate, motivo)

    # Nível

    def config(self):
        self.cfg = {}
        texto = _texto(self.d.get("config_principal"), "config.md da principal")
        try:
            self.cfg = gerar.ler_config_texto(texto)
        except gerar.ErroGerador as erro:
            raise DadoIlegivel(f"config.md da principal ilegível: {erro}")

    def repositorio(self):
        repo = _texto(self.d.get("repositorio"), "repositorio")
        if gerar._sem_caixa(repo.rsplit("/", 1)[-1]) in REPOSITORIOS_SEMPRE_ALTO:
            self.subir(ALTO, f"{repo}: todo PR no agent-core e no repositório de teste é de alto risco")

    def pr_final(self):
        pr = self.d.get("pr")
        if not isinstance(pr, dict):
            raise DadoIlegivel("pr ausente ou ilegível")
        versoes = _lista(self.d.get("issue_mae", {}).get("versoes"), "versões da issue mãe")
        branches = {b.strip("`").strip() for b in _linhas(_texto(versoes[-1] if versoes else None,
                                                                 "issue mãe"), "Branch da feature")}
        principal = self.cfg.get("branch-principal")
        repo = _texto(self.d.get("repositorio"), "repositorio")
        if (len(branches) != 1 or not principal or pr.get("base") != principal
                or pr.get("head") != next(iter(branches)) or pr.get("head") == principal
                or not isinstance(pr.get("repo_da_head"), str)
                or gerar._sem_caixa(pr["repo_da_head"]) != gerar._sem_caixa(repo)):
            self.subir(ALTO, "não é o PR final da feature (base, head da 'Branch da feature:' ou fork)")

    def arquivos(self):
        arquivos = _lista(self.d.get("arquivos"), "arquivos")
        total = self.d["pr"].get("total_arquivos")
        if (not isinstance(total, int) or isinstance(total, bool) or total != len(arquivos)
                or not arquivos or len(arquivos) >= LIMITE_DE_ARQUIVOS):
            self.subir(ALTO, f"lista de arquivos truncada, vazia ou diferente do total ({len(arquivos)} de {total!r})")
        for arquivo in arquivos:
            try:
                nivel, motivo = nivel_do_arquivo(arquivo, self.cfg)
            except (DadoIlegivel, gerar.ErroGerador) as erro:
                nivel, motivo = ALTO, str(erro)
            self.subir(nivel, motivo)

    def plano(self):
        issue = self.d.get("issue_mae")
        versoes = _lista(issue.get("versoes") if isinstance(issue, dict) else None, "versões da issue mãe")
        if not versoes:
            raise DadoIlegivel("issue mãe sem versões")
        if issue.get("editada_apos_aprovacao") is not False:
            self.subir(ALTO, "linha Risco: do plano editada depois da aprovação do dono (ou sem essa informação)")
        for corpo in versoes:
            valores = _linhas(_texto(corpo, "versão da issue mãe"), "Risco")
            if not valores:
                self.subir(ALTO, "plano sem a linha Risco: em alguma versão")
            for valor in valores:
                try:
                    self.subir(nivel_do_texto(valor), f"plano declara Risco: {valor}")
                except DadoIlegivel as erro:
                    self.subir(ALTO, f"plano: {erro}")

    def vereditos(self):
        self.lidos = []
        agentes = gerar._sem_caixa(_texto(self.d.get("conta_dos_agentes"), "conta_dos_agentes"))
        dono = self.d.get("dono")
        dono = gerar._sem_caixa(dono) if isinstance(dono, str) and dono else None
        sha = _texto(self.d["pr"].get("sha"), "sha do PR").lower()
        for comentario in _lista(self.d.get("comentarios_pr_final"), "comentários do PR final"):
            if not isinstance(comentario, dict):
                raise DadoIlegivel("comentário do PR final ilegível")
            veredito = ler_veredito(comentario)
            if veredito is None:
                continue
            autor = comentario.get("autor")
            autor = gerar._sem_caixa(autor) if isinstance(autor, str) else None
            if autor is not None and autor == dono and autor != agentes:
                self.restringir_pelo_dono(veredito, sha)
            if autor is None or autor != agentes:
                continue  # só valem os comentários da conta dos agentes
            if veredito["editado"]:
                self.subir(ALTO, f"veredito editado ({veredito['tipo']})")
            if "ilegivel" in veredito:
                self.subir(ALTO, f"veredito ilegível ({veredito['tipo']}): {veredito['ilegivel']}")
            self.lidos.append(veredito)
        self.atuais = [v for v in self.lidos if v.get("commit") == sha]
        for v in self.atuais:
            if "ilegivel" not in v:
                self.subir(v["risco"], f"veredito ({v['tipo']}) com Risco: {v['risco']}")

    def restringir_pelo_dono(self, veredito, sha):
        """Um veredito da conta do dono no commit atual só restringe: sobe o nível e, se não aprova, falha o gate 2.
        Nunca conta como veredito exigido."""
        if "ilegivel" in veredito or veredito.get("commit") != sha:
            return
        self.subir(veredito["risco"], f"comentário do dono com Risco: {veredito['risco']}")
        if veredito["veredito"] != "APROVADO":
            self.falha(2, f"comentário do dono com Veredito: {veredito['veredito']}")

    def sinais(self):
        for comentario in _lista(self.d.get("comentarios_tarefas"), "comentários dos PRs de tarefa"):
            corpo = _texto(comentario.get("corpo") if isinstance(comentario, dict) else None,
                           "comentário de PR de tarefa")
            if re.search(r"\bRodada 3 de 3\b", _primeira_linha(corpo)):
                self.subir(ALTO, "uma tarefa da feature chegou à rodada 3 de 3")
        for corpo in _lista(self.d.get("sub_issues"), "sub-issues"):
            if re.search(r"\bTentativa \d+ de 2\b", _nfc(_texto(corpo, "sub-issue"))):
                self.subir(ALTO, "a feature teve tarefa de correção (mais de uma tentativa de prova)")

    def dono_decide(self):
        comentarios = (_lista(self.d.get("comentarios_tarefas"), "comentários dos PRs de tarefa")
                       + _lista(self.d.get("comentarios_pr_final"), "comentários do PR final"))
        for comentario in comentarios:
            corpo = _texto(comentario.get("corpo") if isinstance(comentario, dict) else None, "comentário")
            if _primeira_linha(corpo).startswith("Jurídico") and re.search(r"\bDONO DECIDE\b", _nfc(corpo)):
                self.subir(ALTO, "DONO DECIDE do jurídico na feature")
                self.falha(3, "DONO DECIDE do jurídico na feature")

    # Gates

    def gate_switch(self):
        campo = {BAIXO: "auto-merge-baixo", MEDIO: "auto-merge-medio"}.get(self.nivel)
        if campo is None:
            self.falha(1, "alto risco: só o dono mescla")
        elif self.cfg.get(campo) != "sim":
            self.falha(1, f"nível {self.nivel} sem {campo}: sim no config.md da principal")

    def gate_vereditos(self):
        exigidos = {"revisor", "seguranca"}
        motivo_juridico = None
        if any(_primeira_linha(c.get("corpo", "")).startswith("Jurídico") for c in self.d["comentarios_tarefas"]):
            motivo_juridico = "algum PR de tarefa teve veredito do jurídico"
        elif any(v.strip() != "não" for corpo in self.d["issue_mae"]["versoes"]
                 for v in _linhas(corpo, "Jurídico")):  # só exatamente "não" dispensa; outro valor vale "sim"
            motivo_juridico = "o plano traz Jurídico: sim"
        elif any(v["tipo"] == "revisor" and v["juridico"] != "não" for v in self.atuais):
            motivo_juridico = "o revisor marcou Jurídico: sim (ou não trouxe a linha)"
        if motivo_juridico:
            exigidos.add("juridico")
        for tipo in sorted(exigidos):
            deste = [v for v in self.atuais if v["tipo"] == tipo]
            if not deste:
                self.falha(2, f"falta o veredito do {tipo} no commit atual"
                              + (f" ({motivo_juridico})" if tipo == "juridico" else ""))
        for v in self.atuais:
            if "ilegivel" in v or v["veredito"] != "APROVADO" or v["editado"] or v["risco"] == ALTO:
                self.falha(2, f"veredito do {v['tipo']} no commit atual não é APROVADO, ilegível, editado ou alto")

    def gate_checks(self):
        sha = self.d["pr"]["sha"].lower()
        checks = _lista(self.d.get("checks"), "checks")
        if not checks:
            self.falha(4, "nenhum check no commit atual")
        validos = []
        for c in checks:
            if not isinstance(c, dict) or not isinstance(c.get("sha"), str) or c["sha"].lower() != sha:
                self.falha(4, f"check fora do commit atual ou ilegível: {c!r}")
            elif c.get("conclusao") not in CONCLUSOES_QUE_NAO_SEGURAM:  # sem conclusão: na fila ou em andamento
                self.falha(4, f"check {c.get('nome')!r} segura o merge ({c.get('conclusao')!r})")
            else:
                validos.append(c)
        # O agregador "CI ok" do GitHub Actions: nome e app, os dois; todos os que existirem com sucesso.
        ci_ok = [c for c in validos if c.get("nome") == CHECK_CI_OK and c.get("app") == APP_CI_OK]
        if not ci_ok or any(c.get("conclusao") != "success" for c in ci_ok):
            self.falha(4, f"sem o check {CHECK_CI_OK!r} ({APP_CI_OK}) com sucesso no commit atual")
        ci = self.cfg.get("ci-externo")
        if ci and not self.so_pastas_sem_build():
            # Só pelo slug do app que publicou o check, nunca pelo nome: o nome qualquer workflow escolhe.
            if not any(c.get("conclusao") == "success" and c.get("app") == ci.strip() for c in validos):
                self.falha(4, f"sem a prova da feature: nenhum check do ci-externo ({ci}) com sucesso no commit atual")

    def so_pastas_sem_build(self):
        """Diz se todo arquivo do PR, no caminho novo e no antigo, está em pastas-sem-build. Na dúvida, não."""
        try:
            pastas = self.cfg.get("pastas-sem-build", [])
            arquivos = _lista(self.d.get("arquivos"), "arquivos")
            if not pastas or not arquivos:
                return False
            for arquivo in arquivos:
                caminhos = [arquivo["filename"]]
                if arquivo.get("previous_filename") is not None:
                    caminhos.append(arquivo["previous_filename"])
                for caminho in caminhos:
                    if (not isinstance(caminho, str) or _sem_invisiveis(caminho) != caminho
                            or not any(casa_caminho(p, caminho, sem_caixa=False, pasta_inteira="*" not in p)
                                       for p in pastas)):
                        return False
            return True
        except Exception:
            return False

    def gate_etiquetas(self):
        etiquetas = self.d.get("etiquetas")
        if not isinstance(etiquetas, dict):
            raise DadoIlegivel("etiquetas ausentes ou ilegíveis")
        dono = gerar._sem_caixa(_texto(self.d.get("dono"), "dono"))
        for onde in ("pr", "issue_mae"):
            for nome in _lista(etiquetas.get(onde), f"etiquetas ({onde})"):
                if etiqueta_que_segura(_texto(nome, "etiqueta")):
                    self.falha(5, f"etiqueta {nome} ({onde})")
        for evento in _lista(self.d.get("eventos_de_etiqueta"), "eventos de etiqueta"):
            if not isinstance(evento, dict) or evento.get("acao") not in ("labeled", "unlabeled"):
                raise DadoIlegivel(f"evento de etiqueta ilegível: {evento!r}")
            nome = _texto(evento.get("etiqueta"), "etiqueta do evento")
            if evento["acao"] == "unlabeled" and etiqueta_que_segura(nome):
                ator = evento.get("ator")
                if not isinstance(ator, str) or gerar._sem_caixa(ator) != dono:
                    self.falha(5, f"etiqueta {evento['etiqueta']} removida por outra conta ({ator!r})")

    def _agora(self):
        agora = self.d.get("agora")
        if not hasattr(agora, "utcoffset") or agora.utcoffset() is None:
            raise DadoIlegivel("agora ausente ou sem fuso")
        return agora

    def gate_horario(self):
        horario = self.cfg.get("auto-merge-horario")
        if not horario:
            return  # sem o campo, sem restrição de horário (decisão do dono, issue #9)
        m = gerar._HORARIO.match(horario)
        if not m:
            raise DadoIlegivel(f"auto-merge-horario ilegível: {horario!r}")
        local = self._agora().astimezone(timezone(timedelta(hours=int(m.group(3) or 0))))
        minutos = local.hour * 60 + local.minute
        inicio, fim = (int(h) * 60 + int(mi) for h, mi in (t.split(":") for t in (m.group(1), m.group(2))))
        dentro = inicio <= minutos < fim if inicio < fim else (minutos >= inicio or minutos < fim)
        if not dentro:
            self.falha(6, f"fora de auto-merge-horario ({horario})")

    def gate_teto(self):
        agora = self._agora()
        merges = _lista(self.d.get("merges_automaticos"), "merges automáticos")
        recentes = 0
        for quando in merges:
            if not hasattr(quando, "utcoffset") or quando.utcoffset() is None:
                raise DadoIlegivel(f"data de merge automático ilegível: {quando!r}")
            if quando > agora - timedelta(hours=24):
                recentes += 1
        if recentes >= TETO_DIARIO:
            self.falha(7, f"teto diário: {recentes} merges automáticos nas últimas 24 horas (teto {TETO_DIARIO})")

    def gate_identidade(self):
        agentes = gerar._sem_caixa(_texto(self.d.get("conta_dos_agentes"), "conta_dos_agentes"))
        dono = gerar._sem_caixa(_texto(self.d.get("dono"), "dono"))
        if agentes == dono:
            self.falha(8, "os agentes publicam com a conta do dono")


def avaliar(dados):
    """Classifica o PR final e confere os gates. Nunca lança: erro vale alto, com o gate dele falhando."""
    a = _Avaliacao(dados if isinstance(dados, dict) else {})
    a.cfg, a.lidos, a.atuais = {}, [], []
    a.etapa(a.config, gate=1)
    a.etapa(a.repositorio)
    a.etapa(a.pr_final)
    a.etapa(a.arquivos)
    a.etapa(a.plano)
    a.etapa(a.vereditos, gate=2)
    a.etapa(a.sinais)
    a.etapa(a.dono_decide, gate=3)
    a.etapa(a.gate_vereditos, gate=2)
    a.etapa(a.gate_checks, gate=4)
    a.etapa(a.gate_etiquetas, gate=5)
    a.etapa(a.gate_horario, gate=6)
    a.etapa(a.gate_teto, gate=7)
    a.etapa(a.gate_identidade, gate=8)
    # O switch por último: um erro em qualquer etapa já subiu o nível para alto.
    a.etapa(a.gate_switch, gate=1)
    return {
        "nivel": a.nivel,
        "motivos": a.motivos,
        "gates": {n: a.gates[n] for n in sorted(a.gates)},
        "pode_mesclar": not a.gates and a.nivel != ALTO,
    }
