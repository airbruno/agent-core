import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("ao_vivo", ADAPTADOR / "ao-vivo.py")
av = importlib.util.module_from_spec(spec)
spec.loader.exec_module(av)

T0 = 1_765_000_000.0


def ev(nome, **campos):
    return {"session_id": "abcdef1234567890", "hook_event_name": nome, **campos}


class TestAplicar(unittest.TestCase):
    def sessao(self):
        e = av.estado_novo("abcdef1234567890", T0)
        av.aplicar(e, ev("SessionStart", source="startup"), T0)
        return e

    def test_feature_com_subagentes(self):
        e = self.sessao()
        self.assertEqual(e["estado"], "ocioso")
        self.assertTrue(av.aplicar(e, ev("UserPromptSubmit", prompt="/feature Escala em cartões"), T0 + 1))
        self.assertEqual((e["papel"], e["estado"]), ("orquestrador", "rodando"))
        av.aplicar(e, ev("PreToolUse", tool_name="Agent", tool_use_id="toolu_01AAA",
                         tool_input={"subagent_type": "implementador", "description": "Tarefa #420",
                                     "prompt": "Issue mãe: #419. Implemente a tarefa #420."}), T0 + 2)
        av.aplicar(e, ev("PreToolUse", tool_name="Agent", tool_use_id="toolu_01BBB",
                         tool_input={"subagent_type": "revisor", "description": "Revisar PR", "prompt": "PR #425 da tarefa"}), T0 + 3)
        self.assertEqual(e["feature"], 419)
        self.assertEqual([(a["agente"], a["alvo"], a["estado"]) for a in e["agentes"]],
                         [("implementador", "#420", "rodando"), ("revisor", "#425", "rodando")])
        # Ferramenta dentro do subagente: vai para a execução do tipo, quando só há uma rodando.
        self.assertFalse(av.aplicar(e, ev("PostToolUse", tool_name="Edit", agent_type="implementador"), T0 + 4))
        self.assertEqual(e["agentes"][0]["ultimaFerramenta"], "Edit")
        self.assertEqual(e["ultima"]["agente"], "implementador")
        self.assertEqual(e["ferramentas"], {"Edit": 1})
        av.aplicar(e, ev("PostToolUse", tool_name="Agent", tool_use_id="toolu_01AAA",
                         tool_response={"status": "completed", "totalTokens": 51234, "totalToolUseCount": 37}), T0 + 60)
        a = e["agentes"][0]
        self.assertEqual((a["estado"], a["tokens"], a["ferramentas"]), ("concluido", 51234, 37))
        self.assertIsNotNone(a["fim"])
        # Pedido de permissão: esperando você, com o motivo.
        av.aplicar(e, ev("Notification", message="Claude needs your permission to use Bash"), T0 + 61)
        self.assertEqual(e["estado"], "esperando-voce")
        self.assertIn("permission", e["motivo"])
        # Fim do turno: o subagente em primeiro plano que ficou aberto foi interrompido.
        av.aplicar(e, ev("Stop"), T0 + 70)
        self.assertEqual(e["estado"], "ocioso")
        self.assertEqual(e["agentes"][1]["estado"], "interrompido")
        av.aplicar(e, ev("SessionEnd", reason="logout"), T0 + 80)
        self.assertEqual((e["estado"], e["motivo"]), ("encerrada", "logout"))

    def test_subagente_em_segundo_plano(self):
        e = self.sessao()
        av.aplicar(e, ev("PreToolUse", tool_name="Task", tool_use_id="toolu_9",
                         tool_input={"subagent_type": "bibliotecario-de-registro", "description": "Registrar", "run_in_background": True}), T0)
        av.aplicar(e, ev("PostToolUse", tool_name="Task", tool_use_id="toolu_9",
                         tool_response={"status": "async_launched", "agentId": "ag_7"}), T0 + 1)
        self.assertEqual(e["agentes"][0]["estado"], "rodando")
        av.aplicar(e, ev("Stop"), T0 + 2)
        self.assertEqual(e["agentes"][0]["estado"], "rodando")
        av.aplicar(e, ev("SubagentStop", agent_id="ag_7", agent_type="bibliotecario-de-registro"), T0 + 30)
        self.assertEqual(e["agentes"][0]["estado"], "concluido")

    def test_ocioso_pelo_aviso_de_espera(self):
        e = self.sessao()
        av.aplicar(e, ev("Notification", message="Claude is waiting for your input", notification_type="idle_prompt"), T0)
        self.assertEqual(e["estado"], "ocioso")

    def test_guarda_no_maximo_trinta_execucoes(self):
        e = self.sessao()
        for i in range(40):
            av.aplicar(e, ev("PreToolUse", tool_name="Agent", tool_use_id=f"t{i}", tool_input={"subagent_type": "revisor"}), T0 + i)
        self.assertEqual(len(e["agentes"]), av.MAX_EXECUCOES)


