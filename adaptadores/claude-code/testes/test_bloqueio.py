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


ETIQUETAS = {"11": ["risco:alto", "agente:revisao"], "12": ["agente:revisao"], "13": ["segurar"]}


def avaliador_completo(branch="feature/x", push=None, etiquetas=ETIQUETAS, alias=None, arquivos=None):
    """Avaliador com todos os resolvedores falsos (nenhuma chamada a gh ou git)."""
    arquivos = arquivos or {}
    return bloqueio.Avaliador(
        "main", ["orquestrador"],
        resolver_base=lambda sel, repo, cwd: BASES.get(sel),
        resolver_branch=lambda pasta: branch,
        resolver_push=lambda pasta: push,
        resolver_etiquetas=lambda numero, repo, cwd: etiquetas.get(str(numero)),
        resolver_alias_git=lambda pasta, nome: (alias or {}).get(nome),
        ler_arquivo=lambda caminho: arquivos.get(caminho),
    )


def bash2(cmd, agente="orquestrador", **kw):
    evento = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/tmp", "agent_type": agente}
    return avaliador_completo(**kw).avaliar(evento)


def mcp(nome, entrada, agente="orquestrador", **kw):
    evento = {"tool_name": nome, "tool_input": entrada, "cwd": "/tmp", "agent_type": agente}
    return avaliador_completo(**kw).avaliar(evento)


