import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent


def carregar(nome, arquivo):
    spec = importlib.util.spec_from_file_location(nome, ADAPTADOR / arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


gerar = carregar("gerar", "gerar.py")


class TestLeitorYaml(unittest.TestCase):
    def test_mapas_listas_e_via(self):
        texto = (
            'papel: "Um texto: com dois pontos."\n'
            "recebe:\n  descricao: x\n  contratos:\n    - contratos/a.md\n"
            "permissoes:\n  permitido:\n    - ler: vault\n    - escrever: vault\n      via: pr\n  negado: []\n"
        )
        y = gerar.ler_yaml_restrito(texto, "t")
        self.assertEqual(y["papel"], "Um texto: com dois pontos.")
        self.assertEqual(y["recebe"]["contratos"], ["contratos/a.md"])
        self.assertEqual(y["permissoes"]["permitido"][1], {"escrever": "vault", "via": "pr"})
        self.assertEqual(y["permissoes"]["negado"], [])

    def test_recusa_fora_do_formato(self):
        for ruim in ["a: b: c\n", "a: {x: 1}\n", "a:\n\tb: c\n", "a: 1\na: 2\n", "a:\n"]:
            with self.assertRaises(gerar.ErroGerador, msg=ruim):
                gerar.ler_yaml_restrito(ruim, "t")


class TestFichas(unittest.TestCase):
    def test_sete_fichas_validas_e_traduzidas(self):
        fichas = gerar.ler_fichas()
        self.assertEqual(len(fichas), 9)
        traducao = gerar.ler_traducao()
        for f in fichas:
            ferramentas, negadas, _ = gerar.traduzir_permissoes(f, traducao)
            self.assertTrue(ferramentas, f["agente"])
            self.assertFalse(set(ferramentas) & set(negadas), f["agente"])

    def test_orquestrador_aciona_e_nao_edita(self):
        f = {x["agente"]: x for x in gerar.ler_fichas()}["orquestrador"]
        ferramentas, negadas, _ = gerar.traduzir_permissoes(f, gerar.ler_traducao())
        self.assertIn("Agent", ferramentas)
        self.assertNotIn("Edit", ferramentas)
        self.assertIn("Edit", negadas)

    def test_so_orquestrador_pode_mesclar(self):
        podem = [f["agente"] for f in gerar.ler_fichas() if any(p.startswith("fazer-merge:") for p in f["permitido"])]
        self.assertEqual(podem, ["orquestrador"])


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.dir)

    def escrever(self, texto):
        (self.dir / "config.md").write_text(texto, encoding="utf-8")
        return self.dir / "config.md"

    def test_exemplo(self):
        cfg, _ = gerar.ler_config(self.escrever((ADAPTADOR / "testes" / "config-exemplo.md").read_text()))
        self.assertEqual(cfg["pastas-sem-build"], ["docs", ".claude"])
        modelos = gerar.modelos_aplicados(cfg, gerar.ler_traducao())
        self.assertEqual(modelos, {"rapido": "haiku", "equilibrado": "sonnet", "forte": "opus"})

    def test_sobrescreve_modelo(self):
        cfg, _ = gerar.ler_config(self.escrever(
            "projeto: x\nplataforma: claude-code\nversao-agent-core: v1\nbranch-principal: main\nmodelo-rapido: sonnet\n"))
        self.assertEqual(gerar.modelos_aplicados(cfg, gerar.ler_traducao())["rapido"], "sonnet")

    def test_recusa(self):
        casos = [
            "projeto: x\nplataforma: claude-code\nversao-agent-core: v1\n",  # sem branch-principal
            "projeto: x\nplataforma: outra\nversao-agent-core: v1\nbranch-principal: main\n",
            "projeto: x\nplataforma: claude-code\nversao-agent-core: v1\nbranch-principal: main\ninventado: 1\n",
        ]
        for texto in casos:
            with self.assertRaises(gerar.ErroGerador, msg=texto):
                gerar.ler_config(self.escrever(texto))


