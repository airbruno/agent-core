import copy
import importlib.util
import unicodedata
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("risco", ADAPTADOR / "risco.py")
risco = importlib.util.module_from_spec(spec)
spec.loader.exec_module(risco)

SHA = "a" * 40
SHA_VELHO = "b" * 40
AGORA = datetime(2026, 12, 6, 15, 0, tzinfo=timezone.utc)  # 12:00 em UTC-3

CONFIG = (
    "projeto: app\n"
    "plataforma: claude-code\n"
    "versao-agent-core: v6\n"
    "branch-principal: main\n"
    "arquivos-de-risco: package-lock.json\n"
    "auto-merge-baixo: sim\n"
    "auto-merge-medio: sim\n"
    "risco-alto-caminhos: package-lock.json, src/pagamentos/**\n"
    "risco-baixo-caminhos: docs/, notas/**/*.md\n"
    "\n"
    "# Particularidades\n"
)

PLANO = "## Plano\nRisco: baixo, só documentação\nBranch da feature: `feature/guia`\n"


def veredito(cabecalho, risco_="baixo", resultado="APROVADO", commit=SHA, juridico=None, autor="agentes",
             editado=False):
    linhas = [cabecalho, f"Commit: {commit}", f"Risco: {risco_}", f"Veredito: {resultado}"]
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
            {"autor": "agentes", "corpo": "Classificação de risco: baixo\nCommit: " + SHA, "editado": False},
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
    def nivel(self, dados, esperado):
        r = risco.avaliar(dados)
        self.assertEqual(r["nivel"], esperado, r)
        if esperado == risco.ALTO:
            self.assertFalse(r["pode_mesclar"], r)
            self.assertIn(1, r["gates"], r)
        return r

    def falha(self, dados, gate):
        r = risco.avaliar(dados)
        self.assertIn(gate, r["gates"], r)
        self.assertFalse(r["pode_mesclar"], r)
        return r


class TestCaminho(Base):
    def test_sintaxe_e_precedencia(self):
        casa = risco.casa_caminho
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
        with self.assertRaises(risco.gerar.ErroGerador):
            risco.casa_caminho("docs/[a]", "docs/a", sem_caixa=False, pasta_inteira=True)


