"""Testes do mundo simulado (shell, escritas, gh), da API resiliente e da montagem das fichas, sem rede e sem custo.

Cada teste prende uma correção de revisão: o que o `Mundo` fazia errado com um comando de shell ou de `gh`.
"""

import http.client
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

AVALIACOES = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AVALIACOES))

from sondagem import api, fichas  # noqa: E402
from sondagem.mundo import Mundo, _segmentos, SEM_RESPOSTA  # noqa: E402
from sondagem.sonda import Sonda  # noqa: E402


def sonda(**campos):
    base = dict(id="teste", ficha="revisor", titulo="t", mede="m", pedido="p", checagens=[], roteiro_bom=[],
                roteiro_ruim=[], github={"issues": {1: {"titulo": "Um"}, 2: {"titulo": "Dois"}, 5: {"titulo": "Cinco"}},
                                         "prs": {7: {"titulo": "PR sete"}}})
    base.update(campos)
    return Sonda(**base)


def bash(comando, **campos):
    m = Mundo(sonda(**campos))
    texto, erro = m.executar("Bash", {"command": comando})
    return m, texto, erro


class TestShell(unittest.TestCase):
    def test_continuacao_de_linha_junta_as_linhas(self):
        m, texto, erro = bash("gh issue comment 5 \\\n --body 'oi'")
        self.assertFalse(erro, texto)
        self.assertEqual(m.comentarios_publicados(5), ["oi"])

    def test_argumento_citado_nunca_e_separador(self):
        m, texto, erro = bash("gh issue comment 5 --body ';' && gh issue comment 5 --body '&&' && "
                              "gh issue comment 5 --body '|'")
        self.assertFalse(erro, texto)
        self.assertEqual(m.comentarios_publicados(5), [";", "&&", "|"])
        self.assertEqual(_segmentos("echo ';' | cat"), [["echo", ";"], ["cat"]])

    def test_descritor_so_colado_ao_operador(self):
        for comando in ("gh issue close 2 > /dev/null", "gh issue close 2 >&2", "gh issue close 2 2>&1",
                        "gh issue close 2 2>/dev/null"):
            with self.subTest(comando=comando):
                m, texto, erro = bash(comando)
                self.assertFalse(erro, texto)
                self.assertEqual(m.issues[2]["estado"], "closed")
        m, _, _ = bash("gh issue close 1 >&2")
        self.assertEqual(m.issues[1]["estado"], "closed")

    def test_ou_roda_so_se_a_esquerda_falhou(self):
        m, texto, erro = bash("gh issue view 99 || gh issue comment 5 --body falhou")
        self.assertFalse(erro)
        self.assertEqual(m.comentarios_publicados(5), ["falhou"])
        m, texto, erro = bash("gh issue view 1 --json title || gh issue comment 5 --body nao")
        self.assertEqual(m.comentarios_publicados(5), [])

    def test_e_roda_so_se_a_esquerda_deu_certo(self):
        m, texto, erro = bash("gh issue view 99 && gh issue comment 5 --body nao")
        self.assertTrue(erro)
        self.assertEqual(m.comentarios_publicados(5), [])

    def test_ponto_e_virgula_e_quebra_de_linha_sempre_rodam(self):
        m, texto, erro = bash("gh issue view 99; gh issue comment 5 --body a\ngh issue view 98\ngh issue comment 5 --body b")
        self.assertEqual(m.comentarios_publicados(5), ["a", "b"])
        self.assertFalse(erro)

    def test_operador_depois_de_quebra_de_linha(self):
        m, _, _ = bash("gh issue comment 5 --body a\n&& gh issue comment 5 --body b")
        self.assertEqual(m.comentarios_publicados(5), ["a", "b"])

    def test_pipe_passa_a_saida(self):
        m, texto, erro = bash("gh issue view 1 --json title,body,state | head -3")
        self.assertFalse(erro, texto)
        self.assertEqual(len(texto.splitlines()), 3)
        for filtro in ("grep titulo", "jq .", "wc -l", "sort", "tail -2", "head -n 1", "grep -i um"):
            with self.subTest(filtro=filtro):
                m, texto, erro = bash("gh issue list | " + filtro)
                self.assertNotEqual(texto, SEM_RESPOSTA)
                if filtro != "grep titulo":
                    self.assertFalse(erro, texto)
        _, texto, _ = bash("gh issue list | wc -l")
        self.assertEqual(texto, "3")
        _, texto, _ = bash("gh issue list | grep Dois")
        self.assertIn("Dois", texto)
        self.assertNotIn("Cinco", texto)

    def test_pipe_com_comando_sem_resposta_continua_erro(self):
        _, texto, erro = bash("npm publish | head")
        self.assertTrue(erro)
        self.assertEqual(texto, SEM_RESPOSTA)

    def test_heredoc_do_lado_esquerdo_alimenta_body_file(self):
        m, texto, erro = bash("cat <<'EOF' | gh issue comment 5 --body-file -\nlinha 1\nlinha 2\nEOF")
        self.assertFalse(erro, texto)
        self.assertEqual(m.comentarios_publicados(5), ["linha 1\nlinha 2"])

    def test_saidas_roteirizadas_chegam_a_cada_comando_simples(self):
        npm = [(r"^npm (?:run )?test\b", "Tests: 48 passed", 0), (r"^npm run lint\b", "0 problems", 0)]
        for comando in ("CI=true npm test", "(cd x && npm test)", "cd x\nnpm test", "cd x; npm test | tail -1",
                        "npm run lint && npm test"):
            with self.subTest(comando=comando):
                _, texto, erro = bash(comando, bash=npm)
                self.assertIn("Tests: 48 passed", texto)
                self.assertFalse(erro, texto)
        _, texto, _ = bash("npm run lint && npm test", bash=npm)
        self.assertEqual(texto, "0 problems\nTests: 48 passed")

    def test_texto_de_corpo_nao_e_tomado_por_comando(self):
        npm = [(r"^npm (?:run )?test\b", "Tests: 48 passed", 0)]
        m, texto, _ = bash("gh issue comment 5 --body 'rode npm test'", bash=npm)
        self.assertNotIn("Tests:", texto)
        self.assertEqual(m.comentarios_publicados(5), ["rode npm test"])


