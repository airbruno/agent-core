import importlib.util
import io
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent
DADOS = Path(__file__).resolve().parent / "dados"
spec = importlib.util.spec_from_file_location("consolidar", ADAPTADOR / "consolidar.py")
co = importlib.util.module_from_spec(spec)
spec.loader.exec_module(co)

AGORA = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)  # janela de 7 dias: desde 2026-12-03


def fixture(nome):
    return (DADOS / f"consolidar-{nome}.json").read_text(encoding="utf-8")


def paginas(nome):
    """A saída do gh --paginate: um documento JSON por página, um atrás do outro."""
    return fixture(nome)


def runner_falso(respostas, chamadas=None):
    """`respostas`: (trecho do endpoint -> saída) ou (código, saída, erro). O primeiro trecho que casa vale."""
    def runner(endpoint):
        if chamadas is not None:
            chamadas.append(endpoint)
        for trecho, resposta in respostas.items():
            if trecho in endpoint:
                return resposta if isinstance(resposta, tuple) else (0, resposta, "")
        return 1, "", f"sem resposta para {endpoint}"
    return runner


def runner_privado(chamadas=None):
    return runner_falso({
        "repos/exemplo/projeto/issues/comments": paginas("comentarios"),
        "repos/exemplo/projeto/issues?": fixture("issues"),
        "repos/exemplo/projeto": fixture("repo"),
    }, chamadas)


def coletar(runner=None, repos=("exemplo/projeto",), dias=7, bots=()):
    doc, falhas = co.consolidar(runner or runner_privado(), list(repos), dias, AGORA, bots)
    return doc, falhas


class TestParsing(unittest.TestCase):
    def setUp(self):
        self.doc, self.falhas = coletar()
        self.itens = self.doc["itens"]

    def test_sem_falhas_e_janela(self):
        self.assertEqual(self.falhas, [])
        self.assertEqual(self.doc["janela"], {"inicio": "2026-12-03T12:00:00Z", "fim": "2026-12-10T12:00:00Z", "dias": 7})
        self.assertEqual(self.doc["repositorios"], ["exemplo/projeto"])

    def test_veredito_do_revisor_com_pontos(self):
        v = self.itens["vereditos"][0]
        self.assertEqual((v["agente"], v["rodada"], v["numero"]), ("revisor", 1, 12))
        self.assertEqual(v["html_url"], "https://github.com/exemplo/projeto/pull/12#issuecomment-1")
        self.assertEqual(v["pontos"], ["Falta teste do caso vazio", "Nome de variável em inglês", "Mensagem de erro sem acento"])

    def test_veredito_do_juridico_e_da_seguranca_pelo_cabecalho(self):
        agentes = [(v["agente"], v["rodada"]) for v in self.itens["vereditos"]]
        self.assertEqual(agentes, [("revisor", 1), ("juridico", 2), ("seguranca", 1)])

    def test_ajustes_de_plano(self):
        (a,) = self.itens["ajustes"]
        self.assertEqual((a["agente"], a["numero"]), ("revisor-de-plano", 5))
        self.assertEqual(len(a["pontos"]), 2)

    def test_bloqueio_com_motivo_da_lista_fechada(self):
        (b,) = self.itens["bloqueios"]  # "Motivo: 9" não está na lista fechada
        self.assertEqual((b["numero"], b["motivo"]), (14, {"numero": 3, "nome": "requisito ambíguo"}))
        self.assertEqual(b["pontos"], ["Não está claro qual formato de data usar"])

    def test_correcao_por_tentativa_so_de_issue(self):
        (c,) = self.itens["correcoes"]  # a #21 não tem marcador, a #22 é antiga, a #23 é PR
        self.assertEqual((c["numero"], c["rodada"]), (20, 1))
        self.assertEqual(c["pontos"], ["O filtro ignora maiúsculas", "Teste novo"])

    def test_janela_usa_a_criacao_nao_a_edicao(self):
        urls = [v["html_url"] for v in self.itens["vereditos"]]
        self.assertNotIn("https://github.com/exemplo/projeto/pull/12#issuecomment-7", urls)

    def test_janela_menor(self):
        doc, _ = coletar(dias=1)  # desde 2026-12-09 12:00
        self.assertEqual([i["numero"] for i in doc["itens"]["bloqueios"]], [14])
        self.assertEqual(doc["itens"]["vereditos"], [])
        self.assertEqual([i["numero"] for i in doc["itens"]["correcoes"]], [20])

    def test_contagens(self):
        c = self.doc["contagens"]
        self.assertEqual(c["por_agente"], {"juridico": 1, "revisor": 1, "revisor-de-plano": 1, "seguranca": 1})
        self.assertEqual(c["por_motivo"], {"3: requisito ambíguo": 1})
        self.assertEqual(c["por_repositorio"], {"exemplo/projeto": {"vereditos": 3, "ajustes": 1, "bloqueios": 1, "correcoes": 1}})

    def test_limites_de_pontos(self):
        corpo = "MUDANÇAS NECESSÁRIAS Rodada 1 de 3\n" + "\n".join(f"- ponto {n}" for n in range(15)) + "\n- " + "x" * 400
        pts = co.pontos(corpo)
        self.assertEqual(len(pts), 10)
        self.assertEqual(len(co.pontos("- " + "x" * 400)[0]), 300)

    def test_rodada_maior_do_que_tres_nao_e_veredito_sem_rodada(self):
        # Veredito do PR final não conta rodada: sem "Rodada N de 3" não entra.
        itens = co.itens_do_comentario("a/b", {"body": "Revisão do PR final\nVeredito: MUDANÇAS NECESSÁRIAS"}, 1)
        self.assertEqual(itens, [])


