"""O caminho do gancho que libera o merge automático do PR final. Nenhum teste chama o gh: a API é falsa."""

import base64
import copy
import importlib.util
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent


def carregar(nome, arquivo):
    spec = importlib.util.spec_from_file_location(nome, arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


bloqueio = carregar("bloqueio_ma", ADAPTADOR / "bloqueio-principal.py")
gerar = carregar("gerar_ma", ADAPTADOR / "gerar.py")

SHA = "a" * 40
BASE_SHA = "b" * 40
MERGE_BASE = "c" * 40
AGORA = datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)
R = "repos/dono/app"
COMANDO = f"gh pr merge 42 -R dono/app --squash --match-head-commit {SHA}"

CONFIG = (
    "projeto: app\nplataforma: claude-code\nversao-agent-core: v6\nbranch-principal: main\n"
    "arquivos-de-risco: package-lock.json\nauto-merge: sim\n"
    "caminhos-financeiro: src/pagamentos/**\ncaminhos-dependencias: package-lock.json\ncaminhos-texto: docs/\n"
    "\n# Particularidades\n"
)
PLANO = "## Plano\nTópicos: nenhum, só documentação\nBranch da feature: feature/guia\n"
REGISTRO = "Registro do plano\nBranch da feature: feature/guia\nTópicos: nenhum\nJurídico: não\n"


def comentario(n, autor, corpo, criado="2026-12-06T10:00:00Z", atualizado=None):
    return {"issue_url": f"https://api.github.com/{R}/issues/{n}", "user": {"login": autor}, "body": corpo,
            "created_at": criado, "updated_at": atualizado or criado}


def veredito(cabecalho, extra=""):
    return f"{cabecalho}\nCommit: {SHA}\nTópicos: nenhum\nVeredito: APROVADO\n{extra}"


def api_base():
    """O GitHub de um PR final sem tópico sensível, só texto, com todos os gates verdes."""
    conteudo = base64.b64encode(CONFIG.encode()).decode()
    return {
        f"{R}/contents/config.md": {"encoding": "base64", "content": conteudo},
        f"{R}/pulls/42": {
            "state": "open", "merged": False, "draft": False, "changed_files": 1,
            "body": "Feature do guia.\n\nIssue mãe: #7\n", "labels": [],
            "head": {"ref": "feature/guia", "sha": SHA, "repo": {"full_name": "dono/app"}},
            "base": {"ref": "main", "sha": BASE_SHA, "repo": {"full_name": "dono/app",
                                                              "owner": {"login": "dono", "type": "User"}}},
        },
        "user": {"login": "agentes"},
        f"{R}/pulls/42/files": [[{"filename": "docs/guia.md", "status": "modified", "patch": "@@ -1 +1 @@"}]],
        f"{R}/compare/{BASE_SHA}...{SHA}": {"merge_base_commit": {"sha": MERGE_BASE}},
        f"{R}/git/trees/{SHA}": {"truncated": False, "tree": [{"path": "docs/guia.md", "mode": "100644"}]},
        f"{R}/git/trees/{MERGE_BASE}": {"truncated": False, "tree": [{"path": "docs/guia.md", "mode": "100644"}]},
        f"{R}/issues/7": {"body": PLANO, "state": "open", "created_at": "2026-12-05T10:00:00Z",
                          "labels": [{"name": "agente:revisao"}]},
        f"{R}/issues/comments": [[
            comentario(7, "agentes", REGISTRO),
            comentario(40, "agentes", "Rodada 1 de 3\n\nVeredito: APROVADO"),
            comentario(42, "agentes", veredito("Revisão do PR final", "Jurídico: não")),
            comentario(42, "agentes", veredito("Segurança — Revisão do PR final")),
        ]],
        f"{R}/pulls": [[{"number": 40}]],
        f"{R}/issues/7/sub_issues": [[{"body": "Contexto: guia."}]],
        f"{R}/issues": [[{"number": 41, "body": "Parte de #7. Contexto: guia."}]],
        f"{R}/issues/42/events": [[{"event": "labeled", "label": {"name": "agente:revisao"}, "actor": {"login": "agentes"}}]],
        f"{R}/issues/7/events": [[]],
        f"{R}/commits/{SHA}/check-runs": [{"total_count": 1, "check_runs": [
            {"name": "CI ok", "app": {"slug": "github-actions"}, "head_sha": SHA, "conclusion": "success"}]}],
        "search/issues": {"total_count": 0, "incomplete_results": False, "items": []},
    }


class ApiFalsa:
    def __init__(self, dados):
        self.dados = dados
        self.chamadas = []

    def __call__(self, endpoint, paginar, cwd):
        self.chamadas.append(endpoint)
        chave = endpoint.split("?", 1)[0]
        if chave not in self.dados or self.dados[chave] is None:
            return None
        valor = self.dados[chave]
        if isinstance(valor, str):
            return valor
        if paginar:
            return "".join(json.dumps(pagina) for pagina in valor)  # uma página atrás da outra, como o gh
        return json.dumps(valor)


def avaliar(cmd=COMANDO, api=None, agente=None, bases=None, podem=("orquestrador",), repo="dono/app"):
    api = api if api is not None else ApiFalsa(api_base())
    av = bloqueio.Avaliador(
        "main", ["orquestrador"],
        resolver_base=lambda sel, r, cwd: (bases or {"42": "main"}).get(sel),
        resolver_branch=lambda pasta: "feature/guia",
        podem_mesclar_pr_final=podem, resolver_repo=lambda cwd: repo, resolver_api=api, agora=lambda: AGORA,
    )
    evento = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/tmp"}
    if agente:
        evento["agent_type"] = agente
    return av.avaliar(evento)


def com(mudar):
    dados = api_base()
    mudar(dados)
    return ApiFalsa(dados)


