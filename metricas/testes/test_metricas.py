import importlib.util
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent.parent
spec = importlib.util.spec_from_file_location("metricas", RAIZ / "metricas" / "metricas.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

UTC = timezone.utc
FIM = date(2026, 12, 4)


def dt(dia, hora=12):
    return datetime(2026, 12, dia, hora, 0, tzinfo=UTC)


def issue(numero, corpo, aberta=True, criada=1, fechada=None, etiquetas=()):
    return {"numero": numero, "titulo": f"Issue {numero}", "corpo": corpo, "aberta": aberta,
            "criada": dt(criada), "fechada": dt(fechada) if fechada else None, "atualizada": dt(4),
            "etiquetas": list(etiquetas), "link": f"https://github.com/airbruno/x/issues/{numero}"}


def pr(numero, corpo, base, aberto=False, mesclado=None, titulo=None):
    return {"numero": numero, "titulo": titulo or f"PR {numero}", "corpo": corpo, "aberto": aberto,
            "criado": dt(2), "mesclado": dt(mesclado) if mesclado else None, "base": base, "sha": f"sha{numero}",
            "link": f"https://github.com/airbruno/x/pull/{numero}", "tipo": "final" if base == "main" else "tarefa"}


MAE = """## Sua vez
- Fazer merge do PR final [#7](https://github.com/airbruno/x/pull/7)

## Objetivo
Algo.

## Tarefas
- #3 lógica
- #4 tela

## Execuções
- Execução: bibliotecario-de-consulta
- Execução: revisor-de-plano
"""
TAREFA = "## Contexto\nx\n\n## Critério de pronto\ny\n"
PR_TAREFA = """Closes #3

## Prova de verificação
- **Testar:** 10 passaram
- **Não verificado na sessão:** a tela no navegador; o build nativo
"""


def projeto():
    return {
        "id": "teste", "repo": "airbruno/x", "cfg": {"branch-principal": "main", "ci-externo": "xcode-cloud"},
        "issues": [
            issue(2, MAE, criada=1),
            issue(3, TAREFA, aberta=False, criada=2, fechada=3),
            issue(4, TAREFA, criada=2, etiquetas=["agente:bloqueada"]),
            issue(5, TAREFA + "\nTentativa 1 de 2\n", criada=3),
        ],
        "prs": [
            pr(6, PR_TAREFA, "feature/2-x", mesclado=3),
            pr(7, "Feature #2", "main", aberto=True, titulo="Feature #2: x"),
            pr(8, "Closes #4\n\n## Prova de verificação\n- Lint ok", "feature/2-x", aberto=True),
        ],
        "comentarios": {
            6: [{"corpo": "Rodada 1 de 3\nMUDANÇAS NECESSÁRIAS", "criado": dt(3, 9)},
                {"corpo": "Rodada 2 de 3\nAPROVADO", "criado": dt(3, 10)}],
            4: [{"corpo": "Bloqueada.\nMotivo: 2", "criado": dt(3)}],
            2: [{"corpo": "AJUSTES NECESSÁRIOS\n- ponto", "criado": dt(2)},
                {"corpo": "Execução: implementador", "criado": dt(2)}],
        },
        "eventos": {7: [{"evento": "assigned", "criado": dt(4), "atribuido": "airbruno"}],
                    2: [{"evento": "assigned", "criado": dt(2), "atribuido": "airbruno"}]},
        "checks": {7: [{"app": "xcode-cloud", "estado": "in_progress", "conclusao": None},
                       {"app": "github-actions", "estado": "completed", "conclusao": "success"}]},
    }


def metrica(doc, escopo, grupo, ident):
    return next(x for x in doc["escopos"][escopo]["metricas"][grupo] if x["id"] == ident)


class TestMarcadores(unittest.TestCase):
    def test_secao_e_config(self):
        self.assertIn("#3", m.secao(MAE, "Tarefas"))
        self.assertEqual(m.ler_cabecalho_config("projeto: x\nversao-agent-core: v3\n\n# corpo: y")["versao-agent-core"], "v3")

    def test_nao_verificados(self):
        self.assertEqual(m.contar_nao_verificados(PR_TAREFA), 2)
        self.assertEqual(m.contar_nao_verificados("**Não verificado na sessão:** nada"), 0)
        self.assertIsNone(m.contar_nao_verificados("sem a linha"))


class TestMontar(unittest.TestCase):
    def setUp(self):
        self.avisos = []
        notas = [{"arquivo": "teste/decisao.md", "mesclado": dt(3)}, {"arquivo": "outro/x.md", "mesclado": dt(3)}]
        self.doc = m.montar([projeto()], notas, FIM, dt(4, 18), "airbruno", self.avisos)

    def test_raiz(self):
        self.assertEqual(self.doc["periodo"], {"inicio": "2026-11-28", "fim": "2026-12-04"})
        self.assertEqual(self.doc["projetos"], [{"id": "teste", "nome": "teste"}])
        self.assertEqual(set(self.doc["escopos"]), {"geral", "teste"})

    def test_metricas(self):
        d = self.doc
        self.assertEqual(metrica(d, "teste", "vazao", "prs-tarefa-por-dia")["valor"], 0.1)
        self.assertEqual(metrica(d, "teste", "vazao", "ciclo-tarefa")["valor"], 24.0)
        self.assertEqual(metrica(d, "teste", "qualidade", "rodadas-por-pr")["valor"], 2.0)
        self.assertEqual(metrica(d, "teste", "qualidade", "aprovados-de-primeira")["valor"], 0.0)
        bloq = metrica(d, "teste", "qualidade", "tarefas-bloqueadas")
        self.assertEqual(bloq["valor"], round(1 / 3, 2))
        self.assertEqual(bloq["detalhe"], [{"rotulo": "2", "valor": 1}])
        self.assertEqual(metrica(d, "teste", "qualidade", "falhas-prova-feature")["valor"], 1)
        self.assertEqual(metrica(d, "teste", "qualidade", "nao-verificados-por-pr")["valor"], 2.0)
        self.assertEqual(metrica(d, "teste", "planejamento", "ajustes-revisor-de-plano")["valor"], 1)
        self.assertEqual(metrica(d, "teste", "atencao", "chamadas-por-feature")["valor"], 2.0)
        self.assertEqual(metrica(d, "teste", "saude", "execucoes-por-feature")["valor"], 3.0)
        self.assertEqual(metrica(d, "teste", "saude", "ci-externo-por-feature")["valor"], 1.0)
        self.assertEqual(metrica(d, "teste", "conhecimento", "notas-criadas")["valor"], 1)
        self.assertEqual(metrica(d, "geral", "conhecimento", "notas-criadas")["valor"], 1)
        self.assertIsNone(metrica(d, "teste", "planejamento", "conflitos-por-feature")["valor"])

    def test_listas(self):
        e = self.doc["escopos"]["teste"]
        self.assertEqual({q["tipo"] for q in e["quebrou"]}, {"prova-falhou", "tarefa-bloqueada"})
        self.assertEqual(e["features"][0]["feitas"], 1)
        self.assertEqual(e["features"][0]["total"], 2)
        self.assertEqual(e["features"][0]["estado"], "bloqueada")
        self.assertEqual(e["suaVez"][0]["acao"], "fazer-merge")
        self.assertEqual(e["suaVez"][0]["link"], "https://github.com/airbruno/x/pull/7")
        prs = {p["numero"]: p for p in e["prs"]}
        self.assertEqual(prs[7]["estado"], "prova-pendente")
        self.assertEqual(prs[8]["estado"], "em-revisao")
        orq = next(a for a in e["agentes"] if a["agente"] == "orquestrador")
        self.assertEqual(orq["estado"], "esperando-ci")
        self.assertEqual(e["issues"], [{"projeto": "teste", "pronto": 0, "emAndamento": 0, "revisao": 0,
                                        "aguardandoMerge": 0, "bloqueada": 1}])

    def test_bloqueada_sem_motivo_vira_aviso(self):
        p = projeto()
        p["comentarios"].pop(4)
        avisos = []
        doc = m.montar([p], [], FIM, dt(4), "airbruno", avisos)
        self.assertNotIn("tarefa-bloqueada", {q["tipo"] for q in doc["escopos"]["teste"]["quebrou"]})
        self.assertTrue(avisos)

    @unittest.skipUnless(shutil.which("node"), "sem node")
    def test_painel_aceita_o_arquivo(self):
        pasta = Path(tempfile.mkdtemp())
        try:
            arquivo = pasta / "metricas.json"
            arquivo.write_text(json.dumps(self.doc, ensure_ascii=False))
            codigo = (f"import {{ validar }} from '{(RAIZ / 'mission-control' / 'src' / 'dados.mjs').as_uri()}';"
                      f"import {{ readFileSync }} from 'node:fs';"
                      f"const e = validar(JSON.parse(readFileSync('{arquivo}', 'utf8')));"
                      f"console.log(JSON.stringify(e)); process.exit(e.length ? 1 : 0);")
            r = subprocess.run(["node", "--input-type=module", "-e", codigo], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        finally:
            shutil.rmtree(pasta)


class TestGitHub(unittest.TestCase):
    def test_paginacao(self):
        paginas = {
            "https://api/x?per_page=100": ([1, 2], '<https://api/x?page=2>; rel="next"'),
            "https://api/x?page=2": ([3], ""),
        }

        class Resposta(io.BytesIO):
            def __init__(self, dados, link):
                super().__init__(json.dumps(dados).encode())
                self.headers = {"Link": link}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def abrir(pedido, timeout):
            return Resposta(*paginas[pedido.full_url])

        gh = m.GitHub("t", api="https://api", abrir=abrir)
        self.assertEqual(gh.paginar("/x"), [1, 2, 3])
        self.assertEqual(gh.paginar("/x", parar=lambda i: i == 2), [1])


class TestDescoberta(unittest.TestCase):
    def test_lista_consulta_um_a_um(self):
        pedidos = []

        class Falso:
            def get(self, caminho, params=None):
                pedidos.append(caminho)
                if caminho == "/repos/airbruno/a":
                    return {"name": "a", "full_name": "airbruno/a", "owner": {"login": "airbruno"}}
                if caminho == "/repos/airbruno/a/contents/config.md":
                    import base64
                    return {"encoding": "base64", "content": base64.b64encode(b"projeto: a\nversao-agent-core: v5\n").decode()}
                return None

            def paginar(self, *a, **k):
                raise AssertionError("não deve listar a conta")

        projetos = m.descobrir_projetos(Falso(), "airbruno", ["a", "sumiu"])
        self.assertEqual([p["id"] for p in projetos], ["a"])
        self.assertIn("/repos/airbruno/sumiu", pedidos)


if __name__ == "__main__":
    unittest.main()
