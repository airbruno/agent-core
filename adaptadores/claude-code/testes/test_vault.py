import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ADAPTADOR = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("vault", ADAPTADOR / "vault.py")
vault = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vault)


class TestVault(unittest.TestCase):
    def setUp(self):
        self.proj = Path(tempfile.mkdtemp())
        self.antigo = os.environ.get("CLAUDE_PROJECT_DIR")
        os.environ["CLAUDE_PROJECT_DIR"] = str(self.proj)

    def tearDown(self):
        shutil.rmtree(self.proj)
        if self.antigo is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = self.antigo

    def rodar(self, repo):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = vault.main(["--repositorio", repo])
        return codigo, saida.getvalue()

    def test_clona_de_um_repositorio_local(self):
        origem = Path(tempfile.mkdtemp())
        try:
            subprocess.run(["git", "init", "-q", str(origem)], check=True)
            (origem / "INDEX.md").write_text("indice")
            subprocess.run(["git", "-C", str(origem), "add", "."], check=True)
            subprocess.run(["git", "-C", str(origem), "-c", "user.name=t", "-c", "user.email=t@t",
                            "commit", "-qm", "x"], check=True)
            original = vault.clonar
            vault.clonar = lambda repo, destino, projeto: (
                None if subprocess.run(["git", "clone", "-q", str(origem), str(destino)]).returncode == 0 else "erro")
            try:
                codigo, msg = self.rodar("dono/vault")
            finally:
                vault.clonar = original
            self.assertEqual(codigo, 0)
            self.assertIn("clonado", msg)
            self.assertTrue((self.proj / ".vault" / "INDEX.md").is_file())
            codigo, msg = self.rodar("dono/vault")
            self.assertIn("cópia local", msg)
        finally:
            shutil.rmtree(origem)

    def test_pasta_que_nao_e_git_fica_intocada(self):
        (self.proj / ".vault").mkdir()
        (self.proj / ".vault" / "nota.md").write_text("minha")
        codigo, msg = self.rodar("dono/vault")
        self.assertEqual(codigo, 0)
        self.assertIn("não foi tocada", msg)
        self.assertEqual((self.proj / ".vault" / "nota.md").read_text(), "minha")

    def test_falha_nao_barra_a_sessao(self):
        original = vault.clonar
        vault.clonar = lambda *a: "sem rede"
        try:
            codigo, msg = self.rodar("dono/vault")
        finally:
            vault.clonar = original
        self.assertEqual(codigo, 0)
        self.assertIn("não foi possível clonar", msg)


if __name__ == "__main__":
    unittest.main()
