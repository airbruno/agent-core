import copy
import importlib.util
import io
import json
import re
import unittest
from datetime import datetime, timezone
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent
DADOS = Path(__file__).resolve().parent / "dados"
spec = importlib.util.spec_from_file_location("diagnostico", ADAPTADOR / "diagnostico.py")
dg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dg)

AGORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
SHA = "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678"


def base():
    return json.loads((DADOS / "diagnostico-dados.json").read_text(encoding="utf-8"))


def c(corpo, criado="2026-12-10T10:00:00Z", autor="agentes-bot", atualizado=None):
    return {"autor": autor, "corpo": corpo, "criado": criado, "atualizado": atualizado or criado}


def pr_aberto(numero, corpo="Closes #13\n", criado="2026-12-10T10:00:00Z", comentarios=(), rascunho=False):
    return {"numero": numero, "titulo": f"PR {numero}", "estado": "open", "mesclado": False, "rascunho": rascunho,
            "criado": criado, "atualizado": criado, "corpo": corpo, "sha": "c" * 40, "comentarios": list(comentarios)}


def final(checks, rascunho=False, estado="open", mesclado=False, comentarios=()):
    return {"numero": 20, "titulo": "Escala em cartões", "estado": estado, "mesclado": mesclado, "rascunho": rascunho,
            "criado": "2026-12-10T12:00:00Z", "atualizado": "2026-12-10T13:00:00Z", "corpo": "Issue mãe: #12\n",
            "sha": SHA, "checks": checks, "checks_lidos": True, "comentarios": list(comentarios)}


def check(nome, conclusao="success", estado="completed", inicio="2026-12-10T13:00:00Z"):
    return {"nome": nome, "app": "github-actions", "estado": estado, "conclusao": conclusao, "inicio": inicio}


def achados(dados, agora=AGORA):
    return {x["codigo"]: x for x in dg.diagnosticar(dados, agora)["achados"]}


class TestBase(unittest.TestCase):
    def test_feature_saudavel_nao_acha_nada(self):
        r = dg.diagnosticar(base(), AGORA)
        self.assertEqual(r["achados"], [])
        self.assertEqual(r["feature"]["estado"], "em-andamento")
        self.assertEqual(r["sua_vez"], [])
        self.assertEqual([(t["numero"], t["estado"]) for t in r["andamento"]],
                         [(13, "em andamento"), (14, "pronta")])
        self.assertTrue(r["completo"])


class TestFeatureSemAtividade(unittest.TestCase):
    def dados(self, hora):
        d = base()
        d["mae"]["atualizada"] = hora
        d["subissues"][0]["atualizada"] = hora
        d["subissues"][1]["atualizada"] = hora
        d["prs_tarefa"][0]["atualizado"] = hora
        d["ao_vivo"]["sessoes"] = []
        return d

    def test_mais_de_24h(self):
        x = achados(self.dados("2026-12-09T14:00:00Z"))["feature-sem-atividade"]  # 25 h
        self.assertEqual((x["gravidade"], x["quem"]), ("alta", "orquestrador"))
        self.assertIn("há 25 h", x["texto"])

    def test_menos_de_24h_nao_acha(self):
        self.assertNotIn("feature-sem-atividade", achados(self.dados("2026-12-09T16:00:00Z")))  # 23 h

    def test_atividade_de_um_pr_conta(self):
        d = self.dados("2026-12-09T14:00:00Z")
        d["prs_tarefa"][0]["atualizado"] = "2026-12-10T14:00:00Z"
        self.assertNotIn("feature-sem-atividade", achados(d))

    def test_esperando_o_dono_nao_e_sem_atividade(self):
        d = self.dados("2026-12-08T14:00:00Z")
        d["mae"]["corpo"] = d["mae"]["corpo"].replace("nada pendente de você", "- Aprovar o plano")
        self.assertNotIn("feature-sem-atividade", achados(d))

    def test_vigia_marcou_retomar(self):
        d = base()
        d["mae"]["corpo"] = d["mae"]["corpo"].replace("nada pendente de você", "- retomar esta feature")
        x = achados(d)
        self.assertEqual(x["feature-parada-vigia"]["gravidade"], "critica")
        self.assertNotIn("feature-sem-atividade", x)

    def test_mae_fechada(self):
        d = base()
        d["mae"]["estado"] = "closed"
        r = dg.diagnosticar(d, AGORA)
        self.assertEqual([x["codigo"] for x in r["achados"]], ["mae-fechada"])
        self.assertEqual(r["feature"]["estado"], "encerrada")

    def test_sem_branch_da_feature(self):
        d = base()
        d["branch_feature"] = None
        self.assertEqual(achados(d)["branch-da-feature-ausente"]["gravidade"], "alta")


