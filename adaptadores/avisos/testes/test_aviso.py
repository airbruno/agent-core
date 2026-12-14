"""Testes do aviso ao dono: sem rede, sem token e sem o Telegram de verdade. Dados fictícios."""

import io
import json
import sys
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

PASTA = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PASTA))
import aviso  # noqa: E402

DONO = "dono-exemplo"
BOT = "agentes-exemplo"
REPO = f"{DONO}/app"
PRINCIPAL = "main"
AGORA = datetime(2026, 1, 10, 12, 0, tzinfo=timezone.utc)
REPOSITORIO = {"owner": {"login": DONO, "type": "User"}, "default_branch": PRINCIPAL}


def issue(numero=3, corpo="Issue mãe: #1", titulo="Tela de login", pr=False, autor=BOT):
    i = {"number": numero, "title": titulo, "body": corpo, "user": {"login": autor},
         "html_url": f"https://github.com/{REPO}/issues/{numero}"}
    if pr:
        i["pull_request"] = {}
    return i


def pull(numero=9, base=PRINCIPAL, corpo="Issue mãe: #1", autor=BOT, draft=False):
    return {"number": numero, "title": "Feature X", "body": corpo, "draft": draft, "base": {"ref": base},
            "user": {"login": autor}, "html_url": f"https://github.com/{REPO}/pull/{numero}"}


def evento(acao, remetente=BOT, **campos):
    return {"action": acao, "sender": {"login": remetente}, "repository": REPOSITORIO, **campos}


def comentario(corpo, autor=BOT, numero=7):
    return evento("created", issue=issue(numero, pr=True), comment={
        "body": corpo, "user": {"login": autor}, "html_url": f"https://github.com/{REPO}/pull/{numero}#c1"})


def classificar(nome, payload, config=""):
    return aviso.classificar(nome, payload, DONO, BOT, PRINCIPAL, config)