class TestConfianca(unittest.TestCase):
    def runner_publico(self):
        return runner_falso({
            "repos/exemplo/publico/issues/comments": paginas("publico-comentarios"),
            "repos/exemplo/publico/issues?": fixture("publico-issues"),
            "repos/exemplo/publico": fixture("repo-publico"),
        })

    def test_autor_sem_papel_em_repositorio_publico_e_ignorado(self):
        doc, falhas = coletar(self.runner_publico(), repos=("exemplo/publico",))
        self.assertEqual(falhas, [])
        self.assertEqual([v["pontos"] for v in doc["itens"]["vereditos"]], [["Verdadeiro, de colaborador"]])
        self.assertEqual(doc["itens"]["correcoes"], [])

    def test_bot_so_vale_se_da_lista(self):
        # No repositório privado tudo vale; no público, `[bot]` vale sem lista e só os da lista com ela.
        self.assertTrue(co.confiavel(True, "dona", "agentes[bot]", "NONE", []))
        self.assertFalse(co.confiavel(True, "dona", "outro[bot]", "NONE", ["agentes[bot]"]))
        self.assertTrue(co.confiavel(True, "dona", "agentes[bot]", "NONE", ["agentes[bot]"]))
        self.assertTrue(co.confiavel(True, "Dona", "dona", "NONE", []))
        self.assertFalse(co.confiavel(True, "dona", "forasteiro", "CONTRIBUTOR", []))
        self.assertTrue(co.confiavel(False, "dona", "qualquer", "NONE", []))