class TestPrDeTarefa(unittest.TestCase):
    def test_sem_veredito_ha_mais_de_6h(self):
        d = base()
        d["prs_tarefa"].append(pr_aberto(17, criado="2026-12-10T08:00:00Z"))  # 7 h
        x = achados(d)["pr-sem-veredito"]
        self.assertEqual((x["gravidade"], x["quem"]), ("alta", "orquestrador"))

    def test_sem_veredito_ha_menos_de_6h_ou_rascunho_ou_com_rodada(self):
        d = base()
        d["prs_tarefa"].append(pr_aberto(17, criado="2026-12-10T09:30:00Z"))  # 5,5 h
        self.assertNotIn("pr-sem-veredito", achados(d))
        d["prs_tarefa"][-1].update(criado="2026-12-10T08:00:00Z", rascunho=True)
        self.assertNotIn("pr-sem-veredito", achados(d))
        d["prs_tarefa"][-1].update(rascunho=False, comentarios=[c("Rodada 1 de 3\nVeredito: MUDANÇAS NECESSÁRIAS")])
        self.assertNotIn("pr-sem-veredito", achados(d))

    def test_rodada_3_de_3(self):
        d = base()
        d["prs_tarefa"].append(pr_aberto(17, comentarios=[c("Rodada 2 de 3\nMUDANÇAS NECESSÁRIAS"),
                                                           c("Segurança — Rodada 3 de 3\nVeredito: MUDANÇAS NECESSÁRIAS")]))
        x = achados(d)["rodada-3-de-3"]
        self.assertEqual((x["gravidade"], x["quem"]), ("alta", "dono"))
        self.assertIn("ainda não foi marcada como bloqueada", x["texto"])

    def test_rodada_3_aprovada_nao_acha(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:aguardando-merge"]
        d["prs_tarefa"].append(pr_aberto(17, comentarios=[c("Rodada 3 de 3\nVeredito: APROVADO")]))
        self.assertNotIn("rodada-3-de-3", achados(d))

    def test_aprovado_sem_etiqueta(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:revisao"]
        d["prs_tarefa"].append(pr_aberto(17, comentarios=[c("Rodada 1 de 3\nVeredito: APROVADO")]))
        self.assertIn("aprovado-sem-etiqueta", achados(d))

    def test_aprovado_sem_merge(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:aguardando-merge"]
        d["prs_tarefa"].append(pr_aberto(17, comentarios=[c("Rodada 1 de 3\nVeredito: APROVADO")]))
        x = achados(d)["pr-aprovado-sem-merge"]
        self.assertEqual(x["quem"], "orquestrador")


class TestTarefaBloqueada(unittest.TestCase):
    def dados(self, comentarios):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:bloqueada"]
        d["subissues"][0]["comentarios"] = comentarios
        return d

    def test_com_motivo_da_lista_fechada(self):
        d = self.dados([c("Motivo: 4\nO conflito afeta a tarefa #14.")])
        x = achados(d)["tarefa-bloqueada"]
        self.assertEqual((x["gravidade"], x["quem"]), ("critica", "dono"))
        self.assertIn("Motivo 4: Conflito que afeta outra tarefa", x["texto"])
        r = dg.diagnosticar(d, AGORA)
        self.assertEqual(r["feature"]["estado"], "bloqueada")
        self.assertEqual(r["andamento"][0]["estado"], "bloqueada")
        self.assertIn("Destravar a tarefa #13", [i["texto"] for i in r["sua_vez"]])

    def test_motivo_por_extenso(self):
        x = achados(self.dados([c("Motivo: Requisito ambíguo\nQual a escala?")]))["tarefa-bloqueada"]
        self.assertIn("Motivo 3: Requisito ambíguo", x["texto"])

    def test_sem_motivo(self):
        x = achados(self.dados([]))["tarefa-bloqueada"]
        self.assertIn("sem a linha 'Motivo:'", x["texto"])

    def test_motivo_fora_da_lista_nao_vale(self):
        x = achados(self.dados([c("Motivo: 9")]))["tarefa-bloqueada"]
        self.assertIn("sem a linha 'Motivo:'", x["texto"])


class TestPrFinal(unittest.TestCase):
    def dados(self, checks, **kw):
        d = base()
        d["subissues"][0].update(estado="closed", etiquetas=[])
        d["pr_final"] = final(checks, **kw)
        return d

    def test_prova_da_feature_falhou(self):
        d = self.dados([check("CI ok", "failure"), check("Build", "success")])
        r = dg.diagnosticar(d, AGORA)
        x = {y["codigo"]: y for y in r["achados"]}["prova-da-feature-falhou"]
        self.assertEqual((x["gravidade"], x["quem"]), ("critica", "orquestrador"))
        self.assertIn("CI ok (failure)", x["texto"])
        self.assertIn("a1b2c3d", x["texto"])
        self.assertEqual(r["feature"]["estado"], "prova-falhou")
        self.assertEqual(r["achados"][0]["codigo"], "prova-da-feature-falhou")
        self.assertNotIn("pr-final-aguardando-o-dono", {y["codigo"] for y in r["achados"]})

    def test_conclusoes_que_o_painel_trata_como_falha(self):
        for conclusao in ("timed_out", "cancelled", "action_required"):
            with self.subTest(conclusao):
                self.assertIn("prova-da-feature-falhou", achados(self.dados([check("CI ok", conclusao)])))
        for conclusao in ("skipped", "neutral", "success"):
            with self.subTest(conclusao):
                self.assertNotIn("prova-da-feature-falhou", achados(self.dados([check("CI ok", conclusao)])))

    def test_tarefa_de_correcao_na_ultima_tentativa(self):
        d = self.dados([check("CI ok", "failure")])
        d["subissues"].append({"numero": 15, "titulo": "Corrigir a prova", "estado": "open", "etiquetas": ["agente:em-andamento"],
                               "responsaveis": [], "criada": "2026-12-10T13:30:00Z", "atualizada": "2026-12-10T14:00:00Z",
                               "corpo": "Tentativa 2 de 2\nErro no CI.", "comentarios": []})
        x = achados(d)["prova-da-feature-falhou"]
        self.assertIn("#15 (Tentativa 2 de 2)", x["texto"])
        self.assertIn("terceira falha", x["acao_sugerida"])

    def test_ci_em_andamento_recente_e_info(self):
        d = self.dados([check("Build", None, "in_progress", "2026-12-10T14:50:00Z")])
        x = achados(d)["ci-em-andamento"]
        self.assertEqual((x["gravidade"], x["quem"]), ("info", "ninguem"))
        self.assertEqual(dg.diagnosticar(d, AGORA)["feature"]["estado"], "em-andamento")

    def test_ci_em_andamento_alem_do_piso(self):
        x = achados(self.dados([check("Build", None, "queued", "2026-12-10T14:00:00Z")]))["ci-em-andamento"]
        self.assertEqual(x["gravidade"], "media")

    def test_pronto_esperando_o_dono(self):
        d = self.dados([check("CI ok")])
        r = dg.diagnosticar(d, AGORA)
        x = {y["codigo"]: y for y in r["achados"]}["pr-final-aguardando-o-dono"]
        self.assertEqual((x["gravidade"], x["quem"]), ("alta", "dono"))
        self.assertEqual(r["feature"]["estado"], "aguardando-merge")
        self.assertTrue(any("pull/20" in i["link"] for i in r["sua_vez"]))
        self.assertIn("sua-vez-desatualizada", {y["codigo"] for y in r["achados"]})  # o bloco diz "nada pendente"

    def test_rascunho(self):
        d = self.dados([check("CI ok")], rascunho=True)
        self.assertIn("pr-final-rascunho", achados(d))
        self.assertNotIn("pr-final-aguardando-o-dono", achados(d))

    def test_sem_checks(self):
        d = self.dados([])
        self.assertEqual(achados(d)["pr-final-sem-checks"]["gravidade"], "info")
        d["config"]["ci-externo"] = "xcode-cloud"
        self.assertEqual(achados(d)["pr-final-sem-checks"]["gravidade"], "media")

    def test_checks_nao_lidos_nao_viram_aguardando_o_dono(self):
        d = self.dados([check("CI ok")])
        d["pr_final"]["checks_lidos"] = False
        d["pr_final"]["checks"] = []
        self.assertNotIn("pr-final-sem-checks", achados(d))

    def test_tarefas_fechadas_sem_pr_final(self):
        d = base()
        d["subissues"][0].update(estado="closed", etiquetas=[])
        self.assertIn("pr-final-ausente", achados(d))

    def test_entregue_por_merge_automatico(self):
        d = self.dados([check("CI ok")], estado="closed", mesclado=True,
                       comentarios=[c(f"Merge automático: #20 {SHA}")])
        r = dg.diagnosticar(d, AGORA)
        self.assertEqual(r["feature"]["estado"], "entregue")
        self.assertIn("merge automático", {y["codigo"]: y for y in r["achados"]}["feature-entregue"]["texto"])

    def test_pr_final_fechado_sem_merge(self):
        self.assertIn("pr-final-fechado", achados(self.dados([check("CI ok")], estado="closed")))


class TestRegistroDoPlano(unittest.TestCase):
    REGISTRO = "Registro do plano\nBranch da feature: feature/escala\nTópicos: nenhum\nJurídico: não\n"

    def dados(self, comentarios=(), switches=True):
        d = base()
        d["subissues"][0].update(estado="closed", etiquetas=[])
        d["pr_final"] = final([check("CI ok")])
        if switches:
            d["config"]["auto-merge"] = "texto"
        d["mae"]["comentarios"] = list(comentarios)
        return d

    def test_ausente_com_switch_ligado(self):
        x = achados(self.dados())["registro-do-plano-ausente"]
        self.assertEqual((x["gravidade"], x["quem"]), ("alta", "orquestrador"))

    def test_sem_switch_nao_exige(self):
        a = achados(self.dados(switches=False))
        self.assertNotIn("registro-do-plano-ausente", a)
        self.assertNotIn("registro-do-plano-invalido", a)

    def test_sem_pr_final_nao_exige(self):
        d = self.dados()
        d["pr_final"] = None
        self.assertNotIn("registro-do-plano-ausente", achados(d))

    def test_valido(self):
        a = achados(self.dados([c(self.REGISTRO)]))
        self.assertNotIn("registro-do-plano-ausente", a)
        self.assertNotIn("registro-do-plano-invalido", a)

    def test_editado(self):
        a = achados(self.dados([c(self.REGISTRO, atualizado="2026-12-10T11:00:00Z")]))
        self.assertIn("editado", a["registro-do-plano-invalido"]["texto"])

    def test_malformado_e_outra_branch(self):
        for corpo, trecho in [("**Registro do plano**\nBranch da feature: feature/escala\nTópicos: nenhum\nJurídico: não\n",
                               "primeira linha"),
                              (self.REGISTRO.replace("feature/escala", "feature/outra"), "branch do registro"),
                              ("Registro do plano\nBranch da feature: feature/escala\nTópicos: nenhum\n", "falta")]:
            with self.subTest(trecho):
                self.assertIn(trecho, achados(self.dados([c(corpo)]))["registro-do-plano-invalido"]["texto"])

    def test_registro_de_outra_conta_nao_conta(self):
        self.assertIn("registro-do-plano-ausente", achados(self.dados([c(self.REGISTRO, autor="dono")])))


class TestDonoDecide(unittest.TestCase):
    def test_no_pr_de_tarefa_mesclado(self):
        d = base()
        d["prs_tarefa"][0]["comentarios"].append(c("Jurídico — Rodada 1 de 3\nVeredito: DONO DECIDE\nTermos novos."))
        x = achados(d)["dono-decide-pendente"]
        self.assertEqual((x["gravidade"], x["quem"]), ("alta", "dono"))
        self.assertIn("#16", x["texto"])
        self.assertIn("gate 3", x["texto"])

    def test_no_pr_final(self):
        d = base()
        d["pr_final"] = final([check("CI ok")], comentarios=[c("Jurídico — Revisão do PR final\nVeredito: DONO DECIDE")])
        self.assertIn("#20", achados(d)["dono-decide-pendente"]["texto"])

    def test_so_conta_comentario_do_juridico(self):
        d = base()
        d["prs_tarefa"][0]["comentarios"].append(c("Rodada 1 de 3\nO jurídico não disse DONO DECIDE aqui."))
        self.assertNotIn("dono-decide-pendente", achados(d))


class TestSuaVez(unittest.TestCase):
    def test_lista_os_itens(self):
        d = base()
        d["mae"]["corpo"] = d["mae"]["corpo"].replace(
            "nada pendente de você",
            "- Fazer o merge do PR final [#20](https://github.com/exemplo/app/pull/20)\n- Decidir o ponto do jurídico")
        r = dg.diagnosticar(d, AGORA)
        x = {y["codigo"]: y for y in r["achados"]}["sua-vez-pendente"]
        self.assertIn("Fazer o merge do PR final #20", x["texto"])
        self.assertIn("Decidir o ponto do jurídico", x["texto"])
        self.assertEqual(len(r["sua_vez"]), 2)
        self.assertEqual(r["sua_vez"][0]["link"], "https://github.com/exemplo/app/pull/20")

    def test_comentario_html_e_nada_pendente(self):
        d = base()
        d["mae"]["corpo"] = d["mae"]["corpo"].replace("nada pendente de você", "<!-- escreva aqui -->\nNada pendente de você")
        self.assertEqual(dg.diagnosticar(d, AGORA)["sua_vez"], [])

    def test_plano_aguardando(self):
        d = base()
        d["subissues"] = []
        d["prs_tarefa"] = []
        d["mae"]["corpo"] = d["mae"]["corpo"].replace("nada pendente de você", "- Aprovar o plano")
        r = dg.diagnosticar(d, AGORA)
        self.assertEqual(r["feature"]["estado"], "aguardando-plano")
        self.assertIn("plano-aguardando-o-dono", {x["codigo"] for x in r["achados"]})


class TestAoVivo(unittest.TestCase):
    def sessao(self, d, **kw):
        d["ao_vivo"]["sessoes"] = [dict(d["ao_vivo"]["sessoes"][0], **kw)]
        return d

    def test_sem_sinal_acima_de_10_min(self):
        x = achados(self.sessao(base(), atualizado="2026-12-10T14:48:00Z"))["sessao-sem-sinal"]  # 12 min
        self.assertEqual(x["gravidade"], "alta")
        self.assertIn("sem sinal", x["texto"])

    def test_dentro_dos_10_min_nao_acha(self):
        self.assertNotIn("sessao-sem-sinal", achados(self.sessao(base(), atualizado="2026-12-10T14:52:00Z")))

    def test_ocioso_e_encerrada_nao_sao_sem_sinal(self):
        for estado in ("ocioso", "encerrada"):
            self.assertNotIn("sessao-sem-sinal", achados(self.sessao(base(), estado=estado, atualizado="2026-12-10T10:00:00Z")))

    def test_esperando_voce_traz_o_motivo(self):
        x = achados(self.sessao(base(), estado="esperando-voce", motivo="Claude needs your permission to use Bash"))
        self.assertIn("permission to use Bash", x["sessao-esperando-voce"]["texto"])
        self.assertEqual(x["sessao-esperando-voce"]["quem"], "dono")

    def test_nenhuma_sessao_na_feature_em_andamento(self):
        d = base()
        d["ao_vivo"]["sessoes"] = []
        self.assertEqual(achados(d)["sem-sessao-ao-vivo"]["gravidade"], "media")

    def test_canal_desligado(self):
        d = base()
        d["ao_vivo"] = {"consultado": False, "canal": None, "sessoes": []}
        a = achados(d)
        self.assertEqual(a["ao-vivo-desligado"]["gravidade"], "info")
        self.assertNotIn("sem-sessao-ao-vivo", a)


class TestEtiquetas(unittest.TestCase):
    def test_revisao_sem_pr_aberto(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:revisao"]
        self.assertIn("revisao-sem-pr", achados(d))

    def test_revisao_com_pr_aberto_esta_certo(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:revisao"]
        d["prs_tarefa"].append(pr_aberto(17, comentarios=[c("Rodada 1 de 3\nVeredito: MUDANÇAS NECESSÁRIAS")]))
        self.assertNotIn("revisao-sem-pr", achados(d))

    def test_em_andamento_parada_ha_24h(self):
        d = base()
        d["subissues"][0]["atualizada"] = "2026-12-09T10:00:00Z"
        d["mae"]["atualizada"] = "2026-12-10T14:30:00Z"
        x = achados(d)["em-andamento-parada"]
        self.assertEqual(x["gravidade"], "media")
        self.assertIn("#13", x["texto"])

    def test_subissue_aberta_com_pr_mesclado(self):
        d = base()
        d["prs_tarefa"][0]["corpo"] = "Closes #13\n"
        self.assertIn("subissue-aberta-pr-mesclado", achados(d))

    def test_subissue_aberta_com_pr_fechado_sem_merge(self):
        d = base()
        d["prs_tarefa"][0].update(corpo="Closes #13\n", mesclado=False)
        x = achados(d)["subissue-aberta-pr-fechado"]
        self.assertEqual(x["gravidade"], "alta")

    def test_etiquetas_conflitantes_e_sem_etiqueta(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:em-andamento", "agente:revisao"]
        self.assertIn("etiquetas-conflitantes", achados(d))
        d["subissues"][0]["etiquetas"] = []
        self.assertIn("tarefa-sem-etiqueta", achados(d))


class TestOrdem(unittest.TestCase):
    def test_ordenado_por_gravidade(self):
        d = base()
        d["subissues"][0].update(etiquetas=["agente:bloqueada"], comentarios=[c("Motivo: 1")])
        d["subissues"][1].update(estado="open", etiquetas=["agente:revisao"])
        d["ao_vivo"]["sessoes"] = []
        d["pr_final"] = final([check("CI ok", "failure"), check("Build", None, "queued", "2026-12-10T14:55:00Z")])
        gravidades = [x["gravidade"] for x in dg.diagnosticar(d, AGORA)["achados"]]
        self.assertEqual(gravidades, sorted(gravidades, key=dg._ORDEM.__getitem__))
        self.assertEqual(gravidades[0], "critica")
        self.assertIn("info", gravidades)

    def test_todo_achado_tem_o_formato(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:bloqueada"]
        d["pr_final"] = final([check("CI ok", "failure")])
        for x in dg.diagnosticar(d, AGORA)["achados"]:
            self.assertEqual(set(x), {"codigo", "gravidade", "texto", "acao_sugerida", "link", "quem", "vez"})
            self.assertIn(x["gravidade"], dg.GRAVIDADES)
            self.assertIn(x["quem"], dg.QUEM)
            self.assertTrue(x["link"].startswith("https://github.com/exemplo/app/"))


class TestMarkdown(unittest.TestCase):
    def blocos(self, texto):
        return re.findall(r"^## (.+)$", texto, re.M)

    def test_sem_pendencia_diz_nada_pendente(self):
        md = dg.formatar_markdown(dg.diagnosticar(base(), AGORA))
        self.assertEqual(self.blocos(md), ["Sua vez", "Andamento", "Diagnóstico"])
        self.assertIn("## Sua vez\nnada pendente de você\n", md)
        self.assertIn("Nenhum problema encontrado", md)
        self.assertNotIn("DADOS INCOMPLETOS", md)

    def test_tres_blocos_na_ordem_e_diagnostico_depois(self):
        d = base()
        d["subissues"][0]["etiquetas"] = ["agente:bloqueada"]
        d["mae"]["corpo"] = d["mae"]["corpo"].replace("nada pendente de você", "- Destravar a tarefa #13")
        d["pr_final"] = final([check("CI ok", "failure")])
        md = dg.formatar_markdown(dg.diagnosticar(d, AGORA))
        self.assertEqual(self.blocos(md), ["Sua vez", "Andamento", "Atenção", "Diagnóstico"])
        self.assertIn("1. **[crítica]**", md)
        self.assertIn("Quem age: o orquestrador, numa sessão /feature.", md)
        self.assertIn("Quem age: o dono do projeto.", md)
        corpo = md.split("## Diagnóstico")[0].split("## Sua vez")[1]
        self.assertLessEqual(len([l for l in corpo.splitlines() if l.strip()]), 14)

    def test_blocos_limitados(self):
        d = base()
        d["mae"]["corpo"] = d["mae"]["corpo"].replace("nada pendente de você", "\n".join(f"- Item {i}" for i in range(9)))
        for n in range(20, 30):
            d["subissues"].append({"numero": n, "titulo": f"T{n}", "estado": "closed", "etiquetas": [], "responsaveis": [],
                                   "criada": "2026-12-10T10:00:00Z", "atualizada": "2026-12-10T10:00:00Z",
                                   "corpo": "", "comentarios": []})
        md = dg.formatar_markdown(dg.diagnosticar(d, AGORA))
        vez = md.split("## Sua vez")[1].split("## Andamento")[0]
        self.assertEqual(len([l for l in vez.splitlines() if l.strip()]), 4)
        self.assertIn("e mais 6", vez)
        andamento = md.split("## Andamento")[1].split("## Diagnóstico")[0]
        self.assertLessEqual(len([l for l in andamento.splitlines() if l.strip()]), 6)

    def test_lacunas_aparecem_no_topo(self):
        d = base()
        d["lacunas"] = ["não consegui ler os checks do PR final"]
        r = dg.diagnosticar(d, AGORA)
        self.assertFalse(r["completo"])
        md = dg.formatar_markdown(r)
        self.assertLess(md.index("DADOS INCOMPLETOS"), md.index("## Sua vez"))
        self.assertIn("não consegui ler os checks do PR final", md)
        self.assertIn("dados estão incompletos", md)  # nem "nenhum problema" sozinho


# ---------------------------------------------------------------------------------------------------------------
# Camada de leitura, com um gh de mentira


def api_falsa(sobrescrever=None, falhar=()):
    """Runner que atende `gh api -X GET` pelo diagnostico-api.json; anota cada chamada."""
    respostas = json.loads((DADOS / "diagnostico-api.json").read_text(encoding="utf-8"))
    respostas.update(sobrescrever or {})
    chamadas = []

    def rodar(args):
        chamadas.append(list(args))
        if args[:3] != ["api", "-X", "GET"]:
            return 1, "escrita ou comando inesperado"
        endpoint = args[args.index("--") + 1]
        if any(endpoint.startswith(f) for f in falhar):
            return 1, "gh: HTTP 500"
        valor = None
        if endpoint in respostas:
            valor = respostas[endpoint]
        else:
            for chave in sorted((k for k in respostas if k.endswith("*")), key=len, reverse=True):
                if endpoint.startswith(chave[:-1]):
                    valor = respostas[chave]
                    break
        if valor is None:
            return 1, "gh: Not Found (HTTP 404)"
        if isinstance(valor, dict) and "paginas" in valor:
            return 0, "".join(json.dumps(p) for p in valor["paginas"])
        return 0, json.dumps(valor)

    rodar.chamadas = chamadas
    return rodar


class RelogioFalso:
    def __init__(self, passo=0.0):
        self.t, self.passo = 0.0, passo

    def __call__(self):
        self.t += self.passo
        return self.t


def ler(rodar, relogio=None, **kw):
    leitor = dg.Leitor(rodar, relogio or RelogioFalso(), **kw)
    return dg.coletar(12, "exemplo/app", leitor, AGORA)


class TestColeta(unittest.TestCase):
    def test_le_tudo_do_cenario(self):
        rodar = api_falsa()
        dados = ler(rodar)
        self.assertEqual(dados["lacunas"], [])
        self.assertEqual(dados["branch_feature"], "feature/escala")
        self.assertEqual(dados["branch_principal"], "main")
        self.assertEqual([s["numero"] for s in dados["subissues"]], [13, 14, 16])
        self.assertEqual([p["numero"] for p in dados["prs_tarefa"]], [17, 18])
        self.assertEqual(dados["pr_final"]["numero"], 20)
        self.assertEqual({c["nome"] for c in dados["pr_final"]["checks"]}, {"CI ok", "Build"})
        self.assertEqual(dados["conta_dos_agentes"], "agentes-bot")
        # comentários de páginas diferentes chegam, separados por issue ou PR
        self.assertEqual(len(dados["mae"]["comentarios"]), 2)
        self.assertEqual(len(dados["prs_tarefa"][0]["comentarios"]), 2)
        self.assertEqual(len(dados["pr_final"]["comentarios"]), 1)
        # só a sessão desta feature
        self.assertEqual([s["sessao"] for s in dados["ao_vivo"]["sessoes"]], ["abcd1234"])
        self.assertEqual(dados["ao_vivo"]["canal"], 5)

    def test_diagnostico_do_cenario(self):
        r = dg.diagnosticar(ler(api_falsa()), AGORA)
        codigos = {x["codigo"] for x in r["achados"]}
        self.assertTrue({"tarefa-bloqueada", "prova-da-feature-falhou", "ci-em-andamento", "dono-decide-pendente",
                         "rodada-3-de-3", "registro-do-plano-ausente", "sua-vez-pendente", "sessao-sem-sinal"} <= codigos,
                        codigos)
        self.assertEqual(r["achados"][0]["gravidade"], "critica")
        self.assertEqual(r["feature"]["estado"], "bloqueada")
        self.assertIn("Motivo 2: Tarefa maior do que o previsto", {x["codigo"]: x for x in r["achados"]}["tarefa-bloqueada"]["texto"])
        self.assertEqual(r["feature"]["ultima_execucao"]["agente"], "revisor (#17)")
        self.assertTrue(r["completo"])

    def test_nunca_escreve(self):
        rodar = api_falsa()
        dados = ler(rodar)
        dg.diagnosticar(dados, AGORA)
        self.assertGreater(len(rodar.chamadas), 8)
        for args in rodar.chamadas:
            self.assertEqual(args[0], "api")
            self.assertEqual(args[1:3], ["-X", "GET"])
            self.assertFalse({"-f", "-F", "--field", "--raw-field", "--input", "POST", "PATCH", "PUT", "DELETE"} & set(args), args)

    def test_o_codigo_nao_tem_caminho_de_escrita(self):
        fonte = (ADAPTADOR / "diagnostico.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"""["'](-f|-F|--field|--raw-field|--input|POST|PATCH|PUT|DELETE|--method)["']""", fonte))
        self.assertEqual(len(re.findall(r'\["gh", \*args\]', fonte)), 1)  # um só ponto de chamada ao gh

    def test_dentro_do_orcamento(self):
        rodar = api_falsa()
        ler(rodar)
        self.assertLessEqual(len(rodar.chamadas), dg.LIMITE_CHAMADAS)

    def test_orcamento_de_chamadas_estourado(self):
        dados = ler(api_falsa(), limite_chamadas=5)
        self.assertTrue(dados["orcamento_estourado"])
        self.assertEqual(dados["chamadas"], 5)
        self.assertTrue(any("orçamento da leitura esgotado" in l for l in dados["lacunas"]))
        r = dg.diagnosticar(dados, AGORA)
        self.assertFalse(r["completo"])
        self.assertIn("DADOS INCOMPLETOS", dg.formatar_markdown(r))

    def test_orcamento_de_tempo_estourado(self):
        # cada leitura do relógio avança 10 s: passa dos 60 s no meio da coleta
        dados = ler(api_falsa(), relogio=RelogioFalso(passo=10.0), limite_tempo=60)
        self.assertTrue(dados["orcamento_estourado"])
        self.assertTrue(any("60 s" in l for l in dados["lacunas"]), dados["lacunas"])

    def test_leitura_que_falha_vira_lacuna(self):
        dados = ler(api_falsa(falhar=("repos/exemplo/app/commits/",)))
        self.assertEqual(dados["pr_final"]["checks"], [])
        self.assertFalse(dados["pr_final"]["checks_lidos"])
        self.assertTrue(any("checks do PR final" in l for l in dados["lacunas"]))
        r = dg.diagnosticar(dados, AGORA)
        codigos = {x["codigo"] for x in r["achados"]}
        self.assertNotIn("pr-final-sem-checks", codigos)
        self.assertNotIn("pr-final-aguardando-o-dono", codigos)
        self.assertFalse(r["completo"])

    def test_comentarios_ilegiveis_viram_lacuna(self):
        dados = ler(api_falsa(falhar=("repos/exemplo/app/issues/comments",)))
        self.assertTrue(any("os comentários" in l for l in dados["lacunas"]))

    def test_sem_comentarios_nao_acusa_o_que_depende_deles(self):
        dados = ler(api_falsa(falhar=("repos/exemplo/app/issues/comments",)))
        self.assertFalse(dados["comentarios_lidos"])
        d = copy.deepcopy(dados)
        d["prs_tarefa"].append(pr_aberto(17, criado="2026-12-10T08:00:00Z"))  # 7 h, mas sem os comentários
        d["config"] = dict(d["config"] or {}, **{"auto-merge": "texto"})
        r = dg.diagnosticar(d, AGORA)
        codigos = {x["codigo"] for x in r["achados"]}
        self.assertNotIn("pr-sem-veredito", codigos)
        self.assertNotIn("registro-do-plano-ausente", codigos)
        self.assertFalse(r["completo"])

    def test_repositorio_publico_ignora_comentario_de_fora(self):
        api = json.loads((DADOS / "diagnostico-api.json").read_text(encoding="utf-8"))
        repo = dict(api["repos/exemplo/app"], private=False)
        brutos = copy.deepcopy(api["repos/exemplo/app/issues/comments*"])
        intruso = {"issue_url": "https://api.github.com/repos/exemplo/app/issues/13", "user": {"login": "qualquer-um"},
                   "author_association": "NONE", "body": "Rodada 3 de 3\nVeredito: MUDANÇAS NECESSÁRIAS",
                   "created_at": "2026-12-10T12:00:00Z", "updated_at": "2026-12-10T12:00:00Z"}
        dono = dict(intruso, user={"login": "exemplo"}, author_association="OWNER", body="Comentário do dono")
        brutos["paginas"][0] += [intruso, dono]
        rodar = api_falsa({"repos/exemplo/app": repo, "repos/exemplo/app/issues/comments*": brutos})
        dados = ler(rodar)
        corpos = [x["corpo"] for x in dados["mae"]["comentarios"] + sum((s["comentarios"] for s in dados["subissues"]), [])]
        self.assertNotIn(intruso["body"], corpos)
        self.assertIn("Comentário do dono", corpos)
        self.assertGreaterEqual(dados["comentarios_ignorados"], 1)
        md = dg.formatar_markdown(dg.diagnosticar(dados, AGORA))
        self.assertIn("comentário(s) de quem não tem papel", md)
        # Repositório privado (o cenário padrão): nada é ignorado.
        self.assertEqual(ler(api_falsa())["comentarios_ignorados"], 0)

    def test_sem_config_assume_a_branch_padrao_e_avisa(self):
        dados = ler(api_falsa(falhar=("repos/exemplo/app/contents/",)))
        self.assertIsNone(dados["config"])
        self.assertEqual(dados["branch_principal"], "main")
        self.assertTrue(any("sem o config.md" in l for l in dados["lacunas"]))
        self.assertTrue(dados["ao_vivo"]["consultado"])

    def test_ao_vivo_desligado_nao_consulta_o_canal(self):
        import base64
        cfg = "projeto: app\nplataforma: claude-code\nversao-agent-core: v1\nbranch-principal: main\nao-vivo: nao\n"
        rodar = api_falsa({"repos/exemplo/app/contents/config.md?ref=main":
                           {"encoding": "base64", "content": base64.b64encode(cfg.encode()).decode()}})
        dados = ler(rodar)
        self.assertFalse(dados["ao_vivo"]["consultado"])
        self.assertFalse(any("agent-core%3Aao-vivo" in a[-1] for a in rodar.chamadas))

    def test_principal_diferente_da_padrao_le_o_config_dela(self):
        import base64
        cfg = "projeto: app\nplataforma: claude-code\nversao-agent-core: v1\nbranch-principal: producao\n"
        rodar = api_falsa({
            "repos/exemplo/app/contents/config.md?ref=main": {"encoding": "base64", "content": base64.b64encode(cfg.encode()).decode()},
            "repos/exemplo/app/contents/config.md?ref=producao": {"encoding": "base64", "content": base64.b64encode(
                (cfg + "ao-vivo: nao\n").encode()).decode()}})
        dados = ler(rodar)
        self.assertEqual(dados["branch_principal"], "producao")
        self.assertEqual(dados["config"]["ao-vivo"], "nao")

    def test_sem_sub_issues_usa_a_secao_tarefas(self):
        rodar = api_falsa({"repos/exemplo/app/issues/12/sub_issues*": [],
                           "repos/exemplo/app/issues/13": {"number": 13, "title": "T13", "state": "open", "labels": [],
                                                           "created_at": "2026-12-07T10:00:00Z", "updated_at": "2026-12-08T10:00:00Z", "body": ""},
                           "repos/exemplo/app/issues/14": {"number": 14, "title": "T14", "state": "closed", "labels": [],
                                                           "created_at": "2026-12-07T10:00:00Z", "updated_at": "2026-12-08T10:00:00Z", "body": ""},
                           "repos/exemplo/app/issues/15": {"number": 15, "title": "T15", "state": "open", "labels": [],
                                                           "created_at": "2026-12-07T10:00:00Z", "updated_at": "2026-12-08T10:00:00Z", "body": ""}})
        self.assertEqual([s["numero"] for s in ler(rodar)["subissues"]], [13, 14, 15])

    def test_repositorio_resolvido_como_o_gh(self):
        rodar = api_falsa()
        leitor = dg.Leitor(rodar, RelogioFalso())
        dados = dg.coletar(12, None, leitor, AGORA)
        self.assertEqual(rodar.chamadas[0][-1], "repos/{owner}/{repo}")
        self.assertEqual(dados["repositorio"], "exemplo/app")

    def test_repositorio_nao_resolvido(self):
        with self.assertRaises(dg.ErroDeLeitura):
            dg.coletar(12, None, dg.Leitor(api_falsa(falhar=("repos/{owner}",)), RelogioFalso()), AGORA)
        with self.assertRaises(dg.ErroDeLeitura):
            dg.coletar(12, "isto-nao-e-um-repo", dg.Leitor(api_falsa(), RelogioFalso()), AGORA)

    def test_issue_mae_ilegivel_impede_o_diagnostico(self):
        with self.assertRaises(dg.ErroDeLeitura):
            ler(api_falsa(falhar=("repos/exemplo/app/issues/12",)))

    def test_numero_de_um_pr_nao_e_mae(self):
        rodar = api_falsa({"repos/exemplo/app/issues/12": {"number": 12, "title": "x", "state": "open", "pull_request": {}}})
        with self.assertRaises(dg.ErroDeLeitura):
            ler(rodar)

    def test_resposta_ilegivel(self):
        def rodar(args):
            return (0, "isto não é json") if "issues/12" in args[-1] else api_falsa()(args)
        with self.assertRaises(dg.ErroDeLeitura):
            ler(rodar)


class TestLinhaDeComando(unittest.TestCase):
    def executar(self, argv, rodar=None):
        saida, erro = io.StringIO(), io.StringIO()
        leitor = dg.Leitor(rodar or api_falsa(), RelogioFalso())
        codigo = dg.principal(argv, leitor=leitor, agora=AGORA, saida=saida, erro=erro)
        return codigo, saida.getvalue(), erro.getvalue()

    def test_markdown(self):
        codigo, saida, _ = self.executar(["12", "-R", "exemplo/app"])
        self.assertEqual(codigo, 0)
        self.assertIn("## Sua vez", saida)
        self.assertIn("## Diagnóstico", saida)

    def test_json(self):
        codigo, saida, _ = self.executar(["#12", "-R", "exemplo/app", "--json"])
        self.assertEqual(codigo, 0)
        r = json.loads(saida)
        self.assertEqual(r["feature"]["numero"], 12)
        self.assertEqual({"feature", "sua_vez", "andamento", "atencao", "achados", "lacunas", "completo"} - set(r), set())

    def test_dados_faltando_sai_com_3_e_diz_o_que_falta(self):
        codigo, saida, _ = self.executar(["12", "-R", "exemplo/app"], api_falsa(falhar=("repos/exemplo/app/commits/",)))
        self.assertEqual(codigo, 3)
        self.assertIn("DADOS INCOMPLETOS", saida)

    def test_erro_fatal_sai_com_1(self):
        codigo, saida, erro = self.executar(["12", "-R", "exemplo/app"], api_falsa(falhar=("repos/exemplo/app/issues/12",)))
        self.assertEqual(codigo, 1)
        self.assertIn("não consegui ler a issue #12", erro)
        self.assertEqual(saida, "")

    def test_uso_errado(self):
        self.assertEqual(self.executar(["abc"])[0], 2)
        self.assertEqual(self.executar([])[0], 2)


class TestComando(unittest.TestCase):
    def setUp(self):
        self.texto = (ADAPTADOR / "comando-diagnostico.md").read_text(encoding="utf-8")

    def test_formato_do_comando(self):
        cabecalho, _, corpo = self.texto.partition("\n---\n")
        self.assertTrue(cabecalho.startswith("---\ndescription:"))
        self.assertIn('argument-hint: "<número da issue mãe>"', cabecalho)
        self.assertTrue(corpo.startswith("{marcador}\n"))  # o gerador troca pelo marcador de arquivo gerado
        self.assertEqual(self.texto.count("{marcador}"), 1)

    def test_chama_o_script_e_so_le(self):
        self.assertIn('python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-diagnostico.py" "<número>"', self.texto)
        self.assertIn("só lê", self.texto)
        for escrita in ("gh pr merge", "gh issue edit", "gh issue comment", "gh pr comment", "git push"):
            self.assertNotIn(escrita, self.texto)
        for frase in ("DADOS INCOMPLETOS", "/feature", "nada pendente de você", "o dono do projeto",
                      "o orquestrador numa sessão `/feature`", "esperar o CI"):
            self.assertIn(frase, self.texto)


if __name__ == "__main__":
    unittest.main()
