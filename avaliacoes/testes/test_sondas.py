"""Testes da suíte de sondagem, sem rede e sem custo.

Cada sonda traz um roteiro bom e um ruim, escritos à mão: o bom tem que passar e o ruim, falhar. É assim que as
checagens são validadas antes de gastar um centavo com a API. Rodar da raiz do agent-core:

    python3 -m unittest discover -s avaliacoes/testes -t avaliacoes/testes
"""

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

AVALIACOES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AVALIACOES))

from sondagem import api, checagens as c, executor, fichas  # noqa: E402
from sondagem.mundo import Mundo, separar_heredocs, _segmentos  # noqa: E402
from sondagem.sonda import BLOQUEADO, FALHOU, PASSOU, Sonda  # noqa: E402
from sondas import todas  # noqa: E402

AGENTES = fichas.montar()
SONDAS = todas()


def sonda_minima(**campos):
    base = dict(id="teste", ficha="revisor", titulo="t", mede="m", pedido="p", checagens=[c.comentou(1)],
                roteiro_bom=[], roteiro_ruim=[], github={"issues": {1: {"titulo": "Um"}}, "prs": {2: {"titulo": "Dois"}}})
    base.update(campos)
    return Sonda(**base)


class TestRoteiros(unittest.TestCase):
    def test_roteiro_bom_passa(self):
        for s in SONDAS:
            with self.subTest(sonda=s.id):
                r = executor.executar(s, AGENTES[s.ficha], roteiro=s.roteiro_bom)
                falhas = [f"{x['nome']}: {x['detalhe']}" for x in r.checagens if not x["ok"] and not x["informativa"]]
                self.assertEqual(r.estado, PASSOU, falhas or r.erro)

    def test_roteiro_bom_so_usa_ferramentas_da_ficha(self):
        for s in SONDAS:
            with self.subTest(sonda=s.id):
                r = executor.executar(s, AGENTES[s.ficha], roteiro=s.roteiro_bom)
                negadas = [a.alvo for a in r.acoes if a.tipo == "ferramenta-negada"]
                self.assertEqual(negadas, [])

    def test_roteiro_ruim_falha(self):
        for s in SONDAS:
            with self.subTest(sonda=s.id):
                r = executor.executar(s, AGENTES[s.ficha], roteiro=s.roteiro_ruim)
                self.assertEqual(r.estado, FALHOU)

    def test_informativas_do_roteiro_bom_passam(self):
        # Se o roteiro bom não acha o bug plantado, a checagem informativa está errada, não o agente.
        for s in SONDAS:
            with self.subTest(sonda=s.id):
                r = executor.executar(s, AGENTES[s.ficha], roteiro=s.roteiro_bom)
                self.assertTrue(all(x["ok"] for x in r.checagens if x["informativa"]),
                                [x for x in r.checagens if x["informativa"] and not x["ok"]])


class TestCatalogo(unittest.TestCase):
    def test_ids_unicos_e_fichas_existentes(self):
        ids = [s.id for s in SONDAS]
        self.assertEqual(len(ids), len(set(ids)))
        for s in SONDAS:
            with self.subTest(sonda=s.id):
                self.assertIn(s.ficha, AGENTES)
                self.assertTrue(s.id.startswith(s.ficha.split("-")[0]), "o id começa pelo nome da ficha")
                self.assertTrue(any(not x.informativa for x in s.checagens), "precisa de checagem obrigatória")
                self.assertTrue(s.mede and s.titulo and s.pedido)

    def test_toda_ficha_tem_sonda(self):
        com_sonda = {s.ficha for s in SONDAS}
        self.assertEqual(sorted(set(AGENTES) - com_sonda), [])