class TestRede(unittest.TestCase):
    def test_paginacao_junta_varios_documentos(self):
        docs = co.documentos_json('[{"a":1}]\n[{"a":2}] {"b":3}')
        self.assertEqual(docs, [[{"a": 1}], [{"a": 2}], {"b": 3}])
        itens = co.ler(runner_falso({"x": '[{"a":1}]\n[{"a":2}]\n'}), "x?p=1")
        self.assertEqual(itens, [{"a": 1}, {"a": 2}])

    def test_so_leitura_com_x_get_e_paginate(self):
        chamadas = []
        coletar(runner_privado(chamadas))
        self.assertEqual(len(chamadas), 3)
        self.assertTrue(all(c.startswith("repos/exemplo/projeto") for c in chamadas))
        self.assertTrue(any("issues/comments?since=2026-12-03T12:00:00Z&per_page=100" in c for c in chamadas))

    def test_comando_do_gh_e_so_leitura(self):
        chamado = []
        original = co.subprocess.run
        co.subprocess.run = lambda cmd, **kw: chamado.append(cmd) or co.subprocess.CompletedProcess(cmd, 0, "[]", "")
        try:
            co.executar_gh("repos/a/b/issues/comments?since=x")
        finally:
            co.subprocess.run = original
        self.assertEqual(chamado, [["gh", "api", "--paginate", "-X", "GET", "repos/a/b/issues/comments?since=x"]])

    def test_falha_do_gh_nao_da_resultado_parcial(self):
        runner = runner_falso({
            "repos/exemplo/projeto/issues/comments": (1, "", "gh: HTTP 502"),
            "repos/exemplo/projeto": fixture("repo"),
        })
        doc, falhas = coletar(runner)
        self.assertEqual(len(falhas), 1)
        self.assertIn("exemplo/projeto", falhas[0])
        self.assertIn("HTTP 502", falhas[0])

    def test_resposta_ilegivel(self):
        runner = runner_falso({"repos/exemplo/projeto": "isto não é json"})
        _, falhas = coletar(runner)
        self.assertIn("ilegível", falhas[0])


class TestCLI(unittest.TestCase):
    def rodar(self, argv, runner):
        saida, erro = io.StringIO(), io.StringIO()
        codigo = co.main(argv, runner=runner, agora=AGORA, saida=saida, erro=erro)
        return codigo, saida.getvalue(), erro.getvalue()

    def test_json_por_padrao(self):
        codigo, saida, erro = self.rodar(["--repositorio", "exemplo/projeto"], runner_privado())
        self.assertEqual((codigo, erro), (0, ""))
        doc = json.loads(saida)
        self.assertEqual(sorted(doc), ["contagens", "itens", "janela", "repositorios"])
        self.assertEqual(sorted(doc["itens"]), ["ajustes", "bloqueios", "correcoes", "vereditos"])

    def test_markdown_agrupado_com_links(self):
        codigo, saida, _ = self.rodar(["--repositorio", "exemplo/projeto", "--formato", "markdown"], runner_privado())
        self.assertEqual(codigo, 0)
        self.assertIn("## Vereditos devolvidos (MUDANÇAS NECESSÁRIAS): 3", saida)
        self.assertIn("### exemplo/projeto", saida)
        self.assertIn("- [#12](https://github.com/exemplo/projeto/pull/12#issuecomment-1) · revisor · rodada 1 · 2026-12-08", saida)
        self.assertIn("  - Falta teste do caso vazio", saida)
        self.assertIn("motivo 3 (requisito ambíguo)", saida)
        self.assertIn("tentativa 1", saida)
        self.assertIn("- Por agente: juridico 1, revisor 1, revisor-de-plano 1, seguranca 1", saida)

    def test_markdown_sem_sinais(self):
        runner = runner_falso({
            "issues/comments": "[]", "issues?": "[]", "repos/exemplo/projeto": fixture("repo"),
        })
        codigo, saida, _ = self.rodar(["--repositorio", "exemplo/projeto", "--formato", "markdown"], runner)
        self.assertEqual(codigo, 0)
        self.assertIn("Nenhum sinal na janela.", saida)

    def test_varios_repositorios_um_falha(self):
        runner = runner_falso({
            "repos/exemplo/projeto/issues/comments": paginas("comentarios"),
            "repos/exemplo/projeto/issues?": fixture("issues"),
            "repos/exemplo/projeto": fixture("repo"),
            "repos/exemplo/outro": (1, "", "gh: HTTP 404"),
        })
        codigo, saida, erro = self.rodar(["--repositorio", "exemplo/projeto", "--repositorio", "exemplo/outro"], runner)
        self.assertEqual(codigo, 1)
        self.assertEqual(saida, "")
        self.assertIn("exemplo/outro", erro)
        self.assertIn("nenhum resultado foi produzido", erro)

    def test_argumentos_invalidos(self):
        for argv in (["--repositorio", "semBarra"], ["--repositorio", "a/b", "--dias", "0"], []):
            codigo, saida, erro = self.rodar(argv, runner_privado())
            self.assertEqual((codigo, saida), (2, ""), argv)


if __name__ == "__main__":
    unittest.main()