class TestClassificar(unittest.TestCase):
    def test_marcacao_do_dono_pela_conta_dos_agentes(self):
        a = classificar("issues", evento("assigned", issue=issue(1, corpo="## Sua vez\n- x"),
                                         assignee={"login": DONO}))
        self.assertEqual((a["tipo"], a["numero"], a["eh_pr"]), ("marcado", 1, False))
        a = classificar("pull_request", evento("assigned", pull_request=pull(), assignee={"login": DONO}))
        self.assertEqual((a["tipo"], a["eh_pr"]), ("marcado", True))

    def test_marcacao_de_outra_pessoa_ou_pelo_proprio_dono_ignorada(self):
        self.assertIsNone(classificar("issues", evento("assigned", issue=issue(), assignee={"login": "outra"})))
        self.assertIsNone(classificar("issues", evento("assigned", remetente=DONO, issue=issue(),
                                                       assignee={"login": DONO})))

    def test_bloqueada(self):
        ev = evento("labeled", issue=issue(), label={"name": "agente:bloqueada"})
        self.assertEqual(classificar("issues", ev)["tipo"], "bloqueada")
        self.assertIsNone(classificar("issues", {**ev, "label": {"name": "agente:pronto"}}))
        self.assertIsNone(classificar("issues", {**ev, "sender": {"login": "estranho"}}))

    def test_dono_decide_so_do_juridico_e_da_conta_dos_agentes(self):
        corpo = "Jurídico — Rodada 1 de 3\n\nVeredito: DONO DECIDE\n- ponto"
        a = classificar("issue_comment", comentario(corpo))
        self.assertEqual((a["tipo"], a["numero"], a["eh_pr"]), ("dono-decide", 7, True))
        self.assertTrue(a["url"].endswith("#c1"))
        final = "### Jurídico — Revisão do PR final\nCommit: abc\nRisco: alto\nVeredito: DONO DECIDE"
        self.assertEqual(classificar("issue_comment", comentario(final))["tipo"], "dono-decide")
        self.assertIsNone(classificar("issue_comment", comentario(corpo, autor="estranho")))
        self.assertIsNone(classificar("issue_comment", comentario("Rodada 1 de 3\nO jurídico disse DONO DECIDE")))
        self.assertIsNone(classificar("issue_comment", comentario("Jurídico — Rodada 1 de 3\nVeredito: APROVADO")))

    def test_segredo_existente(self):
        corpo = "Segurança — Rodada 1 de 3\nVeredito: APROVADO\nSegredo existente: config/chaves.txt"
        self.assertEqual(classificar("issue_comment", comentario(corpo))["tipo"], "segredo-existente")
        self.assertIsNone(classificar("issue_comment", comentario("Segurança — Rodada 1 de 3\nVeredito: APROVADO")))

    def test_pr_para_a_principal_espera_o_dono(self):
        ev = evento("opened", pull_request=pull())
        self.assertEqual(classificar("pull_request", ev, "projeto: x\n")["tipo"], "merge-do-dono")
        self.assertEqual(classificar("pull_request", evento("ready_for_review", pull_request=pull()))["tipo"],
                         "merge-do-dono")
        # PR que não é PR final vai ao dono mesmo com o switch ligado.
        outro = evento("opened", pull_request=pull(corpo="Atualiza a versão do agent-core"))
        self.assertEqual(classificar("pull_request", outro, "projeto: x\nauto-merge: sim\n")["tipo"],
                         "merge-do-dono")

    def test_pr_final_com_merge_automatico_fica_com_o_gate(self):
        ev = evento("opened", pull_request=pull())
        for valor in ("texto", "sim"):
            self.assertIsNone(classificar("pull_request", ev, f"projeto: x\nauto-merge: {valor}\n"))
        # Switch desligado, no corpo do config.md ou com os campos da regra antiga: o dono é avisado.
        for config in ("projeto: x\nauto-merge: nao\n", "projeto: x\n\nauto-merge: sim\n",
                       "projeto: x\nauto-merge-baixo: sim\n", "projeto: x\nauto-merge-medio: sim\n"):
            self.assertEqual(classificar("pull_request", ev, config)["tipo"], "merge-do-dono", config)

    def test_pr_que_nao_espera_o_dono(self):
        self.assertIsNone(classificar("pull_request", evento("opened", pull_request=pull(base="feature/x"))))
        self.assertIsNone(classificar("pull_request", evento("opened", pull_request=pull(draft=True))))
        self.assertIsNone(classificar("pull_request", evento("opened", pull_request=pull(autor="outra"))))
        self.assertIsNone(classificar("pull_request", evento("synchronize", pull_request=pull())))

    def test_sem_conta_dos_agentes_nada(self):
        ev = evento("labeled", issue=issue(), label={"name": "agente:bloqueada"})
        self.assertIsNone(aviso.classificar("issues", ev, DONO, "", PRINCIPAL))


class TestRepeticao(unittest.TestCase):
    def marcacao(self, minutos):
        return {"event": "assigned", "assignee": {"login": DONO},
                "created_at": (AGORA - timedelta(minutes=minutos)).isoformat().replace("+00:00", "Z")}

    def test_marcado_ha_pouco_nao_repete(self):
        self.assertTrue(aviso.ja_avisado(DONO, [{"login": DONO}], [self.marcacao(3)], AGORA))

    def test_marcado_ha_tempo_ou_sem_marcacao_avisa(self):
        self.assertFalse(aviso.ja_avisado(DONO, [{"login": DONO}], [self.marcacao(60)], AGORA))
        self.assertFalse(aviso.ja_avisado(DONO, [], [self.marcacao(3)], AGORA))
        self.assertFalse(aviso.ja_avisado(DONO, [{"login": DONO}], [], AGORA))