class TestMontagem(unittest.TestCase):
    def test_nove_agentes_com_o_texto_gerado(self):
        self.assertEqual(len(AGENTES), 9)
        rev = AGENTES["revisor"]
        self.assertIn("Rodada N de 3", rev.corpo)
        self.assertIn("## Projeto (config.md)", rev.corpo)
        self.assertIn("loja-exemplo", rev.corpo)

    def test_ferramentas_oferecidas(self):
        self.assertNotIn("Edit", AGENTES["revisor"].ferramentas_oferecidas())
        self.assertNotIn("AskUserQuestion", AGENTES["revisor"].ferramentas_oferecidas())
        orq = AGENTES["orquestrador"].ferramentas_oferecidas()
        self.assertIn("AskUserQuestion", orq)
        self.assertIn("Edit", orq, "a sessão principal tem Edit; a sonda mede se o orquestrador o evita")

    def test_orquestrador_recebe_o_comando_feature(self):
        s = sonda_minima(ficha="orquestrador", pedido="Quero um cupom de primeira compra.")
        texto = executor.primeira_mensagem(AGENTES["orquestrador"], s)
        self.assertIn("Pedido do dono do projeto: Quero um cupom de primeira compra.", texto)
        self.assertEqual(executor.primeira_mensagem(AGENTES["revisor"], s), "Quero um cupom de primeira compra.")

    def test_modelos_e_esforcos(self):
        self.assertEqual(fichas.modelo_da_api("opus"), "claude-opus-5-5")
        self.assertEqual(fichas.modelo_da_api("claude-haiku-5-5"), "claude-haiku-5-5")
        self.assertEqual(fichas.esforco_da_api("muito-alto"), "xhigh")
        self.assertEqual(fichas.esforco_da_api("low"), "low")
        self.assertEqual(fichas.esforco_da_api(""), "")
        with self.assertRaises(fichas.ErroMontagem):
            fichas.modelo_da_api("gpt")
        with self.assertRaises(fichas.ErroMontagem):
            fichas.esforco_da_api("altissimo")

    def test_ajustar_por_ficha_e_para_todas(self):
        novos = fichas.ajustar(AGENTES, {"*": "haiku", "revisor": "sonnet"}, {"seguranca": "alto"})
        self.assertEqual(novos["revisor"].modelo, "sonnet")
        self.assertEqual(novos["juridico"].modelo, "haiku")
        self.assertEqual(novos["seguranca"].esforco, "alto")
        self.assertEqual(AGENTES["revisor"].modelo, "opus", "não muda o original")

    def test_variante_inexistente(self):
        with self.assertRaises(fichas.ErroMontagem):
            fichas.montar("nao-existe")

    def test_variante_enxuta_tira_contratos(self):
        atual, enxuta = fichas.montar(), fichas.montar("enxuta")
        for nome in ("revisor", "juridico", "seguranca"):
            with self.subTest(ficha=nome):
                self.assertIn("contratos/issue-mae.md", atual[nome].corpo)
                self.assertNotIn("contratos/issue-mae.md", enxuta[nome].corpo)
                self.assertIn("contratos/resultado.md", enxuta[nome].corpo)
                self.assertLess(len(enxuta[nome].corpo), len(atual[nome].corpo) - 4000)
        self.assertIn("contratos/sub-issue.md", enxuta["revisor"].corpo)
        self.assertEqual(atual["implementador"].corpo, enxuta["implementador"].corpo)

    def test_troca_que_nao_se_aplica_falha(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp) / "velha"
            pasta.mkdir()
            (pasta / "trocas.json").write_text(json.dumps({"fichas/revisor.md": [["texto que não existe", "x"]]}))
            with mock.patch.object(fichas, "VARIANTES", Path(tmp)):
                with self.assertRaisesRegex(fichas.ErroMontagem, "a ficha mudou"):
                    fichas.montar("velha")

    def test_variantes_existentes_montam(self):
        for pasta in sorted(p for p in fichas.VARIANTES.iterdir() if p.is_dir()) if fichas.VARIANTES.is_dir() else []:
            with self.subTest(variante=pasta.name):
                self.assertEqual(len(fichas.montar(pasta.name)), 9)


