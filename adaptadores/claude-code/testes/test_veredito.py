import importlib.util
import io
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent


def carregar(nome, arquivo):
    spec = importlib.util.spec_from_file_location(nome, ADAPTADOR / arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


veredito = carregar("veredito", "veredito.py")
SHA = "3f2a9c1e5b7d4a6f8e0c2b4d6f8a0c2e4b6d8f0a"


def rodar(texto, *args):
    saida = io.StringIO()
    codigo = veredito.main(list(args), entrada=texto, saida=saida)
    return codigo, saida.getvalue()


class TestTarefa(unittest.TestCase):
    def test_veredito_valido(self):
        codigo, texto = rodar("Rodada 1 de 3\n\nVeredito: MUDANÇAS NECESSÁRIAS\n\n- falta teste", "revisor", "--rodada", "1")
        self.assertEqual(codigo, 0, texto)

    def test_cabecalho_com_prefixo_do_tipo(self):
        self.assertEqual(rodar("Jurídico — Rodada 2 de 3\n\nDONO DECIDE: termos novos.", "juridico")[0], 0)
        self.assertEqual(rodar("Segurança — Rodada 1 de 3\nAPROVADO", "seguranca")[0], 0)
        codigo, texto = rodar("Rodada 1 de 3\nAPROVADO", "seguranca")
        self.assertEqual(codigo, 1)
        self.assertIn("Segurança — Rodada N de 3", texto)

    def test_cabecalho_em_negrito_ou_titulo_falha(self):
        for ruim in ("**Rodada 1 de 3**\nAPROVADO", "## Rodada 1 de 3\nAPROVADO", "Revisão — Rodada 1 de 3\nAPROVADO"):
            with self.subTest(ruim=ruim):
                self.assertEqual(rodar(ruim, "revisor")[0], 1)

    def test_rodada_errada(self):
        codigo, texto = rodar("Rodada 1 de 3\nAPROVADO", "revisor", "--rodada", "2")
        self.assertEqual(codigo, 1)
        self.assertIn("conte os vereditos anteriores", texto)

    def test_sem_veredito_ou_com_dois(self):
        self.assertIn("falta o veredito", rodar("Rodada 1 de 3\nTudo certo.", "revisor")[1])
        self.assertIn("mais de um veredito", rodar("Rodada 1 de 3\nAPROVADO, mas MUDANÇAS NECESSÁRIAS", "revisor")[1])

    def test_dono_decide_so_no_juridico(self):
        self.assertIn("falta o veredito", rodar("Rodada 1 de 3\nDONO DECIDE", "revisor")[1])

    def test_rodada_3_sem_aprovacao_lembra_o_bloqueio(self):
        codigo, texto = rodar("Rodada 3 de 3\nMUDANÇAS NECESSÁRIAS", "revisor")
        self.assertEqual(codigo, 0)
        self.assertIn("agente:bloqueada", texto)


class TestPrFinal(unittest.TestCase):
    def texto(self, cabeca="Revisão do PR final", commit=SHA, topicos="nenhum", valor="APROVADO", juridico="não"):
        linhas = [cabeca, f"Commit: {commit}", f"Tópicos: {topicos}", f"Veredito: {valor}"]
        if juridico is not None:
            linhas.append(f"Jurídico: {juridico}")
        return "\n".join(linhas) + "\n\n- critério atendido"

    def test_valido_e_lido_pelo_gate(self):
        codigo, texto = rodar(self.texto(), "revisor", "--pr-final", "--sha", SHA)
        self.assertEqual(codigo, 0, texto)
        self.assertIn("o gate o lê", texto)

    def test_sha_diferente_ou_curto(self):
        self.assertIn("não é o commit atual", rodar(self.texto(), "revisor", "--pr-final", "--sha", "a" * 40)[1])
        self.assertIn("40 caracteres", rodar(self.texto(commit="3f2a9c1"), "revisor", "--pr-final", "--sha", SHA)[1])

    def test_veredito_com_pontuacao_ou_negrito(self):
        for valor in ("APROVADO.", "**APROVADO**", "Aprovado"):
            with self.subTest(valor=valor):
                codigo, texto = rodar(self.texto(valor=valor), "revisor", "--pr-final", "--sha", SHA)
                self.assertEqual(codigo, 1)
                self.assertIn("APROVADO exato", texto)

    def test_cabecalho_em_negrito_o_gate_nao_reconhece(self):
        codigo, texto = rodar(self.texto(cabeca="**Revisão do PR final**"), "revisor", "--pr-final", "--sha", SHA)
        self.assertEqual(codigo, 1)
        self.assertIn("o gate não reconhece", texto)

    def test_revisor_precisa_da_linha_juridico(self):
        self.assertIn("Jurídico: sim", rodar(self.texto(juridico=None), "revisor", "--pr-final", "--sha", SHA)[1])
        self.assertEqual(rodar(self.texto(cabeca="Segurança — Revisão do PR final", juridico=None), "seguranca",
                               "--pr-final", "--sha", SHA)[0], 0)

    def test_linha_repetida_e_ilegivel(self):
        texto = self.texto() + "\nTópicos: financeiro"
        codigo, saida = rodar(texto, "revisor", "--pr-final", "--sha", SHA)
        self.assertEqual(codigo, 1)
        self.assertIn("ausente ou repetida", saida)

    def test_juridico_aceita_dono_decide(self):
        texto = self.texto(cabeca="Jurídico — Revisão do PR final", valor="DONO DECIDE", topicos="juridico-e-regulado", juridico=None)
        self.assertEqual(rodar(texto, "juridico", "--pr-final", "--sha", SHA)[0], 0)

    def test_juridico_aprovado_que_cita_dono_decide(self):
        texto = self.texto(cabeca="Jurídico — Revisão do PR final", juridico=None) + "\nNenhum ponto de DONO DECIDE."
        codigo, saida = rodar(texto, "juridico", "--pr-final", "--sha", SHA)
        self.assertEqual(codigo, 1)
        self.assertIn("trava a feature", saida)

    def test_nao_conta_rodada(self):
        codigo, texto = rodar(self.texto() + "\nRodada 1 de 3", "revisor", "--pr-final", "--sha", SHA)
        self.assertEqual(codigo, 1)
        self.assertIn("não conta rodada", texto)

    def test_arquivo_que_nao_existe(self):
        saida = io.StringIO()
        codigo = veredito.main(["revisor", "--rodada", "1", "/nao/existe/veredito.md"], saida=saida)
        self.assertEqual(codigo, 2)
        self.assertIn("não deu para ler", saida.getvalue())

    def test_uso_errado(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            veredito.main(["revisor", "--pr-final"], entrada="x", saida=io.StringIO())
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            veredito.main(["outro"], entrada="x", saida=io.StringIO())


if __name__ == "__main__":
    unittest.main()
