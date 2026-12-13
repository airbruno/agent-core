"""Testes do despachante: tabela fixa e executor, sem rede, sem chave e sem o SDK."""

import json
import re
import sys
import unittest
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))
import despachante  # noqa: E402
import tabela  # noqa: E402

BOT = "airbruno-agents"
PRINCIPAL = "main"


def pr(numero=7, base="feature/x", sha="abc123", corpo="Closes #3", merged=False, draft=False):
    return {"number": numero, "base": {"ref": base}, "head": {"sha": sha, "ref": "tarefa"}, "body": corpo,
            "merged": merged, "draft": draft, "merge_commit_sha": "m1" if merged else None, "state": "open",
            "title": "t"}


class FakeGitHub:
    def __init__(self, itens=None, comentarios=None):
        self.itens = itens or {}
        self.coments = comentarios or {}
        self.posts, self.deletes = [], []

    def get(self, caminho, **kw):
        if caminho in self.itens:
            return self.itens[caminho]
        raise KeyError(caminho)

    def post(self, caminho, dados):
        self.posts.append((caminho, dados))
        m = re.match(r"^/issues/(\d+)/comments$", caminho)
        if m:
            self.coments.setdefault(int(m.group(1)), []).append({"body": dados["body"], "user": {"login": BOT},
                                                                 "created_at": "x"})
        return {}

    def delete(self, caminho):
        self.deletes.append(caminho)

    def comentarios(self, numero):
        return self.coments.get(numero, [])

    def arquivo(self, caminho, ref):
        return self.itens.get(f"arquivo:{caminho}", "")


