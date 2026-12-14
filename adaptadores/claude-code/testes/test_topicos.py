import copy
import importlib.util
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("topicos", ADAPTADOR / "topicos.py")
topicos = importlib.util.module_from_spec(spec)
spec.loader.exec_module(topicos)

SHA = "a" * 40
SHA_VELHO = "b" * 40
AGORA = datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)  # 12:00 em UTC-3

CONFIG = (
    "projeto: app\n"
    "plataforma: claude-code\n"
    "versao-agent-core: v6\n"
    "branch-principal: main\n"
    "arquivos-de-risco: package-lock.json\n"
    "auto-merge: sim\n"
    "caminhos-texto: docs/, notas/**/*.md\n"
    "caminhos-financeiro: src/pagamentos/**, src/carrinho/total.ts\n"
    "caminhos-dependencias: package-lock.json\n"
    "\n"
    "# Particularidades\n"
)

PLANO = "## Plano\nTópicos: nenhum, só documentação\nBranch da feature: `feature/guia`\n"


def veredito(cabecalho, topicos_="nenhum", resultado="APROVADO", commit=SHA, juridico=None, autor="agentes",
             editado=False):
    linhas = [cabecalho, f"Commit: {commit}", f"Tópicos: {topicos_}", f"Veredito: {resultado}"]
    if juridico is not None:
        linhas.append(f"Jurídico: {juridico}")
    return {"autor": autor, "corpo": "\n".join(linhas) + "\n\nPontos: nenhum.", "editado": editado}


def arquivo(nome, status="modified", anterior=None, modo_antigo="100644", modo_novo="100644", patch="@@ -1 +1 @@"):
    a = {"filename": nome, "status": status, "modo_antigo": modo_antigo, "modo_novo": modo_novo}
    if anterior is not None:
        a["previous_filename"] = anterior
    if patch is not None:
        a["patch"] = patch
    return a


def base():
    return {
        "repositorio": "dono/app",
        "config_principal": CONFIG,
        "pr": {"base": "main", "head": "feature/guia", "repo_da_head": "dono/app", "sha": SHA, "total_arquivos": 1},
        "arquivos": [arquivo("docs/guia.md")],
        "issue_mae": {"versoes": [PLANO], "editada_apos_aprovacao": False},
        "comentarios_pr_final": [
            {"autor": "agentes", "corpo": "Classificação de tópicos: nenhum\nCommit: " + SHA, "editado": False},
            veredito("Revisão do PR final", juridico="não"),
            veredito("Segurança — Revisão do PR final"),
        ],
        "comentarios_tarefas": [{"autor": "agentes", "corpo": "Rodada 1 de 3\n\nVeredito: APROVADO"}],
        "sub_issues": ["Contexto: guia.\n\nCritério de pronto: guia escrito."],
        "checks": [{"nome": "CI ok", "app": "github-actions", "sha": SHA, "conclusao": "success"}],
        "etiquetas": {"pr": [], "issue_mae": ["agente:revisao"]},
        "eventos_de_etiqueta": [{"acao": "labeled", "etiqueta": "agente:revisao", "ator": "agentes"}],
        "conta_dos_agentes": "agentes",
        "dono": "dono",
        "merges_automaticos": [],
        "agora": AGORA,
    }


def com_arquivos(*arquivos):
    d = base()
    d["arquivos"] = list(arquivos)
    d["pr"]["total_arquivos"] = len(arquivos)
    return d


class Base(unittest.TestCase):
    def sensivel(self, dados, topico=None, trava=False):
        """O PR final fica para o dono: algum tópico sensível ou alguma trava, e o gate 1 falha."""
        r = topicos.avaliar(dados)
        self.assertTrue(r["sensivel"], r)
        self.assertFalse(r["pode_mesclar"], r)
        self.assertIn(1, r["gates"], r)
        if topico is not None:
            self.assertIn(topico, r["topicos"], r)
        if trava:
            self.assertTrue(r["travas"], r)
        return r

    def livre(self, dados, classe):
        """Nenhum tópico sensível e nenhuma trava, com a classe esperada (texto ou código)."""
        r = topicos.avaliar(dados)
        self.assertFalse(r["sensivel"], r)
        self.assertEqual(r["topicos"], [], r)
        self.assertEqual(r["travas"], [], r)
        self.assertEqual(r["classe"], classe, r)
        return r

    def falha(self, dados, gate):
        r = topicos.avaliar(dados)
        self.assertIn(gate, r["gates"], r)
        self.assertFalse(r["pode_mesclar"], r)
        return r