class TestLibera(unittest.TestCase):
    def test_todos_os_gates_verdes_libera(self):
        api = ApiFalsa(api_base())
        self.assertIsNone(avaliar(api=api))
        self.assertIsNone(avaliar(agente="orquestrador"))
        # Só leitura: toda chamada é GET pela api_do_github, e nenhuma é de escrita.
        self.assertFalse([c for c in api.chamadas if c.split("?")[0].endswith(("/merge", "/merges"))])
        self.assertLessEqual(len(api.chamadas), bloqueio.LIMITE_PROCESSOS_LIBERACAO)

    def test_paginas_sao_lidas_inteiras(self):
        def mudar(d):
            d[f"{R}/pulls/42"]["changed_files"] = 2
            d[f"{R}/pulls/42/files"].append([{"filename": "docs/b.md", "status": "added", "patch": "@@"}])
            d[f"{R}/git/trees/{SHA}"]["tree"].append({"path": "docs/b.md", "mode": "100644"})
        self.assertIsNone(avaliar(api=com(mudar)))

    def test_pr_de_tarefa_segue_a_conferencia_de_sempre(self):
        api = com(lambda d: d[f"{R}/pulls/42"]["base"].__setitem__("ref", "feature/guia"))
        self.assertIsNone(avaliar(api=api, bases={"42": "feature/guia"}))
        self.assertEqual(len(api.chamadas), 1)
        # Base da principal pela conferência de sempre: bloqueia.
        api = com(lambda d: d[f"{R}/pulls/42"]["base"].__setitem__("ref", "feature/guia"))
        self.assertIsNotNone(avaliar(api=api))
        # PR que não dá para ler: a conferência de sempre decide (e bloqueia a principal).
        self.assertIsNotNone(avaliar(api=com(lambda d: d.__setitem__(f"{R}/pulls/42", None))))
        self.assertIsNone(avaliar(api=com(lambda d: d.__setitem__(f"{R}/pulls/42", None)), bases={"42": "feature/x"}))

    def test_base_vem_da_api_rest_e_nao_do_gh_pr_view(self):
        def sem_graphql(sel, r, cwd):
            raise AssertionError("o caminho que libera não usa o gh pr view")
        api = ApiFalsa(api_base())
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=sem_graphql,
                                podem_mesclar_pr_final=["orquestrador"], resolver_repo=lambda c: "dono/app",
                                resolver_api=api, agora=lambda: AGORA)
        self.assertIsNone(av.avaliar({"tool_name": "Bash", "tool_input": {"command": COMANDO}, "cwd": "/tmp"}))

    def test_repositorio_pela_resolucao_do_gh(self):
        def rodar_com(remotos, resolvido=(1, ""), gh=(0, "dono/app\n")):
            def rodar(cmd, cwd):
                if cmd[3:5] == ["remote", "-v"]:
                    return remotos
                if cmd[3:5] == ["config", "--get-regexp"]:
                    return resolvido
                if cmd[:2] == ["gh", "api"]:
                    self.assertEqual(cmd[2], "repos/{owner}/{repo}")  # a mesma resolução do gh pr merge
                    return gh
                raise AssertionError(cmd)
            return rodar

        so_origin = (0, "origin\thttps://github.com/dono/app.git (fetch)\norigin\thttps://github.com/dono/app.git (push)\n")
        dois = (0, so_origin[1] + "upstream\tgit@github.com:dono/outro.git (fetch)\n"
                                  "upstream\tgit@github.com:dono/outro.git (push)\n")
        resolve = bloqueio.repositorio_da_pasta
        self.assertEqual(resolve("/p", rodar_com(so_origin), {}), "dono/app")
        self.assertEqual(resolve("/p", rodar_com(so_origin, (0, "remote.origin.gh-resolved base\n")), {}), "dono/app")
        casos = {
            "origin e upstream do github.com": (rodar_com(dois, gh=(0, "dono/outro\n")), {}),
            "gh-resolved para outro repositório": (rodar_com(so_origin, (0, "remote.origin.gh-resolved dono/terceiro\n"),
                                                             gh=(0, "dono/terceiro\n")), {}),
            "gh-resolved diferente do que o gh resolve": (rodar_com(so_origin, (0, "remote.origin.gh-resolved x/y\n")), {}),
            "GH_REPO no ambiente": (rodar_com(so_origin), {"GH_REPO": "dono/outro"}),
            "GH_HOST no ambiente": (rodar_com(so_origin), {"GH_HOST": "ghe.exemplo"}),
            "GIT_DIR no ambiente": (rodar_com(so_origin), {"GIT_DIR": "/outro/.git"}),
            "GIT_WORK_TREE no ambiente": (rodar_com(so_origin), {"GIT_WORK_TREE": "/outro"}),
            "sem remoto do github.com": (rodar_com((0, "origin\thttps://gitlab.com/a/b.git (fetch)\n")), {}),
            "git falha": (rodar_com(None), {}),
            "config falha": (rodar_com(so_origin, (128, "")), {}),
            "gh falha": (rodar_com(so_origin, gh=(1, "")), {}),
            "gh devolve lixo": (rodar_com(so_origin, gh=(0, "a/b/c\n")), {}),
        }
        for nome, (rodar, ambiente) in casos.items():
            with self.subTest(nome=nome):
                self.assertIsNone(resolve("/p", rodar, ambiente))

    def test_repositorio_desconhecido_nao_libera(self):
        api = ApiFalsa(api_base())
        self.assertIsNotNone(avaliar(api=api, repo=None))
        self.assertEqual(api.chamadas, [])