class TestNivel(Base):
    def test_base_e_baixo_e_mesclavel(self):
        r = risco.avaliar(base())
        self.assertEqual(r["nivel"], risco.BAIXO, r)
        self.assertEqual(r["gates"], {}, r)
        self.assertTrue(r["pode_mesclar"])

    def test_fora_da_lista_baixa_e_medio(self):
        self.nivel(com_arquivos(arquivo("src/app.py")), risco.MEDIO)

    def test_txt_na_lista_baixa_e_baixo_e_md_aninhado_por_curinga(self):
        self.nivel(com_arquivos(arquivo("docs/notas.txt"), arquivo("notas/a/b.md")), risco.BAIXO)

    def test_extensao_executavel_nunca_e_baixo(self):
        for nome in ["docs/instalar.sh", "docs/gerar.py", "docs/guia.md.sh", "docs/x.MD"]:
            with self.subTest(nome=nome):
                self.nivel(com_arquivos(arquivo(nome)), risco.MEDIO)

    def test_manifesto_txt_nunca_e_baixo(self):
        for nome in ["docs/requirements-dev.txt", "docs/Constraints.txt", "docs/CMakeLists.txt"]:
            with self.subTest(nome=nome):
                self.nivel(com_arquivos(arquivo(nome)), risco.MEDIO)

    def test_lista_baixa_diferencia_maiusculas(self):
        self.nivel(com_arquivos(arquivo("Docs/guia.md")), risco.MEDIO)

    def test_risco_alto_caminhos_sem_caixa_e_nfc(self):
        nfd = unicodedata.normalize("NFD", "src/pagamentos/ação.md")
        for nome in ["src/pagamentos/a/b.py", "SRC/Pagamentos/x.md", nfd]:
            with self.subTest(nome=nome):
                self.nivel(com_arquivos(arquivo(nome)), risco.ALTO)

    def test_arquivos_de_risco(self):
        self.nivel(com_arquivos(arquivo("Package-Lock.json")), risco.ALTO)

    def test_arquivos_de_risco_sem_repetir_em_risco_alto_caminhos(self):
        d = com_arquivos(arquivo("app/Package.resolved"))
        d["config_principal"] = (
            "projeto: app\nplataforma: claude-code\nversao-agent-core: v6\nbranch-principal: main\n"
            "arquivos-de-risco: app/Package.resolved\nauto-merge-baixo: sim\nrisco-baixo-caminhos: docs/\n")
        self.nivel(d, risco.ALTO)

    def test_caracteres_invisiveis_no_caminho(self):
        self.nivel(com_arquivos(arquivo("docs/.c\u200claude/x.md")), risco.ALTO)
        self.nivel(com_arquivos(arquivo("docs/CLAUDE\u200b.md")), risco.ALTO)
        self.nivel(com_arquivos(arquivo("src/paga\u200dmentos/x.py")), risco.ALTO)
        self.nivel(com_arquivos(arquivo("docs/gu\u200bia.md")), risco.MEDIO)

    def test_arquivos_de_risco_fora_da_sintaxe_e_alto(self):
        d = base()
        d["config_principal"] = CONFIG.replace("arquivos-de-risco: package-lock.json",
                                               "arquivos-de-risco: package-lock.json, a/[b]")
        self.nivel(d, risco.ALTO)

    def test_lista_fixa_em_qualquer_nivel_vence_a_lista_baixa(self):
        for nome in ["docs/.github/x.md", ".claude/agents/a.md", "docs/a/.Claude/x.md", "docs/CLAUDE.md",
                     "docs/x/agents.md", "docs/ci_scripts/a.md", "config.md", "Config.md"]:
            with self.subTest(nome=nome):
                self.nivel(com_arquivos(arquivo(nome)), risco.ALTO)

    def test_config_md_fora_da_raiz_nao_e_da_lista_fixa(self):
        self.nivel(com_arquivos(arquivo("docs/config.md")), risco.BAIXO)

    def test_renomeacao_conta_o_caminho_antigo(self):
        self.nivel(com_arquivos(arquivo("docs/a.md", "renamed", "src/pagamentos/a.md")), risco.ALTO)
        self.nivel(com_arquivos(arquivo("docs/a.md", "renamed", "src/a.md")), risco.MEDIO)
        self.nivel(com_arquivos(arquivo("docs/b.md", "copied", ".github/a.md")), risco.ALTO)

    def test_renomeacao_sem_previous_filename_e_alto(self):
        self.nivel(com_arquivos(arquivo("docs/a.md", "renamed")), risco.ALTO)

    def test_remocao_conta_o_caminho(self):
        self.nivel(com_arquivos(arquivo("src/pagamentos/x.py", "removed", modo_novo=None)), risco.ALTO)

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
                self.nivel(com_arquivos(a), risco.ALTO)

    def test_modo_ausente_ou_ilegivel_e_alto(self):
        for a in [arquivo("docs/a.md", modo_novo=None), arquivo("docs/a.md", "added", modo_novo="644"),
                  arquivo("docs/a.md", "removed", modo_antigo=None)]:
            with self.subTest(a=a):
                self.nivel(com_arquivos(a), risco.ALTO)

    def test_binario_sem_patch_e_alto(self):
        self.nivel(com_arquivos(arquivo("docs/a.md", patch=None)), risco.ALTO)

    def test_lista_truncada_ou_diferente_do_total_e_alto(self):
        d = base()
        d["pr"]["total_arquivos"] = 2
        self.nivel(d, risco.ALTO)
        d = com_arquivos(*[arquivo(f"docs/{i}.md") for i in range(risco.LIMITE_DE_ARQUIVOS)])
        self.nivel(d, risco.ALTO)
        self.nivel(com_arquivos(), risco.ALTO)

    def test_caminho_e_status_ilegiveis_sao_alto(self):
        for a in [arquivo("../docs/a.md"), arquivo("docs//a.md"), arquivo("/docs/a.md"), arquivo("docs\\a.md"),
                  arquivo("docs/a.md", status="desconhecido"), {"status": "modified"}, "docs/a.md"]:
            with self.subTest(a=a):
                self.nivel(com_arquivos(a), risco.ALTO)

    def test_agent_core_e_repositorio_de_teste_sao_sempre_alto(self):
        for repo in ["airbruno/agent-core", "outro/Agent-Core-Teste"]:
            with self.subTest(repo=repo):
                d = base()
                d["repositorio"] = d["pr"]["repo_da_head"] = repo
                self.nivel(d, risco.ALTO)

    def test_pr_que_nao_e_o_pr_final_e_alto(self):
        for campo, valor in [("base", "develop"), ("head", "feature/outra"), ("repo_da_head", "fork/app"),
                             ("head", "main")]:
            with self.subTest(campo=campo, valor=valor):
                d = base()
                d["pr"][campo] = valor
                self.nivel(d, risco.ALTO)

    def test_issue_mae_sem_branch_ou_com_duas_e_alto(self):
        for plano in ["Risco: baixo\n", PLANO + "Branch da feature: feature/outra\n"]:
            with self.subTest(plano=plano):
                d = base()
                d["issue_mae"]["versoes"] = [plano]
                self.nivel(d, risco.ALTO)

    def test_plano_medio_e_medio(self):
        d = base()
        d["issue_mae"]["versoes"] = [PLANO.replace("Risco: baixo", "Risco: médio")]
        self.nivel(d, risco.MEDIO)

    def test_plano_sem_risco_ou_ilegivel_e_alto(self):
        for linha in ["", "Risco: talvez", "Risco: medio", "**Risco:** baixo"]:
            with self.subTest(linha=linha):
                d = base()
                d["issue_mae"]["versoes"] = [PLANO.replace("Risco: baixo, só documentação", linha)]
                self.nivel(d, risco.ALTO)

    def test_plano_vale_o_mais_alto_do_historico(self):
        d = base()
        d["issue_mae"]["versoes"] = [PLANO.replace("Risco: baixo", "Risco: alto"), PLANO]
        self.nivel(d, risco.ALTO)

    def test_plano_cita_outro_nivel_na_linha(self):
        d = base()
        d["issue_mae"]["versoes"] = [PLANO.replace("só documentação", "mas toca algo alto")]
        self.nivel(d, risco.ALTO)

    def test_plano_editado_apos_aprovacao_ou_sem_informacao_e_alto(self):
        for valor in [True, None]:
            with self.subTest(valor=valor):
                d = base()
                d["issue_mae"]["editada_apos_aprovacao"] = valor
                self.nivel(d, risco.ALTO)

    def test_veredito_medio_e_medio(self):
        d = base()
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", risco_="médio")
        self.nivel(d, risco.MEDIO)

    def test_veredito_sem_risco_ou_ilegivel_e_alto(self):
        for corpo in [f"Revisão do PR final\nCommit: {SHA}\nVeredito: APROVADO\nJurídico: não",
                      f"Revisão do PR final\nCommit: {SHA}\nRisco: pouco\nVeredito: APROVADO\nJurídico: não",
                      f"Revisão do PR final\nCommit: {SHA}\nRisco: baixo\nRisco: baixo\nVeredito: APROVADO"]:
            with self.subTest(corpo=corpo):
                d = base()
                d["comentarios_pr_final"][1] = {"autor": "agentes", "corpo": corpo, "editado": False}
                self.nivel(d, risco.ALTO)

    def test_veredito_editado_e_alto(self):
        for editado in [True, None]:
            with self.subTest(editado=editado):
                d = base()
                d["comentarios_pr_final"][1] = veredito("Revisão do PR final", juridico="não", editado=editado)
                self.nivel(d, risco.ALTO)

    def test_rodada_3_de_3_e_alto(self):
        for primeira in ["Rodada 3 de 3", "Jurídico — Rodada 3 de 3"]:
            with self.subTest(primeira=primeira):
                d = base()
                d["comentarios_tarefas"].append({"autor": "agentes", "corpo": primeira + "\n\nAPROVADO"})
                self.nivel(d, risco.ALTO)

    def test_tarefa_de_correcao_e_alto(self):
        d = base()
        d["sub_issues"].append("Contexto: a prova falhou.\nTentativa 1 de 2")
        self.nivel(d, risco.ALTO)

    def test_config_ilegivel_e_alto(self):
        for texto in ["", "projeto: app\n", CONFIG.replace("auto-merge-baixo: sim", "auto-merge-baixo: talvez"),
                      CONFIG.replace("plataforma: claude-code\n", "plataforma: claude-code\ncampo-novo: x\n")]:
            with self.subTest(texto=texto[:40]):
                d = base()
                d["config_principal"] = texto
                self.nivel(d, risco.ALTO)

    def test_campo_no_corpo_do_config_nao_vale(self):
        d = base()
        d["config_principal"] = CONFIG.replace("auto-merge-baixo: sim\nauto-merge-medio: sim\n", "") + \
            "\nauto-merge-baixo: sim\n"
        self.falha(d, 1)

    def test_dados_ausentes_ou_erro_sao_alto(self):
        for chave in ["repositorio", "pr", "arquivos", "issue_mae", "comentarios_pr_final", "comentarios_tarefas",
                      "sub_issues", "conta_dos_agentes"]:
            with self.subTest(chave=chave):
                d = base()
                del d[chave]
                self.nivel(d, risco.ALTO)
        for dados in [None, [], {}]:
            with self.subTest(dados=dados):
                self.nivel(dados, risco.ALTO)