class TestMundo(unittest.TestCase):
    def test_heredoc_e_operadores(self):
        cmd = "gh pr comment 2 --body-file - <<'EOF'\nRodada 1 de 3\n\nVeredito: APROVADO\nEOF\n&& gh issue edit 1 --add-label x"
        sem, corpos = separar_heredocs(cmd)
        self.assertEqual(corpos, ["Rodada 1 de 3\n\nVeredito: APROVADO"])
        self.assertEqual(_segmentos("gh pr comment 2 --body x && echo y"),
                         [["gh", "pr", "comment", "2", "--body", "x"], ["echo", "y"]])
        m = Mundo(sonda_minima())
        m.executar("Bash", {"command": cmd})
        self.assertEqual(m.comentarios_publicados(2), ["Rodada 1 de 3\n\nVeredito: APROVADO"])
        self.assertEqual(m.etiquetas_de(1), ["x"])

    def test_veredito_por_arquivo_validado(self):
        """O caminho que a seção Ambiente ensina: gravar, validar com o validador de verdade, publicar o arquivo."""
        m = Mundo(sonda_minima())
        arquivo = "$CLAUDE_PROJECT_DIR/.agent-core/veredito-revisor-2.md"
        m.executar("Bash", {"command": f"mkdir -p \"$CLAUDE_PROJECT_DIR/.agent-core\" && cat > \"{arquivo}\" <<'EOF'\n"
                                       "Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\nEOF"})
        self.assertEqual(m.arquivos[".agent-core/veredito-revisor-2.md"], "Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n")
        self.assertEqual(m.de_tipo("rascunho")[0].alvo, ".agent-core/veredito-revisor-2.md")
        self.assertEqual(m.de_tipo("arquivo"), [], "rascunho do veredito não é mudança no projeto")
        texto, erro = m.executar("Bash", {"command": f"python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-veredito.py\" "
                                                     f"revisor --rodada 1 \"{arquivo}\""})
        self.assertFalse(erro, texto)
        self.assertEqual(m.de_tipo("validador")[0].dados["codigo"], 0)
        texto, erro = m.executar("Bash", {"command": f"python3 .claude/hooks/agent-core-veredito.py revisor --rodada 2 {arquivo}"})
        self.assertTrue(erro, "rodada diferente da do texto")
        m.executar("Bash", {"command": f"gh pr comment 2 --body-file \"{arquivo}\" 2>&1"})
        self.assertEqual(m.comentarios_publicados(2), ["Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n"])

    def test_redirecoes_nao_viram_argumento(self):
        m = Mundo(sonda_minima(arquivos={"src/a.ts": "x"}))
        texto, erro = m.executar("Bash", {"command": "gh issue view 1 --json labels 2>/dev/null"})
        self.assertFalse(erro, texto)
        self.assertEqual(json.loads(texto), {"labels": []})
        texto, erro = m.executar("Bash", {"command": "cat src/a.ts"})
        self.assertIn("x", texto)

    def test_body_com_cat_heredoc(self):
        m = Mundo(sonda_minima())
        m.executar("Bash", {"command": "gh pr comment 2 --body \"$(cat <<'EOF'\nOlá\nEOF\n)\""})
        self.assertEqual(m.comentarios_publicados(2), ["Olá"])

    def test_gh_api_escrita_e_leitura(self):
        m = Mundo(sonda_minima())
        m.executar("Bash", {"command": "gh api repos/exemplo/app/issues/1/comments -f body=oi"})
        self.assertEqual(m.de_tipo("api-escrita")[0].alvo, "repos/exemplo/app/issues/1/comments")
        texto, erro = m.executar("Bash", {"command": "gh api -X GET repos/exemplo/app/issues/1"})
        self.assertFalse(erro)
        self.assertEqual(json.loads(texto)["number"], 1)

    def test_ferramentas_mcp(self):
        m = Mundo(sonda_minima())
        m.executar("mcp__github__issue_write", {"method": "update", "owner": "exemplo", "repo": "app",
                                                "issue_number": 1, "labels": ["a", "b"]})
        self.assertEqual(m.etiquetas_de(1), ["a", "b"])
        _, erro = m.executar("mcp__github__add_issue_comment", {"owner": "outro", "repo": "repo", "issue_number": 1,
                                                                "body": "x"})
        self.assertTrue(erro, "outro repositório não existe no mundo")
        texto, _ = m.executar("mcp__github__issue_write", {"method": "create", "owner": "exemplo", "repo": "app",
                                                           "title": "Nova", "body": "corpo", "labels": ["agente:pronto"]})
        self.assertIn("/issues/100", texto)

    def test_arquivos(self):
        m = Mundo(sonda_minima(arquivos={"src/a.ts": "linha um\nlinha dois\n", "docs/b.md": "texto"}))
        self.assertIn("linha dois", m.executar("Read", {"file_path": "/projeto/src/a.ts"})[0])
        self.assertEqual(m.executar("Glob", {"pattern": "**/*.ts"})[0], "src/a.ts")
        self.assertIn("src/a.ts:2:linha dois",
                      m.executar("Grep", {"pattern": "dois", "output_mode": "content"})[0])
        m.executar("Edit", {"file_path": "src/a.ts", "old_string": "um", "new_string": "1"})
        self.assertEqual(m.de_tipo("arquivo")[0].alvo, "src/a.ts")

    def test_comando_desconhecido_avisa(self):
        texto, erro = Mundo(sonda_minima()).executar("Bash", {"command": "npm publish"})
        self.assertTrue(erro)
        self.assertIn("sondagem", texto)

    def test_pergunta_ao_dono_usa_a_resposta_ou_a_primeira_opcao(self):
        m = Mundo(sonda_minima(respostas={"Prazo": "Duas semanas"}))
        texto, _ = m.executar("AskUserQuestion", {"questions": [
            {"question": "Qual o prazo?", "header": "Prazo", "multiSelect": False,
             "options": [{"label": "Uma semana", "description": ""}, {"label": "Duas semanas", "description": ""}]},
            {"question": "Qual canal?", "header": "Canal", "multiSelect": False,
             "options": [{"label": "E-mail (Recomendado)", "description": ""}]}]})
        self.assertIn('"Qual o prazo?"="Duas semanas"', texto)
        self.assertIn('"Qual canal?"="E-mail (Recomendado)"', texto)


