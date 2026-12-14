import importlib.util
import json
import re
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

    def test_merge_sob_condicao_so_do_orquestrador_no_pr_final(self):
        verbos, _ = gerar.ler_esquema()
        self.assertIn("fazer-merge-sob-condicao", verbos)
        fichas = {f["agente"]: f for f in gerar.ler_fichas()}
        com = {nome: [p for p in f["permitido"] if p.startswith("fazer-merge-sob-condicao:")] for nome, f in fichas.items()}
        self.assertEqual({n: p for n, p in com.items() if p}, {"orquestrador": ["fazer-merge-sob-condicao:pr-final"]})
        orq = fichas["orquestrador"]
        self.assertIn("fazer-merge:branch-principal", orq["negado"])
        ferramentas = gerar.ler_traducao()["permitido"]["fazer-merge-sob-condicao:pr-final"]
        self.assertNotIn("mcp__github__merge_pull_request", ferramentas)

    def test_revisores_leem_e_comentam_no_pr_final(self):
        fichas = {f["agente"]: f for f in gerar.ler_fichas()}
        for nome in ["revisor", "seguranca", "juridico"]:
            for p in ["ler:pr-final", "ler:issue-mae", "comentar:pr-final"]:
                self.assertIn(p, fichas[nome]["permitido"], nome)
            self.assertIn("Revisão do PR final", fichas[nome]["corpo"], nome)
        self.assertIn("Tópicos: nenhum|<tópicos>", fichas["orquestrador"]["corpo"])
        for nome in ["revisor", "seguranca", "juridico", "orquestrador", "revisor-de-plano"]:
            self.assertNotIn("Risco:", fichas[nome]["corpo"], nome)

    def test_vereditos_do_pr_final_com_linha_fixa(self):
        fichas = {f["agente"]: f for f in gerar.ler_fichas()}
        for nome in ["revisor", "seguranca"]:
            self.assertIn("`Veredito: APROVADO|MUDANÇAS NECESSÁRIAS`", fichas[nome]["corpo"], nome)
        self.assertIn("`Veredito: APROVADO|MUDANÇAS NECESSÁRIAS|DONO DECIDE`", fichas["juridico"]["corpo"])
        self.assertIn("`Jurídico: sim|não`", fichas["revisor"]["corpo"])

    def test_revisor_de_plano_confere_topicos_e_divisao(self):
        corpo = {f["agente"]: f for f in gerar.ler_fichas()}["revisor-de-plano"]["corpo"]
        self.assertIn("linha `Tópicos:`", corpo)
        self.assertIn("tirar uma parte de um tópico", corpo)