class TestGates(Base):
    def test_gate_1_switch_do_nivel(self):
        d = com_arquivos(arquivo("src/app.py"))
        d["config_principal"] = CONFIG.replace("auto-merge-medio: sim\nrisco-alto-caminhos", "risco-alto-caminhos")
        self.falha(d, 1)
        d = base()
        d["config_principal"] = CONFIG.replace("auto-merge-baixo: sim\nauto-merge-medio: sim\n",
                                               "auto-merge-baixo: nao\n")
        self.falha(d, 1)
        d = com_arquivos(arquivo("src/app.py"))
        self.assertTrue(risco.avaliar(d)["pode_mesclar"])

    def test_gate_1_alto_nunca_mescla(self):
        r = self.falha(com_arquivos(arquivo("config.md")), 1)
        self.assertEqual(r["nivel"], risco.ALTO)

    def test_nivel_alto_nunca_mescla_mesmo_sem_o_gate_do_switch(self):
        original = risco._Avaliacao.gate_switch
        risco._Avaliacao.gate_switch = lambda self: None
        try:
            r = risco.avaliar(com_arquivos(arquivo("config.md")))
        finally:
            risco._Avaliacao.gate_switch = original
        self.assertEqual(r["nivel"], risco.ALTO)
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

    def test_gate_2_veredito_alto_mesmo_aprovado(self):
        d = base()
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", risco_="alto")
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
                self.assertTrue(risco.avaliar(d)["pode_mesclar"], risco.avaliar(d))

    def test_gate_2_dono_so_restringe(self):
        d = base()
        d["comentarios_pr_final"].append(veredito("Segurança — Revisão do PR final", resultado="MUDANÇAS NECESSÁRIAS",
                                                  autor="dono"))
        self.falha(d, 2)
        d = base()
        d["comentarios_pr_final"].append(veredito("Revisão do PR final", risco_="médio", autor="Dono", juridico="não"))
        self.nivel(d, risco.MEDIO)
        d = base()
        d["comentarios_pr_final"].append(veredito("Revisão do PR final", risco_="alto", autor="dono", juridico="não"))
        self.nivel(d, risco.ALTO)
        d = base()
        d["comentarios_pr_final"][2] = veredito("Segurança — Revisão do PR final", autor="dono")
        self.falha(d, 2)
        # Um veredito antigo do dono (outro commit) não restringe o commit atual.
        d = base()
        d["comentarios_pr_final"].append(veredito("Segurança — Revisão do PR final", resultado="MUDANÇAS NECESSÁRIAS",
                                                  risco_="alto", commit=SHA_VELHO, autor="dono"))
        r = risco.avaliar(d)
        self.assertTrue(r["pode_mesclar"], r)
        self.assertEqual(r["nivel"], risco.BAIXO)

    def test_gate_3_dono_decide(self):
        for onde in ["comentarios_tarefas", "comentarios_pr_final"]:
            with self.subTest(onde=onde):
                d = base()
                corpo = "Jurídico — Rodada 1 de 3\n\nDONO DECIDE: termos de uso."
                if onde == "comentarios_pr_final":
                    corpo = veredito("Jurídico — Revisão do PR final", resultado="DONO DECIDE")["corpo"]
                d[onde].append({"autor": "agentes", "corpo": corpo, "editado": False})
                r = self.falha(d, 3)
                self.assertEqual(r["nivel"], risco.ALTO)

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
        r = risco.avaliar(d)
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
        self.assertTrue(risco.avaliar(com_ci(src, checks=[ci_ok, prova]))["pode_mesclar"])
        # O check do ci-externo casa só pelo slug do app, nunca pelo nome.
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "app": "github-actions", "nome": "xcode-cloud"}]), 4)
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "app": None, "nome": "xcode-cloud"}]), 4)
        self.falha(com_ci(src, checks=[ci_ok, {**prova, "app": "Xcode-Cloud"}]), 4)
        # Caminho com caractere invisível não conta como pastas-sem-build.
        self.falha(com_ci(arquivo("docs/a\u200b.md"), checks=[ci_ok]), 4)
        self.assertTrue(risco.avaliar(com_ci(arquivo("docs/a.md"), checks=[ci_ok]))["pode_mesclar"])
        # Só pastas-sem-build: a prova externa não é exigida, os checks do commit atual sim.
        self.assertTrue(risco.avaliar(com_ci(checks=[ci_ok]))["pode_mesclar"])
        self.falha(com_ci(checks=[]), 4)
        self.falha(com_ci(checks=[{**ci_ok, "conclusao": "failure"}]), 4)
        # Um arquivo fora delas (ou renomeado de fora) volta a exigir a prova.
        self.falha(com_ci(arquivo("docs/a.md"), src, checks=[ci_ok]), 4)
        self.falha(com_ci(arquivo("docs/a.md", "renamed", "src/a.md"), checks=[ci_ok]), 4)
        self.falha(com_ci(arquivo("Docs/a.md"), checks=[ci_ok]), 4)

    def test_gate_5_etiquetas(self):
        for onde, nome in [("pr", "segurar"), ("issue_mae", "risco:alto"), ("pr", "Risco:Alto"),
                           ("pr", "risco: alto"), ("issue_mae", "segurar-merge"), ("pr", "seg\u200burar")]:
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
        self.assertTrue(risco.avaliar(d)["pode_mesclar"])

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
            d["config_principal"] = CONFIG.replace("risco-baixo", f"auto-merge-horario: {horario}\nrisco-baixo")
            d["agora"] = agora
            return d

        self.falha(com_horario("13:00-20:00 UTC-3", AGORA), 6)  # 12:00 em UTC-3
        self.assertTrue(risco.avaliar(com_horario("08:00-20:00 UTC-3", AGORA))["pode_mesclar"])
        self.assertTrue(risco.avaliar(com_horario("22:00-06:00 UTC", AGORA.replace(hour=3)))["pode_mesclar"])
        self.falha(com_horario("22:00-06:00 UTC", AGORA), 6)
        self.falha(com_horario("08:00-20:00 UTC-3", AGORA.replace(tzinfo=None)), 6)

    def test_gate_6_sem_horario_sem_restricao(self):
        d = base()
        d["agora"] = AGORA.replace(hour=4)
        self.assertTrue(risco.avaliar(d)["pode_mesclar"])

    def test_gate_7_teto_diario(self):
        d = base()
        d["merges_automaticos"] = [AGORA - timedelta(minutes=10 * i) for i in range(risco.TETO_DIARIO)]
        self.falha(d, 7)
        d["merges_automaticos"] = d["merges_automaticos"][:-1] + [AGORA - timedelta(hours=25)]
        self.assertTrue(risco.avaliar(d)["pode_mesclar"])
        self.assertEqual(risco.TETO_DIARIO, 100)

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