class TestClassificar(unittest.TestCase):
    def test_tarefa_pronta(self):
        g = tabela.classificar("issues", {"action": "labeled", "label": {"name": "agente:pronto"},
                                          "issue": {"number": 3, "body": "Issue mãe: #1", "updated_at": "t1"}},
                               PRINCIPAL, BOT)
        self.assertEqual((g["gatilho"], g["numero"], g["candidatos"]), ("tarefa-pronta", 3, ["implementador"]))

    def test_etiqueta_outra_ou_sem_mae_ignorada(self):
        base = {"action": "labeled", "issue": {"number": 3, "body": "Issue mãe: #1"}}
        self.assertIsNone(tabela.classificar("issues", {**base, "label": {"name": "agente:revisao"}}, PRINCIPAL, BOT))
        sem_mae = {"action": "labeled", "label": {"name": "agente:pronto"}, "issue": {"number": 3, "body": "oi"}}
        self.assertIsNone(tabela.classificar("issues", sem_mae, PRINCIPAL, BOT))

    def test_pr_tarefa_aberto_e_rascunho(self):
        g = tabela.classificar("pull_request", {"action": "opened", "pull_request": pr()}, PRINCIPAL, BOT)
        self.assertEqual(g["gatilho"], "pr-tarefa-atualizado")
        self.assertEqual(g["candidatos"], ["juridico", "revisor", "seguranca"])
        self.assertIsNone(tabela.classificar("pull_request", {"action": "opened", "pull_request": pr(draft=True)},
                                             PRINCIPAL, BOT))
        self.assertIsNone(tabela.classificar("pull_request", {"action": "edited", "pull_request": pr()},
                                             PRINCIPAL, BOT))

    def test_pr_final_so_com_merge_automatico(self):
        final = pr(base="main", corpo="Issue mãe: #1")
        ev = {"action": "synchronize", "pull_request": final}
        self.assertIsNone(tabela.classificar("pull_request", ev, PRINCIPAL, BOT, config_principal="projeto: x\n"))
        g = tabela.classificar("pull_request", ev, PRINCIPAL, BOT, config_principal="projeto: x\nauto-merge-baixo: sim\n")
        self.assertEqual(g["gatilho"], "pr-final-atualizado")
        cfg_corpo = "projeto: x\n\nauto-merge-baixo: sim\n"  # fora do cabeçalho não vale
        self.assertIsNone(tabela.classificar("pull_request", ev, PRINCIPAL, BOT, config_principal=cfg_corpo))

    def test_pr_mesclado_bibliotecario_so_com_decisoes(self):
        com = pr(merged=True, corpo="Closes #3\n\n## Decisões e aprendizados\n\n- Usar cache local.\n")
        sem = pr(merged=True, corpo="Closes #3\n\n## Decisões e aprendizados\n\nNada novo a registrar.\n")
        g1 = tabela.classificar("pull_request", {"action": "closed", "pull_request": com}, PRINCIPAL, BOT)
        g2 = tabela.classificar("pull_request", {"action": "closed", "pull_request": sem}, PRINCIPAL, BOT)
        self.assertEqual(g1["candidatos"], ["orquestrador", "bibliotecario-de-registro"])
        self.assertEqual(g2["candidatos"], ["orquestrador"])
        fechado = pr(merged=False)
        self.assertIsNone(tabela.classificar("pull_request", {"action": "closed", "pull_request": fechado},
                                             PRINCIPAL, BOT))

    def test_veredito_so_da_conta_dos_agentes_e_com_cabecalho(self):
        def ev(login, corpo):
            return {"action": "created", "issue": {"number": 7, "pull_request": {}},
                    "comment": {"id": 9, "user": {"login": login}, "body": corpo}}
        p = pr()
        self.assertEqual(tabela.classificar("issue_comment", ev(BOT, "Rodada 1 de 3\nAPROVADO"), PRINCIPAL, BOT,
                                            pr=p)["gatilho"], "veredito-em-pr-tarefa")
        self.assertEqual(tabela.classificar("issue_comment", ev("AirBruno-Agents", "Jurídico — Rodada 2 de 3"),
                                            PRINCIPAL, BOT, pr=p)["gatilho"], "veredito-em-pr-tarefa")
        self.assertIsNone(tabela.classificar("issue_comment", ev("estranho", "Rodada 1 de 3"), PRINCIPAL, BOT, pr=p))
        self.assertIsNone(tabela.classificar("issue_comment", ev(BOT, "Execução: revisor"), PRINCIPAL, BOT, pr=p))
        self.assertIsNone(tabela.classificar("issue_comment", ev(BOT, "Rodada 4 de 3"), PRINCIPAL, BOT, pr=p))
        g = tabela.classificar("issue_comment", ev(BOT, "Revisão do PR final\nCommit: abc"), PRINCIPAL, BOT,
                               pr=pr(base="main"))
        self.assertEqual(g["gatilho"], "veredito-em-pr-final")
        self.assertEqual(g["candidatos"], ["juridico", "orquestrador"])

    def test_ci_falhou_no_pr_final(self):
        final = pr(base="main", corpo="Issue mãe: #1", sha="s1")
        ev = {"action": "completed", "check_suite": {"conclusion": "failure", "head_sha": "s1"}}
        self.assertEqual(tabela.classificar("check_suite", ev, PRINCIPAL, BOT, pr=final)["gatilho"],
                         "ci-falhou-pr-final")
        antigo = {"action": "completed", "check_suite": {"conclusion": "failure", "head_sha": "velho"}}
        self.assertIsNone(tabela.classificar("check_suite", antigo, PRINCIPAL, BOT, pr=final))
        ok = {"action": "completed", "check_suite": {"conclusion": "success", "head_sha": "s1"}}
        self.assertIsNone(tabela.classificar("check_suite", ok, PRINCIPAL, BOT, pr=final))

    def test_eventos_desconhecidos(self):
        self.assertIsNone(tabela.classificar("push", {}, PRINCIPAL, BOT))