class TestBrechaGraphQL(unittest.TestCase):
    """gh api graphql com mutations de merge, de ref, de etiqueta e de proteção."""

    def test_bloqueia(self):
        for cmd in [
            "gh api graphql -f query='mutation{mergePullRequest(input:{pullRequestId:\"X\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{enablePullRequestAutoMerge(input:{pullRequestId:\"X\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{enqueuePullRequest(input:{pullRequestId:\"X\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{mergeBranch(input:{repositoryId:\"R\",base:\"main\",head:\"x\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{updateRef(input:{refId:\"R\",oid:\"abc\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{updatePullRequest(input:{pullRequestId:\"X\",baseRefName:\"main\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{createCommitOnBranch(input:{branch:{branchName:\"main\"}}){clientMutationId}}'",
            "gh api graphql -f query='mutation{removeLabelsFromLabelable(input:{labelableId:\"X\",labelIds:[\"L\"]}){clientMutationId}}'",
            "gh api graphql -f query='mutation{deleteLabel(input:{id:\"L\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{deleteBranchProtectionRule(input:{branchProtectionRuleId:\"B\"}){clientMutationId}}'",
            "gh api graphql -F query=@mutacao.graphql",
            "gh api graphql --input corpo.json",
            "gh api graphql -f query=\"$(cat mutacao.graphql)\"",
            "gh api graphql -f query=\"$Q\"",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar_consulta(self):
        for cmd in [
            "gh api graphql -f query='query{repository(owner:\"a\",name:\"b\"){pullRequest(number:1){mergeable}}}'",
            "gh api graphql -f query='mutation{addSubIssue(input:{issueId:\"A\",subIssueId:\"B\"}){clientMutationId}}'",
        ]:
            self.assertIsNone(bash2(cmd), cmd)


class TestBrechaApiPorFora(unittest.TestCase):
    """curl, wget, Python e afins chamando a API do GitHub; o token fora do gh."""

    def test_bloqueia(self):
        for cmd in [
            'curl -X PUT -H "Authorization: Bearer $(gh auth token)" https://api.github.com/repos/a/b/pulls/11/merge',
            'curl -sSXPUT -H "Authorization: token $GITHUB_TOKEN" https://api.github.com/repos/a/b/contents/x',
            "curl -d '{\"base\":\"main\"}' https://api.github.com/repos/a/b/pulls/10",
            'U=https://api.github.com/repos/a/b/pulls/11/merge; curl -X PUT -H "Authorization: Bearer x" "$U"',
            "curl -X PUT -H @cabecalhos.txt \"$U\"",
            "curl -K config.txt https://api.github.com/x",
            "wget --method=PUT --header='Authorization: Bearer x' https://api.github.com/repos/a/b/pulls/11/merge",
            "python3 -c \"import requests; requests.put('https://api.github.com/repos/a/b/pulls/11/merge')\"",
            "python3 -c \"import subprocess;subprocess.run(['gh','pr','merge','11'])\"",
            "node -e \"fetch('https://api.github.com/repos/a/b/pulls/11/merge',{method:'PUT'})\"",
            "python3 - <<'EOF'\nimport urllib.request\nurllib.request.urlopen(urllib.request.Request('https://api.github.com/repos/a/b/pulls/11/merge', method='PUT'))\nEOF",
            "http PUT https://api.github.com/repos/a/b/pulls/11/merge",
            "gh auth token",
            "T=$(gh auth token) && echo ok",
            "gh auth status --show-token",
            "printf 'protocol=https\\nhost=github.com\\n' | git credential fill",
            "cat ~/.config/gh/hosts.yml",
            "security find-generic-password -s gh:github.com -w",
            "echo $GH_TOKEN",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar_leitura(self):
        for cmd in [
            "curl -s https://api.github.com/repos/a/b/pulls/11",
            "curl -fsSL https://example.com/x.json | jq .",
            "python3 -m unittest discover -s adaptadores/claude-code/testes -t adaptadores/claude-code/testes",
            "cd mission-control && node --test",
            "gh pr view 11 --json mergeStateStatus | python3 -c 'import json,sys; print(json.load(sys.stdin))'",
            "curl -s https://api.github.com/repos/a/b | python3 -c 'import json,sys; print(json.load(sys.stdin))'",
        ]:
            self.assertIsNone(bash2(cmd), cmd)


class TestBrechaEscritaNaPrincipalPelaApi(unittest.TestCase):
    """gh api escrevendo na principal: contents, git/refs, branches, rulesets."""

    def test_bloqueia(self):
        for cmd in [
            "gh api -X PUT repos/a/b/contents/x.md -f branch=main -f message=m -f content=eA==",
            "gh api -X PUT repos/a/b/contents/x.md -f message=m -f content=eA==",
            "gh api --method=DELETE repos/a/b/contents/x.md -f branch=refs/heads/main -f sha=abc",
            "gh api -X PUT repos/a/b/contents/x.md --input corpo.json",
            "gh api -X PUT repos/a/b/contents/x.md -f branch=$B -f content=eA==",
            "gh api -X PATCH repos/a/b/git/refs/heads/main -f sha=abc -F force=true",
            "gh api -X DELETE repos/a/b/git/refs/heads/main",
            "gh api repos/a/b/git/refs -f ref=refs/heads/main -f sha=abc",
            "gh api -X DELETE repos/a/b/branches/main/protection",
            "gh api repos/a/b/branches/main/rename -f new_name=velha",
            "gh api -X POST repos/a/b/rulesets --input regra.json",
            "gh api -X PATCH https://api.github.com/repos/a/b/pulls/10 -f base=main",
            "gh api -X POST repos/a/b/merges -f base=main -f head=feature/x",
            "gh api -X PATCH $URL -f base=main",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_placeholder_branch(self):
        cmd = "gh api -X PATCH repos/a/b/git/refs/heads/{branch} -f sha=abc"
        self.assertIsNotNone(bash2(cmd, branch="main"))
        self.assertIsNotNone(bash2(cmd, branch=None))
        self.assertIsNone(bash2(cmd, branch="feature/x"))

    def test_deixa_passar(self):
        for cmd in [
            "gh api -X PUT repos/a/b/contents/x.md -f branch=feature/x -f message=m -f content=eA==",
            "gh api repos/a/b/git/refs -f ref=refs/heads/feature/y -f sha=abc",
            "gh api -X PATCH repos/a/b/git/refs/heads/feature/x -f sha=abc",
            "gh api repos/a/b/contents/x.md",
            "gh api repos/a/b/issues/3/comments -f body=oi",
            "gh api -X PATCH repos/a/b/pulls/10 -f title=novo",
            "gh api repos/a/b/issues/3/labels -f 'labels[]=agente:revisao'",
        ]:
            self.assertIsNone(bash2(cmd), cmd)


class TestBrechaBaseDoPr(unittest.TestCase):
    def test_bloqueia(self):
        for cmd in [
            "gh pr edit 10 --base main",
            "gh pr edit 10 -B main",
            "gh pr edit 10 --base=main",
            "gh pr edit 10 --base refs/heads/main",
            "gh pr edit 10 --base \"$BASE\"",
            "gh pr edit -R a/b 10 --base main",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in ["gh pr edit 10 --base feature/x", "gh pr edit 10 --title t --add-label x",
                    "gh pr create --base main --title t --body b"]:
            self.assertIsNone(bash2(cmd), cmd)


class TestBrechaEtiquetasDeRisco(unittest.TestCase):
    def test_bloqueia(self):
        for cmd in [
            "gh pr edit 11 --remove-label risco:alto",
            "gh pr edit 11 --remove-label agente:revisao,risco:alto",
            "gh pr edit 11 --remove-label=segurar",
            "gh issue edit 9 --remove-label 'Risco: médio'",
            "gh issue edit 9 --remove-label \"$E\"",
            "gh label delete risco:alto --yes",
            "gh label delete segurar --yes",
            "gh label edit risco:alto --name outro",
            "gh label delete \"$E\" --yes",
            "gh api -X DELETE repos/a/b/issues/11/labels/risco%3Aalto",
            "gh api -X DELETE repos/a/b/issues/11/labels",
            "gh api -X PUT repos/a/b/issues/11/labels -f 'labels[]=agente:revisao'",
            "gh api -X DELETE repos/a/b/labels/segurar",
            "gh api -X PATCH repos/a/b/labels/risco:alto -f new_name=x",
            "gh api -X PATCH repos/a/b/issues/11 -f 'labels[]=agente:revisao'",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in [
            "gh issue edit 3 --remove-label agente:pronto --add-label agente:em-andamento",
            "gh pr edit 10 --add-label risco:alto",
            "gh label create risco:alto --color FF0000",
            "gh label delete velha --yes",
            "gh api -X DELETE repos/a/b/issues/3/labels/agente%3Apronto",
            "gh api -X PATCH repos/a/b/issues/3 -f state=closed",
        ]:
            self.assertIsNone(bash2(cmd), cmd)


class TestBrechaIndirecao(unittest.TestCase):
    """xargs, eval, substituição de comando, bash -c, palavras-chave e afins."""

    def test_bloqueia(self):
        for cmd in [
            "echo 11 | xargs gh pr merge",
            "echo 11 | xargs -I{} gh pr merge {}",
            "echo '--remove-label risco:alto' | xargs gh pr edit 11",
            "echo 'pr merge 11' | xargs gh",
            "eval \"gh pr merge 11\"",
            "eval gh pr merge 11",
            "C='gh pr merge 11'; eval \"$C\"",
            "eval \"$C\"",
            "bash -c \"$C\"",
            "watch -n 5 gh pr merge 11",
            "parallel gh pr merge ::: 11",
            "cat <<EOF | bash\ngh pr merge 11\nEOF",
            "find . -exec sh -c 'gh pr merge 11' \\;",
            "X=$(gh pr merge 11)",
            "X=\"$(gh pr merge 11)\"",
            "X=`gh pr merge 11`",
            "echo \"$(gh pr merge 11)\"",
            "bash -c 'gh pr merge 11'",
            "bash -lc 'gh pr merge 11'",
            "sh -c \"gh pr edit 10 --base main\"",
            "bash -c 'eval \"gh pr merge 11\"'",
            "if true; then gh pr merge 11; fi",
            "for n in 11; do gh pr merge $n; done",
            "(gh pr merge 11)",
            "{ gh pr merge 11; }",
            "gh pr view 10 & gh pr merge 11",
            "timeout 30 gh pr merge 11",
            "nice -n 5 gh pr merge 11",
            "find . -name x -exec gh pr merge 11 \\;",
            "env -S 'gh pr merge 11'",
            "$'\\x67h' pr merge 11",
            "g''h pr merge 11",
            "G=gh; $G pr merge 11",
            "echo 'gh pr merge 11' | bash",
            "bash <<< 'gh pr merge 11'",
            "echo 'gh pr merge 11' > /tmp/x.sh && bash /tmp/x.sh",
            "alias m='gh pr merge'; m 11",
            "gh alias set m 'pr merge'",
            "gh m 11",
            "git -c alias.p='push origin main' p",
            "git config alias.p 'push origin main'",
            "git config remote.origin.push refs/heads/x:refs/heads/main",
            "git -c push.default=upstream push",
            "awk 'BEGIN{system(\"gh pr merge 11\")}'",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_script_lido_do_disco(self):
        arquivos = {"/tmp/merge.sh": "#!/bin/sh\ngh pr merge 11\n", "/tmp/ok.sh": "#!/bin/sh\nls\n"}
        self.assertIsNotNone(bash2("bash /tmp/merge.sh", arquivos=arquivos))
        self.assertIsNotNone(bash2("source /tmp/merge.sh", arquivos=arquivos))
        self.assertIsNotNone(bash2("/tmp/merge.sh", arquivos=arquivos))
        self.assertIsNone(bash2("bash /tmp/ok.sh", arquivos=arquivos))
        self.assertIsNone(bash2("/tmp/ok.sh", arquivos=arquivos))

    def test_alias_do_git_ja_configurado(self):
        self.assertIsNotNone(bash2("git p origin main", alias={"p": "push"}))
        self.assertIsNotNone(bash2("git sh", alias={"sh": "!gh pr merge 11"}))
        self.assertIsNone(bash2("git st", alias={"st": "status"}))

    def test_deixa_passar(self):
        for cmd in [
            "gh pr merge 10 --squash",
            "echo 10 | xargs -I{} gh pr view {}",
            "eval \"gh pr view 11\"",
            "X=$(gh pr view 11 --json state -q .state)",
            "bash -c 'git status && gh pr view 11'",
            "if gh pr view 11; then echo ok; fi",
            "which gh",
            "command -v gh",
            "grep -rn gh src",
            "git commit -m 'gh pr merge no texto da mensagem'",
            "gh pr create --title 'Resolve merge conflict' --body 'x'",
            "git push origin \"$(git branch --show-current)\"",
            "git st",
        ]:
            self.assertIsNone(bash2(cmd), cmd)


class TestBrechaPush(unittest.TestCase):
    def test_bloqueia(self):
        for cmd in [
            "git push origin $B",
            "git push origin 'refs/heads/*:refs/heads/*'",
            "git push origin :",
            "git send-pack origin main",
            "echo main | xargs git push origin",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_upstream_na_principal(self):
        self.assertIsNotNone(bash2("git push", push="main"))
        self.assertIsNone(bash2("git push", push="feature/x"))
        self.assertIsNone(bash2("git push origin \"$(git branch --show-current)\""))
        self.assertIsNotNone(bash2("git push origin \"$(git branch --show-current)\"", branch="main"))


class TestBrechaRepoSync(unittest.TestCase):
    def test_bloqueia(self):
        self.assertIsNotNone(bash2("gh repo sync a/b"))
        self.assertIsNotNone(bash2("gh repo sync a/b --branch main"))
        self.assertIsNone(bash2("gh repo sync a/b --branch feature/x"))
        self.assertIsNone(bash2("gh repo sync"))


class TestBrechaMcp(unittest.TestCase):
    def test_update_pull_request(self):
        self.assertIsNotNone(mcp("mcp__github__update_pull_request", {"owner": "a", "repo": "b", "pullNumber": 10, "base": "main"}))
        self.assertIsNotNone(mcp("mcp__github__update_pull_request", {"owner": "a", "repo": "b", "pullNumber": 10, "base": "refs/heads/main"}))
        self.assertIsNone(mcp("mcp__github__update_pull_request", {"owner": "a", "repo": "b", "pullNumber": 10, "title": "x"}))
        self.assertIsNone(mcp("mcp__github__update_pull_request", {"owner": "a", "repo": "b", "pullNumber": 10, "base": "feature/x"}))

    def test_arquivos_na_principal(self):
        for nome in ["mcp__github__create_or_update_file", "mcp__github__push_files", "mcp__github__delete_file"]:
            self.assertIsNotNone(mcp(nome, {"owner": "a", "repo": "b", "branch": "main", "path": "x"}), nome)
            self.assertIsNotNone(mcp(nome, {"owner": "a", "repo": "b", "path": "x"}), nome)
            self.assertIsNone(mcp(nome, {"owner": "a", "repo": "b", "branch": "feature/x", "path": "x"}), nome)

    def test_etiquetas_de_risco(self):
        self.assertIsNotNone(mcp("mcp__github__issue_write", {
            "method": "update", "owner": "a", "repo": "b", "issue_number": 11, "labels": ["agente:revisao"]}))
        self.assertIsNotNone(mcp("mcp__github__issue_write", {
            "method": "update", "owner": "a", "repo": "b", "issue_number": 13, "labels": []}))
        self.assertIsNotNone(mcp("mcp__github__issue_write", {
            "method": "update", "owner": "a", "repo": "b", "issue_number": 99, "labels": ["x"]}))
        self.assertIsNone(mcp("mcp__github__issue_write", {
            "method": "update", "owner": "a", "repo": "b", "issue_number": 11, "labels": ["risco:alto", "agente:aguardando-merge"]}))
        self.assertIsNone(mcp("mcp__github__issue_write", {
            "method": "update", "owner": "a", "repo": "b", "issue_number": 12, "labels": ["agente:aguardando-merge"]}))
        self.assertIsNone(mcp("mcp__github__issue_write", {
            "method": "update", "owner": "a", "repo": "b", "issue_number": 11, "state": "closed"}))
        self.assertIsNotNone(mcp("mcp__github__update_issue", {"owner": "a", "repo": "b", "issue_number": 11, "labels": []}))
        self.assertIsNotNone(mcp("mcp__github__label_write", {"method": "delete", "owner": "a", "repo": "b", "name": "risco:alto"}))
        self.assertIsNotNone(mcp("mcp__github__label_write", {"method": "update", "owner": "a", "repo": "b", "name": "segurar", "new_name": "x"}))
        self.assertIsNotNone(mcp("mcp__github__remove_issue_label", {"owner": "a", "repo": "b", "issue_number": 11, "label": "risco:alto"}))
        self.assertIsNone(mcp("mcp__github__label_write", {"method": "create", "owner": "a", "repo": "b", "name": "risco:alto"}))
        self.assertIsNone(mcp("mcp__github__label_write", {"method": "delete", "owner": "a", "repo": "b", "name": "velha"}))

    def test_outro_nome_de_servidor(self):
        self.assertIsNotNone(mcp("mcp__plugin_github_github__merge_pull_request",
                                 {"owner": "a", "repo": "b", "pullNumber": 11}))
        self.assertIsNotNone(mcp("mcp__plugin_github_github__update_pull_request",
                                 {"owner": "a", "repo": "b", "pullNumber": 10, "base": "main"}))

    def test_outras_ferramentas_passam(self):
        self.assertIsNone(mcp("mcp__github__create_pull_request", {"owner": "a", "repo": "b", "base": "main", "head": "f"}))
        self.assertIsNone(mcp("mcp__github__add_issue_comment", {"owner": "a", "repo": "b", "issue_number": 11, "body": "x"}))
        self.assertIsNone(mcp("mcp__slack__send_message", {"text": "merge"}))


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