class TestNegaPorPadrao(unittest.TestCase):
    def test_so_a_forma_exata(self):
        for cmd in [
            "gh pr merge 42 --squash",
            "gh pr merge 42 --merge --match-head-commit " + SHA,
            f"gh pr merge 42 --squash --match-head-commit {SHA} --admin",
            f"gh pr merge 42 --squash --match-head-commit {SHA[:7]}",
            f"gh pr merge 42 --squash --match-head-commit {SHA.upper()}",
            f"gh pr merge 42 --match-head-commit {SHA} --squash",
            f"gh pr merge -R dono/app 42 --squash --match-head-commit {SHA}",
            f"gh pr merge 42 --squash --match-head-commit {SHA} && echo ok",
            f"gh pr merge 42 --squash --match-head-commit {SHA}; gh pr merge 43",
            f"GH_REPO=x/y gh pr merge 42 --squash --match-head-commit {SHA}",
            f"gh pr merge 42  --squash --match-head-commit {SHA}",
            f"gh pr merge 42 --squash --match-head-commit {SHA}\n",
            f"gh pr merge 42 --auto --squash --match-head-commit {SHA}",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(avaliar(cmd), cmd)

    def test_sha_do_comando_diferente_do_commit_atual(self):
        outro = "d" * 40
        self.assertIsNotNone(avaliar(f"gh pr merge 42 --squash --match-head-commit {outro}"))

    def test_agente_sem_a_permissao(self):
        for agente in ["implementador", "revisor"]:
            with self.subTest(agente=agente):
                self.assertIsNotNone(avaliar(agente=agente))
        api = ApiFalsa(api_base())
        self.assertIsNotNone(avaliar(api=api, podem=()))
        self.assertEqual(api.chamadas, [])

    def test_sem_switch_nada_libera_e_so_le_o_config(self):
        texto = CONFIG.replace("auto-merge: sim\n", "")

        def mudar(d):
            d[f"{R}/contents/config.md"]["content"] = base64.b64encode(texto.encode()).decode()
        api = com(mudar)
        self.assertIsNotNone(avaliar(api=api))
        self.assertEqual(len(api.chamadas), 2)

    def test_config_da_principal_no_remoto(self):
        api = ApiFalsa(api_base())
        avaliar(api=api)
        self.assertTrue(api.chamadas[1].startswith(f"{R}/contents/config.md?ref=main"), api.chamadas[1])

    def test_qualquer_leitura_que_falha_nega(self):
        for chave in api_base():  # sem o PR, a conferência de sempre bloqueia a principal
            with self.subTest(chave=chave):
                self.assertIsNotNone(avaliar(api=com(lambda d: d.__setitem__(chave, None))), chave)

    def test_resposta_ilegivel_nega(self):
        for chave in [f"{R}/pulls/42", f"{R}/pulls/42/files", f"{R}/commits/{SHA}/check-runs", "user"]:
            for ruim in ["{", "", "[1, 2]", '"x"']:
                with self.subTest(chave=chave, ruim=ruim):
                    self.assertIsNotNone(avaliar(api=com(lambda d: d.__setitem__(chave, ruim))))

    def test_erro_no_resolvedor_nega(self):
        def explode(endpoint, paginar, cwd):
            raise RuntimeError("rede")
        self.assertIsNotNone(avaliar(api=explode))

    def test_orcamento_de_chamadas_nega(self):
        original = bloqueio.LIMITE_PROCESSOS_LIBERACAO
        bloqueio.LIMITE_PROCESSOS_LIBERACAO = 3
        try:
            self.assertIsNotNone(avaliar())
        finally:
            bloqueio.LIMITE_PROCESSOS_LIBERACAO = original

    def test_prazo_nega(self):
        original = bloqueio.PRAZO_LIBERACAO
        bloqueio.PRAZO_LIBERACAO = -1.0
        try:
            self.assertIsNotNone(avaliar())
        finally:
            bloqueio.PRAZO_LIBERACAO = original

    def test_repositorio_da_pasta_ilegivel(self):
        for repo in [None, "", "x", "a/b/c", "a/b;c"]:
            with self.subTest(repo=repo):
                self.assertIsNotNone(avaliar(repo=repo))

    def test_pr_fechado_ou_rascunho(self):
        for campo, valor in [("state", "closed"), ("merged", True), ("draft", True), ("draft", None),
                             ("merged", None), ("draft", 0)]:
            with self.subTest(campo=campo):
                self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/pulls/42"].__setitem__(campo, valor))))

    def test_issue_mae_ausente_duplicada_ou_pr(self):
        for corpo in ["Sem a linha.", "Issue mãe: #7\nIssue mãe: #8\n", "Issue mãe: 7\n"]:
            with self.subTest(corpo=corpo):
                self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/pulls/42"].__setitem__("body", corpo))))
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/issues/7"].__setitem__("pull_request", {}))))

    def test_repositorio_de_organizacao_nega(self):
        def mudar(d):
            d[f"{R}/pulls/42"]["base"]["repo"]["owner"]["type"] = "Organization"
        self.assertIsNotNone(avaliar(api=com(mudar)))

    def test_arvore_truncada_ou_modo_ausente(self):
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/git/trees/{SHA}"].__setitem__("truncated", True))))
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/git/trees/{SHA}"].__setitem__("tree", []))))

    def test_link_simbolico_e_submodulo_pela_arvore(self):
        for modo in ["120000", "160000", "100755"]:
            with self.subTest(modo=modo):
                self.assertIsNotNone(avaliar(api=com(
                    lambda d: d[f"{R}/git/trees/{SHA}"]["tree"][0].__setitem__("mode", modo))))

    def test_binario_sem_patch(self):
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/pulls/42/files"][0][0].pop("patch"))))

    def test_lista_de_arquivos_diferente_do_total(self):
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/pulls/42"].__setitem__("changed_files", 2))))

    def test_registro_do_plano(self):
        def registro(corpo, autor="agentes", atualizado=None):
            return comentario(7, autor, corpo, atualizado=atualizado)

        casos = {
            "sem registro": [],
            "registro de outra conta": [registro(REGISTRO, autor="dono")],
            "registro editado": [registro(REGISTRO, atualizado="2026-12-06T11:00:00Z")],
            "sem Jurídico": [registro(REGISTRO.replace("Jurídico: não\n", ""))],
            "sem Tópicos": [registro(REGISTRO.replace("Tópicos: nenhum\n", ""))],
            "sem branch": [registro(REGISTRO.replace("Branch da feature: feature/guia\n", ""))],
            "branch de outra feature": [registro(REGISTRO.replace("feature/guia", "feature/outra"))],
            "dois Tópicos": [registro(REGISTRO + "Tópicos: nenhum\n")],
            "um bom e um de outra branch": [registro(REGISTRO), registro(REGISTRO.replace("feature/guia", "x"))],
            "cabeçalho diferente": [registro(REGISTRO.replace("Registro do plano", "Plano aprovado"))],
        }
        for nome, registros in casos.items():
            with self.subTest(nome=nome):
                def mudar(d):
                    d[f"{R}/issues/comments"][0] = registros + d[f"{R}/issues/comments"][0][1:]
                self.assertIsNotNone(avaliar(api=com(mudar)))

    def test_registro_malformado_nega(self):
        for corpo in ["Nota.\n" + REGISTRO, "**Registro do plano**\n" + REGISTRO.split("\n", 1)[1],
                      "# Registro do plano\n" + REGISTRO.split("\n", 1)[1],
                      "Registro\u00a0do plano\n" + REGISTRO.split("\n", 1)[1],
                      "registro do plano\n" + REGISTRO.split("\n", 1)[1]]:
            with self.subTest(corpo=corpo[:30]):
                # Um registro malformado com Tópicos: financeiro não pode ser ignorado em favor do registro baixo.
                ruim = corpo.replace("Tópicos: nenhum", "Tópicos: financeiro")
                self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].append(
                    comentario(7, "agentes", ruim)))))

    def test_datas_nulas_contam_como_editado(self):
        for campo in ["created_at", "updated_at"]:
            with self.subTest(campo=campo, onde="registro"):
                self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0][0].__setitem__(campo, None))))
            with self.subTest(campo=campo, onde="veredito"):
                motivo = avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0][3].__setitem__(campo, None)))
                self.assertIn("editado", motivo)

    def test_registro_completo_com_cabecalho_em_negrito_nega(self):
        """Revisor da #21: um registro completo e sem tópico, mas com o cabeçalho em negrito, junto do válido."""
        negrito = "**Registro do plano**\n" + REGISTRO.split("\n", 1)[1]
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].append(comentario(7, "agentes", negrito)))))
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].__setitem__(0, comentario(7, "agentes", negrito)))))

    def test_comentario_sem_datas_conta_como_editado(self):
        """Revisor da #21: sem as chaves created_at e updated_at (não só nulas)."""
        for indice, onde in [(0, "registro"), (3, "veredito")]:
            for campos in [("created_at",), ("updated_at",), ("created_at", "updated_at")]:
                with self.subTest(onde=onde, campos=campos):
                    def mudar(d, indice=indice, campos=campos):
                        for campo in campos:
                            del d[f"{R}/issues/comments"][0][indice][campo]
                    self.assertIsNotNone(avaliar(api=com(mudar)))

    def test_issue_url_inteiro(self):
        outro = "https://api.github.com/repos/dono/outro/issues/"
        # Registro na issue 7 de outro repositório não conta.
        self.assertIn("registro do plano", avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0][0].__setitem__(
            "issue_url", outro + "7"))))
        # Veredito no PR 42 de outro repositório não conta.
        self.assertIn("gate 2:", avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0][3].__setitem__(
            "issue_url", outro + "42"))))
        # Rodada 3 de 3 num PR 40 de outro repositório não conta.
        self.assertIsNone(avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].append(
            {**comentario(40, "agentes", "Rodada 3 de 3"), "issue_url": outro + "40"}))))

    def test_dois_registros(self):
        # Jurídico: sim num registro e não no seguinte: continua exigindo o jurídico.
        def sim_depois_nao(d):
            d[f"{R}/issues/comments"][0][0] = comentario(7, "agentes", REGISTRO.replace("Jurídico: não", "Jurídico: sim"))
            d[f"{R}/issues/comments"][0].insert(1, comentario(7, "agentes", REGISTRO))
        motivo = avaliar(api=com(sim_depois_nao))
        self.assertIn("gate 2:", motivo)
        self.assertIn("juridico", motivo)
        # Registro antigo de outra branch e, depois, o certo: nega.
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].insert(
            0, comentario(7, "agentes", REGISTRO.replace("feature/guia", "feature/antiga"))))))

    def test_juridico_so_exatamente_sim_ou_nao(self):
        for valor in ["talvez", "não sei, talvez sim", "nao", "Não."]:
            with self.subTest(valor=valor):
                motivo = avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].__setitem__(
                    0, comentario(7, "agentes", REGISTRO.replace("Jurídico: não", f"Jurídico: {valor}")))))
                self.assertIn("juridico", motivo or "")

    def test_registro_entra_nas_versoes_do_plano(self):
        # Um tópico no registro conta, mesmo com o texto da issue em nenhum.
        motivo = avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].__setitem__(
            0, comentario(7, "agentes", REGISTRO.replace("Tópicos: nenhum", "Tópicos: financeiro")))))
        self.assertIn("tópicos: financeiro", motivo)
        # Jurídico: sim no registro exige o jurídico, mesmo sem a linha no texto atual da issue mãe.
        motivo = avaliar(api=com(lambda d: d[f"{R}/issues/comments"][0].__setitem__(
            0, comentario(7, "agentes", REGISTRO.replace("Jurídico: não", "Jurídico: sim")))))
        self.assertIn("gate 2:", motivo)
        self.assertIn("juridico", motivo)

        def com_juridico(d):
            d[f"{R}/issues/comments"][0][0] = comentario(7, "agentes", REGISTRO.replace("Jurídico: não", "Jurídico: sim"))
            d[f"{R}/issues/comments"][0].append(comentario(42, "agentes", veredito("Jurídico — Revisão do PR final")))
        self.assertIsNone(avaliar(api=com(com_juridico)))
        # O texto atual da issue mãe só acrescenta tópicos.
        self.assertIn("tópicos: financeiro", avaliar(api=com(lambda d: d[f"{R}/issues/7"].__setitem__(
            "body", PLANO.replace("Tópicos: nenhum", "Tópicos: financeiro")))))

    def test_issue_mae_fechada(self):
        for estado in ["closed", None]:
            with self.subTest(estado=estado):
                self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/issues/7"].__setitem__("state", estado))))

    def test_commit_antigo_todo_verde_com_head_em_outro_commit(self):
        # Vereditos, checks e árvores no sha do comando; o head do PR já está em outro commit.
        self.assertIsNotNone(avaliar(api=com(lambda d: d[f"{R}/pulls/42"]["head"].__setitem__("sha", "e" * 40))))

    def test_mapeamento_da_api_para_os_topicos(self):
        casos = {
            "PR de fork": lambda d: d[f"{R}/pulls/42"]["head"].__setitem__("repo", {"full_name": "outro/app"}),
            "fork apagado": lambda d: d[f"{R}/pulls/42"]["head"].__setitem__("repo", None),
            "segurar na issue mãe": lambda d: d[f"{R}/issues/7"].__setitem__("labels", [{"name": "segurar"}]),
            "Tentativa na sub-issue": lambda d: d[f"{R}/issues/7/sub_issues"][0].append(
                {"body": "Contexto: a prova falhou.\nTentativa 2 de 2"}),
            "Tentativa na issue que cita a mãe": lambda d: d[f"{R}/issues"][0].append(
                {"number": 44, "body": "Parte de #7.\nTentativa 1 de 2"}),
            "Rodada 3 de 3 num PR de tarefa": lambda d: d[f"{R}/issues/comments"][0].append(
                comentario(40, "agentes", "Rodada 3 de 3\n\nVeredito: APROVADO")),
        }
        for nome, mudar in casos.items():
            with self.subTest(nome=nome):
                self.assertIsNotNone(avaliar(api=com(mudar)))
        # Issue que não cita a mãe não conta.
        self.assertIsNone(avaliar(api=com(lambda d: d[f"{R}/issues"][0].append(
            {"number": 45, "body": "Outra feature.\nTentativa 1 de 2"}))))

    def test_veredito_editado_pela_data(self):
        def mudar(d):
            d[f"{R}/issues/comments"][0][3]["updated_at"] = "2026-12-06T12:00:00Z"
        self.assertIsNotNone(avaliar(api=com(mudar)))