class TestConferir(unittest.TestCase):
    def setUp(self):
        self.g = tabela.classificar("pull_request", {"action": "opened", "pull_request": pr()}, PRINCIPAL, BOT)

    def test_aceita_candidato_no_alvo(self):
        self.assertEqual(tabela.conferir_acionamento({"agente": "revisor", "numero": 7, "regra": "sem jurídico"},
                                                     self.g), (True, ""))

    def test_recusa(self):
        casos = [{"agente": "implementador", "numero": 7, "regra": "x"},
                 {"agente": "revisor", "numero": 8, "regra": "x"},
                 {"agente": "revisor", "numero": 7, "regra": " "},
                 {"agente": "dono", "numero": 7, "regra": "x"},
                 "revisor"]
        for c in casos:
            self.assertFalse(tabela.conferir_acionamento(c, self.g)[0], c)

    def test_toda_tarefa_existe_e_cita_o_alvo(self):
        for (gat, agente) in tabela.TAREFAS:
            g = {"gatilho": gat, "numero": 42}
            self.assertIn("#42", tabela.tarefa(agente, g))
            self.assertIn(agente, tabela.AGENTES_ACIONAVEIS)

    def test_chave_muda_com_o_estado(self):
        outro = dict(self.g, ref="outro-sha")
        self.assertNotEqual(tabela.chave("revisor", self.g), tabela.chave("revisor", outro))
        self.assertNotEqual(tabela.chave("revisor", self.g), tabela.chave("seguranca", self.g))
        self.assertEqual(tabela.chave("revisor", self.g), tabela.chave("revisor", dict(self.g)))

    def test_linha_execucao_legivel_pelo_painel(self):
        linha = tabela.linha_execucao("revisor", self.g, "abc")
        self.assertTrue(linha.startswith("Execução: revisor ("))
        self.assertTrue(tabela.ja_acionado("abc", ["x", linha]))
        self.assertFalse(tabela.ja_acionado("abd", [linha]))


class TestExecutor(unittest.TestCase):
    def contexto(self):
        return {"repo": "dono/app", "principal": "main", "mae": 1, "workflow": "agent-core-agente.yml"}

    def test_acionar_dispara_registra_e_nao_repete(self):
        gh = FakeGitHub()
        g = tabela.classificar("pull_request", {"action": "opened", "pull_request": pr()}, PRINCIPAL, BOT)
        texto, erro = despachante.acionar(gh, {"agente": "revisor", "numero": 7, "regra": "sem jurídico"}, g,
                                          self.contexto())
        self.assertFalse(erro, texto)
        despacho = [d for c, d in gh.posts if c.endswith("/dispatches")]
        self.assertEqual(len(despacho), 1)
        self.assertEqual(despacho[0]["ref"], "main")
        self.assertEqual(despacho[0]["inputs"]["agente"], "revisor")
        self.assertEqual(despacho[0]["inputs"]["numero"], "7")
        self.assertTrue(gh.coments[1][0]["body"].startswith("Execução: revisor (#7, despachante, chave "))
        texto2, erro2 = despachante.acionar(gh, {"agente": "revisor", "numero": 7, "regra": "de novo"}, g,
                                            self.contexto())
        self.assertFalse(erro2)
        self.assertIn("já foi acionado", texto2)
        self.assertEqual(len([1 for c, _ in gh.posts if c.endswith("/dispatches")]), 1)

    def test_acionar_recusado_nao_toca_no_github(self):
        gh = FakeGitHub()
        g = tabela.classificar("pull_request", {"action": "opened", "pull_request": pr()}, PRINCIPAL, BOT)
        texto, erro = despachante.acionar(gh, {"agente": "orquestrador", "numero": 7, "regra": "x"}, g,
                                          self.contexto())
        self.assertTrue(erro)
        self.assertEqual(gh.posts, [])

    def test_implementador_troca_a_etiqueta(self):
        gh = FakeGitHub()
        g = tabela.classificar("issues", {"action": "labeled", "label": {"name": "agente:pronto"},
                                          "issue": {"number": 3, "body": "Issue mãe: #1", "updated_at": "t"}},
                               PRINCIPAL, BOT)
        despachante.acionar(gh, {"agente": "implementador", "numero": 3, "regra": "pronta"}, g, self.contexto())
        self.assertIn(("/issues/3/labels", {"labels": ["agente:em-andamento"]}), gh.posts)
        self.assertEqual(gh.deletes, ["/issues/3/labels/agente%3Apronto"])

    def test_preparar_acha_a_mae_pela_sub_issue(self):
        gh = FakeGitHub({"/pulls/7": pr(), "/issues/3": {"body": "Issue mãe: #1"}})
        g, mae = despachante.preparar(gh, "pull_request", {"action": "opened", "pull_request": pr()}, "main", BOT)
        self.assertEqual((g["gatilho"], mae), ("pr-tarefa-atualizado", 1))

    def test_preparar_sem_mae_nao_despacha(self):
        gh = FakeGitHub({"/pulls/7": pr(corpo="sem nada"), "/issues/3": {"body": ""}})
        g, motivo = despachante.preparar(gh, "pull_request",
                                         {"action": "opened", "pull_request": pr(corpo="sem nada")}, "main", BOT)
        self.assertIsNone(g)
        self.assertIn("issue mãe", motivo)

    def test_ler_github_valida_entrada(self):
        gh = FakeGitHub({"/issues/3": {"title": "t", "state": "open", "labels": [{"name": "agente:pronto"}],
                                       "body": "Issue mãe: #1"}})
        saida = json.loads(despachante.ler_github(gh, {"tipo": "issue", "numero": 3}))
        self.assertEqual(saida["etiquetas"], ["agente:pronto"])
        for ruim in ({"tipo": "issue", "numero": "3"}, {"tipo": "repo", "numero": 3}, {"tipo": "pr", "numero": 0}):
            with self.assertRaises(ValueError):
                despachante.ler_github(gh, ruim)