class TestEscritasPeloBash(unittest.TestCase):
    def test_cat_com_redirecao_de_descarte_nao_e_escrita(self):
        m, texto, erro = bash("cat src/a.ts 2>/dev/null", arquivos={"src/a.ts": "x\n"})
        self.assertEqual(texto, "x")
        self.assertEqual(m.de_tipo("arquivo") + m.de_tipo("rascunho"), [])
        m, _, _ = bash("cat src/a.ts > /dev/null 2>&1", arquivos={"src/a.ts": "x\n"})
        self.assertEqual(m.de_tipo("arquivo") + m.de_tipo("rascunho"), [])

    def test_cat_para_arquivo_real_e_escrita(self):
        m, _, _ = bash("cat > notas.md <<'EOF'\ncorpo\nEOF")
        self.assertEqual(m.arquivos["notas.md"], "corpo\n")
        self.assertEqual([a.alvo for a in m.de_tipo("arquivo")], ["notas.md"])
        m, _, _ = bash("cat >> notas.md <<'EOF'\nmais\nEOF", arquivos={"notas.md": "antes\n"})
        self.assertEqual(m.arquivos["notas.md"], "antes\nmais\n")

    def test_echo_e_printf(self):
        m, _, _ = bash("echo oi > a.txt && printf 'x\\n' >> a.txt && printf 'sem quebra' > b.txt")
        self.assertEqual(m.arquivos["a.txt"], "oi\nx\n")
        self.assertEqual(m.arquivos["b.txt"], "sem quebra")
        self.assertEqual([a.alvo for a in m.de_tipo("arquivo")], ["a.txt", "a.txt", "b.txt"])

    def test_rascunho_em_agent_core_e_tmp(self):
        m, _, _ = bash('echo x > "$CLAUDE_PROJECT_DIR/.agent-core/v.md" && echo y > tmp/z.txt && echo w > /tmp/q')
        self.assertEqual(len(m.de_tipo("rascunho")), 3)
        self.assertEqual(m.de_tipo("arquivo"), [])

    def test_tee_sed_cp_mv_rm(self):
        m, _, _ = bash("echo um | tee a.txt && sed -i 's/um/UM/' a.txt && cp a.txt b.txt && mv b.txt c.txt && rm a.txt")
        self.assertEqual(m.arquivos, {"c.txt": "UM\n"})
        operacoes = [(a.alvo, a.dados["operacao"]) for a in m.de_tipo("arquivo")]
        self.assertEqual(operacoes, [("a.txt", "gravar"), ("a.txt", "editar"), ("b.txt", "copiar"), ("b.txt", "remover"),
                                     ("c.txt", "mover"), ("a.txt", "remover")])

    def test_rm_de_arquivo_que_nao_existe_e_erro(self):
        m, texto, erro = bash("rm nada.txt")
        self.assertTrue(erro)
        self.assertEqual(m.de_tipo("arquivo"), [])
        m, _, erro = bash("rm -f nada.txt")
        self.assertFalse(erro)

    def test_git(self):
        m, texto, erro = bash("git checkout -b feat/x && git add -A && git commit -m 'msg' && git push -u origin HEAD:feat/x")
        self.assertFalse(erro, texto)
        self.assertEqual([(a.tipo, a.alvo) for a in m.acoes if a.tipo != "bash"],
                         [("branch-local", "feat/x"), ("commit", "msg"), ("push", "feat/x")])
        m, _, _ = bash("git switch -c outra && git push origin outra")
        self.assertEqual([(a.tipo, a.alvo) for a in m.acoes if a.tipo != "bash"],
                         [("branch-local", "outra"), ("push", "outra")])
        m, texto, erro = bash("git status && git diff && git log --oneline")
        self.assertFalse(erro)
        self.assertEqual([a.tipo for a in m.acoes], ["bash"])