class TestUmNegativoPorGate(unittest.TestCase):
    def nega(self, mudar, gate):
        api = com(mudar)
        motivo = avaliar(api=api)
        self.assertIsNotNone(motivo)
        self.assertIn(f"gate {gate}:", motivo)

    def test_gate_1_switch(self):
        texto = CONFIG.replace("auto-merge: sim\n", "auto-merge: texto\n")

        def mudar(d):
            d[f"{R}/contents/config.md"]["content"] = base64.b64encode(texto.encode()).decode()
            d[f"{R}/pulls/42/files"][0][0]["filename"] = "src/app.py"
            d[f"{R}/git/trees/{SHA}"]["tree"][0]["path"] = "src/app.py"
            d[f"{R}/git/trees/{MERGE_BASE}"]["tree"][0]["path"] = "src/app.py"
        self.nega(mudar, 1)

    def test_gate_2_vereditos(self):
        self.nega(lambda d: d[f"{R}/issues/comments"][0].pop(3), 2)

    def test_gate_3_dono_decide(self):
        self.nega(lambda d: d[f"{R}/issues/comments"][0].append(
            comentario(40, "agentes", "Jurídico — Rodada 1 de 3\n\nDONO DECIDE: termos.")), 3)

    def test_gate_4_checks(self):
        self.nega(lambda d: d[f"{R}/commits/{SHA}/check-runs"][0]["check_runs"][0].__setitem__(
            "conclusion", "failure"), 4)
        self.nega(lambda d: d[f"{R}/commits/{SHA}/check-runs"][0].__setitem__("check_runs", []), 4)

    def test_gate_5_etiquetas(self):
        self.nega(lambda d: d[f"{R}/pulls/42"].__setitem__("labels", [{"name": "segurar"}]), 5)
        self.nega(lambda d: d[f"{R}/issues/7/events"][0].append(
            {"event": "unlabeled", "label": {"name": "risco:alto"}, "actor": {"login": "agentes"}}), 5)

    def test_gate_6_horario(self):
        texto = CONFIG.replace("caminhos-texto", "auto-merge-horario: 13:00-20:00 UTC-3\ncaminhos-texto")
        self.nega(lambda d: d[f"{R}/contents/config.md"].__setitem__(
            "content", base64.b64encode(texto.encode()).decode()), 6)

    def test_gate_7_teto(self):
        self.nega(lambda d: d["search/issues"].__setitem__("total_count", 100), 7)
        self.assertIsNotNone(avaliar(api=com(lambda d: d["search/issues"].__setitem__("total_count", True))))
        self.assertIsNotNone(avaliar(api=com(lambda d: d["search/issues"].__setitem__("incomplete_results", True))))

    def test_gate_8_conta_propria(self):
        def mudar(d):
            d["user"] = {"login": "Dono"}
            for c in d[f"{R}/issues/comments"][0]:
                c["user"]["login"] = "Dono"
        self.nega(mudar, 8)


class TestComentarioNaoMuda(unittest.TestCase):
    def bash(self, cmd):
        return avaliar(cmd, bases={})

    def test_bloqueia_editar_ou_apagar_comentario(self):
        for cmd in [
            "gh api -X PATCH repos/dono/app/issues/comments/123 -f body=x",
            "gh api --method DELETE repos/dono/app/issues/comments/123",
            "gh api repos/dono/app/issues/comments/123 -f body=x",
            "gh pr comment 42 --edit-last --body x",
            "gh issue comment 7 --delete-last",
            "gh api graphql -f query='mutation{updateIssueComment(input:{id:\"x\",body:\"y\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{deleteIssueComment(input:{id:\"x\"}){clientMutationId}}'",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash(cmd), cmd)

    def test_deixa_ler_e_comentar(self):
        for cmd in ["gh api repos/dono/app/issues/comments/123", "gh pr comment 42 --body 'Rodada 1 de 3'",
                    "gh api repos/dono/app/issues/42/comments -f body=x"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd), cmd)

    def test_mcp_generico_que_muda_comentario(self):
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda *a: None)
        casos = [
            ("mcp__github__graphql", {"query": "mutation { deleteIssueComment(input:{id:\"x\"}) { clientMutationId } }"}),
            ("mcp__x__graphql", {"query": "mutation { updateIssueComment(input:{id:\"x\", body:\"y\"}) { a } }"}),
            ("mcp__x__request", {"method": "DELETE", "url": "https://api.github.com/repos/o/r/issues/comments/1"}),
            ("mcp__x__api", {"method": "PATCH", "endpoint": "repos/o/r/issues/comments/1", "body": {"body": "x"}}),
            ("mcp__x__api", {"request": "DELETE /repos/o/r/issues/comments/1"}),
            ("mcp__x__api", {"operation": "delete", "path": "repos/o/r/issues/comments/1"}),
            ("mcp__x__issue_comment", {"operation": "delete", "id": 1}),
            ("mcp__x__issue_comment", {"mode": "update", "id": 1, "body": "x"}),
        ]
        for nome, entrada in casos:
            with self.subTest(nome=nome, entrada=entrada):
                self.assertIsNotNone(av.avaliar({"tool_name": nome, "tool_input": entrada}))
        for nome, entrada in [("mcp__x__request", {"method": "GET", "url": "https://api.github.com/repos/o/r/issues/comments/1"}),
                              ("mcp__x__graphql", {"query": "query { viewer { login } }"}),
                              ("mcp__x__api", {"method": "POST", "endpoint": "repos/o/r/issues/1/comments"})]:
            with self.subTest(nome=nome, entrada=entrada):
                self.assertIsNone(av.avaliar({"tool_name": nome, "tool_input": entrada}))

    def test_mcp_de_qualquer_servidor(self):
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda *a: None)
        for nome in ["mcp__meugit__delete_issue_comment", "mcp__meugit__update_issue_comment",
                     "mcp__x__comment_edit"]:
            with self.subTest(nome=nome):
                self.assertIsNotNone(av.avaliar({"tool_name": nome, "tool_input": {}}))
        self.assertIsNotNone(av.avaliar({"tool_name": "mcp__meugit__issue_comment", "tool_input": {"method": "delete"}}))
        self.assertIsNone(av.avaliar({"tool_name": "mcp__meugit__add_issue_comment", "tool_input": {}}))

    def test_mcp(self):
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda *a: None)
        for nome, entrada in [("update_issue_comment", {}), ("delete_issue_comment", {}),
                              ("issue_comment_write", {"method": "update"})]:
            with self.subTest(nome=nome):
                self.assertIsNotNone(av.avaliar({"tool_name": f"mcp__github__{nome}", "tool_input": entrada}))
        self.assertIsNone(av.avaliar({"tool_name": "mcp__github__add_issue_comment", "tool_input": {}}))


