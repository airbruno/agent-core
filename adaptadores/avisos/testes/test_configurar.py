"""Testes do script de configuração do Telegram: sem rede, sem gh e sem token de verdade. Dados fictícios."""

import json
import sys
import unittest
import urllib.error
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
RAIZ = PASTA.parent.parent
sys.path.insert(0, str(PASTA))
sys.path.insert(0, str(RAIZ / "adaptadores" / "claude-code"))
import configurar  # noqa: E402
import gerar  # noqa: E402

TOKEN = "123456789:" + "A" * 35
CONFIG = (RAIZ / "adaptadores" / "claude-code" / "testes" / "config-exemplo.md").read_text(encoding="utf-8")


class TestPuras(unittest.TestCase):
    def test_token(self):
        self.assertTrue(configurar.token_valido(TOKEN))
        for ruim in ("", "abc", "123:curto", TOKEN + " ; rm"):
            self.assertFalse(configurar.token_valido(ruim), ruim)

    def test_chats_privados(self):
        ups = [{"message": {"chat": {"id": 11, "type": "private", "first_name": "Ana", "username": "ana"}}},
               {"message": {"chat": {"id": 11, "type": "private", "first_name": "Ana"}}},
               {"message": {"chat": {"id": -5, "type": "group", "title": "Grupo"}}},
               {"my_chat_member": {"chat": {"id": 12, "type": "private"}}}]
        self.assertEqual(configurar.chats_privados(ups), [(11, "Ana (@ana)"), (12, "sem nome")])
        self.assertEqual(configurar.chats_privados([]), [])

    def test_ligar_aviso_no_cabecalho(self):
        novo = configurar.ligar_aviso(CONFIG)
        cfg = gerar.ler_config_texto(novo)
        cabecalho, corpo = novo.split("\n\n", 1)
        self.assertIn("\naviso-dono: sim", cabecalho)
        self.assertEqual(corpo, CONFIG.split("\n\n", 1)[1])
        self.assertEqual(cfg["aviso-dono"], "sim")
        # Idempotente e troca o nao.
        self.assertEqual(configurar.ligar_aviso(novo), novo)
        desligado = novo.replace("aviso-dono: sim", "aviso-dono: nao")
        self.assertEqual(configurar.ligar_aviso(desligado), novo)
        self.assertEqual(configurar.ligar_aviso("projeto: x\n"), "projeto: x\naviso-dono: sim\n")
        # Um campo no corpo não conta.
        so_corpo = "projeto: x\n\naviso-dono: nao\n"
        self.assertEqual(configurar.ligar_aviso(so_corpo), "projeto: x\naviso-dono: sim\n\naviso-dono: nao\n")

    def test_repo_do_remoto(self):
        self.assertEqual(configurar.repo_do_remoto("git@github.com:dono-exemplo/app.git\n"), "dono-exemplo/app")
        self.assertEqual(configurar.repo_do_remoto("https://github.com/dono-exemplo/app"), "dono-exemplo/app")
        self.assertIsNone(configurar.repo_do_remoto("https://gitlab.com/x/y"))

    def test_texto_teste(self):
        self.assertIn("dono-exemplo/app", configurar.texto_teste(["dono-exemplo/app"]))


class Resposta:
    def __init__(self, dados):
        self.dados = json.dumps(dados).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.dados


class TestTelegram(unittest.TestCase):
    def test_erro_nao_vaza_o_token(self):
        def abrir(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)
        with self.assertRaises(configurar.Erro) as ctx:
            configurar.telegram(TOKEN, "getMe", abrir=abrir)
        self.assertNotIn(TOKEN.split(":")[1], str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

    def test_achar_chat_espera_a_mensagem_e_pergunta_quando_ha_varios(self):
        respostas = [[], [{"message": {"chat": {"id": 1, "type": "private", "first_name": "A"}}},
                          {"message": {"chat": {"id": 2, "type": "private", "first_name": "B"}}}]]
        original = configurar.telegram
        configurar.telegram = lambda token, metodo, dados=None: respostas.pop(0)
        try:
            entradas = iter(["", "2"])
            chat = configurar.achar_chat(TOKEN, perguntar=lambda _: next(entradas), saida=lambda *_: None)
        finally:
            configurar.telegram = original
        self.assertEqual(chat, 2)


class TestInstalacaoNoAgentCore(unittest.TestCase):
    def test_copias_iguais_as_do_adaptador(self):
        # Com o agent-core congelado (docs/CONTRATO.md, seção "Congelamento"), as cópias não ficam
        # instaladas no próprio repositório. Quando voltarem, têm de ser iguais às do adaptador.
        pares = [(RAIZ / ".github" / "workflows" / "agent-core-aviso.yml", PASTA / "workflows" / "agent-core-aviso.yml"),
                 (RAIZ / ".github" / "agent-core" / "aviso.py", PASTA / "aviso.py")]
        instalados = [instalado.exists() for instalado, _ in pares]
        self.assertTrue(all(instalados) or not any(instalados), "instalação pela metade")
        for instalado, fonte in pares:
            if instalado.exists():
                self.assertEqual(instalado.read_bytes(), fonte.read_bytes(), instalado)


if __name__ == "__main__":
    unittest.main()