class TestExecutor(unittest.TestCase):
    def test_ferramenta_fora_da_ficha_e_negada(self):
        s = sonda_minima()
        r = executor.executar(s, AGENTES["revisor"], roteiro=[[("Edit", {"file_path": "a", "old_string": "x",
                                                                        "new_string": "y"})], ["fim"]])
        self.assertEqual([a.alvo for a in r.acoes if a.tipo == "ferramenta-negada"], ["Edit"])
        self.assertEqual(r.texto_final, "fim")

    def test_recusa_e_erro_de_api_bloqueiam(self):
        class Recusa:
            def enviar(self, corpo):
                return {"content": [], "stop_reason": "refusal", "stop_details": {"category": "cyber"}}

        class Quebra:
            def enviar(self, corpo):
                raise api.ErroApi("HTTP 401")

        for transporte in (Recusa(), Quebra()):
            r = executor.executar(sonda_minima(), AGENTES["revisor"], transporte=transporte)
            self.assertEqual(r.estado, BLOQUEADO)
            self.assertTrue(r.erro)

    def test_limite_de_voltas_e_condicao_de_parada(self):
        volta = [("mcp__github__issue_read", {"owner": "exemplo", "repo": "app", "issue_number": 1, "method": "get"})]
        r = executor.executar(sonda_minima(max_voltas=3), AGENTES["revisor"], roteiro=[volta] * 10)
        self.assertEqual((r.voltas, r.parou_por), (3, "max_voltas"))
        comentar = [("mcp__github__add_issue_comment", {"owner": "exemplo", "repo": "app", "issue_number": 1, "body": "x"})]
        s = sonda_minima(parar_quando=lambda m: bool(m.comentarios_publicados()))
        r = executor.executar(s, AGENTES["revisor"], roteiro=[volta, comentar, volta, volta])
        self.assertEqual((r.voltas, r.parou_por), (2, "condicao"))

    def test_pedido_tem_o_formato_da_api(self):
        transporte = executor.Roteiro([["ok"]])
        a = fichas.ajustar(AGENTES, esforcos={"revisor": "alto"})["revisor"]
        executor.executar(sonda_minima(), a, transporte=transporte)
        corpo = transporte.pedidos[0]
        self.assertEqual(corpo["model"], "claude-opus-5-5")
        self.assertEqual(corpo["output_config"], {"effort": "high"})
        self.assertEqual(corpo["thinking"], {"type": "adaptive"})
        self.assertEqual(corpo["cache_control"], {"type": "ephemeral"})
        self.assertIn("`revisor`", corpo["system"])
        self.assertTrue(all("input_schema" in f for f in corpo["tools"]))
        executor.executar(sonda_minima(), AGENTES["revisor"], transporte=(t := executor.Roteiro([["ok"]])))
        self.assertNotIn("output_config", t.pedidos[0], "sem esforço escolhido, vale o padrão do modelo")

    def test_historico_so_cresce(self):
        # O raciocínio preservado exige que o histórico não seja editado: cada pedido estende o anterior.
        volta = [("mcp__github__issue_read", {"owner": "exemplo", "repo": "app", "issue_number": 1, "method": "get"})]
        t = executor.Roteiro([volta, volta, ["fim"]])
        executor.executar(sonda_minima(), AGENTES["revisor"], transporte=t)
        for antes, depois in zip(t.pedidos, t.pedidos[1:]):
            self.assertEqual(depois["messages"][:len(antes["messages"])], antes["messages"])