class TestGitHubCru(unittest.TestCase):
    """O config.md vem cru (vnd.github.raw+json): é texto, não JSON (falha real no PR final do yield-maker)."""

    def responder(self, corpo):
        class Resposta:
            def __enter__(self_):
                return self_

            def __exit__(self_, *a):
                return False

            def read(self_):
                return corpo.encode("utf-8")
        return lambda req, timeout=None: Resposta()

    def test_arquivo_cru_volta_como_texto(self):
        original = despachante.urllib.request.urlopen
        despachante.urllib.request.urlopen = self.responder("projeto: x\nauto-merge-baixo: sim\n")
        try:
            texto = despachante.GitHub("dono/app", "t").arquivo("config.md", "main")
        finally:
            despachante.urllib.request.urlopen = original
        self.assertEqual(texto, "projeto: x\nauto-merge-baixo: sim\n")

    def test_resposta_da_api_volta_como_json(self):
        original = despachante.urllib.request.urlopen
        despachante.urllib.request.urlopen = self.responder('{"number": 7}')
        try:
            dados = despachante.GitHub("dono/app", "t").get("/pulls/7")
        finally:
            despachante.urllib.request.urlopen = original
        self.assertEqual(dados, {"number": 7})


class TestArquivosDoAgente(unittest.TestCase):
    def test_enum_do_agente_bate_com_a_tabela(self):
        texto = (PASTA / "agents" / "despachante.md").read_text(encoding="utf-8")
        enum = re.search(r"enum: \[(orquestrador[^\]]*)\]", texto).group(1)
        self.assertEqual([a.strip() for a in enum.split(",")], tabela.AGENTES_ACIONAVEIS)
        wf = (PASTA / "workflows" / "agent-core-agente.yml").read_text(encoding="utf-8")
        opcoes = re.search(r"options: \[([^\]]*)\]", wf).group(1)
        self.assertEqual([a.strip() for a in opcoes.split(",")], tabela.AGENTES_ACIONAVEIS)

    def test_prompt_cobre_todos_os_gatilhos(self):
        texto = (PASTA / "agents" / "despachante.md").read_text(encoding="utf-8")
        for gat in tabela.CANDIDATOS:
            self.assertIn(f"**{gat}**", texto)

    def test_teto_padrao_vinte_centavos(self):
        fonte = (PASTA / "despachante.py").read_text(encoding="utf-8")
        self.assertIn('os.environ.get("AGENT_CORE_TETO_CENTAVOS", "20")', fonte)


if __name__ == "__main__":
    unittest.main()