class TestComentario(unittest.TestCase):
    def test_corpo_sem_campos_locais(self):
        e = av.estado_novo("abcdef1234567890", T0)
        av.aplicar(e, ev("PreToolUse", tool_name="Agent", tool_use_id="x", tool_input={"subagent_type": "revisor"}), T0)
        e["_comentario"] = 99
        corpo = av.corpo_do_comentario(e)
        self.assertTrue(corpo.startswith(av.MARCADOR))
        self.assertIn("rodando: revisor", corpo)
        dados = json.loads(re.search(r"```json\n(.*)\n```", corpo, re.S).group(1))
        self.assertEqual(dados["v"], 1)
        self.assertEqual(dados["sessao"], "abcdef12")
        self.assertFalse([k for k in dados if k.startswith("_")])
        self.assertFalse([k for k in dados["agentes"][0] if k.startswith("_")])

    def test_repo_do_remoto(self):
        self.assertEqual(av.repo_do_remoto("https://github.com/airbruno/logbook.git"), "airbruno/logbook")
        self.assertEqual(av.repo_do_remoto("git@github.com:airbruno/agent-core.git\n"), "airbruno/agent-core")
        self.assertEqual(av.repo_do_remoto("http://local_proxy@127.0.0.1:1234/git/airbruno/logbook"), "airbruno/logbook")
        self.assertIsNone(av.repo_do_remoto("https://gitlab.com/x/y.git"))

    def test_tokens_da_transcricao(self):
        pasta = Path(tempfile.mkdtemp())
        try:
            linhas = [
                {"type": "user", "message": {"role": "user", "content": "oi"}},
                {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}}},
                {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 5, "cache_read_input_tokens": 100}}},
                {"type": "assistant", "message": {"id": "m2", "usage": {"input_tokens": 3, "output_tokens": 7, "cache_creation_input_tokens": 20}}},
            ]
            (pasta / "t.jsonl").write_text("\n".join(json.dumps(l) for l in linhas) + "\nlixo\n")
            self.assertEqual(av.tokens_da_transcricao(pasta / "t.jsonl"), {"entrada": 13, "saida": 12, "cache": 120})
            self.assertIsNone(av.tokens_da_transcricao(pasta / "nao-existe.jsonl"))
        finally:
            shutil.rmtree(pasta)