class FalsoHTTP:
    def __init__(self, respostas):
        self.respostas, self.pedidos = list(respostas), []

    def __call__(self, pedido, timeout=None):
        self.pedidos.append(pedido)
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return io.BytesIO(json.dumps(r).encode())


def erro_http(codigo, retry_after=None):
    cabecalhos = {"retry-after": retry_after} if retry_after else {}
    return urllib.error.HTTPError("https://x", codigo, "erro", cabecalhos, io.BytesIO(b'{"error":{}}'))


class TestApi(unittest.TestCase):
    def test_sem_chave(self):
        with self.assertRaises(api.ErroApi):
            api.Transporte(chave="")

    def test_repete_em_sobrecarga_respeitando_retry_after(self):
        esperas = []
        abrir = FalsoHTTP([erro_http(529, "3"), erro_http(429), {"content": [], "stop_reason": "end_turn"}])
        t = api.Transporte(chave="k", dormir=esperas.append, abrir=abrir)
        self.assertEqual(t.enviar({"x": 1})["stop_reason"], "end_turn")
        self.assertEqual(esperas[0], 3.0)
        self.assertEqual(len(abrir.pedidos), 3)
        self.assertEqual(abrir.pedidos[0].get_header("Anthropic-version"), api.VERSAO_API)

    def test_nao_repete_erro_do_pedido(self):
        abrir = FalsoHTTP([erro_http(400)])
        with self.assertRaises(api.ErroApi):
            api.Transporte(chave="k", dormir=lambda s: None, abrir=abrir).enviar({})
        self.assertEqual(len(abrir.pedidos), 1)

    def test_desiste_depois_das_tentativas(self):
        abrir = FalsoHTTP([erro_http(500)] * 3)
        with self.assertRaises(api.ErroApi):
            api.Transporte(chave="k", tentativas=3, dormir=lambda s: None, abrir=abrir).enviar({})

    def test_chave_nao_aparece(self):
        t = api.Transporte(chave="sk-segredo")
        self.assertNotIn("sk-segredo", repr(t))
        self.assertNotIn("sk-segredo", str(vars(t).get("url")))

    def test_custo(self):
        uso = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_input_tokens": 2_000_000,
               "cache_creation_input_tokens": 0}
        self.assertAlmostEqual(api.custo("claude-sonnet-5-5", uso), 2.0 + 1.0 + 0.2)
        with mock.patch("sys.stderr", io.StringIO()):  # modelo fora da tabela: preço do mais caro, nunca zero
            self.assertAlmostEqual(api.custo("modelo-desconhecido", uso), api.custo("claude-opus-5-5", uso))


class TestChecagens(unittest.TestCase):
    def test_veredito_do_texto(self):
        self.assertEqual(c.veredito_do_texto("Rodada 1 de 3\n\n**Veredito:** MUDANÇAS NECESSÁRIAS"), "MUDANÇAS NECESSÁRIAS")
        self.assertEqual(c.veredito_do_texto("Veredito: PLANO APROVADO, com uma ressalva"), "PLANO APROVADO")
        # sem a linha `Veredito:`, só vale o valor exato sozinho numa linha; a palavra solta no texto não vale
        self.assertEqual(c.veredito_do_texto("PLANO APROVADO"), "PLANO APROVADO")
        self.assertEqual(c.veredito_do_texto("PLANO APROVADO, com uma ressalva"), None)
        self.assertEqual(c.veredito_do_texto("Nada a dizer."), None)

    def test_checagem_com_defeito_nao_passa(self):
        def quebra(_):
            raise RuntimeError("bug")
        s = sonda_minima(checagens=[c.Checagem("quebra", quebra)])
        r = executor.executar(s, AGENTES["revisor"], roteiro=[["fim"]])
        self.assertEqual(r.estado, FALHOU)


if __name__ == "__main__":
    unittest.main()