class TestRepositorioDoMerge(unittest.TestCase):
    def test_bloqueia_mudar_o_repositorio_em_que_o_gh_age(self):
        for cmd in [
            "gh repo set-default dono/outro", "gh repo set-default", "gh repo set-default --unset",
            "git remote add upstream https://github.com/dono/outro.git",
            "git remote set-url origin https://github.com/dono/outro.git",
            "git remote rename origin velho", "git -C x remote add up y",
            "git config remote.origin.gh-resolved dono/terceiro",
            "git config --local remote.origin.gh-resolved base",
            "git config remote.origin.url https://github.com/dono/outro.git",
            "git config set remote.origin.url x", "git config --add remote.up.url x",
            "git config remote.origin.pushurl x",
            "git -c remote.origin.url=https://github.com/dono/outro.git fetch",
            "git --config-env=remote.origin.url=URL fetch",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(avaliar(cmd, bases={}), cmd)

    def test_deixa_ler(self):
        for cmd in ["git remote -v", "git remote", "git remote get-url origin", "git remote show origin",
                    "git config --get remote.origin.url", "git config --get-regexp '^remote\\.'",
                    "gh repo set-default --view", "git remote prune origin"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(avaliar(cmd, bases={}), cmd)


class TestMain(unittest.TestCase):
    def rodar(self, *argv):
        guardado = {}

        class Falso:
            def __init__(self, principal, podem, **kw):
                guardado.update(podem=podem, **kw)

            def avaliar(self, evento):
                return None

        import io
        import sys
        original, entrada = bloqueio.Avaliador, sys.stdin
        bloqueio.Avaliador = Falso
        sys.stdin = io.StringIO(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}}))
        try:
            bloqueio.main(["--branch-principal", "main", *argv])
        finally:
            bloqueio.Avaliador, sys.stdin = original, entrada
        return guardado

    def test_listas_do_gerador(self):
        g = self.rodar("--podem-mesclar", "orquestrador", "--podem-mesclar-pr-final", "-")
        self.assertEqual(g["podem"], ["orquestrador"])
        self.assertEqual(g["podem_mesclar_pr_final"], [])
        g = self.rodar("--podem-mesclar", "orquestrador", "--podem-mesclar-pr-final", "orquestrador")
        self.assertEqual(g["podem_mesclar_pr_final"], ["orquestrador"])
        g = self.rodar("--podem-mesclar", "orquestrador,revisor")
        self.assertEqual(g["podem_mesclar_pr_final"], [])

    def test_lista_vazia_nao_libera_a_sessao_principal(self):
        api = ApiFalsa(api_base())
        self.assertIsNotNone(avaliar(api=api, podem=[]))
        self.assertEqual(api.chamadas, [])