class TestCaminho(Base):
    def test_sintaxe_e_precedencia(self):
        casa = topicos.casa_caminho
        self.assertTrue(casa("docs", "docs/a/b.md", sem_caixa=False, pasta_inteira=True))
        self.assertTrue(casa("docs/", "docs/a.md", sem_caixa=False, pasta_inteira=True))
        self.assertTrue(casa("docs/*.md", "docs/a.md", sem_caixa=False, pasta_inteira=False))
        self.assertFalse(casa("docs/*.md", "docs/x/a.md", sem_caixa=False, pasta_inteira=False))
        self.assertTrue(casa("docs/**/*.md", "docs/a.md", sem_caixa=False, pasta_inteira=False))
        self.assertTrue(casa("docs/**/*.md", "docs/x/y/a.md", sem_caixa=False, pasta_inteira=False))
        self.assertFalse(casa("docs", "docsx/a.md", sem_caixa=False, pasta_inteira=True))
        self.assertFalse(casa("docs", "Docs/a.md", sem_caixa=False, pasta_inteira=True))
        self.assertTrue(casa("docs", "Docs/a.md", sem_caixa=True, pasta_inteira=True))
        # Curinga do padrão só é '*': o resto do texto vale literal.
        self.assertFalse(casa("a.b/*.md", "axb/c.md", sem_caixa=False, pasta_inteira=False))

    def test_padrao_fora_da_sintaxe_e_erro(self):
        with self.assertRaises(topicos.gerar.ErroGerador):
            topicos.casa_caminho("docs/[a]", "docs/a", sem_caixa=False, pasta_inteira=True)