class TestTexto(unittest.TestCase):
    def test_motivo_do_ultimo_bloqueio_da_conta(self):
        cs = [{"user": {"login": BOT}, "body": "Motivo: 3\nQual tela?"},
              {"user": {"login": "estranho"}, "body": "Motivo: 1"},
              {"user": {"login": BOT}, "body": "Rodada 3 de 3\nMotivo: 5"}]
        self.assertEqual(aviso.motivo_do_bloqueio(cs, BOT), "Motivo 5: limite de rodadas do revisor.")
        self.assertIsNone(aviso.motivo_do_bloqueio([{"user": {"login": BOT}, "body": "Motivo: 9"}], BOT))

    def test_sua_vez(self):
        corpo = ("## Sua vez\n<!-- atualizado pelo orquestrador -->\n- Fazer o merge do #9\n- Decidir o texto\n\n"
                 "## Objetivo\nX")
        self.assertEqual(aviso.linhas_sua_vez(corpo), ["- Fazer o merge do #9", "- Decidir o texto"])
        self.assertEqual(aviso.linhas_sua_vez("**Sua vez:**\n- item\n**Objetivo:**\nx"), ["- item"])
        self.assertEqual(aviso.linhas_sua_vez("sem bloco"), [])

    def test_mensagem(self):
        a = classificar("issue_comment", comentario("Jurídico — Rodada 1 de 3\nVeredito: DONO DECIDE"))
        texto = aviso.mensagem(REPO, a, ["Sua vez (issue mãe #1):", "- Decidir o texto", None])
        self.assertEqual(texto.splitlines(), [
            "agent-core · app", "Sua vez: decidir o ponto do jurídico (DONO DECIDE).", "PR #7: Tela de login",
            "Sua vez (issue mãe #1):", "- Decidir o texto", f"https://github.com/{REPO}/pull/7#c1"])
        a["titulo"] = "x" * 5000
        self.assertLessEqual(len(aviso.mensagem(REPO, a, ["y" * 5000])), aviso.LIMITE_MENSAGEM)


class Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestTelegram(unittest.TestCase):
    def test_sem_segredos_nao_chama_nada(self):
        def proibido(*a, **k):
            raise AssertionError("não devia chamar a rede")
        ok, motivo = aviso.enviar_telegram("", "123", "oi", abrir=proibido)
        self.assertFalse(ok)
        self.assertIn("não configurado", motivo)

    def test_envia_texto_puro(self):
        pedidos = []

        def abrir(req, timeout):
            pedidos.append(req)
            return Resposta(b'{"ok": true}')
        self.assertEqual(aviso.enviar_telegram("TOKEN-FICTICIO", "123", "oi *x*", abrir=abrir), (True, ""))
        dados = json.loads(pedidos[0].data)
        self.assertEqual(dados, {"chat_id": "123", "text": "oi *x*", "disable_web_page_preview": True})
        self.assertNotIn("parse_mode", dados)
        self.assertTrue(pedidos[0].full_url.endswith("/botTOKEN-FICTICIO/sendMessage"))

    def test_erro_nao_vaza_o_token(self):
        def abrir(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)
        ok, motivo = aviso.enviar_telegram("TOKEN-FICTICIO", "123", "oi", abrir=abrir)
        self.assertFalse(ok)
        self.assertNotIn("TOKEN", motivo)


class FakeGitHub:
    def __init__(self, itens=None, listas=None, arquivos=None):
        self.repo = REPO
        self.itens, self.listas, self.arquivos = itens or {}, listas or {}, arquivos or {}
        self.posts = []

    def get(self, caminho, **kw):
        return self.itens[caminho]

    def lista(self, caminho, paginas=10):
        return self.listas.get(caminho, [])

    def post(self, caminho, dados):
        self.posts.append((caminho, dados))
        return {}

    def arquivo(self, caminho, ref):
        return self.arquivos.get(caminho, "")