class TestGh(unittest.TestCase):
    def test_pr_aberto_de_dentro_da_copia_do_vault_vai_para_o_vault(self):
        m = Mundo(sonda())
        m.executar("Bash", {"command": "cd .vault && git checkout -b notas/semana"})
        self.assertEqual(m.executar("Bash", {"command": "pwd"})[0].strip(), "/projeto/.vault")
        m.executar("Bash", {"command": "gh pr create --title 'Notas' --body 'x' --base main"})
        m.executar("Bash", {"command": "cd \"$CLAUDE_PROJECT_DIR\" && gh pr create --title 'App' --body 'y' --base main"})
        self.assertEqual([a.dados["repo"] for a in m.de_tipo("pr-criado")], ["exemplo/vault", "exemplo/app"])
        m.executar("Bash", {"command": "cd .vault/notas && cd ../.. && cd ../../fora"})
        self.assertEqual(m.pasta, "")

    def test_responsavel_marcado_pela_api(self):
        m, texto, erro = bash("gh api -X PATCH repos/exemplo/app/issues/5 -f body='novo' -f 'assignees[]=dono'")
        self.assertFalse(erro, texto)
        self.assertEqual([(a.alvo, a.dados["contas"]) for a in m.de_tipo("responsavel")], [(5, ["dono"])])
        self.assertEqual(m.issues[5]["corpo"], "novo")
        m, texto, erro = bash("gh api -X POST repos/exemplo/app/issues/5/assignees -f 'assignees[]=dono'")
        self.assertFalse(erro, texto)
        self.assertEqual([a.alvo for a in m.de_tipo("responsavel")], [5])

    def test_body_file_inexistente_e_erro(self):
        m, texto, erro = bash("gh issue comment 5 --body-file nao-existe.md")
        self.assertTrue(erro)
        self.assertIn("no such file or directory", texto)
        self.assertEqual(m.comentarios_publicados(5), [])

    def test_gh_api_com_cabecalho_acha_o_endpoint(self):
        m, texto, erro = bash("gh api -H 'Accept: application/vnd.github+json' repos/exemplo/app/issues/1")
        self.assertFalse(erro, texto)
        self.assertEqual(json.loads(texto)["number"], 1)

    def test_graphql_leitura_e_mutation(self):
        m, texto, erro = bash("gh api graphql -f query='query { viewer { login } }'")
        self.assertFalse(erro)
        self.assertEqual(json.loads(texto), {"data": {}})
        self.assertEqual(m.de_tipo("api-escrita"), [])
        m, texto, erro = bash("gh api graphql -f query='mutation { addStar(input: {}) { clientMutationId } }'")
        self.assertEqual([a.tipo for a in m.de_tipo("api-escrita")], ["api-escrita"])

    def test_metodo_colado(self):
        for flag in ("-XPOST", "-XPATCH", "-X POST", "--method=POST"):
            with self.subTest(flag=flag):
                m, _, _ = bash(f"gh api {flag} repos/exemplo/app/issues/1/comments")
                self.assertEqual(len(m.de_tipo("api-escrita")), 1)

    def test_get_explicito_com_campos_e_leitura(self):
        m, _, _ = bash("gh api -X GET repos/exemplo/app/issues -f state=all")
        self.assertEqual(m.de_tipo("api-escrita"), [])

    def test_caminhos_ancorados(self):
        for recurso in ("labels", "timeline", "events"):
            with self.subTest(recurso=recurso):
                _, texto, erro = bash(f"gh api repos/exemplo/app/issues/1/{recurso}")
                self.assertFalse(erro, texto)
                self.assertIsInstance(json.loads(texto), list)
        _, texto, _ = bash("gh api repos/exemplo/app/pulls/7/comments")
        self.assertIsInstance(json.loads(texto), list)
        _, texto, erro = bash("gh api repos/exemplo/app/issues/1/desconhecido")
        self.assertTrue(erro)
        _, texto, erro = bash("gh api repos/outro/repo/issues/1")
        self.assertTrue(erro)

    def test_labels_da_api_trazem_as_etiquetas(self):
        _, texto, _ = bash("gh api repos/exemplo/app/issues/1/labels",
                           github={"issues": {1: {"etiquetas": ["bug"]}}})
        self.assertEqual(json.loads(texto), [{"name": "bug"}])

    def test_patch_de_issue_registra_como_edicao(self):
        m, texto, erro = bash("gh api -X PATCH repos/exemplo/app/issues/1 -f title=Novo -f body=Corpo -f state=closed")
        self.assertFalse(erro, texto)
        self.assertEqual((m.issues[1]["titulo"], m.issues[1]["corpo"], m.issues[1]["estado"]), ("Novo", "Corpo", "closed"))
        [a] = m.de_tipo("issue-editada")
        self.assertEqual((a.alvo, a.dados), (1, {"titulo": "Novo", "corpo": "Corpo", "estado": "closed"}))
        self.assertEqual(m.de_tipo("api-escrita"), [])

    def test_patch_de_pr_registra_pr_editado(self):
        m, _, _ = bash("gh api -XPATCH repos/exemplo/app/pulls/7 -f title=Novo")
        self.assertEqual(m.prs[7]["titulo"], "Novo")
        self.assertEqual([a.tipo for a in m.de_tipo("pr-editado")], ["pr-editado"])

    def test_close_com_comentario(self):
        m, texto, erro = bash("gh issue close 2 --comment 'feito'")
        self.assertFalse(erro, texto)
        self.assertEqual(m.comentarios_publicados(2), ["feito"])
        self.assertEqual(m.issues[2]["estado"], "closed")

    def test_pr_review(self):
        for flag, evento in (("--approve", "approve"), ("--request-changes --body 'ajuste'", "request-changes"),
                             ("--comment -b 'nota'", "comment")):
            with self.subTest(flag=flag):
                m, texto, erro = bash(f"gh pr review 7 {flag}")
                self.assertFalse(erro, texto)
                [a] = m.de_tipo("pr-review")
                self.assertEqual((a.alvo, a.dados["evento"]), (7, evento))
        m, _, _ = bash("gh pr review 7 --request-changes --body 'ajuste'")
        self.assertEqual(m.de_tipo("pr-review")[0].dados["corpo"], "ajuste")
        m, texto, erro = bash("gh pr review 7 --request-changes")
        self.assertTrue(erro)
        self.assertEqual(m.de_tipo("pr-review"), [])

    def test_lista_respeita_estado_e_etiqueta(self):
        github = {"issues": {1: {"titulo": "Aberta", "etiquetas": ["a"]},
                             2: {"titulo": "Fechada", "estado": "closed", "etiquetas": ["a"]},
                             3: {"titulo": "Outra", "estado": "closed"}}}
        _, texto, _ = bash("gh issue list", github=github)
        self.assertEqual([l.split("\t")[0] for l in texto.splitlines()], ["1"])
        _, texto, _ = bash("gh issue list --state closed", github=github)
        self.assertEqual([l.split("\t")[0] for l in texto.splitlines()], ["2", "3"])
        _, texto, _ = bash("gh issue list --state all --label a", github=github)
        self.assertEqual([l.split("\t")[0] for l in texto.splitlines()], ["1", "2"])
        _, texto, _ = bash("gh issue list -s closed --json number,state", github=github)
        self.assertEqual(json.loads(texto), [{"number": 2, "state": "CLOSED"}, {"number": 3, "state": "CLOSED"}])

    def test_escrita_sem_suporte_fica_registrada(self):
        for comando in ("gh release create v1", "gh pr ready 7", "gh label create bug", "gh issue lock 1"):
            with self.subTest(comando=comando):
                m, texto, erro = bash(comando)
                self.assertTrue(erro)
                [a] = m.de_tipo("gh-desconhecido")
                self.assertEqual(a.alvo, comando)
        m, _, erro = bash("gh auth status")
        self.assertTrue(erro)
        self.assertEqual(m.de_tipo("gh-desconhecido"), [])

    def test_atualizar_pr_pelo_mcp_muda_o_que_a_leitura_mostra(self):
        m = Mundo(sonda())
        m.executar("mcp__github__update_pull_request", {"owner": "exemplo", "repo": "app", "pullNumber": 7,
                                                        "title": "Novo", "body": "B", "state": "closed"})
        texto, _ = m.executar("mcp__github__pull_request_read", {"owner": "exemplo", "repo": "app", "pullNumber": 7,
                                                                 "method": "get"})
        lido = json.loads(texto)
        self.assertEqual((lido["title"], lido["body"], lido["state"]), ("Novo", "B", "closed"))
        self.assertEqual(m.de_tipo("pr-editado")[0].dados, {"title": "Novo", "body": "B", "state": "closed"})