class TestNivel(Base):
    def test_base_e_baixo_e_mesclavel(self):
        r = topicos.avaliar(base())
        self.assertEqual(r["topicos"], [], r)
        self.assertEqual(r["classe"], topicos.TEXTO, r)
        self.assertEqual(r["gates"], {}, r)
        self.assertTrue(r["pode_mesclar"])

    def test_fora_da_lista_baixa_e_medio(self):
        self.livre(com_arquivos(arquivo("src/app.py")), topicos.CODIGO)

    def test_txt_na_lista_baixa_e_baixo_e_md_aninhado_por_curinga(self):
        self.livre(com_arquivos(arquivo("docs/notas.txt"), arquivo("notas/a/b.md")), topicos.TEXTO)

    def test_extensao_executavel_nunca_e_baixo(self):
        for nome in ["docs/instalar.sh", "docs/gerar.py", "docs/guia.md.sh", "docs/x.MD"]:
            with self.subTest(nome=nome):
                self.livre(com_arquivos(arquivo(nome)), topicos.CODIGO)

    def test_manifesto_txt_nunca_e_texto_e_toca_dependencias(self):
        for nome in ["docs/requirements-dev.txt", "docs/Constraints.txt", "docs/CMakeLists.txt"]:
            with self.subTest(nome=nome):
                r = topicos.avaliar(com_arquivos(arquivo(nome)))
                self.assertEqual(r["classe"], topicos.CODIGO, r)
                self.assertIn("dependencias", r["topicos"], r)

    def test_manifestos_e_lockfiles_tocam_dependencias_sem_config(self):
        # auto-merge: sim e só caminhos-financeiro: manifesto, lockfile e imagem de contêiner ficam para o dono.
        nomes = ["requirements.txt", "package.json", "web/yarn.lock", "go.mod", "Dockerfile", "ios/Podfile.lock",
                 "pyproject.toml", "app/build.gradle.kts", "PACKAGE-LOCK.JSON", "deploy/Dockerfile.prod",
                 "pnpm-lock.yaml", "Cargo.lock", "app.csproj", "infra/api.dockerfile"]
        for nome in nomes:
            with self.subTest(nome=nome):
                r = topicos.avaliar(com_arquivos(arquivo(nome)))
                self.assertIn("dependencias", r["topicos"], r)
                self.assertTrue(r["sensivel"], r)
                self.assertFalse(r["pode_mesclar"], r)
        # Renomear um manifesto conta no caminho antigo.
        r = topicos.avaliar(com_arquivos(arquivo("src/x.json", status="renamed", anterior="package.json")))
        self.assertIn("dependencias", r["topicos"], r)
        # Nome parecido não é manifesto.
        for nome in ["src/package.ts", "docs/pyproject.md", "src/dockerfile_util.py"]:
            with self.subTest(nome=nome):
                self.assertNotIn("dependencias", topicos.avaliar(com_arquivos(arquivo(nome)))["topicos"])

    def test_lista_baixa_diferencia_maiusculas(self):
        self.livre(com_arquivos(arquivo("Docs/guia.md")), topicos.CODIGO)

    def test_caminhos_de_topico_sem_caixa_e_nfc(self):
        nfd = unicodedata.normalize("NFD", "src/pagamentos/ação.md")
        for nome in ["src/pagamentos/a/b.py", "SRC/Pagamentos/x.md", nfd, "src/carrinho/Total.ts"]:
            with self.subTest(nome=nome):
                self.sensivel(com_arquivos(arquivo(nome)), "financeiro")

    def test_cada_campo_de_caminhos_da_o_seu_topico(self):
        for topico in topicos.TOPICOS:
            with self.subTest(topico=topico):
                d = com_arquivos(arquivo("lib/x/y.py"))
                cfg = "".join(l for l in CONFIG.splitlines(True) if not l.startswith(f"caminhos-{topico}:"))
                d["config_principal"] = cfg.replace("branch-principal", f"caminhos-{topico}: lib/x\nbranch-principal")
                r = self.sensivel(d, topico)
                self.assertEqual(r["topicos"], [topico], r)

    def test_um_arquivo_pode_tocar_mais_de_um_topico(self):
        d = com_arquivos(arquivo("src/pagamentos/webhook.ts"))
        d["config_principal"] = CONFIG.replace("branch-principal",
                                               "caminhos-efeito-externo: src/**/webhook.ts\nbranch-principal")
        r = self.sensivel(d)
        self.assertEqual(r["topicos"], ["efeito-externo", "financeiro"], r)

    def test_arquivos_de_risco_sao_producao_e_ci(self):
        r = self.sensivel(com_arquivos(arquivo("Package-Lock.json")), "producao-e-ci")
        self.assertIn("dependencias", r["topicos"])

    def test_arquivos_de_risco_sem_repetir_em_caminhos(self):
        d = com_arquivos(arquivo("app/Package.resolved"))
        d["config_principal"] = (
            "projeto: app\nplataforma: claude-code\nversao-agent-core: v6\nbranch-principal: main\n"
            "arquivos-de-risco: app/Package.resolved\nauto-merge: texto\ncaminhos-texto: docs/\n")
        self.sensivel(d, "producao-e-ci")

    def test_caracteres_invisiveis_no_caminho(self):
        self.sensivel(com_arquivos(arquivo("docs/.c\u200claude/x.md")))
        self.sensivel(com_arquivos(arquivo("docs/CLAUDE\u200b.md")))
        self.sensivel(com_arquivos(arquivo("src/paga\u200dmentos/x.py")))
        self.livre(com_arquivos(arquivo("docs/gu\u200bia.md")), topicos.CODIGO)

    def test_arquivos_de_risco_fora_da_sintaxe_trava(self):
        d = base()
        d["config_principal"] = CONFIG.replace("arquivos-de-risco: package-lock.json",
                                               "arquivos-de-risco: package-lock.json, a/[b]")
        self.sensivel(d)

    def test_lista_fixa_em_qualquer_nivel_vence_caminhos_texto(self):
        for nome in ["docs/.github/x.md", ".claude/agents/a.md", "docs/a/.Claude/x.md", "docs/CLAUDE.md",
                     "docs/x/agents.md", "docs/ci_scripts/a.md", "config.md", "Config.md"]:
            with self.subTest(nome=nome):
                self.sensivel(com_arquivos(arquivo(nome)), "governanca-dos-agentes")

    def test_config_md_fora_da_raiz_nao_e_da_lista_fixa(self):
        self.livre(com_arquivos(arquivo("docs/config.md")), topicos.TEXTO)

    def test_renomeacao_conta_o_caminho_antigo(self):
        self.sensivel(com_arquivos(arquivo("docs/a.md", "renamed", "src/pagamentos/a.md")))
        self.livre(com_arquivos(arquivo("docs/a.md", "renamed", "src/a.md")), topicos.CODIGO)
        self.sensivel(com_arquivos(arquivo("docs/b.md", "copied", ".github/a.md")))

    def test_renomeacao_sem_previous_filename_trava(self):
        self.sensivel(com_arquivos(arquivo("docs/a.md", "renamed")))

    def test_remocao_conta_o_caminho(self):
        self.sensivel(com_arquivos(arquivo("src/pagamentos/x.py", "removed", modo_novo=None)))

    def test_link_simbolico_submodulo_e_modo(self):
        casos = [
            arquivo("docs/a.md", "added", modo_antigo=None, modo_novo="120000"),
            arquivo("docs/lib", "added", modo_antigo=None, modo_novo="160000"),
            arquivo("docs/a.md", modo_antigo="100644", modo_novo="100755"),
            arquivo("docs/a.md", "changed"),
            arquivo("docs/a.md", "removed", modo_antigo="120000", modo_novo=None),
        ]
        for a in casos:
            with self.subTest(a=a):
                self.sensivel(com_arquivos(a))

    def test_modo_ausente_ou_ilegivel_trava(self):
        for a in [arquivo("docs/a.md", modo_novo=None), arquivo("docs/a.md", "added", modo_novo="644"),
                  arquivo("docs/a.md", "removed", modo_antigo=None)]:
            with self.subTest(a=a):
                self.sensivel(com_arquivos(a))

    def test_binario_sem_patch_trava(self):
        self.sensivel(com_arquivos(arquivo("docs/a.md", patch=None)))

    def test_lista_truncada_ou_diferente_do_total_trava(self):
        d = base()
        d["pr"]["total_arquivos"] = 2
        self.sensivel(d)
        d = com_arquivos(*[arquivo(f"docs/{i}.md") for i in range(topicos.LIMITE_DE_ARQUIVOS)])
        self.sensivel(d)
        self.sensivel(com_arquivos())

    def test_caminho_e_status_ilegiveis_travam(self):
        for a in [arquivo("../docs/a.md"), arquivo("docs//a.md"), arquivo("/docs/a.md"), arquivo("docs\\a.md"),
                  arquivo("docs/a.md", status="desconhecido"), {"status": "modified"}, "docs/a.md"]:
            with self.subTest(a=a):
                self.sensivel(com_arquivos(a))

    def test_agent_core_e_repositorio_de_teste_sao_governanca(self):
        for repo in ["airbruno/agent-core", "outro/Agent-Core-Teste"]:
            with self.subTest(repo=repo):
                d = base()
                d["repositorio"] = d["pr"]["repo_da_head"] = repo
                self.sensivel(d)

    def test_pr_que_nao_e_o_pr_final_trava(self):
        for campo, valor in [("base", "develop"), ("head", "feature/outra"), ("repo_da_head", "fork/app"),
                             ("head", "main")]:
            with self.subTest(campo=campo, valor=valor):
                d = base()
                d["pr"][campo] = valor
                self.sensivel(d)

    def test_issue_mae_sem_branch_ou_com_duas_trava(self):
        for plano in ["Tópicos: nenhum\n", PLANO + "Branch da feature: feature/outra\n"]:
            with self.subTest(plano=plano):
                d = base()
                d["issue_mae"]["versoes"] = [plano]
                self.sensivel(d)

    def test_plano_com_topico_e_sensivel(self):
        for linha, esperado in [("Tópicos: financeiro", ["financeiro"]),
                                ("Tópicos: Financeiro, dados-pessoais", ["dados-pessoais", "financeiro"]),
                                ("Tópicos: `financeiro` (reembolso)", ["financeiro"]),
                                ("Tópicos: saude", ["saude"])]:
            with self.subTest(linha=linha):
                d = base()
                d["issue_mae"]["versoes"] = [PLANO.replace("Tópicos: nenhum, só documentação", linha)]
                r = self.sensivel(d)
                self.assertEqual(r["topicos"], esperado, r)

    def test_plano_sem_topicos_ou_ilegivel_trava(self):
        for linha in ["", "Tópicos:", "Tópicos: ---", "**Tópicos:** nenhum", "Risco: baixo"]:
            with self.subTest(linha=linha):
                d = base()
                d["issue_mae"]["versoes"] = [PLANO.replace("Tópicos: nenhum, só documentação", linha)]
                self.sensivel(d)

    def test_plano_vale_a_uniao_do_historico(self):
        d = base()
        d["issue_mae"]["versoes"] = [PLANO.replace("Tópicos: nenhum", "Tópicos: financeiro"), PLANO]
        self.sensivel(d, "financeiro")

    def test_nenhum_que_cita_um_topico_conta_o_topico(self):
        d = base()
        d["issue_mae"]["versoes"] = [PLANO.replace("só documentação", "mas mexe no financeiro")]
        self.sensivel(d, "financeiro")

    def test_plano_editado_apos_aprovacao_ou_sem_informacao_trava(self):
        for valor in [True, None]:
            with self.subTest(valor=valor):
                d = base()
                d["issue_mae"]["editada_apos_aprovacao"] = valor
                self.sensivel(d)

    def test_veredito_com_topico_e_sensivel(self):
        d = base()
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", topicos_="acesso-e-segredos")
        self.sensivel(d, "acesso-e-segredos")

    def test_veredito_sem_topicos_ou_ilegivel_trava(self):
        for corpo in [f"Revisão do PR final\nCommit: {SHA}\nVeredito: APROVADO\nJurídico: não",
                      f"Revisão do PR final\nCommit: {SHA}\nRisco: baixo\nVeredito: APROVADO\nJurídico: não",
                      f"Revisão do PR final\nCommit: {SHA}\nTópicos: --\nVeredito: APROVADO\nJurídico: não",
                      f"Revisão do PR final\nCommit: {SHA}\nTópicos: nenhum\nTópicos: nenhum\nVeredito: APROVADO"]:
            with self.subTest(corpo=corpo):
                d = base()
                d["comentarios_pr_final"][1] = {"autor": "agentes", "corpo": corpo, "editado": False}
                self.sensivel(d)

    def test_veredito_editado_trava(self):
        for editado in [True, None]:
            with self.subTest(editado=editado):
                d = base()
                d["comentarios_pr_final"][1] = veredito("Revisão do PR final", juridico="não", editado=editado)
                self.sensivel(d)

    def test_rodada_3_de_3_trava(self):
        for primeira in ["Rodada 3 de 3", "Jurídico — Rodada 3 de 3"]:
            with self.subTest(primeira=primeira):
                d = base()
                d["comentarios_tarefas"].append({"autor": "agentes", "corpo": primeira + "\n\nAPROVADO"})
                self.sensivel(d, trava=True)

    def test_tarefa_de_correcao_trava(self):
        d = base()
        d["sub_issues"].append("Contexto: a prova falhou.\nTentativa 1 de 2")
        r = self.sensivel(d, trava=True)
        self.assertEqual(r["topicos"], [], r)

    def test_config_ilegivel_trava(self):
        for texto in ["", "projeto: app\n", CONFIG.replace("auto-merge: sim", "auto-merge: talvez"),
                      CONFIG.replace("auto-merge: sim", "auto-merge-medio: sim"),
                      CONFIG.replace("plataforma: claude-code\n", "plataforma: claude-code\ncampo-novo: x\n")]:
            with self.subTest(texto=texto[:40]):
                d = base()
                d["config_principal"] = texto
                self.sensivel(d)

    def test_campo_no_corpo_do_config_nao_vale(self):
        d = base()
        d["config_principal"] = CONFIG.replace("auto-merge: sim\n", "") + "\nauto-merge: sim\n"
        self.falha(d, 1)

    def test_dados_ausentes_ou_erro_travam(self):
        for chave in ["repositorio", "pr", "arquivos", "issue_mae", "comentarios_pr_final", "comentarios_tarefas",
                      "sub_issues", "conta_dos_agentes"]:
            with self.subTest(chave=chave):
                d = base()
                del d[chave]
                self.sensivel(d)
        for dados in [None, [], {}]:
            with self.subTest(dados=dados):
                self.sensivel(dados)