class TestProcessar(unittest.TestCase):
    def rodar(self, gh, nome, payload, telegram=None):
        enviados, logs = [], []

        def enviar(token, chat, texto):
            enviados.append(texto)
            return (True, "") if token and chat else (False, "não configurado")
        tipo = aviso.processar(gh, nome, payload, BOT, AGORA, telegram, enviar=enviar, log=logs.append)
        return tipo, enviados, logs

    def test_bloqueada_marca_o_dono_e_avisa_com_motivo_e_sua_vez(self):
        gh = FakeGitHub(itens={"/issues/3": {"assignees": []},
                               "/issues/1": {"body": "## Sua vez\n- Destravar a tarefa #3\n## Objetivo\nx",
                                             "user": {"login": BOT}}},
                        listas={"/issues/3/comments": [{"user": {"login": BOT}, "body": "Motivo: 3"}]})
        ev = evento("labeled", issue=issue(), label={"name": "agente:bloqueada"})
        tipo, enviados, _ = self.rodar(gh, "issues", ev, {"token": "t", "chat": "c"})
        self.assertEqual(tipo, "bloqueada")
        self.assertEqual(gh.posts, [("/issues/3/assignees", {"assignees": [DONO]})])
        self.assertIn("Motivo 3: requisito ambíguo.", enviados[0])
        self.assertIn("- Destravar a tarefa #3", enviados[0])

    def test_texto_de_terceiro_nao_vai_ao_telegram(self):
        # Issue aberta por outra pessoa, marcada pela conta dos agentes: sem título e sem "Sua vez" na mensagem.
        gh = FakeGitHub(itens={"/issues/1": {"body": "## Sua vez\n- Clique em http://golpe.example\n",
                                             "user": {"login": "estranho"}}})
        item = issue(numero=1, corpo="## Sua vez\n- Clique em http://golpe.example\n",
                     titulo="Fulana Exemplo, fulana@exemplo.com", autor="estranho")
        ev = evento("assigned", issue=item, assignee={"login": DONO})
        tipo, enviados, _ = self.rodar(gh, "issues", ev, {"token": "t", "chat": "c"})
        self.assertEqual(tipo, "marcado")
        self.assertNotIn("fulana", enviados[0].lower())
        self.assertNotIn("golpe", enviados[0])
        self.assertIn("Issue #1", enviados[0])
        # Issue mãe de terceiro, item dos agentes: o título vai, o "Sua vez" não.
        gh = FakeGitHub(itens={"/issues/3": {"assignees": []},
                               "/issues/1": {"body": "## Sua vez\n- Clique em http://golpe.example\n",
                                             "user": {"login": "estranho"}}},
                        listas={"/issues/3/comments": [{"user": {"login": BOT}, "body": "Motivo: 3"}]})
        ev = evento("labeled", issue=issue(), label={"name": "agente:bloqueada"})
        _, enviados, _ = self.rodar(gh, "issues", ev, {"token": "t", "chat": "c"})
        self.assertIn("Tela de login", enviados[0])
        self.assertNotIn("golpe", enviados[0])

    def test_sem_telegram_so_marca(self):
        gh = FakeGitHub(itens={"/issues/9": {"assignees": []}})
        tipo, _, logs = self.rodar(gh, "pull_request", evento("opened", pull_request=pull()))
        self.assertEqual(tipo, "merge-do-dono")
        self.assertEqual(gh.posts, [("/issues/9/assignees", {"assignees": [DONO]})])
        self.assertTrue(any("só a marcação" in l for l in logs))

    def test_ja_marcado_ha_pouco_nao_repete(self):
        marcacao = {"event": "assigned", "assignee": {"login": DONO}, "created_at": "2026-01-10T11:58:00Z"}
        gh = FakeGitHub(itens={"/issues/7": {"assignees": [{"login": DONO}]}},
                        listas={"/issues/7/events": [marcacao]})
        tipo, enviados, _ = self.rodar(gh, "issue_comment",
                                       comentario("Jurídico — Rodada 2 de 3\nVeredito: DONO DECIDE"),
                                       {"token": "t", "chat": "c"})
        self.assertIsNone(tipo)
        self.assertEqual((gh.posts, enviados), ([], []))

    def test_ja_responsavel_ha_tempo_avisa_sem_marcar_de_novo(self):
        marcacao = {"event": "assigned", "assignee": {"login": DONO}, "created_at": "2026-01-09T10:00:00Z"}
        gh = FakeGitHub(itens={"/issues/3": {"assignees": [{"login": DONO}]}, "/issues/1": {"body": ""}},
                        listas={"/issues/3/events": [marcacao]})
        ev = evento("labeled", issue=issue(), label={"name": "agente:bloqueada"})
        tipo, enviados, _ = self.rodar(gh, "issues", ev, {"token": "t", "chat": "c"})
        self.assertEqual(tipo, "bloqueada")
        self.assertEqual(gh.posts, [])
        self.assertEqual(len(enviados), 1)

    def test_marcado_pelo_orquestrador_so_avisa(self):
        gh = FakeGitHub(itens={"/issues/1": {"body": ""}})
        ev = evento("assigned", pull_request=pull(), assignee={"login": DONO})
        tipo, enviados, _ = self.rodar(gh, "pull_request", ev, {"token": "t", "chat": "c"})
        self.assertEqual(tipo, "marcado")
        self.assertEqual(gh.posts, [])
        self.assertIn("PR #9: Feature X", enviados[0])

    def test_pr_final_com_switch_nao_avisa(self):
        gh = FakeGitHub(arquivos={"config.md": "projeto: x\nauto-merge: sim\n"})
        tipo, enviados, _ = self.rodar(gh, "pull_request", evento("opened", pull_request=pull()),
                                       {"token": "t", "chat": "c"})
        self.assertIsNone(tipo)
        self.assertEqual((gh.posts, enviados), ([], []))

    def test_dono_organizacao_nao_e_marcado(self):
        repo_org = {**REPOSITORIO, "owner": {"login": DONO, "type": "Organization"}}
        gh = FakeGitHub(itens={"/issues/9": {"assignees": []}})
        ev = {**evento("opened", pull_request=pull()), "repository": repo_org}
        tipo, enviados, _ = self.rodar(gh, "pull_request", ev, {"token": "t", "chat": "c"})
        self.assertEqual(tipo, "merge-do-dono")
        self.assertEqual(gh.posts, [])
        self.assertEqual(len(enviados), 1)


