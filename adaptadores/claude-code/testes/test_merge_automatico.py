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
COMANDO = f"gh pr merge 42 --squash --match-head-commit {SHA}"

CONFIG = (
    "projeto: app\nplataforma: claude-code\nversao-agent-core: v6\nbranch-principal: main\n"
    "arquivos-de-risco: package-lock.json\nauto-merge-baixo: sim\nauto-merge-medio: sim\n"
    "risco-alto-caminhos: package-lock.json, src/pagamentos/**\nrisco-baixo-caminhos: docs/\n\n# Particularidades\n"
)
PLANO = "## Plano\nRisco: baixo, só documentação\nBranch da feature: feature/guia\n"


def comentario(n, autor, corpo, criado="2026-12-06T10:00:00Z", atualizado=None):
    return {"issue_url": f"https://api.github.com/{R}/issues/{n}", "user": {"login": autor}, "body": corpo,
            "created_at": criado, "updated_at": atualizado or criado}


def veredito(cabecalho, extra=""):
    return f"{cabecalho}\nCommit: {SHA}\nRisco: baixo\nVeredito: APROVADO\n{extra}"


def api_base():
    """O GitHub de um PR final de baixo risco, com todos os gates verdes."""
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
        f"{R}/issues/7": {"body": PLANO, "created_at": "2026-12-05T10:00:00Z", "labels": [{"name": "agente:revisao"}]},
        f"{R}/issues/comments": [[
            comentario(7, "dono", "Plano aprovado\nRisco: baixo"),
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
        api = ApiFalsa(api_base())
        self.assertIsNone(avaliar(api=api, bases={"42": "feature/guia"}))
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
        texto = CONFIG.replace("auto-merge-baixo: sim\nauto-merge-medio: sim\n", "")

        def mudar(d):
            d[f"{R}/contents/config.md"]["content"] = base64.b64encode(texto.encode()).decode()
        api = com(mudar)
        self.assertIsNotNone(avaliar(api=api))
        self.assertEqual(len(api.chamadas), 1)

    def test_config_da_principal_no_remoto(self):
        api = ApiFalsa(api_base())
        avaliar(api=api)
        self.assertTrue(api.chamadas[0].startswith(f"{R}/contents/config.md?ref=main"), api.chamadas[0])

    def test_qualquer_leitura_que_falha_nega(self):
        for chave in api_base():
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
        for campo, valor in [("state", "closed"), ("merged", True), ("draft", True)]:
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

    def test_aprovacao_do_dono(self):
        casos = {
            "sem aprovação": [],
            "aprovação de outra conta": [comentario(7, "agentes", "Plano aprovado\nRisco: baixo")],
            "aprovação sem Risco:": [comentario(7, "dono", "Plano aprovado")],
            "Risco: aprovado diferente do atual": [comentario(7, "dono", "Plano aprovado\nRisco: médio")],
            "aprovação editada": [comentario(7, "dono", "Plano aprovado\nRisco: baixo",
                                             atualizado="2026-12-06T11:00:00Z")],
        }
        for nome, aprovacao in casos.items():
            with self.subTest(nome=nome):
                def mudar(d):
                    d[f"{R}/issues/comments"][0] = aprovacao + d[f"{R}/issues/comments"][0][1:]
                self.assertIsNotNone(avaliar(api=com(mudar)))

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
        texto = CONFIG.replace("auto-merge-medio: sim\n", "")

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
        texto = CONFIG.replace("risco-baixo", "auto-merge-horario: 13:00-20:00 UTC-3\nrisco-baixo")
        self.nega(lambda d: d[f"{R}/contents/config.md"].__setitem__(
            "content", base64.b64encode(texto.encode()).decode()), 6)

    def test_gate_7_teto(self):
        self.nega(lambda d: d["search/issues"].__setitem__("total_count", 100), 7)
        self.assertIsNotNone(avaliar(api=com(lambda d: d["search/issues"].__setitem__("incomplete_results", True))))

    def test_gate_8_conta_propria(self):
        self.nega(lambda d: d.__setitem__("user", {"login": "Dono"}), 8)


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

    def test_mcp(self):
        av = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda *a: None)
        for nome, entrada in [("update_issue_comment", {}), ("delete_issue_comment", {}),
                              ("issue_comment_write", {"method": "update"})]:
            with self.subTest(nome=nome):
                self.assertIsNotNone(av.avaliar({"tool_name": f"mcp__github__{nome}", "tool_input": entrada}))
        self.assertIsNone(av.avaliar({"tool_name": "mcp__github__add_issue_comment", "tool_input": {}}))


class TestGerador(unittest.TestCase):
    def test_copia_risco_e_gerar_junto_do_gancho(self):
        pasta = Path(tempfile.mkdtemp())
        try:
            shutil.copy(ADAPTADOR / "testes" / "config-exemplo.md", pasta / "config.md")
            manifesto = gerar.gerar(pasta, checar_versao=False, saida=lambda *a: None)
            hooks = pasta / ".claude" / "hooks"
            for nome in ["agent-core-bloqueio-principal.py", "agent-core-risco.py", "agent-core-gerar.py"]:
                self.assertTrue((hooks / nome).is_file(), nome)
                self.assertIn(f".claude/hooks/{nome}", manifesto["arquivos"])
            self.assertEqual(manifesto["podem-mesclar-pr-final"], ["orquestrador"])
            settings = json.loads((pasta / ".claude" / "settings.json").read_text())
            comando = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            self.assertIn("--podem-mesclar-pr-final orquestrador", comando)
            self.assertGreater(gerar.TIMEOUT_GANCHO, bloqueio.PRAZO_LIBERACAO + 10)
            # O gancho copiado carrega o risco.py copiado, que carrega o gerar.py copiado.
            gancho = carregar("gancho_copiado", hooks / "agent-core-bloqueio-principal.py")
            risco = gancho.MergeAutomatico("main", None).carregar_risco()
            self.assertTrue(Path(risco.__file__).name == "agent-core-risco.py")
            self.assertTrue(Path(risco.gerar.__file__).name == "agent-core-gerar.py")
            # A autoproteção cobre os dois módulos.
            av = gancho.Avaliador("main", ["orquestrador"])
            for nome in ["agent-core-risco.py", "agent-core-gerar.py"]:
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