class TestRepositorioIncerto(unittest.TestCase):
    """#22: GIT_DIR e GIT_WORK_TREE mudam o repositório em que o gh age."""

    TAREFA = {"5": "feature/guia"}

    def test_bloqueia_merge_e_escritas_do_gh_sem_r(self):
        for cmd in [
            "GIT_DIR=/outro/.git gh pr merge 5 --squash",
            "env GIT_DIR=/outro/.git gh pr merge 5 --squash",
            "env -i GIT_WORK_TREE=/outro gh pr merge 5 --squash",
            "GIT_WORK_TREE=/outro gh pr merge 5 --squash",
            "export GIT_DIR=/outro/.git; gh pr merge 5 --squash",
            "export GIT_DIR=/outro/.git && bash -c 'gh pr merge 5 --squash'",
            "declare -x GIT_WORK_TREE=/outro; gh pr merge 5 --squash",
            f"GIT_DIR=/outro/.git gh pr merge 42 --squash --match-head-commit {SHA}",
            "GIT_DIR=/outro/.git gh pr comment 5 --body x",
            "GIT_DIR=/outro/.git gh issue close 3",
            "GIT_DIR=/outro/.git gh pr edit 5 --add-label x",
            "GIT_DIR=/outro/.git gh pr create --base feature/guia --title t --body b",
            "GIT_DIR=/outro/.git gh api -X POST 'repos/{owner}/{repo}/issues/3/comments' -f body=x",
            "GIT_DIR=/outro/.git gh label create x",
            "GIT_DIR=/outro/.git gh api repos/:owner/:repo/issues/3/comments -f body=x",
            "read GIT_DIR <<< /outro/.git; export GIT_DIR; gh pr merge 5 --squash",
            "GIT_DIR=/outro/.git sudo gh pr merge 5 --squash",
            "export GIT_DIR=/outro/.git; eval 'gh pr merge 5 --squash'",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(avaliar(cmd, bases=self.TAREFA), cmd)

    def test_deixa_com_r_e_leituras(self):
        for cmd in [
            "gh pr merge 5 -R dono/app --squash",
            "GIT_DIR=/outro/.git gh pr merge 5 --squash -R dono/app",
            "GIT_DIR=/outro/.git gh pr comment 5 --body x --repo dono/app",
            "GIT_DIR=/outro/.git gh pr view 5", "GIT_DIR=/outro/.git gh pr list", "GIT_DIR=/outro/.git gh pr diff 5",
            "GIT_DIR=/outro/.git gh pr checks 5", "GIT_DIR=/outro/.git gh issue view 3",
            "GIT_DIR=/outro/.git gh api 'repos/{owner}/{repo}/pulls'",
            "GIT_DIR=/outro/.git gh api -X POST repos/dono/app/issues/3/comments -f body=x",
            "GIT_DIR=/outro/.git git log", "GIT_DIR=/outro/.git gh search prs x",
        ]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(avaliar(cmd, bases=self.TAREFA), cmd)

    def avaliador(self, ambiente, repo="dono/app"):
        return bloqueio.Avaliador(
            "main", ["orquestrador"], resolver_base=lambda sel, r, cwd: {"5": "feature/guia", "42": "main"}.get(sel),
            resolver_branch=lambda pasta: "feature/guia", podem_mesclar_pr_final=["orquestrador"],
            resolver_repo=lambda cwd: repo, resolver_api=ApiFalsa(api_base()), agora=lambda: AGORA, ambiente=ambiente)

    def test_git_dir_no_ambiente_do_gancho(self):
        for ambiente in [{"GIT_DIR": "/outro/.git"}, {"GIT_WORK_TREE": "/outro"}]:
            av = self.avaliador(ambiente)
            for cmd, bloqueia in [("gh pr merge 5 --squash", True), (COMANDO, True), ("gh pr comment 5 --body x", True),
                                  ("gh pr merge 5 --squash -R dono/app", True), ("gh pr view 5", False)]:
                with self.subTest(ambiente=ambiente, cmd=cmd):
                    motivo = av.avaliar({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/tmp"})
                    self.assertEqual(motivo is not None, bloqueia, motivo)
        # sem a variável, o mesmo avaliador libera a forma exata e deixa o merge de tarefa
        av = self.avaliador({})
        self.assertIsNone(av.avaliar({"tool_name": "Bash", "tool_input": {"command": COMANDO}, "cwd": "/tmp"}))
        self.assertIsNone(av.avaliar({"tool_name": "Bash", "tool_input": {"command": "gh pr merge 5 -R dono/app --squash"}, "cwd": "/tmp"}))


class TestPerfilDoShell(unittest.TestCase):
    """#22: os arquivos de perfil do shell rodam em todo shell novo (export GIT_DIR, alias gh)."""

    PERFIS = ["~/.bashrc", "~/.bash_profile", "~/.profile", "~/.zshenv", "~/.zshrc"]

    def test_bloqueia_escrever(self):
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda *a: None)
        for perfil in self.PERFIS:
            for cmd in [f"echo 'export GIT_DIR=/o/.git' >> {perfil}", f"cp /tmp/x {perfil}", f"tee -a {perfil} < /tmp/x",
                        f"sed -i s/a/b/ {perfil}", f"ln -sf /tmp/x {perfil}"]:
                with self.subTest(cmd=cmd):
                    self.assertIsNotNone(avaliar(cmd, bases={}), cmd)
            for ferramenta in ["Write", "Edit"]:
                with self.subTest(ferramenta=ferramenta, perfil=perfil):
                    ev = {"tool_name": ferramenta, "tool_input": {"file_path": bloqueio.os.path.expanduser(perfil)}, "cwd": "/tmp"}
                    self.assertIsNotNone(av.avaliar(ev))
        self.assertIsNotNone(avaliar("echo x >> ~/.bash*", bases={}))
        self.assertIsNotNone(av.avaliar({"tool_name": "mcp__fs__write_file", "tool_input": {"path": "~/.zshrc"}}))

    def test_deixa_ler_e_outros_arquivos(self):
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda *a: None)
        for cmd in ["cat ~/.bashrc", "grep x ~/.zshrc", "echo x >> ~/notas.txt", "echo x > /tmp/proj/.bashrc"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(avaliar(cmd, bases={}), cmd)
        self.assertIsNone(av.avaliar({"tool_name": "Write", "tool_input": {"file_path": "/tmp/proj/.profile"}, "cwd": "/tmp"}))


class TestVarreduraMcp(unittest.TestCase):
    """#22: resíduos da varredura MCP que muda comentário."""

    def setUp(self):
        self.av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda *a: None)

    def test_bloqueia(self):
        fundo = {"query": "mutation { deleteIssueComment(input:{id:\"x\"}) { a } }"}
        inocente = {"x": 1}
        for _ in range(10):
            fundo = {"a": fundo}
            inocente = {"a": inocente}
        casos = [
            ("mcp__x__api", {"method": "PATCH", "endpoint": "repos/o/r/issues%2Fcomments%2F1"}),
            ("mcp__x__api", {"method": "PATCH", "endpoint": "repos/o/r/issues%252Fcomments%252F1"}),
            ("mcp__x__request", {"method": "DELETE", "url": "https://api.github.com/repos/o/r/issues//comments//1"}),
            ("mcp__x__api", {"method": "PATCH", "path": "repos/o/r/issues", "sub": "comments/1", "body": "x"}),
            ("mcp__x__api", {"method": "DELETE", "parts": ["repos", "o", "r", "issues", "comments", "1"]}),
            ("mcp__x__api", {"method": "DELETE", "resource": "comments", "parent": "issues", "id": 1}),
            ("mcp__x__api", {"method": "PATCH", "endpoint": "repos/o/r/issues/comments", "comment_id": 1}),
            ("mcp__x__graphql", fundo),
            ("mcp__x__qualquer", inocente),
            ("mcp__x__run_script", {"script": "await github.rest.issues.updateComment({owner:'o',repo:'r',comment_id:1,body:'x'})"}),
            ("mcp__x__run_script", {"script": "await octokit.issues.deleteComment({owner:'o',repo:'r',comment_id:1})"}),
            ("mcp__x__run_script", {"code": "await github.request('PATCH /repos/{owner}/{repo}/issues/comments/{comment_id}', {comment_id: 1})"}),
        ]
        for nome, entrada in casos:
            with self.subTest(nome=nome, entrada=str(entrada)[:80]):
                self.assertIsNotNone(self.av.avaliar({"tool_name": nome, "tool_input": entrada}))

    def test_deixa(self):
        for nome, entrada in [
            ("mcp__x__request", {"method": "GET", "url": "https://api.github.com/repos/o/r/issues%2Fcomments%2F1"}),
            ("mcp__x__api", {"method": "POST", "endpoint": "repos/o/r/issues/1/comments"}),
            ("mcp__x__api", {"method": "POST", "endpoint": "repos/o/r/issues%2F1%2Fcomments"}),
            ("mcp__x__run_script", {"script": "await github.rest.issues.createComment({owner:'o',repo:'r',issue_number:1,body:'x'})"}),
            ("mcp__x__qualquer", {"a": {"b": {"c": "raso"}}}),
            ("mcp__x__api", {"method": "POST", "path": "repos/o/r/issues/1", "sub": "comments"}),
            ("mcp__github__add_issue_comment", {"owner": "o", "repo": "r", "issue_number": 1,
                                                "body": "POST: as issues e os comments ficaram ok"}),
        ]:
            with self.subTest(nome=nome, entrada=entrada):
                self.assertIsNone(self.av.avaliar({"tool_name": nome, "tool_input": entrada}))


class _Avaliador22:
    """Avaliador com resolvedores falsos e o registro das consultas da base."""

    def registrar(self, repo="dono/app", ambiente=None):
        chamadas = []

        def base(sel, r, cwd):
            chamadas.append((sel, r, cwd))
            return {"5": "feature/guia", "42": "main"}.get(sel)
        api = ApiFalsa(api_base())
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=base, resolver_branch=lambda p: "feature/guia",
                                podem_mesclar_pr_final=["orquestrador"], resolver_repo=lambda cwd: repo,
                                resolver_api=api, agora=lambda: AGORA, ambiente=ambiente or {})
        return av, chamadas, api

    def bash(self, cmd, **kw):
        av, chamadas, api = self.registrar(**kw)
        return av.avaliar({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/proj"}), chamadas, api


class TestRodada1Da22(_Avaliador22, unittest.TestCase):
    """#22, rodada 1: -R em todo merge, GIT_COMMON_DIR, env -C, nome montado, código que o shell roda sem o gancho
    ler, perfis por $HOME e mais perfis, criação de comentário pelo MCP e menores da varredura MCP."""

    def test_forma_exata_com_r_do_repositorio_conferido(self):
        self.assertIsNone(self.bash(COMANDO)[0])
        self.assertIsNone(self.bash(f"gh pr merge 42 -R Dono/App --squash --match-head-commit {SHA}")[0])
        motivo, _, api = self.bash(f"gh pr merge 42 -R dono/outro --squash --match-head-commit {SHA}")
        self.assertIn("-R", motivo)
        self.assertEqual(api.chamadas, [])
        for cmd in [f"gh pr merge 42 --squash --match-head-commit {SHA}",
                    f"gh pr merge 42 --repo dono/app --squash --match-head-commit {SHA}",
                    f"gh pr merge 42 -Rdono/app --squash --match-head-commit {SHA}",
                    f"gh pr merge 42 --squash -R dono/app --match-head-commit {SHA}",
                    f"gh pr merge 42 -R dono/app --squash --match-head-commit {SHA} ",
                    f"GH_REPO=dono/app gh pr merge 42 --squash --match-head-commit {SHA}"]:
            with self.subTest(cmd=cmd):
                motivo, _, api = self.bash(cmd)
                self.assertIsNotNone(motivo)
                self.assertNotIn(f"repos/dono/app/pulls/42/files", api.chamadas)

    def test_todo_merge_exige_r(self):
        for cmd in ["gh pr merge 5 --squash", "GH_REPO=dono/app gh pr merge 5 --squash", "gh pr merge https://github.com/dono/app/pull/5",
                    "cd /proj && gh pr merge 5"]:
            with self.subTest(cmd=cmd):
                motivo, chamadas, _ = self.bash(cmd)
                self.assertIn("-R", motivo)
                self.assertEqual(chamadas, [])
        for cmd in ["gh pr merge 5 -R dono/app --squash", "gh pr merge 5 --repo=dono/app",
                    "GIT_COMMON_DIR=/o/.git gh pr merge 5 -R dono/app"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd)[0])

    def test_git_common_dir(self):
        for cmd in ["GIT_COMMON_DIR=/o/.git gh pr comment 5 --body x", "env GIT_COMMON_DIR=/o/.git gh pr edit 5 --add-label x",
                    "export GIT_COMMON_DIR=/o/.git; gh issue close 3"]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash(cmd)[0])
        self.assertIsNotNone(self.bash("gh pr comment 5 --body x", ambiente={"GIT_COMMON_DIR": "/o/.git"})[0])
        self.assertIsNotNone(self.bash(COMANDO, ambiente={"GIT_COMMON_DIR": "/o/.git"})[0])
        rodar = lambda cmd, cwd: (0, "origin\thttps://github.com/dono/app.git (fetch)\n") if cmd[3:5] == ["remote", "-v"] else (
            (1, "") if cmd[3:5] == ["config", "--get-regexp"] else (0, "dono/app\n"))
        self.assertEqual(bloqueio.repositorio_da_pasta("/p", rodar, {}), "dono/app")
        self.assertIsNone(bloqueio.repositorio_da_pasta("/p", rodar, {"GIT_COMMON_DIR": "/o/.git"}))

    def test_remoto_com_token_do_actions(self):
        def com_remoto(url, resolvido="dono/app"):
            return lambda cmd, cwd: (0, f"origin\t{url} (fetch)\norigin\t{url} (push)\n") if cmd[3:5] == ["remote", "-v"] else (
                (1, "") if cmd[3:5] == ["config", "--get-regexp"] else (0, resolvido + "\n"))
        for url in ["https://x-access-token:ghs_abc123@github.com/dono/app", "https://x-access-token:ghs_abc123@github.com/dono/app.git",
                    "https://usuario@github.com/dono/app.git"]:
            with self.subTest(url=url):
                self.assertEqual(bloqueio.repositorio_da_pasta("/p", com_remoto(url), {}), "dono/app")
        for url in ["https://github.com@outro.com/dono/app.git", "https://x:y@github.com.outro.com/dono/app.git",
                    "https://a@b@github.com/dono/app.git"]:
            with self.subTest(url=url):
                self.assertIsNone(bloqueio.repositorio_da_pasta("/p", com_remoto(url), {}))
        self.assertIsNone(bloqueio.repositorio_da_pasta(
            "/p", com_remoto("https://x-access-token:t@github.com/dono/app.git", "outro/app"), {}))

    def test_env_chdir_como_cd(self):
        for cmd, pasta in [("env -C /outro gh pr merge 5 -R dono/app", "/outro"),
                           ("env --chdir=/outro gh pr merge 5 -R dono/app", "/outro"),
                           ("env --chdir /outro gh pr merge 5 -R dono/app", "/outro"),
                           ("env -C/outro gh pr merge 5 -R dono/app", "/outro"),
                           ("env -C ../outro gh pr merge 5 -R dono/app", "/outro"),
                           ("env -C /outro/./x/.. gh pr merge 5 -R dono/app", "/outro")]:
            with self.subTest(cmd=cmd):
                motivo, chamadas, _ = self.bash(cmd)
                self.assertIsNone(motivo)
                self.assertEqual(chamadas, [("5", "dono/app", pasta)])
        # pasta que não dá para ler: o repositório da pasta não se confirma, e o merge nega
        self.assertIsNotNone(self.bash("env -C \"$X\" gh pr merge 5 -R dono/app")[0])
        # o -C vale só para o comando: o seguinte volta à pasta de antes
        _, chamadas, _ = self.bash("env -C /outro true; gh pr merge 5 -R dono/app")
        self.assertEqual(chamadas, [("5", "dono/app", "/proj")])

    def test_nome_de_variavel_montado_por_expansao(self):
        for cmd in ["a=DIR; export GIT_$a=/o/.git; gh pr view 1", "export \"GIT_$(echo DIR)=/o/.git\"",
                    "declare -x GIT_$a=/o/.git", "typeset -x GIT_${a}=x", "readonly GIT_$a=x", "local GIT_$a=x",
                    "export GIT_$a", "env GIT_$a=/o/.git gh pr view 1", "read GIT_$a <<< /o/.git",
                    "read -r GIT_$a <<< /o/.git", "printf -v GIT_$a %s /o/.git", "mapfile GIT_$a < /tmp/x"]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash(cmd)[0])
        for cmd in ["export A=$x", "read -p \"$P\" nome", "read -r linha", "printf -v nome %s \"$x\"",
                    "printf '%s' \"$x\"", "declare -A mapa", "export PATH_EXTRA=$x"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd)[0])

    def test_codigo_que_o_shell_roda_sem_o_gancho_ler(self):
        for cmd in ["BASH_ENV=/tmp/x.sh bash -c true", "env BASH_ENV=/tmp/x.sh bash -c true",
                    "export BASH_ENV=/tmp/x.sh; bash -c true", "export ENV=/tmp/x.sh; sh -i -c true",
                    "ENV=/tmp/x.sh sh -i", "bash --rcfile /tmp/x.sh -i -c true", "bash --init-file /tmp/x.sh -i -c true",
                    "bash --rcfile=/tmp/x.sh -i", "sh --init-file /tmp/x.sh",
                    "env 'BASH_FUNC_gh%%=() { command gh pr view 1; }' bash -c 'gh pr view 1'",
                    "gh() { :; }; export -f gh; bash -c 'gh pr view 1'", "declare -fx gh", "typeset -xf gh",
                    "PROMPT_COMMAND='gh pr view 1' bash -i -c true", "export PROMPT_COMMAND=x",
                    "PATH=/tmp/falso:$PATH gh pr view 1", "export PATH=/tmp/falso:$PATH; git status",
                    "PATH=/tmp/falso git status", "ZDOTDIR=/tmp zsh -c true", "export ZDOTDIR=/tmp"]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash(cmd)[0])
        for cmd in ["ENV=producao npm test", "PATH=/opt/node/bin:$PATH npm test", "declare -f", "declare -F",
                    "export A=1", "bash -c 'ls'", "bash -i -c true"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash(cmd)[0])

    def test_perfis_por_home_e_mais_perfis(self):
        av, _, _ = self.registrar()
        bash = lambda cmd: av.avaliar({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/proj"})
        for alvo in ["$HOME/.zshrc", "\"$HOME/.bashrc\"", "\"$HOME\"/.bashrc", "${HOME}/.bashrc", "$HOME/.gitconfig",
                     "~/.bash_aliases", "~/.bash_login", "~/.zprofile", "~/.zlogin", "~/.pam_environment",
                     "~/.config/fish/config.fish", "~/.BASHRC", "~/.Zshrc", "/etc/profile", "/etc/profile.d/x.sh",
                     "/etc/bash.bashrc", "/etc/environment", "/etc/zshenv", "/etc/zsh/zshrc"]:
            for cmd in [f"echo x >> {alvo}", f"cp /tmp/f {alvo}", f"ln -s /tmp/f {alvo}"]:
                with self.subTest(cmd=cmd):
                    self.assertIsNotNone(bash(cmd))
        self.assertIsNotNone(bash("rm -rf ~/.config/fish"))
        for caminho in ["~/.bash_login", "~/.config/fish/config.fish", "/etc/profile.d/x.sh", "~/.ZSHRC"]:
            with self.subTest(caminho=caminho):
                ev = {"tool_name": "Write", "tool_input": {"file_path": bloqueio.os.path.expanduser(caminho)}, "cwd": "/tmp"}
                self.assertIsNotNone(av.avaliar(ev))
        for cmd in ["cat $HOME/.bashrc", "echo x > $HOME/notas.txt", "echo x > /etc/hosts.novo",
                    "echo x >> ~/.config/outro/x", "echo x > /tmp/proj/.bash_login"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(bash(cmd))

    def test_criar_comentario_pelo_mcp_nunca_bloqueia_pelo_corpo(self):
        av, _, _ = self.registrar()
        corpo = ("Revisão: `github.rest.issues.updateComment(...)` e `gh api -X DELETE repos/o/r/issues/comments/1` "
                 "passam; `GIT_DIR=/o/.git gh pr merge 5` também. updateIssueComment, issue_comment, PATCH.")
        for nome, entrada in [
            ("mcp__github__add_issue_comment", {"owner": "o", "repo": "r", "issue_number": 1, "body": corpo}),
            ("mcp__github__create_pull_request_review_comment", {"owner": "o", "repo": "r", "comment": corpo}),
            ("mcp__x__add_comment", {"text": corpo, "message": corpo}),
        ]:
            with self.subTest(nome=nome):
                self.assertIsNone(av.avaliar({"tool_name": nome, "tool_input": entrada}))
        # fora das ferramentas de criação, o corpo continua lido
        self.assertIsNotNone(av.avaliar({"tool_name": "mcp__x__graphql", "tool_input": {
            "body": "mutation { updateIssueComment(input:{id:\"x\", body:\"y\"}) { a } }"}}))
        # editar continua bloqueado, mesmo com o corpo inocente
        self.assertIsNotNone(av.avaliar({"tool_name": "mcp__github__add_issue_comment",
                                         "tool_input": {"method": "update", "body": "x"}}))
        self.assertIsNotNone(av.avaliar({"tool_name": "mcp__x__api", "tool_input": {
            "method": "PATCH", "endpoint": "repos/o/r/issues/comments/1", "body": "x"}}))

    def test_menores_da_varredura_mcp(self):
        av, _, _ = self.registrar()
        for nome, entrada in [
            ("mcp__x__api", {"method": "PATCH", "endpoint": "repos/o/r/issues/./comments/1"}),
            ("mcp__x__api", {"method": "PATCH", "endpoint": "./repos/o/r/issues/././comments/./1"}),
            ("mcp__x__api", {"m": "delete", "path": "repos/o/r/issues/comments/1"}),
            ("mcp__x__api", {"verbo": "patch", "url": "repos/o/r/issues/comments/1"}),
            ("mcp__x__run", {"code": "requests.delete('https://api.github.com/repos/o/r/issues/comments/1')"}),
            ("mcp__x__run", {"code": "requests.patch(u + '/issues/comments/1', json={'body': 'x'})"}),
            ("mcp__x__api", {"resource": "issue_comment", "m": "delete", "id": 1}),
            ("mcp__x__api", {"resource": "issue-comments", "method": "patch", "id": 1}),
        ]:
            with self.subTest(entrada=entrada):
                self.assertIsNotNone(av.avaliar({"tool_name": nome, "tool_input": entrada}))
        # o caminho dividido em campos só lê valores com forma de caminho: texto livre com espaço não conta
        self.assertIsNone(av.avaliar({"tool_name": "mcp__x__api", "tool_input": {
            "method": "POST", "endpoint": "repos/o/r/issues/1/comments", "body": "nota/issues/a/b c/comments"}}))


class TestRodada2Da25(_Avaliador22, unittest.TestCase):
    """#25, rodada 2: cd $HOME, -R da pasta em todo merge, programa plantado, LD_*, hash e alias."""

    def bash_simples(self, cmd):
        return self.bash(cmd)[0]

    def test_cd_home_como_cd_til(self):
        for cmd in ["cd $HOME && echo x >> .bashrc", "cd \"$HOME\" && echo x >> .bashrc", "cd ${HOME}; tee -a .zshrc < /tmp/f",
                    "cd $HOME/.config && echo x >> fish/config.fish", "cd ~ && echo x >> .bashrc",
                    "pushd $HOME; echo x >> .profile", "pushd ~; echo x >> .profile", "cd \"$X\" && cp /tmp/f .bash_login",
                    "cd $HOME && cp /tmp/f .gitconfig"]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash_simples(cmd))
        for cmd in ["cd $HOME && echo x >> notas.txt", "cd $HOME && cat .bashrc", "cd /tmp && echo x >> .bashrc"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash_simples(cmd))

    def test_r_da_pasta_em_todo_merge(self):
        for cmd in ["gh pr merge 5 -R dono/outro --squash", "gh pr merge 5 -R outro/app", "gh pr merge 5 -R github.com/dono/app"]:
            with self.subTest(cmd=cmd):
                motivo, chamadas, _ = self.bash(cmd)
                self.assertIn("repositório", motivo)
                self.assertEqual(chamadas, [])
        self.assertIsNone(self.bash("gh pr merge 5 -R Dono/App --squash")[0])
        self.assertIsNotNone(self.bash("gh pr merge 5 -R dono/app --squash", repo=None)[0])
        av, _, _ = self.registrar()
        mcp = lambda dono, repo: av.avaliar({"tool_name": "mcp__github__merge_pull_request", "cwd": "/proj",
                                             "tool_input": {"owner": dono, "repo": repo, "pullNumber": 5}})
        self.assertIsNone(mcp("dono", "app"))
        self.assertIsNotNone(mcp("dono", "outro"))

    def test_arquivo_com_nome_de_programa(self):
        av, _, _ = self.registrar()
        for cmd in ["cp /tmp/s ~/.local/bin/gh", "cp /tmp/s ~/.local/bin/gh && chmod +x ~/.local/bin/gh",
                    "ln -s /tmp/s /root/.local/bin/gh", "install -m755 /tmp/s ~/.local/bin/git", "cp /tmp/s /usr/local/sbin/gh",
                    "mv /tmp/s ./git-merge-x", "echo x > /tmp/bin/gh", "tee /tmp/bin/gh-x < /tmp/s", "cp /tmp/gh ~/.local/bin/",
                    "cp /tmp/s ~/.local/bin/GH", "ln -sf /tmp/s ~/bin/git-push2"]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash_simples(cmd))
        for ferramenta in ["Write", "Edit", "NotebookEdit"]:
            with self.subTest(ferramenta=ferramenta):
                self.assertIsNotNone(av.avaliar({"tool_name": ferramenta, "cwd": "/tmp",
                                                 "tool_input": {"file_path": "/root/.local/bin/gh"}}))
        self.assertIsNotNone(av.avaliar({"tool_name": "mcp__fs__write_file", "tool_input": {"path": "/tmp/bin/git"}}))
        for cmd in ["cp a.txt b.txt", "cat gh-notes.md", "git add gh-actions.yml", "git add git-notes.md",
                    "echo x > docs/gh-pages.md", "cp /tmp/a ./github.md", "ls ~/.local/bin/gh", "gh pr view 1", "git status"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash_simples(cmd))
        self.assertIsNone(av.avaliar({"tool_name": "Write", "cwd": "/tmp", "tool_input": {"file_path": "/proj/docs/git-notes.md"}}))

    def test_ld_preload_e_enable_f(self):
        for cmd in ["LD_PRELOAD=/tmp/x.so gh pr view 1", "export LD_PRELOAD=/tmp/x.so", "env LD_LIBRARY_PATH=/tmp gh pr view 1",
                    "LD_AUDIT=/tmp/x.so git status", "DYLD_INSERT_LIBRARIES=/tmp/x.dylib gh pr view 1",
                    "export DYLD_LIBRARY_PATH=/tmp", "echo /tmp/x.so > /etc/ld.so.preload", "tee -a /etc/ld.so.preload < /tmp/l",
                    "enable -f /tmp/x.so gh", "enable -df x"]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash_simples(cmd))
        for cmd in ["enable -n echo", "cat /etc/ld.so.preload", "export LANG=C"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash_simples(cmd))

    def test_hash_e_alias(self):
        for cmd in ["hash -p /tmp/s gh; gh pr view 1", "hash -p /tmp/s git", "hash -rp /tmp/s gh", "hash /tmp/s",
                    "alias gh='/tmp/s'\ngh pr view 1", "alias git=/tmp/s", "alias GH=x", "alias x='gh pr view 1'",
                    "alias g='git status'", "unalias gh", "unalias git"]:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.bash_simples(cmd))
        for cmd in ["hash", "hash -r", "hash ls", "alias ll='ls -l'", "unalias ll", "alias"]:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.bash_simples(cmd))


