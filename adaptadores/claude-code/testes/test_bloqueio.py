import importlib.util
import io
import json
import sys
import unittest
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bloqueio", ADAPTADOR / "bloqueio-principal.py")
bloqueio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bloqueio)

BASES = {"10": "feature/x", "11": "main", None: "feature/x"}


def avaliador(branch="feature/x", bases=BASES):
    return bloqueio.Avaliador(
        "main", ["orquestrador"],
        resolver_base=lambda sel, repo, cwd: bases.get(sel),
        resolver_branch=lambda pasta: branch,
    )


def bash(cmd, agente=None, **kw):
    evento = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/tmp"}
    if agente:
        evento["agent_type"] = agente
    return avaliador(**kw).avaliar(evento)


class TestPush(unittest.TestCase):
    def test_bloqueia(self):
        for cmd in [
            "git push origin main",
            "git push -f origin main",
            "git push origin HEAD:main",
            "git push origin +x:refs/heads/main",
            "git push origin --delete main",
            "git -C ../outro push origin main",
            "git push --all",
            "cd x && git push origin main",
            "FOO=1 git push origin main",
            "bash -c 'git push origin main'",
        ]:
            self.assertIsNotNone(bash(cmd), cmd)

    def test_bloqueia_sem_refspec_na_principal(self):
        self.assertIsNotNone(bash("git push", branch="main"))
        self.assertIsNotNone(bash("git push origin HEAD", branch="main"))
        self.assertIsNotNone(bash("git push", branch=None))

    def test_deixa_passar(self):
        for cmd in [
            "git push origin feature/x",
            "git push -u origin passo-2",
            "git push origin main-novo",
            "git push",
            "git status",
            "echo main",
        ]:
            self.assertIsNone(bash(cmd), cmd)


class TestMerge(unittest.TestCase):
    def test_orquestrador_mescla_na_feature(self):
        self.assertIsNone(bash("gh pr merge 10 --squash", agente="orquestrador"))

    def test_ninguem_mescla_na_principal(self):
        self.assertIsNotNone(bash("gh pr merge 11 --merge", agente="orquestrador"))
        self.assertIsNotNone(bash("gh pr merge 11"))

    def test_agente_sem_permissao(self):
        self.assertIsNotNone(bash("gh pr merge 10", agente="implementador"))
        self.assertIsNotNone(bash("gh pr merge 10", agente="revisor"))

    def test_base_desconhecida_bloqueia(self):
        self.assertIsNotNone(bash("gh pr merge 99", agente="orquestrador"))

    def test_api_de_merge_bloqueia(self):
        self.assertIsNotNone(bash("gh api -X PUT repos/a/b/pulls/10/merge"))

    def test_mcp(self):
        a = avaliador()
        ev = {"tool_name": "mcp__github__merge_pull_request", "cwd": "/tmp",
              "tool_input": {"owner": "a", "repo": "b", "pullNumber": 11}, "agent_type": "orquestrador"}
        self.assertIsNotNone(a.avaliar(ev))
        ev["tool_input"]["pullNumber"] = 10
        self.assertIsNone(a.avaliar(ev))
        ev["agent_type"] = "revisor"
        self.assertIsNotNone(a.avaliar(ev))

    def test_outros_gh_passam(self):
        self.assertIsNone(bash("gh pr view 11"))
        self.assertIsNone(bash("gh issue edit 3 --add-label agente:revisao"))


class TestSaida(unittest.TestCase):
    def rodar(self, evento):
        entrada, erro = sys.stdin, sys.stderr
        sys.stdin, sys.stderr = io.StringIO(json.dumps(evento) if isinstance(evento, dict) else evento), io.StringIO()
        try:
            return bloqueio.main(["--branch-principal", "main", "--podem-mesclar", "orquestrador"]), sys.stderr.getvalue()
        finally:
            sys.stdin, sys.stderr = entrada, erro

    def test_codigo_2_com_motivo(self):
        codigo, msg = self.rodar({"tool_name": "Bash", "tool_input": {"command": "git push origin main"}})
        self.assertEqual(codigo, 2)
        self.assertIn("Bloqueado pelo agent-core", msg)

    def test_codigo_0(self):
        codigo, _ = self.rodar({"tool_name": "Bash", "tool_input": {"command": "ls"}})
        self.assertEqual(codigo, 0)

    def test_entrada_invalida_com_push_bloqueia(self):
        self.assertEqual(self.rodar("não é json git push")[0], 2)
        self.assertEqual(self.rodar("não é json")[0], 0)


if __name__ == "__main__":
    unittest.main()