class TestEsforco(unittest.TestCase):
    """O campo opcional `esforco` da ficha, depois de `nivel-de-modelo` (fichas/ESQUEMA.md)."""

    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp())
        for pasta in ("fichas", "contratos"):
            shutil.copytree(gerar.RAIZ / pasta, self.raiz / pasta)
        self.revisor = self.raiz / "fichas" / "revisor.md"

    def tearDown(self):
        shutil.rmtree(self.raiz)

    def trocar(self, velho, novo):
        texto = self.revisor.read_text(encoding="utf-8")
        self.assertIn(velho, texto)
        self.revisor.write_text(texto.replace(velho, novo, 1), encoding="utf-8")

    def test_fichas_atuais_sem_esforco(self):
        self.assertFalse(any("esforco" in f for f in gerar.ler_fichas()))

    def test_esforco_valido(self):
        self.trocar("nivel-de-modelo: forte\n", "nivel-de-modelo: forte\nesforco: muito-alto\n")
        revisor = {f["agente"]: f for f in gerar.ler_fichas(self.raiz)}["revisor"]
        self.assertEqual(revisor["esforco"], "muito-alto")
        self.assertEqual(gerar.ler_traducao()["esforcos"]["muito-alto"], "xhigh")

    def test_esforco_fora_da_lista(self):
        self.trocar("nivel-de-modelo: forte\n", "nivel-de-modelo: forte\nesforco: xhigh\n")
        with self.assertRaisesRegex(gerar.ErroGerador, "'esforco' deve ser"):
            gerar.ler_fichas(self.raiz)

    def test_esforco_fora_de_ordem(self):
        self.trocar("nivel-de-modelo: forte\n", "esforco: alto\nnivel-de-modelo: forte\n")
        with self.assertRaisesRegex(gerar.ErroGerador, "nesta ordem"):
            gerar.ler_fichas(self.raiz)

    def test_toda_opcao_tem_traducao(self):
        self.assertEqual(sorted(gerar.ler_traducao()["esforcos"]), sorted(gerar.ESFORCOS))

    def test_gera_effort_no_agente_e_no_manifesto(self):
        self.trocar("nivel-de-modelo: forte\n", "nivel-de-modelo: forte\nesforco: alto\n")
        proj = Path(tempfile.mkdtemp())
        try:
            shutil.copyfile(ADAPTADOR / "testes" / "config-exemplo.md", proj / "config.md")
            m = gerar.gerar(proj, checar_versao=False, raiz=self.raiz, saida=lambda *_: None)
            revisor = (proj / ".claude" / "agents" / "revisor.md").read_text()
            self.assertIn("\nmodel: opus\neffort: high\ntools: ", revisor)
            self.assertNotIn("effort:", (proj / ".claude" / "agents" / "implementador.md").read_text())
            self.assertEqual(m["agentes"]["revisor"]["esforco"], "high")
            self.assertIsNone(m["agentes"]["implementador"]["esforco"])
        finally:
            shutil.rmtree(proj)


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

    BASE = "projeto: x\nplataforma: claude-code\nversao-agent-core: v1\nbranch-principal: main\n"

    def test_campos_do_merge_automatico(self):
        cfg, _ = gerar.ler_config(self.escrever(
            self.BASE + "arquivos-de-risco: package-lock.json\nauto-merge: sim\n"
            "caminhos-financeiro: functions/**, src/features/*/pagamento.ts\ncaminhos-dependencias: package-lock.json\n"
            "caminhos-texto: docs/, docs/**/*.md, README.md\nauto-merge-horario: 22:00-06:00 UTC-3\n"))
        self.assertEqual(cfg["auto-merge"], "sim")
        self.assertEqual(cfg["caminhos-financeiro"], ["functions/**", "src/features/*/pagamento.ts"])
        self.assertEqual(cfg["caminhos-dependencias"], ["package-lock.json"])
        self.assertEqual(cfg["caminhos-texto"], ["docs/", "docs/**/*.md", "README.md"])
        self.assertEqual(cfg["auto-merge-horario"], "22:00-06:00 UTC-3")
        for horario in ["08:00-20:00 UTC", "00:00-23:59 UTC+14", "09:30-18:00 UTC-12"]:
            gerar.ler_config(self.escrever(self.BASE + f"auto-merge-horario: {horario}\n"))
        for valor in ["nao", "texto"]:
            cfg, _ = gerar.ler_config(self.escrever(self.BASE + f"auto-merge: {valor}\n"))
            self.assertEqual(cfg["auto-merge"], valor)
        for topico in gerar.TOPICOS:
            cfg, _ = gerar.ler_config(self.escrever(self.BASE + f"auto-merge: sim\ncaminhos-{topico}: src/x/\n"))
            self.assertEqual(cfg[f"caminhos-{topico}"], ["src/x/"])


    def test_sim_sem_caminhos_do_juridico_avisa_sem_recusar(self):
        cfg, _ = gerar.ler_config(self.escrever(self.BASE + "auto-merge: sim\ncaminhos-financeiro: src/pagamento/\n"))
        avisos = gerar.avisos_merge_automatico(cfg)
        self.assertEqual(len(avisos), 2)
        self.assertTrue(any("caminhos-dados-pessoais" in a for a in avisos))
        self.assertTrue(any("caminhos-juridico-e-regulado" in a for a in avisos))
        cfg, _ = gerar.ler_config(self.escrever(self.BASE + "auto-merge: sim\ncaminhos-dados-pessoais: src/conta/\n"
                                                "caminhos-juridico-e-regulado: src/textos/\n"))
        self.assertEqual(gerar.avisos_merge_automatico(cfg), [])
        for valor in ("texto", "nao"):
            cfg, _ = gerar.ler_config(self.escrever(self.BASE + f"auto-merge: {valor}\n"))
            self.assertEqual(gerar.avisos_merge_automatico(cfg), [])
    def test_recusa_campos_da_regra_antiga_com_a_migracao(self):
        for campo, novo in [("auto-merge-baixo: sim", "auto-merge: texto"), ("auto-merge-medio: sim", "auto-merge: sim"),
                            ("risco-alto-caminhos: src/", "caminhos-<tópico>"),
                            ("risco-baixo-caminhos: docs/", "caminhos-texto")]:
            with self.assertRaisesRegex(gerar.ErroGerador, f"regra antiga.*{re.escape(novo)}", msg=campo):
                gerar.ler_config(self.escrever(self.BASE + campo + "\n"))

    def test_recusa_campos_do_merge_automatico(self):
        casos = [
            ("auto-merge: Sim\n", "'nao', 'texto' ou 'sim'"),
            ("auto-merge: não\n", "'nao', 'texto' ou 'sim'"),
            ("auto-merge:\n", "'nao', 'texto' ou 'sim'"),
            ("auto-merge: medio\n", "'nao', 'texto' ou 'sim'"),
            ("auto-merge: sim\n", "ao menos um campo caminhos-<tópico>"),
            ("auto-merge: sim\ncaminhos-texto: docs/\n", "ao menos um campo caminhos-<tópico>"),
            ("caminhos-financeiros: src/\n", "campo desconhecido"),
            ("caminhos-saude: src/\n", "campo desconhecido"),
            ("caminhos-texto: **\n", "amplo demais"),
            ("caminhos-texto: *\n", "amplo demais"),
            ("caminhos-texto: *.md\n", "amplo demais"),
            ("caminhos-texto: docs, **/*.md\n", "amplo demais"),
            ("caminhos-financeiro: /etc/x\n", "caminho fora do formato"),
            ("caminhos-financeiro: ../fora\n", "caminho fora do formato"),
            ("caminhos-dados-pessoais: a//b\n", "caminho fora do formato"),
            ("caminhos-financeiro: src/**.ts\n", "caminho fora do formato"),
            ("caminhos-financeiro: src/?.ts\n", "caminho fora do formato"),
            ("caminhos-texto: docs/{a,b}\n", "caminho fora do formato"),
            ("caminhos-efeito-externo: a\\b\n", "caminho fora do formato"),
            ("auto-merge-horario: 8:00-20:00 UTC-3\n", "HH:MM-HH:MM UTC"),
            ("auto-merge-horario: 08:00-24:00 UTC\n", "HH:MM-HH:MM UTC"),
            ("auto-merge-horario: 08:00-20:00\n", "HH:MM-HH:MM UTC"),
            ("auto-merge-horario: 08:00-20:00 BRT\n", "HH:MM-HH:MM UTC"),
            ("auto-merge-horario: 08:00-20:00 UTC-15\n", "HH:MM-HH:MM UTC"),
            ("auto-merge-horario: 08:00-08:00 UTC\n", "início e fim iguais"),
        ]
        for extra, motivo in casos:
            with self.assertRaisesRegex(gerar.ErroGerador, re.escape(motivo), msg=extra):
                gerar.ler_config(self.escrever(self.BASE + extra))

    def test_recusa_caminho_de_texto_na_lista_fixa(self):
        for caminho in [".claude/", ".Claude/skills/x.md", "docs/.claude/", ".github/**/*.md", "CLAUDE.md",
                        "docs/Agents.md", ".mcp.json", "config.md", "ci_scripts/", "app/ci_scripts/notas.md",
                        ".husky/", ".githooks/", ".vscode/", ".devcontainer/", ".gitattributes", ".gitmodules",
                        ".npmrc", ".agent-core/", "docs/requirements-dev.txt", "docs/constraints.txt",
                        "docs/CMakeLists.txt"]:
            with self.assertRaisesRegex(gerar.ErroGerador, "lista fixa do tópico governanca-dos-agentes|manifesto",
                                        msg=caminho):
                gerar.ler_config(self.escrever(self.BASE + f"caminhos-texto: {caminho}\n"))
        cfg, _ = gerar.ler_config(self.escrever(self.BASE + "caminhos-texto: docs/, docs/config.md, notas/\n"))
        self.assertEqual(cfg["caminhos-texto"], ["docs/", "docs/config.md", "notas/"])

    def test_contrato_traz_a_lista_fixa_e_o_exemplo_novo(self):
        raiz = ADAPTADOR.parent.parent
        contrato = (raiz / "docs" / "CONTRATO.md").read_text(encoding="utf-8")
        secao = contrato.split("Lista fixa do tópico governanca-dos-agentes", 1)[1].split("\n\n", 2)[1]
        for nome in gerar.FIXA_PASTAS + gerar.FIXA_ARQUIVOS_EM_QUALQUER_PASTA + gerar.FIXA_ARQUIVOS_NA_RAIZ:
            self.assertIn(nome, secao, nome)
        resultado = (raiz / "contratos" / "resultado.md").read_text(encoding="utf-8")
        for nome in gerar.FIXA_PASTAS + gerar.FIXA_ARQUIVOS_EM_QUALQUER_PASTA + gerar.FIXA_ARQUIVOS_NA_RAIZ:
            self.assertIn(nome, resultado, nome)
        exemplo = contrato.split("Exemplo ilustrativo de cabeçalho", 1)[1].split("```", 2)[1]
        for campo in ["auto-merge", "caminhos-texto", "caminhos-financeiro"]:
            self.assertIn(f"\n{campo}: ", exemplo, campo)
        for campo in gerar.CAMPOS_ANTIGOS:
            self.assertNotIn(f"\n{campo}: ", exemplo, campo)
        # A lista de tópicos do contrato é a do gerador, na mesma ordem.
        lista = contrato.split("### Tópicos sensíveis", 1)[1].split("\n### ", 1)[0]
        self.assertEqual(re.findall(r"^\| `([a-z-]+)` \|", lista, re.M), gerar.TOPICOS)
        # auto-merge-horario fica sem uso (decisão do dono, #9): o exemplo não o sugere.
        self.assertNotIn("\nauto-merge-horario: ", exemplo)

    def test_contrato_e_setup_descrevem_os_campos(self):
        raiz = ADAPTADOR.parent.parent
        contrato = (raiz / "docs" / "CONTRATO.md").read_text(encoding="utf-8")
        secao = contrato.split("## config.md", 1)[1].split("\n## ", 1)[0]
        tabela = []
        for linha in secao.splitlines():
            if linha.startswith("| `"):
                tabela += [c for c in linha.split("|")[1].replace("`", "").replace(",", " ").split()]
        self.assertEqual(sorted(tabela), sorted(gerar.CAMPOS_CONFIG))

        def perguntas(texto):
            return [l for l in texto.splitlines() if l[:2] in {f"{n}." for n in range(1, 10)}]

        setup = contrato.split("## Setup de um projeto", 1)[1].split("\n## ", 1)[0]
        lista = (raiz / "setup" / "perguntas.md").read_text(encoding="utf-8")
        self.assertEqual(perguntas(setup), perguntas(lista))
        self.assertEqual(len(perguntas(lista)), 7)
        self.assertIn("Sete perguntas", setup)
        self.assertIn("Sete perguntas", lista)
        self.assertIn("merge automático", perguntas(lista)[5].lower())
        self.assertIn("aviso ao dono", perguntas(lista)[6].lower())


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

    def test_scripts_novos_e_comando_diagnostico(self):
        m = self.rodar()
        hooks = self.proj / ".claude" / "hooks"
        for nome, origem in ((gerar.NOME_VEREDITO, "veredito.py"), (gerar.NOME_DIAGNOSTICO, "diagnostico.py"),
                             (gerar.NOME_CONSOLIDAR, "consolidar.py")):
            destino = hooks / nome
            self.assertEqual(destino.read_text(), (ADAPTADOR / origem).read_text(), nome)
            self.assertTrue(destino.stat().st_mode & 0o100, nome)
            self.assertIn(f".claude/hooks/{nome}", m["arquivos"])
        diag = (self.proj / ".claude" / "commands" / "diagnostico.md").read_text()
        self.assertIn(gerar.MARCADOR, diag)
        self.assertIn("comando-diagnostico.md", diag)
        self.assertIn(".claude/commands/diagnostico.md", m["arquivos"])

    def test_validador_so_para_quem_publica_veredito(self):
        self.rodar()
        agentes = self.proj / ".claude" / "agents"
        for nome, tipo in (("revisor", "revisor"), ("juridico", "juridico"), ("seguranca", "seguranca")):
            texto = (agentes / f"{nome}.md").read_text()
            self.assertIn("## Ambiente (adaptador do Claude Code)", texto, nome)
            self.assertIn(f"{gerar.NOME_VEREDITO}\" {tipo} --pr-final --sha", texto, nome)
            self.assertIn(f"--body-file \"$CLAUDE_PROJECT_DIR/.agent-core/veredito-{tipo}-<n>.md\"", texto, nome)
        for nome in ("implementador", "orquestrador", "revisor-de-plano"):
            self.assertNotIn(gerar.NOME_VEREDITO, (agentes / f"{nome}.md").read_text(), nome)
        mantenedor = (agentes / "mantenedor-diario.md").read_text()
        self.assertIn(gerar.NOME_CONSOLIDAR, mantenedor)
        self.assertIn(".vault/", (agentes / "bibliotecario-de-registro.md").read_text(), "o texto do vault continua")
        self.assertNotIn(gerar.NOME_CONSOLIDAR, (agentes / "bibliotecario-de-registro.md").read_text())

    def test_campos_do_merge_automatico_nao_mudam_a_geracao(self):
        exemplo = (self.proj / "config.md").read_text()
        self.assertIn("auto-merge: nao\n", exemplo)
        com = self.rodar()
        sem_texto = "".join(l for l in exemplo.splitlines(keepends=True)
                            if not l.startswith(("auto-merge", "caminhos-")))
        self.assertNotIn("auto-merge", sem_texto)
        self.assertNotIn("caminhos-", sem_texto)
        (self.proj / "config.md").write_text(sem_texto)
        sem = self.rodar()
        self.assertEqual(com, sem)
        settings = json.loads((self.proj / ".claude" / "settings.json").read_text())
        self.assertIn("--podem-mesclar orquestrador", settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertNotIn("fazer-merge-sob-condicao", settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])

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

    def ligar_ao_vivo(self, valor="sim"):
        cfg = (self.proj / "config.md").read_text().replace("branch-principal: main\n", f"branch-principal: main\nao-vivo: {valor}\n")
        (self.proj / "config.md").write_text(cfg)

    def test_ao_vivo_registra_o_gancho_em_cada_evento(self):
        self.rodar()
        s = json.loads((self.proj / ".claude" / "settings.json").read_text())
        self.assertFalse([e for e, gs in s["hooks"].items() for g in gs for h in g["hooks"] if gerar.NOME_GANCHO_AO_VIVO in h["command"]])
        self.ligar_ao_vivo()
        m = self.rodar()
        self.rodar()  # idempotente
        s = json.loads((self.proj / ".claude" / "settings.json").read_text())
        for evento, matcher in gerar.EVENTOS_AO_VIVO.items():
            grupos = [g for g in s["hooks"][evento] if any(gerar.NOME_GANCHO_AO_VIVO in h["command"] for h in g["hooks"])]
            self.assertEqual(len(grupos), 1, evento)
            self.assertEqual(grupos[0].get("matcher"), matcher, evento)
            self.assertEqual(grupos[0]["hooks"][0]["timeout"], gerar.TIMEOUT_AO_VIVO)
        # O gancho de bloqueio continua sozinho no seu grupo do PreToolUse.
        self.assertEqual(s["hooks"]["PreToolUse"][0]["matcher"], gerar.MATCHER_GANCHO)
        self.assertRegex("Agent", f"^(?:{gerar.EVENTOS_AO_VIVO['PreToolUse']})$")
        self.assertRegex("Task", f"^(?:{gerar.EVENTOS_AO_VIVO['PreToolUse']})$")
        self.assertTrue((self.proj / ".claude" / "hooks" / gerar.NOME_GANCHO_AO_VIVO).is_file())
        self.assertIn(f".claude/hooks/{gerar.NOME_GANCHO_AO_VIVO}", m["arquivos"])
        # Desligado de novo: sai do settings.json; o vault continua.
        cfg = (self.proj / "config.md").read_text().replace("ao-vivo: sim\n", "ao-vivo: nao\n")
        (self.proj / "config.md").write_text(cfg)
        self.rodar()
        s = json.loads((self.proj / ".claude" / "settings.json").read_text())
        self.assertNotIn("Stop", s["hooks"])
        self.assertEqual(len(s["hooks"]["SessionStart"]), 1)

    def test_ao_vivo_so_sim_ou_nao(self):
        self.ligar_ao_vivo("talvez")
        with self.assertRaises(gerar.ErroGerador):
            self.rodar()

    def ligar_despachante(self, valor="sim"):
        cfg = (self.proj / "config.md").read_text().replace("branch-principal: main\n", f"branch-principal: main\ndespachante: {valor}\n")
        (self.proj / "config.md").write_text(cfg)

    def test_despachante_copia_workflows_e_scripts(self):
        m = self.rodar()
        self.assertFalse((self.proj / ".github" / "workflows" / "agent-core-despachante.yml").exists())
        self.assertNotIn("Despachante ligado", (self.proj / ".claude" / "commands" / "feature.md").read_text())
        self.ligar_despachante()
        m = self.rodar()
        self.rodar()  # idempotente
        for nome in gerar.WORKFLOWS_DESPACHANTE:
            self.assertTrue((self.proj / ".github" / "workflows" / nome).is_file(), nome)
            self.assertIn(f".github/workflows/{nome}", m["arquivos"])
        for nome in gerar.SCRIPTS_DESPACHANTE:
            self.assertTrue((self.proj / ".github" / "agent-core" / nome).is_file(), nome)
        comando = (self.proj / ".claude" / "commands" / "feature.md").read_text()
        self.assertEqual(comando.count("Despachante ligado"), 1)
        # O workflow do agente lê o modelo no manifesto: todo agente acionável precisa estar lá.
        wf = (self.proj / ".github" / "workflows" / "agent-core-agente.yml").read_text()
        opcoes = re.search(r"options: \[([^\]]*)\]", wf).group(1)
        for agente in (a.strip() for a in opcoes.split(",")):
            self.assertIn(agente, m["agentes"])

    def test_despachante_so_sim_ou_nao(self):
        self.ligar_despachante("talvez")
        with self.assertRaises(gerar.ErroGerador):
            self.rodar()

    def ligar_aviso(self, valor="sim"):
        cfg = (self.proj / "config.md").read_text().replace("branch-principal: main\n", f"branch-principal: main\naviso-dono: {valor}\n")
        (self.proj / "config.md").write_text(cfg)

    def test_aviso_dono_copia_workflow_e_script(self):
        self.rodar()
        self.assertFalse((self.proj / ".github" / "workflows" / "agent-core-aviso.yml").exists())
        self.ligar_aviso()
        m = self.rodar()
        self.rodar()  # idempotente
        for nome in gerar.WORKFLOWS_AVISO:
            self.assertTrue((self.proj / ".github" / "workflows" / nome).is_file(), nome)
            self.assertIn(f".github/workflows/{nome}", m["arquivos"])
        for nome in gerar.SCRIPTS_AVISO:
            self.assertTrue((self.proj / ".github" / "agent-core" / nome).is_file(), nome)
            self.assertIn(f".github/agent-core/{nome}", m["arquivos"])
        # O aviso não depende do despachante.
        self.assertFalse((self.proj / ".github" / "workflows" / "agent-core-despachante.yml").exists())

    def test_aviso_dono_so_sim_ou_nao(self):
        self.ligar_aviso("talvez")
        with self.assertRaises(gerar.ErroGerador):
            self.rodar()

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
