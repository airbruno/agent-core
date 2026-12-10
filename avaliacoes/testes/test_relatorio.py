"""Testes da agregação, da comparação com a linha de base, da recomendação e da linha de comando, sem rede."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

AVALIACOES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AVALIACOES))

import rodar  # noqa: E402
from sondagem import relatorio  # noqa: E402


def resultado(sonda, estado, modelo="claude-opus-5-5", esforco="padrão", custo=0.1, checagens=(), erro=""):
    return {"ficha": "revisor", "sonda": sonda, "estado": estado, "modelo": modelo, "esforco": esforco, "custo": custo,
            "segundos": 10.0, "voltas": 3, "erro": erro, "checagens": list(checagens)}


class TestAgregar(unittest.TestCase):
    def test_bloqueadas_ficam_fora_da_taxa(self):
        rs = [resultado("a", "passou"), resultado("a", "falhou", checagens=[
            {"nome": "veredito", "ok": False, "informativa": False},
            {"nome": "acha bug", "ok": True, "informativa": True}]), resultado("a", "bloqueado", erro="HTTP 529")]
        [l] = relatorio.agregar(rs)
        self.assertEqual((l["n"], l["passou"], l["falhou"], l["bloqueado"]), (3, 1, 1, 1))
        self.assertEqual(l["taxa"], 0.5)
        self.assertEqual(l["falhas"], {"veredito": 1})
        self.assertEqual(l["informativas"], {"acha bug": "1/1"})
        self.assertEqual(l["erros"], ["HTTP 529"])

    def test_so_bloqueadas_nao_tem_taxa(self):
        [l] = relatorio.agregar([resultado("a", "bloqueado", erro="x")])
        self.assertIsNone(l["taxa"])


class TestComparar(unittest.TestCase):
    def test_regressao_acima_da_tolerancia(self):
        base = relatorio.linha_de_base(relatorio.agregar([resultado("a", "passou")] * 5 + [resultado("b", "passou")] * 5))
        atual = relatorio.agregar([resultado("a", "passou")] * 4 + [resultado("a", "falhou")]
                                  + [resultado("b", "passou")] * 2 + [resultado("b", "falhou")] * 3)
        comp = {c["sonda"]: c for c in relatorio.comparar(atual, base)}
        self.assertFalse(comp["a"]["regressao"], "queda de 20 pontos está na tolerância")
        self.assertTrue(comp["b"]["regressao"])

    def test_compara_com_resumo_de_outra_rodada(self):
        """O resumo.json de uma rodada (variante atual) serve de base para outra (variante enxuta)."""
        anterior = relatorio.agregar([resultado("a", "passou")] * 5)
        resumo = {"sondas": anterior, "configuracoes": relatorio.por_configuracao(anterior)}
        atual = relatorio.agregar([resultado("a", "falhou")] * 5)
        [c] = relatorio.comparar(atual, resumo)
        self.assertEqual(c["base"], 1.0)
        self.assertTrue(c["regressao"])

    def test_configuracao_diferente_nao_compara(self):
        base = relatorio.linha_de_base(relatorio.agregar([resultado("a", "passou")]))
        atual = relatorio.agregar([resultado("a", "falhou", modelo="claude-sonnet-5-5")])
        [c] = relatorio.comparar(atual, base)
        self.assertIsNone(c["base"])
        self.assertFalse(c["regressao"])


class TestRecomendar(unittest.TestCase):
    def test_mais_barata_dentro_da_tolerancia(self):
        rs = ([resultado("a", "passou", modelo="claude-opus-5-5", custo=0.5)] * 10
              + [resultado("a", "passou", modelo="claude-sonnet-5-5", custo=0.2)] * 10
              + [resultado("a", "passou", modelo="claude-haiku-5-5", custo=0.01)] * 6
              + [resultado("a", "falhou", modelo="claude-haiku-5-5", custo=0.01)] * 4)
        rec = relatorio.recomendar(relatorio.por_configuracao(relatorio.agregar(rs)))
        self.assertEqual(rec["revisor"]["modelo"], "claude-sonnet-5-5")
        self.assertEqual(rec["revisor"]["melhor_taxa"], 1.0)

    def test_markdown_tem_as_secoes(self):
        linhas = relatorio.agregar([resultado("a", "passou"), resultado("a", "bloqueado", erro="rede")])
        texto = relatorio.markdown(linhas, relatorio.comparar(linhas, {"sondas": {}}),
                                   relatorio.recomendar(relatorio.por_configuracao(linhas)))
        for trecho in ("## Recomendação", "## Por sonda", "## Bloqueios", "## Comparação com a linha de base"):
            self.assertIn(trecho, texto)


class TransporteFalso:
    def __init__(self, *args, **kwargs):
        pass

    def enviar(self, corpo):
        return {"content": [{"type": "text", "text": "Nada a fazer."}], "stop_reason": "end_turn",
                "usage": {"input_tokens": 1000, "output_tokens": 100}}


class TestLinhaDeComando(unittest.TestCase):
    def rodar(self, *args):
        saida = io.StringIO()
        with redirect_stdout(saida):
            codigo = rodar.main(list(args))
        return codigo, saida.getvalue()

    def test_simular_e_seco(self):
        codigo, texto = self.rodar("--simular", "--ficha", "revisor")
        self.assertEqual(codigo, 0, texto)
        codigo, texto = self.rodar("--seco", "--varrer", "--ficha", "revisor", "--modelos", "opus,haiku",
                                   "--esforcos", "baixo", "--repeticoes", "2")
        self.assertEqual(codigo, 0)
        self.assertIn("4 configuração(ões)".replace("4", "2"), texto)

    def test_execucao_completa_com_transporte_falso(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso), \
                mock.patch.object(rodar, "LINHA_DE_BASE", Path(tmp) / "base.json"):
            codigo, texto = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "2", "--saida", tmp,
                                       "--gravar-linha-de-base")
            self.assertEqual(codigo, 0)
            linhas = (Path(tmp) / "resultados.jsonl").read_text().splitlines()
            self.assertEqual(len(linhas), 2)
            self.assertEqual(json.loads(linhas[0])["estado"], "falhou", "não comentar nada falha a sonda")
            self.assertTrue((Path(tmp) / "relatorio.md").is_file())
            base = json.loads((Path(tmp) / "base.json").read_text())
            self.assertIn("revisor-pr-limpo|claude-opus-5-5|padrão", base["sondas"])

    def test_orcamento_para_de_iniciar(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso):
            codigo, texto = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "6", "--paralelo", "1",
                                       "--saida", tmp, "--orcamento", "0.005")
            linhas = (Path(tmp) / "resultados.jsonl").read_text().splitlines()
            self.assertLess(len(linhas), 6)
            self.assertIn("não iniciadas", texto)

    def test_argumentos_invalidos(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            rodar.main(["--modelo", "gpt", "--seco"])
        with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
            rodar.main(["--sonda", "nao-existe", "--seco"])


class TestRodarRevisao(unittest.TestCase):
    """As correções da revisão do `rodar.py`: exceção em worker, linha de base, comparação, pasta e orçamento."""

    def rodar(self, *args):
        saida, erro = io.StringIO(), io.StringIO()
        with redirect_stdout(saida), mock.patch("sys.stderr", erro):
            codigo = rodar.main(list(args))
        return codigo, saida.getvalue(), erro.getvalue()

    def test_excecao_no_worker_vira_bloqueada(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso), \
                mock.patch.object(rodar.executor, "executar", side_effect=RuntimeError("quebrou")):
            codigo, texto, _ = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "2", "--saida", tmp)
            linhas = [json.loads(l) for l in (Path(tmp) / "resultados.jsonl").read_text().splitlines()]
            self.assertEqual([l["estado"] for l in linhas], ["bloqueado", "bloqueado"])
            self.assertIn("RuntimeError: quebrou", linhas[0]["erro"])
            self.assertNotIn("não iniciadas", texto, "quebrar não é pular por orçamento")
            self.assertIn("2 execução(ões) bloqueadas", texto)

    def test_orcamento_conta_so_as_nao_iniciadas(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso):
            _, texto, _ = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "6", "--paralelo", "1",
                                     "--saida", tmp, "--orcamento", "0.005")
            feitas = len((Path(tmp) / "resultados.jsonl").read_text().splitlines())
            self.assertIn(f"{6 - feitas} execução(ões) não iniciadas", texto)

    def test_orcamento_limita_o_estouro_com_paralelo(self):
        """Com 8 execuções em paralelo, o gasto para perto do teto: o custo é somado a cada chamada."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso):
            self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "40", "--paralelo", "4", "--saida", tmp,
                       "--orcamento", "0.02")
            linhas = [json.loads(l) for l in (Path(tmp) / "resultados.jsonl").read_text().splitlines()]
            gasto = sum(l["custo"] for l in linhas)
            self.assertLess(len(linhas), 40)
            self.assertLess(gasto, 0.02 + 4 * 0.006 + 1e-9, "estouro de no máximo uma chamada por execução simultânea")

    def test_linha_de_base_mescla_por_chave(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso):
            base = Path(tmp) / "base.json"
            antiga = {"versao": 1, "sondas": {"outra-sonda|claude-opus-5-5|padrão": {"ficha": "revisor", "taxa": 0.8, "n": 5,
                                                                                   "custo_medio": 0.1},
                                              "revisor-pr-limpo|claude-opus-5-5|padrão": {"ficha": "revisor", "taxa": 1.0,
                                                                                         "n": 5, "custo_medio": 0.1}}}
            base.write_text(json.dumps(antiga))
            with mock.patch.object(rodar, "LINHA_DE_BASE", base):
                codigo, texto, _ = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "1", "--saida", tmp,
                                              "--gravar-linha-de-base")
            depois = json.loads(base.read_text())["sondas"]
            self.assertEqual(depois["outra-sonda|claude-opus-5-5|padrão"]["taxa"], 0.8, "o que não rodou fica")
            self.assertEqual(depois["revisor-pr-limpo|claude-opus-5-5|padrão"]["taxa"], 0.0)
            self.assertIn("atualizada: revisor-pr-limpo|claude-opus-5-5|padrão", texto)
            self.assertIn("1 mantida(s)", texto)

    def test_comparar_sai_com_erro_se_houve_bloqueio(self):
        class Fora(TransporteFalso):
            def enviar(self, corpo):
                raise rodar.api.ErroApi("HTTP 529")

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", Fora):
            base = Path(tmp) / "base.json"
            base.write_text(json.dumps({"sondas": {}}))
            codigo, texto, _ = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "5", "--saida", tmp,
                                          "--comparar", str(base))
            self.assertEqual(codigo, 2, "API fora do ar não pode passar como aprovação")
            codigo, texto, _ = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "1", "--saida", tmp)
            self.assertEqual(codigo, 0, "sem --comparar, bloqueio não muda o código")

    def test_comparar_avisa_poucas_repeticoes_e_base_ausente(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso):
            base = Path(tmp) / "base.json"
            base.write_text(json.dumps({"sondas": {
                "revisor-pr-limpo|claude-opus-5-5|padrão": {"ficha": "revisor", "taxa": 0.0, "n": 5, "custo_medio": 0},
                "sonda-sumida|claude-opus-5-5|padrão": {"ficha": "revisor", "taxa": 1.0, "n": 5, "custo_medio": 0}}}))
            codigo, texto, erro = self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "3", "--saida", tmp,
                                             "--comparar", str(base))
            self.assertIn("uma só falha move a taxa em 33 pontos", erro)
            self.assertIn("sonda-sumida", erro)
            self.assertIn("ausente da rodada", texto)

    def test_comparar_marca_sonda_da_base_ausente(self):
        base = relatorio.linha_de_base(relatorio.agregar([resultado("a", "passou"), resultado("b", "passou")]))
        comp = relatorio.comparar(relatorio.agregar([resultado("a", "passou")]), base)
        self.assertEqual([(c["sonda"], c.get("ausente")) for c in comp], [("a", None), ("b", True)])
        self.assertFalse(any(c["regressao"] for c in comp))

    def test_pasta_padrao_nao_colide(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(rodar.api, "Transporte", TransporteFalso), \
                mock.patch.object(rodar, "RESULTADOS", Path(tmp)):
            self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "1")
            self.rodar("--sonda", "revisor-pr-limpo", "--repeticoes", "1")
            self.assertEqual(len(list(Path(tmp).iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