class TestGeracao(unittest.TestCase):
    def setUp(self):
        self.proj = Path(tempfile.mkdtemp())
        shutil.copyfile(ADAPTADOR / "testes" / "config-exemplo.md", self.proj / "config.md")

    def tearDown(self):
        shutil.rmtree(self.proj)

    def rodar(self, **kw):
        return gerar.gerar(self.proj, checar_versao=False, saida=lambda *_: None, **kw)

    def test_gera_tudo(self):
        m = self.rodar()
        agentes = sorted(p.name for p in (self.proj / ".claude" / "agents").glob("*.md"))
        self.assertEqual(len(agentes), 9)
        impl = (self.proj / ".claude" / "agents" / "implementador.md").read_text()
        self.assertTrue(impl.startswith("---\nname: implementador\n"))
        self.assertIn("model: sonnet\n", impl)
        self.assertIn("disallowedTools: mcp__github__merge_pull_request\n", impl)
        self.assertIn("### Contrato: sub-issue (tarefa)", impl)
        self.assertIn("comando-testar: swift test", impl)
        self.assertEqual(m["agentes"]["bibliotecario-de-consulta"]["modelo"], "haiku")
        s = json.loads((self.proj / ".claude" / "settings.json").read_text())
        self.assertIn("Bash(git push origin main *)", s["permissions"]["deny"])
        cmd = s["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertIn("--podem-mesclar orquestrador", cmd)
        matcher = s["hooks"]["PreToolUse"][0]["matcher"]
        for ferramenta in ["Bash", "mcp__github__merge_pull_request", "mcp__github__update_pull_request",
                           "mcp__github__create_or_update_file", "mcp__github__push_files",
                           "mcp__github__delete_file", "mcp__github__issue_write", "mcp__github__label_write",
                           "mcp__plugin_github_github__merge_pull_request"]:
            self.assertRegex(ferramenta, f"^(?:{matcher})$", ferramenta)
        for ferramenta in ["Edit", "Write", "MultiEdit", "NotebookEdit"]:
            self.assertRegex(ferramenta, f"^(?:{matcher})$", ferramenta)
        for ferramenta in ["Read", "Glob", "Grep", "WebFetch"]:
            self.assertNotRegex(ferramenta, f"^(?:{matcher})$", ferramenta)
        self.assertEqual(s["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"], gerar.TIMEOUT_GANCHO)
        self.assertTrue((self.proj / ".claude" / "hooks" / gerar.NOME_GANCHO).is_file())

    def test_preserva_settings_e_e_idempotente(self):
        pasta = self.proj / ".claude"
        pasta.mkdir()
        (pasta / "settings.json").write_text(json.dumps({
            "permissions": {"allow": ["Bash(ls)"], "deny": ["Bash(rm -rf *)"]},
            "hooks": {"PreToolUse": [{"matcher": "Edit", "hooks": [{"type": "command", "command": "outro"}]}]},
        }))
        self.rodar()
        self.rodar()
        s = json.loads((pasta / "settings.json").read_text())
        self.assertEqual(s["permissions"]["allow"], ["Bash(ls)"])
        self.assertEqual(s["permissions"]["deny"].count("Bash(git push origin main *)"), 1)
        self.assertIn("Bash(rm -rf *)", s["permissions"]["deny"])
        self.assertEqual(len(s["hooks"]["PreToolUse"]), 2)

    def test_atualiza_matcher_antigo(self):
        pasta = self.proj / ".claude"
        pasta.mkdir()
        antigo = gerar.comando_gancho("main", ["orquestrador"])
        (pasta / "settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [
            {"matcher": "Bash|mcp__github__merge_pull_request", "hooks": [{"type": "command", "command": antigo}]}]}}))
        self.rodar()
        grupos = json.loads((pasta / "settings.json").read_text())["hooks"]["PreToolUse"]
        self.assertEqual([g["matcher"] for g in grupos], [gerar.MATCHER_GANCHO])
        self.assertEqual(grupos[0]["hooks"][0].get("timeout"), gerar.TIMEOUT_GANCHO)

    def test_troca_de_branch_principal_remove_regras_antigas(self):
        self.rodar()
        cfg = (self.proj / "config.md").read_text().replace("branch-principal: main", "branch-principal: trunk")
        (self.proj / "config.md").write_text(cfg)
        self.rodar()
        deny = json.loads((self.proj / ".claude" / "settings.json").read_text())["permissions"]["deny"]
        self.assertEqual(deny, ["Bash(git push origin trunk *)", "Bash(git push origin HEAD:trunk *)"])

    def test_nao_sobrescreve_agente_escrito_a_mao(self):
        pasta = self.proj / ".claude" / "agents"
        pasta.mkdir(parents=True)
        (pasta / "revisor.md").write_text("feito à mão")
        with self.assertRaises(gerar.ErroGerador):
            self.rodar()
        self.assertEqual((pasta / "revisor.md").read_text(), "feito à mão")
        self.rodar(substituir=True)
        self.assertIn(gerar.MARCADOR, (pasta / "revisor.md").read_text())

    def test_comando_feature_vault_e_gitignore(self):
        m = self.rodar()
        cmd = (self.proj / ".claude" / "commands" / "feature.md").read_text()
        self.assertTrue(cmd.startswith("---\ndescription:"))
        self.assertIn("$ARGUMENTS", cmd)
        self.assertIn(gerar.MARCADOR, cmd)
        self.assertNotIn("{marcador}", cmd)
        s = json.loads((self.proj / ".claude" / "settings.json").read_text())
        inicio = s["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        self.assertIn("--repositorio airbruno/knowledge-vault", inicio)
        self.assertTrue((self.proj / ".claude" / "hooks" / gerar.NOME_GANCHO_VAULT).is_file())
        consulta = (self.proj / ".claude" / "agents" / "bibliotecario-de-consulta.md").read_text()
        self.assertIn("`.vault/`", consulta)
        self.assertNotIn("`.vault/`", (self.proj / ".claude" / "agents" / "revisor.md").read_text())
        ignore = (self.proj / ".gitignore").read_text().splitlines()
        self.assertIn(".vault/", ignore)
        self.assertIn(".agent-core/", ignore)
        self.assertIn(".claude/commands/feature.md", m["arquivos"])
        self.rodar()
        self.assertEqual((self.proj / ".gitignore").read_text().count(".vault/"), 1)

    def test_sem_vault_tira_o_gancho(self):
        self.rodar()
        cfg = (self.proj / "config.md").read_text().replace("repositorio-de-conhecimento: airbruno/knowledge-vault\n", "")
        (self.proj / "config.md").write_text(cfg)
        self.rodar()
        s = json.loads((self.proj / ".claude" / "settings.json").read_text())
        self.assertNotIn("SessionStart", s["hooks"])
        consulta = (self.proj / ".claude" / "agents" / "bibliotecario-de-consulta.md").read_text()
        self.assertIn("não há vault configurado", consulta)

    def test_preserva_outro_gancho_de_inicio(self):
        pasta = self.proj / ".claude"
        pasta.mkdir()
        (pasta / "settings.json").write_text(json.dumps({"hooks": {"SessionStart": [
            {"matcher": "startup|resume", "hooks": [{"type": "command", "command": "python3 agent-core-inicio.py"}]}]}}))
        self.rodar()
        self.rodar()
        inicio = json.loads((pasta / "settings.json").read_text())["hooks"]["SessionStart"]
        self.assertEqual(len(inicio), 2)
        self.assertIn("agent-core-inicio.py", inicio[0]["hooks"][0]["command"])

    def test_nao_sobrescreve_comando_escrito_a_mao(self):
        pasta = self.proj / ".claude" / "commands"
        pasta.mkdir(parents=True)
        (pasta / "feature.md").write_text("feito à mão")
        with self.assertRaises(gerar.ErroGerador):
            self.rodar()

    def test_checa_versao(self):
        with self.assertRaises(gerar.ErroGerador):
            gerar.gerar(self.proj, checar_versao=True, saida=lambda *_: None,
                        raiz=Path(tempfile.gettempdir()) / "nao-e-repositorio")


if __name__ == "__main__":
    unittest.main()