class TestGancho(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.disparos = []

    def tearDown(self):
        shutil.rmtree(self.pasta)

    def rodar(self, evento, t):
        av.gancho(evento, pasta=self.pasta, t=t, disparar=self.disparos.append)

    def test_um_envio_por_vez_e_batimento(self):
        self.rodar(ev("SessionStart", source="startup"), T0)
        self.rodar(ev("UserPromptSubmit", prompt="oi"), T0 + 1)
        self.assertEqual(len(self.disparos), 1)  # o segundo evento entra no envio já disparado
        estado = json.loads((self.pasta / "abcdef1234567890.json").read_text())
        self.assertEqual(estado["_versao"], 2)
        # Ferramenta comum, logo depois de um envio: não pede envio novo.
        estado["_enviando"], estado["_enviada"], estado["_enviadoEm"] = 0, 2, T0 + 2
        (self.pasta / "abcdef1234567890.json").write_text(json.dumps(estado))
        self.rodar(ev("PostToolUse", tool_name="Read"), T0 + 3)
        self.assertEqual(len(self.disparos), 1)
        # Passado o intervalo do batimento, pede.
        self.rodar(ev("PostToolUse", tool_name="Read"), T0 + 3 + av.BATIMENTO_S)
        self.assertEqual(len(self.disparos), 2)

    def test_sem_sessao_nao_faz_nada(self):
        av.gancho({"hook_event_name": "Stop"}, pasta=self.pasta, t=T0, disparar=self.disparos.append)
        self.assertEqual(list(self.pasta.iterdir()), [])

    def test_main_nunca_falha(self):
        # Sem estado gravado, o envio para antes de qualquer acesso à rede.
        chamadas = []
        original, av.gh = av.gh, lambda *a, **k: chamadas.append(a)
        try:
            self.assertEqual(av.main(["--enviar", str(self.pasta / "nada.json")]), 0)
        finally:
            av.gh = original
        self.assertEqual(chamadas, [])

    def test_envio_publica_e_guarda_o_comentario(self):
        self.rodar(ev("SessionStart", source="startup"), T0)
        caminho = self.pasta / "abcdef1234567890.json"
        pedidos = []

        def gh_falso(args, entrada=None):
            pedidos.append((args, entrada))
            if "issues?labels=" in args[0]:
                return [{"number": 7}]
            if "comments?since=" in args[0]:
                return []
            return {"id": 555}

        originais = (av.gh, av.descobrir_repo, av.shutil.which, av.JUNTAR_S)
        av.gh, av.descobrir_repo, av.shutil.which, av.JUNTAR_S = gh_falso, lambda *_: "airbruno/demo", lambda _: "/usr/bin/gh", 0
        try:
            av.enviar(caminho)
            self.rodar(ev("UserPromptSubmit", prompt="oi"), T0 + 1)
            av.enviar(caminho)
        finally:
            av.gh, av.descobrir_repo, av.shutil.which, av.JUNTAR_S = originais
        caminhos = [p[0][0] for p in pedidos]
        self.assertEqual(caminhos[0], "repos/airbruno/demo/issues?labels=agent-core:ao-vivo&state=open&sort=created&direction=asc&per_page=1")
        self.assertTrue(caminhos[1].startswith("repos/airbruno/demo/issues/7/comments?since="))
        self.assertEqual(caminhos[2:], ["repos/airbruno/demo/issues/7/comments", "repos/airbruno/demo/issues/comments/555"])
        self.assertIn("PATCH", pedidos[3][0])
        estado = json.loads(caminho.read_text())
        self.assertEqual((estado["_comentario"], estado["_enviada"], estado["_versao"], estado["_enviando"]), (555, 2, 2, 0))

    def test_reinicio_reaproveita_o_comentario_da_sessao(self):
        # Na nuvem o estado local some quando a máquina reinicia: o envio acha o comentário da mesma sessão.
        self.rodar(ev("SessionStart", source="startup"), T0)
        caminho = self.pasta / "abcdef1234567890.json"
        pedidos = []
        outro = {"id": 111, "body": f"{av.MARCADOR}\n**Sessão `zzzzzzzz`** · sessao · ocioso"}
        meu = {"id": 222, "body": f"{av.MARCADOR}\n**Sessão `abcdef12`** · sessao · ocioso"}

        def gh_falso(args, entrada=None):
            pedidos.append((args, entrada))
            if "issues?labels=" in args[0]:
                return [{"number": 7}]
            if "comments?since=" in args[0]:
                return [outro, meu]
            return {"id": 222}

        originais = (av.gh, av.descobrir_repo, av.shutil.which, av.JUNTAR_S)
        av.gh, av.descobrir_repo, av.shutil.which, av.JUNTAR_S = gh_falso, lambda *_: "airbruno/demo", lambda _: "/usr/bin/gh", 0
        try:
            av.enviar(caminho)
        finally:
            av.gh, av.descobrir_repo, av.shutil.which, av.JUNTAR_S = originais
        self.assertEqual(pedidos[-1][0][:3], ["repos/airbruno/demo/issues/comments/222", "-X", "PATCH"])
        self.assertFalse(any(p[0][0] == "repos/airbruno/demo/issues/7/comments" for p in pedidos))
        self.assertEqual(json.loads(caminho.read_text())["_comentario"], 222)



class TestModoGlobal(unittest.TestCase):
    """Sessão que começa fora do projeto (na nuvem, com vários repositórios): o gancho do usuário acha o projeto."""

    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp())
        self.pinos = self.raiz / "pinos"
        for nome, aovivo in [("agent-core", None), ("knowledge-vault", None), ("yield", "sim"), ("outro", "nao")]:
            (self.raiz / nome).mkdir()
            if aovivo:
                (self.raiz / nome / "config.md").write_text(f"projeto: {nome}\nao-vivo: {aovivo}\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.raiz)

    def achar(self, cwd=None, sessao="s1", base=None):
        evento = {"session_id": sessao, "hook_event_name": "SessionStart"}
        if cwd:
            evento["cwd"] = str(cwd)
        return av.projeto_global(evento, base or self.raiz, self.pinos)

    def test_unico_projeto_com_canal_entre_os_repositorios(self):
        self.assertEqual(self.achar(), self.raiz / "yield")

    def test_pela_pasta_atual_e_presa_ao_primeiro(self):
        (self.raiz / "logbook").mkdir()
        (self.raiz / "logbook" / "config.md").write_text("ao-vivo: sim\n", encoding="utf-8")
        self.assertIsNone(self.achar())  # dois com o canal e a sessão na pasta de cima: não chuta
        self.assertEqual(self.achar(cwd=self.raiz / "logbook" / "src"), self.raiz / "logbook")
        # Depois, mesmo trabalhando em outro projeto, a sessão continua publicando no primeiro.
        self.assertEqual(self.achar(cwd=self.raiz / "yield"), self.raiz / "logbook")

    def test_sessao_que_comecou_no_projeto_fica_com_o_gancho_do_projeto(self):
        self.assertIsNone(self.achar(base=self.raiz / "yield"))

    def test_sem_projeto_com_canal_nao_publica(self):
        (self.raiz / "yield" / "config.md").write_text("ao-vivo: nao\n", encoding="utf-8")
        self.assertIsNone(self.achar())
        disparos = []
        av.gancho({"session_id": "s2", "hook_event_name": "Stop", "cwd": str(self.raiz)}, t=T0,
                  disparar=disparos.append, modo_global=True)
        self.assertEqual(disparos, [])

    def test_gancho_global_grava_no_projeto_achado(self):
        originais = (av.projeto, av.PINOS)
        av.projeto, av.PINOS = (lambda: self.raiz), self.pinos
        disparos = []
        try:
            av.gancho({"session_id": "s3", "hook_event_name": "SessionStart", "source": "startup", "cwd": str(self.raiz)},
                      t=T0, disparar=disparos.append, modo_global=True)
        finally:
            av.projeto, av.PINOS = originais
        caminho = self.raiz / "yield" / ".agent-core" / "ao-vivo" / "s3.json"
        self.assertEqual(disparos, [caminho])
        self.assertEqual(av.raiz_do_estado(caminho), (self.raiz / "yield").resolve())


spec_inst = importlib.util.spec_from_file_location("instalar_global", ADAPTADOR / "instalar-global.py")
inst = importlib.util.module_from_spec(spec_inst)
spec_inst.loader.exec_module(inst)


class TestInstalarGlobal(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.pasta)

    def test_instala_sem_mexer_no_resto_e_remove(self):
        outro = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo meu"}]}
        (self.pasta / "settings.json").write_text(json.dumps({"model": "x", "hooks": {"PreToolUse": [outro]}}), encoding="utf-8")
        inst.instalar(self.pasta)
        inst.instalar(self.pasta)  # de novo: não duplica
        dados = json.loads((self.pasta / "settings.json").read_text())
        self.assertEqual(dados["model"], "x")
        self.assertEqual(set(dados["hooks"]), set(inst.gerar.EVENTOS_AO_VIVO))
        self.assertEqual(dados["hooks"]["PreToolUse"][0], outro)
        self.assertEqual(len(dados["hooks"]["PreToolUse"]), 2)
        self.assertEqual(dados["hooks"]["PreToolUse"][1]["matcher"], "Agent|Task")
        cmd = dados["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertTrue(cmd.endswith('agent-core-ao-vivo.py" --global'), cmd)
        self.assertTrue((self.pasta / "hooks" / "agent-core-ao-vivo.py").is_file())
        inst.instalar(self.pasta, remover=True)
        dados = json.loads((self.pasta / "settings.json").read_text())
        self.assertEqual(dados["hooks"], {"PreToolUse": [outro]})
        self.assertFalse((self.pasta / "hooks" / "agent-core-ao-vivo.py").exists())

    def test_sem_settings_cria(self):
        inst.instalar(self.pasta / "nova")
        self.assertIn("SessionEnd", json.loads((self.pasta / "nova" / "settings.json").read_text())["hooks"])

if __name__ == "__main__":
    unittest.main()