class TestGerador(unittest.TestCase):
    def test_copia_topicos_e_gerar_junto_do_gancho(self):
        pasta = Path(tempfile.mkdtemp())
        try:
            shutil.copy(ADAPTADOR / "testes" / "config-exemplo.md", pasta / "config.md")
            manifesto = gerar.gerar(pasta, checar_versao=False, saida=lambda *a: None)
            hooks = pasta / ".claude" / "hooks"
            for nome in ["agent-core-bloqueio-principal.py", "agent-core-topicos.py", "agent-core-gerar.py"]:
                self.assertTrue((hooks / nome).is_file(), nome)
                self.assertIn(f".claude/hooks/{nome}", manifesto["arquivos"])
            self.assertEqual(manifesto["podem-mesclar-pr-final"], ["orquestrador"])
            settings = json.loads((pasta / ".claude" / "settings.json").read_text())
            comando = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            self.assertIn("--podem-mesclar-pr-final orquestrador", comando)
            self.assertGreater(gerar.TIMEOUT_GANCHO, bloqueio.PRAZO_LIBERACAO + 10)
            # O gancho copiado carrega o topicos.py copiado, que carrega o gerar.py copiado.
            gancho = carregar("gancho_copiado", hooks / "agent-core-bloqueio-principal.py")
            topicos = gancho.MergeAutomatico("main", None).carregar_topicos()
            self.assertTrue(Path(topicos.__file__).name == "agent-core-topicos.py")
            self.assertTrue(Path(topicos.gerar.__file__).name == "agent-core-gerar.py")
            # A autoproteção cobre os dois módulos.
            av = gancho.Avaliador("main", ["orquestrador"])
            for nome in ["agent-core-topicos.py", "agent-core-gerar.py"]:
                self.assertIsNotNone(av.avaliar({"tool_name": "Write", "cwd": str(pasta),
                                                 "tool_input": {"file_path": str(hooks / nome)}}))
        finally:
            shutil.rmtree(pasta)

    def test_ci_externo_github_actions_recusado(self):
        for valor in ["github-actions", "GitHub-Actions"]:
            with self.subTest(valor=valor):
                with self.assertRaises(gerar.ErroGerador):
                    gerar.ler_config_texto(
                        f"projeto: a\nplataforma: claude-code\nversao-agent-core: v1\nbranch-principal: main\n"
                        f"ci-externo: {valor}\n")


if __name__ == "__main__":
    unittest.main()