class TestLerTopicos(unittest.TestCase):
    def test_valores(self):
        casos = [
            ("nenhum", []), ("Nenhum.", []), ("nenhum (só texto de tela)", []),
            ("nenhum: não toca o financeiro", ["financeiro"]),
            ("financeiro", ["financeiro"]), ("financeiro, efeito-externo", ["efeito-externo", "financeiro"]),
            ("`dados-pessoais` (e-mail no log)", ["dados-pessoais"]),
            ("FINANCEIRO", ["financeiro"]), ("saúde, financeiro", ["financeiro", "saúde"]),
            ("financeiros", ["financeiros"]), ("nenhuma", ["nenhuma"]),
        ]
        for valor, esperado in casos:
            with self.subTest(valor=valor):
                self.assertEqual(topicos.ler_topicos(valor), esperado)

    def test_ilegivel(self):
        for valor in ["", "   ", "--", ", ,"]:
            with self.subTest(valor=valor):
                with self.assertRaises(topicos.DadoIlegivel):
                    topicos.ler_topicos(valor)

    def test_lista_do_contrato(self):
        self.assertEqual(topicos.TOPICOS, [
            "financeiro", "dados-pessoais", "integridade-de-dados", "acesso-e-segredos", "dependencias",
            "producao-e-ci", "efeito-externo", "juridico-e-regulado", "governanca-dos-agentes"])