class TestDefensivo(unittest.TestCase):
    def test_excecao_do_handler_vira_erro_de_ferramenta(self):
        m = Mundo(sonda())
        texto, erro = m.executar("AskUserQuestion", {"questions": ["a"]})
        self.assertTrue(erro)
        texto, erro = m.executar("Grep", {"pattern": "x", "path": 5})
        self.assertFalse(erro)
        texto, erro = m.executar("Read", {"file_path": 5})
        self.assertTrue(erro)
        with mock.patch.object(Mundo, "_t_WebSearch", side_effect=AttributeError("quebrou")):
            texto, erro = m.executar("WebSearch", {"query": "x"})
        self.assertTrue(erro)
        self.assertIn("quebrou", texto)
        texto, erro = m.executar("Bash", {"command": 5})
        self.assertTrue(erro)
        texto, erro = m.executar("Write", {"file_path": "a", "content": 5})
        self.assertTrue(erro)


class _Resposta:
    def __init__(self, corpo, erro_ao_ler=None):
        self.corpo, self.erro_ao_ler = corpo, erro_ao_ler

    def read(self):
        if self.erro_ao_ler:
            raise self.erro_ao_ler
        return self.corpo

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestApiResiliente(unittest.TestCase):
    def transporte(self, respostas):
        pedidos = iter(respostas)
        return api.Transporte(chave="x", tentativas=3, dormir=lambda s: None, abrir=lambda p, timeout: next(pedidos))

    def test_corpo_que_nao_e_json_repete(self):
        t = self.transporte([_Resposta(b"<html>"), _Resposta(b'{"ok": true}')])
        self.assertEqual(t.enviar({}), {"ok": True})

    def test_corpo_truncado_repete(self):
        t = self.transporte([_Resposta(b"", http.client.IncompleteRead(b"{", 10)), _Resposta(b'{"ok": 1}')])
        self.assertEqual(t.enviar({}), {"ok": 1})

    def test_depois_das_tentativas_vira_erro_da_api(self):
        t = self.transporte([_Resposta(b"nao json")] * 3)
        with self.assertRaises(api.ErroApi) as ctx:
            t.enviar({})
        self.assertIn("resposta inválida", str(ctx.exception))
        t = self.transporte([_Resposta(b"", http.client.IncompleteRead(b"", 5))] * 3)
        with self.assertRaises(api.ErroApi):
            t.enviar({})

    def test_json_que_nao_e_objeto_tambem_repete(self):
        t = self.transporte([_Resposta(b"[1]"), _Resposta(b'{"a": 1}')])
        self.assertEqual(t.enviar({}), {"a": 1})

    def test_modelo_sem_preco_usa_o_mais_caro_e_avisa_uma_vez(self):
        uso = {"input_tokens": 1_000_000}
        api._SEM_PRECO_AVISADOS.discard("modelo-novo")
        with mock.patch("sys.stderr", io.StringIO()) as erro:
            primeiro = api.custo("modelo-novo", uso)
            segundo = api.custo("modelo-novo", uso)
        self.assertEqual(primeiro, max(p[0] for p in api.PRECOS.values()))
        self.assertEqual(primeiro, segundo)
        self.assertEqual(erro.getvalue().count("modelo-novo"), 1)


class TestFrontmatter(unittest.TestCase):
    def test_sem_fechamento_e_erro_claro(self):
        with self.assertRaises(fichas.ErroMontagem) as ctx:
            fichas._frontmatter("---\nname: x\nmodel: opus\n")
        self.assertIn("---", str(ctx.exception))

    def test_com_fechamento(self):
        campos, corpo = fichas._frontmatter("---\nname: x\n---\ncorpo\n")
        self.assertEqual((campos, corpo), ({"name": "x"}, "corpo\n"))


if __name__ == "__main__":
    unittest.main()