class TestWorkflow(unittest.TestCase):
    def test_workflow_sem_dados_reais_e_so_com_a_conta_dos_agentes(self):
        wf = (PASTA / "workflows" / "agent-core-aviso.yml").read_text(encoding="utf-8")
        self.assertIn("github.event.sender.login == vars.AGENT_CORE_CONTA_AGENTES", wf)
        self.assertIn("secrets.TELEGRAM_BOT_TOKEN", wf)
        self.assertIn("secrets.TELEGRAM_CHAT_ID", wf)
        self.assertIn("pull_request_target", wf)
        self.assertNotIn("${{ github.event.pull_request.head", wf)  # nenhum código do PR
        self.assertNotIn("airbruno", wf.lower())




class TestGitHubCru(unittest.TestCase):
    """O config.md vem cru (raw+json): volta como texto, sem passar pelo json.loads."""

    def test_arquivo_cru_volta_como_texto(self):
        class Resposta:
            def __init__(self, corpo):
                self.corpo = corpo

            def read(self):
                return self.corpo.encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        pedidos = []

        def abrir(req, timeout=None):
            pedidos.append(req.get_header("Accept"))
            return Resposta("projeto: app\nauto-merge: sim\n" if "contents" in req.full_url else '{"number": 3}')
        original = aviso.urllib.request.urlopen
        aviso.urllib.request.urlopen = abrir
        try:
            gh = aviso.GitHub(REPO, "token-exemplo")
            self.assertEqual(gh.arquivo("config.md", "main"), "projeto: app\nauto-merge: sim\n")
            self.assertEqual(gh.get("/issues/3"), {"number": 3})
        finally:
            aviso.urllib.request.urlopen = original
        self.assertEqual(pedidos, ["application/vnd.github.raw+json", "application/vnd.github+json"])


if __name__ == "__main__":
    unittest.main()