class TestGates(Base):
    def test_gate_1_switch(self):
        # auto-merge: texto libera só texto; código sem tópico fica para o dono.
        d = com_arquivos(arquivo("src/app.py"))
        d["config_principal"] = CONFIG.replace("auto-merge: sim", "auto-merge: texto")
        self.falha(d, 1)
        d = base()
        d["config_principal"] = CONFIG.replace("auto-merge: sim", "auto-merge: texto")
        self.assertTrue(topicos.avaliar(d)["pode_mesclar"])
        for valor in ["auto-merge: nao\n", ""]:
            with self.subTest(valor=valor):
                d = base()
                d["config_principal"] = CONFIG.replace("auto-merge: sim\n", valor)
                self.falha(d, 1)
        # auto-merge: sim libera código sem tópico.
        d = com_arquivos(arquivo("src/app.py"))
        self.assertTrue(topicos.avaliar(d)["pode_mesclar"])

    def test_gate_1_topico_sensivel_nunca_mescla(self):
        r = self.falha(com_arquivos(arquivo("config.md")), 1)
        self.assertEqual(r["topicos"], ["governanca-dos-agentes"])
        r = self.falha(com_arquivos(arquivo("src/pagamentos/reembolso.ts")), 1)
        self.assertEqual(r["topicos"], ["financeiro"])

    def test_financeiro_nao_se_desliga_pelo_config(self):
        # Nenhum campo libera um tópico: nem auto-merge: sim, nem caminhos-texto que caia no caminho do tópico.
        d = com_arquivos(arquivo("src/pagamentos/LEIA.md"))
        d["config_principal"] = CONFIG.replace("caminhos-texto: docs/", "caminhos-texto: docs/, src/pagamentos")
        self.sensivel(d, "financeiro")
        d = base()
        d["comentarios_pr_final"][1] = veredito("Revisão do PR final", topicos_="financeiro", juridico="não")
        self.sensivel(d, "financeiro")

    def test_topico_nunca_mescla_mesmo_sem_o_gate_do_switch(self):
        original = topicos._Avaliacao.gate_switch
        topicos._Avaliacao.gate_switch = lambda self: None
        try:
            r = topicos.avaliar(com_arquivos(arquivo("config.md")))
        finally:
            topicos._Avaliacao.gate_switch = original
        self.assertTrue(r["sensivel"])
        self.assertEqual(r["gates"], {}, r)
        self.assertFalse(r["pode_mesclar"])

    def test_gate_2_falta_veredito_exigido(self):
        for i in [1, 2]:
            with self.subTest(i=i):
                d = base()
                del d["comentarios_pr_final"][i]
                self.falha(d, 2)

    def test_gate_2_veredito_nao_aprovado(self):
        for resultado in ["MUDANÇAS NECESSÁRIAS", "aprovado", "APROVADO, com ressalvas"]:
            with self.subTest(resultado=resultado):
                d = base()
                d["comentarios_pr_final"].append(veredito("Segurança — Revisão do PR final", resultado=resultado))
                self.falha(d, 2)

    def test_gate_2_so_le_a_linha_veredito(self):
        d = base()
        d["comentarios_pr_final"][2]["corpo"] = d["comentarios_pr_final"][2]["corpo"].replace(
            "Veredito: APROVADO", "APROVADO")
        self.falha(d, 2)

    def test_gate_2_veredito_de_outro_commit(self):
        d = base()
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", commit=SHA_VELHO)
        self.falha(d, 2)
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", commit=SHA[:7])
        self.falha(d, 2)

    def test_gate_2_veredito_de_outra_conta_nao_vale(self):
        for autor in ["dono", "estranho", None]:
            with self.subTest(autor=autor):
                d = base()
                d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", autor=autor)
                self.falha(d, 2)

    def test_gate_2_veredito_com_topico_mesmo_aprovado(self):
        d = base()
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", topicos_="dependencias")
        self.falha(d, 2)

    def test_gate_2_juridico_exigido(self):
        casos = []
        d = base()
        d["comentarios_pr_final"][1] = veredito("Revisão do PR final", juridico="sim")
        casos.append(d)
        d = base()
        d["comentarios_pr_final"][1] = veredito("Revisão do PR final")
        casos.append(d)
        d = base()
        d["issue_mae"]["versoes"] = [PLANO + "Jurídico: sim\n"]
        casos.append(d)
        d = base()
        d["comentarios_tarefas"].append({"autor": "agentes", "corpo": "Jurídico — Rodada 1 de 3\n\nAPROVADO"})
        casos.append(d)
        for i, d in enumerate(casos):
            with self.subTest(caso=i):
                self.falha(d, 2)
                d["comentarios_pr_final"].append(veredito("Jurídico — Revisão do PR final"))
                self.assertTrue(topicos.avaliar(d)["pode_mesclar"], topicos.avaliar(d))

    def test_gate_2_dono_so_restringe(self):
        d = base()
        d["comentarios_pr_final"].append(veredito("Segurança — Revisão do PR final", resultado="MUDANÇAS NECESSÁRIAS",
                                                  autor="dono"))
        self.falha(d, 2)
        d = base()
        d["comentarios_pr_final"].append(veredito("Revisão do PR final", topicos_="financeiro", autor="Dono",
                                                  juridico="não"))
        self.sensivel(d, "financeiro")
        d = base()
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", autor="dono")
        self.falha(d, 2)
        # Um veredito antigo do dono (outro commit) não restringe o commit atual.
        d = base()
        d["comentarios_pr_final"].append(veredito("Segurança — Revisão do PR final", resultado="MUDANÇAS NECESSÁRIAS",
                                                  topicos_="financeiro", commit=SHA_VELHO, autor="dono"))
        r = topicos.avaliar(d)
        self.assertTrue(r["pode_mesclar"], r)
        self.assertEqual(r["topicos"], [])

    def test_gate_3_dono_decide(self):
        for onde in ["comentarios_tarefas", "comentarios_pr_final"]:
            with self.subTest(onde=onde):
                d = base()
                corpo = "Jurídico — Rodada 1 de 3\n\nDONO DECIDE: termos de uso."
                if onde == "comentarios_pr_final":
                    corpo = veredito("Jurídico — Revisão do PR final", resultado="DONO DECIDE")["corpo"]
                d[onde].append({"autor": "agentes", "corpo": corpo, "editado": False})
                r = self.falha(d, 3)
                self.assertIn("juridico-e-regulado", r["topicos"])

    def test_gate_4_checks(self):
        ok = {"nome": "CI ok", "app": "github-actions", "sha": SHA, "conclusao": "success"}
        casos = [[], [{**ok, "conclusao": "failure"}], [{**ok, "conclusao": None}], [{**ok, "sha": SHA_VELHO}],
                 [{**ok, "conclusao": "skipped"}], [{**ok, "conclusao": "neutral"}],
                 [{**ok, "app": "outro-app"}], [{**ok, "nome": "ci ok"}], [{**ok, "app": None}],
                 [{"nome": "Testes", "app": "github-actions", "sha": SHA, "conclusao": "success"}],
                 [ok, {**ok, "conclusao": "failure"}]]
        for outra in ["failure", "cancelled", "timed_out", "action_required", "stale", None, "queued"]:
            casos.append([ok, {"nome": "Outro", "app": "github-actions", "sha": SHA, "conclusao": outra}])
        for checks in casos:
            with self.subTest(checks=checks):
                d = base()
                d["checks"] = checks
                self.falha(d, 4)
        d = base()
        del d["checks"]
        self.falha(d, 4)

    def test_gate_4_checks_reais_do_logbook(self):
        # Os 10 check runs do commit do PR #416 do Logbook (nome, app.slug e conclusion, como a API devolve):
        # os pulados por filtro de caminho não seguram. A prova do Xcode Cloud fica por último.
        reais = [
            {"nome": "CI ok", "app": "github-actions", "conclusao": "success"},
            {"nome": "Family app (build)", "app": "github-actions", "conclusao": "skipped"},
            {"nome": "Firestore security rules (emulator)", "app": "github-actions", "conclusao": "skipped"},
            {"nome": "Android capture module (JVM tests)", "app": "github-actions", "conclusao": "skipped"},
            {"nome": "Sync + Cloud Functions (typecheck + build)", "app": "github-actions", "conclusao": "success"},
            {"nome": "Core (tests + typecheck)", "app": "github-actions", "conclusao": "success"},
            {"nome": "Família nativa (tests + typecheck)", "app": "github-actions", "conclusao": "success"},
            {"nome": "iOS app (tests + typecheck)", "app": "github-actions", "conclusao": "success"},
            {"nome": "changes", "app": "github-actions", "conclusao": "success"},
            {"nome": "Logbook | Prova da feature (PR) | Build - iOS", "app": "xcode-cloud", "conclusao": "success"},
        ]
        d = com_arquivos(arquivo("src/app.py"))
        d["config_principal"] = CONFIG.replace("branch-principal", "ci-externo: xcode-cloud\nbranch-principal")
        d["checks"] = [{**c, "sha": SHA} for c in reais]
        r = topicos.avaliar(d)
        self.assertTrue(r["pode_mesclar"], r)
        self.assertNotIn(4, r["gates"], r)
        sem_prova = copy.deepcopy(d)
        sem_prova["checks"] = sem_prova["checks"][:-1]
        self.falha(sem_prova, 4)
        prova_em_andamento = copy.deepcopy(d)
        prova_em_andamento["checks"][-1]["conclusao"] = None
        self.falha(prova_em_andamento, 4)
        prova_pulada = copy.deepcopy(d)
        prova_pulada["checks"][-1]["conclusao"] = "skipped"
        self.falha(prova_pulada, 4)
        sem_ci_ok = copy.deepcopy(d)
        sem_ci_ok["checks"] = sem_ci_ok["checks"][1:]
        self.falha(sem_ci_ok, 4)
        cancelado = copy.deepcopy(d)
        cancelado["checks"][2]["conclusao"] = "cancelled"
        self.falha(cancelado, 4)

    def test_gate_4_prova_da_feature_do_ci_externo(self):
        def com_ci(*arquivos, checks):
            d = com_arquivos(*arquivos) if arquivos else base()
            d["config_principal"] = CONFIG.replace("branch-principal", "ci-externo: xcode-cloud\n"
                                                   "pastas-sem-build: docs, notas\nbranch-principal")
            d["checks"] = checks
            return d

        ci_ok = {"nome": "CI ok", "app": "github-actions", "sha": SHA, "conclusao": "success"}
        prova = {"nome": "Logbook | Build", "app": "xcode-cloud", "sha": SHA, "conclusao": "success"}
        src = arquivo("src/app.py")
        # Sem a prova, um check qualquer verde não basta.
        self.falha(com_ci(src, checks=[ci_ok]), 4)
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "conclusao": "in_progress"}]), 4)
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "sha": SHA_VELHO}]), 4)
        self.assertTrue(topicos.avaliar(com_ci(src, checks=[ci_ok, prova]))["pode_mesclar"])
        # O check do ci-externo casa só pelo slug do app, nunca pelo nome.
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "app": "github-actions", "nome": "xcode-cloud"}]), 4)
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "app": None, "nome": "xcode-cloud"}]), 4)
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "app": "Xcode-Cloud"}]), 4)
        # Caminho com caractere invisível não conta como pastas-sem-build.
        self.falha(com_ci(arquivo("docs/a\u200b.md"), checks=[ci_ok]), 4)
        self.assertTrue(topicos.avaliar(com_ci(arquivo("docs/a.md"), checks=[ci_ok]))["pode_mesclar"])
        # Só pastas-sem-build: a prova externa não é exigida, os checks do commit atual sim.
        self.assertTrue(topicos.avaliar(com_ci(checks=[ci_ok]))["pode_mesclar"])
        self.falha(com_ci(checks=[]), 4)
        self.falha(com_ci(checks=[{**ci_ok, "conclusao": "failure"}]), 4)
        # Um arquivo fora delas (ou renomeado de fora) volta a exigir a prova.
        self.falha(com_ci(arquivo("docs/a.md"), src, checks=[ci_ok]), 4)
        self.falha(com_ci(arquivo("docs/a.md", "renamed", "src/a.md"), checks=[ci_ok]), 4)
        self.falha(com_ci(arquivo("Docs/a.md"), checks=[ci_ok]), 4)

    def test_gate_5_etiquetas(self):
        for onde, nome in [("pr", "segurar"), ("issue_mae", "risco:alto"), ("pr", "Risco:Alto"),
                           ("pr", "risco: alto"), ("issue_mae", "segurar-merge"), ("pr", "seg\u200burar"),
                           ("pr", "sensível"), ("issue_mae", "Tópico Sensivel")]:
            with self.subTest(onde=onde, nome=nome):
                d = base()
                d["etiquetas"][onde].append(nome)
                self.falha(d, 5)

    def test_gate_5_remocao_por_outra_conta_nao_vale(self):
        for ator in ["agentes", "estranho", None]:
            with self.subTest(ator=ator):
                d = base()
                d["eventos_de_etiqueta"] += [{"acao": "labeled", "etiqueta": "segurar", "ator": "dono"},
                                             {"acao": "unlabeled", "etiqueta": "segurar", "ator": ator}]
                self.falha(d, 5)
        d = base()
        d["eventos_de_etiqueta"].append({"acao": "unlabeled", "etiqueta": "Risco: Alto", "ator": "agentes"})
        self.falha(d, 5)
        d = base()
        d["eventos_de_etiqueta"] += [{"acao": "labeled", "etiqueta": "segurar", "ator": "agentes"},
                                     {"acao": "unlabeled", "etiqueta": "segurar", "ator": "Dono"}]
        self.assertTrue(topicos.avaliar(d)["pode_mesclar"])

    def test_gate_5_dados_ilegiveis(self):
        for chave, valor in [("etiquetas", None), ("etiquetas", {"pr": []}), ("eventos_de_etiqueta", None),
                             ("eventos_de_etiqueta", [{"acao": "outra", "etiqueta": "x", "ator": "dono"}])]:
            with self.subTest(chave=chave, valor=valor):
                d = base()
                d[chave] = valor
                self.falha(d, 5)

    def test_gate_6_horario(self):
        def com_horario(horario, agora):
            d = base()
            d["config_principal"] = CONFIG.replace("caminhos-texto", f"auto-merge-horario: {horario}\ncaminhos-texto")
            d["agora"] = agora
            return d

        self.falha(com_horario("13:00-20:00 UTC-3", AGORA), 6)  # 12:00 em UTC-3
        self.assertTrue(topicos.avaliar(com_horario("08:00-20:00 UTC-3", AGORA))["pode_mesclar"])
        self.assertTrue(topicos.avaliar(com_horario("22:00-06:00 UTC", AGORA.replace(hour=3)))["pode_mesclar"])
        self.falha(com_horario("22:00-06:00 UTC", AGORA), 6)
        self.falha(com_horario("08:00-20:00 UTC-3", AGORA.replace(tzinfo=None)), 6)

    def test_gate_6_sem_horario_sem_restricao(self):
        d = base()
        d["agora"] = AGORA.replace(hour=4)
        self.assertTrue(topicos.avaliar(d)["pode_mesclar"])

    def test_gate_7_teto_diario(self):
        d = base()
        d["merges_automaticos"] = [AGORA - timedelta(minutes=10 * i) for i in range(topicos.TETO_DIARIO)]
        self.falha(d, 7)
        d["merges_automaticos"] = d["merges_automaticos"][:-1] + [AGORA - timedelta(hours=25)]
        self.assertTrue(topicos.avaliar(d)["pode_mesclar"])
        self.assertEqual(topicos.TETO_DIARIO, 100)

    def test_gate_7_dados_ilegiveis(self):
        for valor in [None, [AGORA.replace(tzinfo=None)], ["2026-12-06"]]:
            with self.subTest(valor=valor):
                d = base()
                d["merges_automaticos"] = valor
                self.falha(d, 7)
        d = base()
        del d["agora"]
        self.falha(d, 7)

    def test_gate_8_conta_propria_dos_agentes(self):
        for agentes, dono in [("dono", "dono"), ("Dono", "dono"), ("agentes", None), ("agentes", "")]:
            with self.subTest(agentes=agentes, dono=dono):
                d = base()
                d["conta_dos_agentes"], d["dono"] = agentes, dono
                self.falha(d, 8)


if __name__ == "__main__":
    unittest.main()
