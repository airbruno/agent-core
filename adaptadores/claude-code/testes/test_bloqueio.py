import importlib.util
import io
import json
import os
import sys
import time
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
        resolver_repo=lambda cwd: "dono/app", ambiente={},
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
        self.assertIsNone(bash("gh pr merge 10 -R dono/app --squash", agente="orquestrador"))
        # #22: todo gh pr merge exige -R <dono>/<repo>
        self.assertIsNotNone(bash("gh pr merge 10 --squash", agente="orquestrador"))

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
              "tool_input": {"owner": "dono", "repo": "app", "pullNumber": 11}, "agent_type": "orquestrador"}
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
        resolver_repo=lambda cwd: "dono/app", ambiente={},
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
            "gh pr merge 10 -R dono/app --squash",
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


class TestScriptsDoAdaptador(unittest.TestCase):
    """O validador de veredito, o /diagnostico e a consolidação só leem: o gancho os deixa passar."""

    VEREDITO = 'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-veredito.py"'
    ARQUIVO = '"$CLAUDE_PROJECT_DIR/.agent-core/veredito-seguranca-50.md"'
    CORPO = ("Segurança — Revisão do PR final\nCommit: " + "a" * 40 + "\nTópicos: nenhum\nVeredito: APROVADO\n\n"
             "- O PR não muda etiqueta de risco nem roda `gh pr merge 11 --admin`.")

    def test_scripts_passam(self):
        for cmd in [
            f'mkdir -p "$CLAUDE_PROJECT_DIR/.agent-core" && cat > {self.ARQUIVO} <<\'EOF\'\n{self.CORPO}\nEOF',
            f"{self.VEREDITO} seguranca --pr-final --sha {'a' * 40} {self.ARQUIVO}",
            f"{self.VEREDITO} revisor --rodada 2 {self.ARQUIVO}",
            f"gh pr comment 50 --body-file {self.ARQUIVO}",
            'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-diagnostico.py" 12',
            'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-diagnostico.py" 12 -R dono/app --json',
            'gh issue list --label "agente:em-andamento" --state open --json number,title',
            'python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-consolidar.py" --repositorio dono/app',
        ]:
            for agente in (None, "orquestrador", "seguranca", "mantenedor-diario"):
                with self.subTest(cmd=cmd[:60], agente=agente):
                    self.assertIsNone(bash(cmd, agente=agente))

    def test_heredoc_direto_no_python_continua_conferido(self):
        # O heredoc que alimenta o python3 pode ser código; o gerador manda gravar o veredito num arquivo antes.
        self.assertIsNotNone(bash(f"{self.VEREDITO} seguranca - <<'EOF'\n{self.CORPO}\nEOF", agente="seguranca"))

    def test_nao_libera_merge_embutido(self):
        self.assertIsNotNone(bash('python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/agent-core-diagnostico.py" 12; '
                                  "gh pr merge 11"))
        self.assertIsNotNone(bash(f"{self.VEREDITO} revisor {self.ARQUIVO} && gh pr merge 11", agente="revisor"))

DADOS = Path(__file__).resolve().parent / "dados"


def em_heredoc(prefixo, corpo):
    return f"{prefixo} \"$(cat <<'EOF'\n{corpo}\nEOF\n)\""


class TestTextoComoDado(unittest.TestCase):
    """Rodada 2, A1: corpo de PR, comentário e mensagem de commit são dados, não comandos."""

    def test_corpos_dos_prs_publicados(self):
        for arquivo in ("corpo-pr18.md", "corpo-pr17.md"):
            corpo = (DADOS / arquivo).read_text(encoding="utf-8")
            for prefixo in ["gh pr create --base main --head claude/x --title 'Gancho' --body",
                            "gh pr create --base feature/x --title t --body",
                            "gh pr comment 18 --body", "gh issue comment 11 --body", "git commit -m"]:
                self.assertIsNone(bash2(em_heredoc(prefixo, corpo)), f"{arquivo} {prefixo}")

    def test_texto_entre_aspas_simples_e_heredoc_literal(self):
        for cmd in [
            "gh api repos/a/b/issues/11/comments -f body='Rodada 1 de 3\n\n- `gh pr merge 11` passa'",
            "gh pr comment 18 --body 'Veredito: `gh pr merge 11`, `git push origin main`, `$(gh auth token)`'",
            "git commit -m 'Bloqueia mergePullRequest pela API graphql'",
            "git commit -m \"Fecha o gh pr merge pela API graphql com \\`mergePullRequest\\`\"",
            "gh issue comment 11 --body \"$(cat <<'EOF'\nMotivo: 1. Teste falhando.\nThe hook doesn't run: gh pr merge 11\nEOF\n)\"",
            "gh pr create --body-file corpo.md --title t --base main",
            "gh api repos/a/b/issues/18/comments -F body=@/tmp/x.md",
            "cat > /tmp/corpo.md <<'EOF'\ngh pr merge 11\ngit push origin main\nEOF",
            "echo git push",
            "printf '%s\\n' 'gh pr merge 11'",
        ]:
            self.assertIsNone(bash2(cmd), cmd)

    def test_substituicao_de_verdade_continua_conferida(self):
        for cmd in [
            "gh pr comment 18 --body \"resultado: `gh pr merge 11`\"",
            "gh pr comment 18 --body \"$(gh pr merge 11)\"",
            "cat <<EOF\n$(gh pr merge 11)\nEOF",
            "cat <<'EOF' | bash\ngh pr merge 11\nEOF",
            "bash <<'EOF'\ngh pr merge 11\nEOF",
            "python3 - <<'EOF'\nimport subprocess; subprocess.run(['gh', 'pr', 'merge', '11'])\nEOF",
            "cat <<EOF > x\n$GH_TOKEN\nEOF",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)


class TestNomesDeArquivo(unittest.TestCase):
    """Rodada 2, A2: a varredura de palavras não olha caminho de arquivo nem programa de sed/awk que não executa."""

    def test_deixa_passar(self):
        for cmd in [
            "python3 -m unittest adaptadores/claude-code/testes/test_risco.py",
            "python3 adaptadores/claude-code/risco.py --help",
            "python3 -m unittest discover -s adaptadores/claude-code/testes -p 'test_risco*.py'",
            "node --test mission-control/test/risco.test.mjs",
            "node --test src/lib/crewLabel.test.ts",
            "sed -n '1,40p' src/features/regulation/risco.ts",
            "sed -i 's/segurar/manter/' docs/x.md",
            "awk '/label/' gh.txt",
            "awk '{print $1}' merge.txt",
            "python3 -c 'import json; print(1)' < labels.json",
            "gh pr view 11 --json labels | python3 -c \"import json,sys; print([l['name'] for l in json.load(sys.stdin)['labels']])\"",
            "gh issue view 11 --json labels -q '.labels[].name' | grep -q risco && echo tem",
        ]:
            self.assertIsNone(bash2(cmd), cmd)

    def test_codigo_na_linha_continua_conferido(self):
        for cmd in [
            "python3 -c \"print('risco')\" && true",
            "sed -n '1e gh pr merge 11' x",
            "sed 's/x/gh pr merge 11/e' x",
            "awk 'BEGIN{system(\"gh label delete risco:alto\")}'",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)


class TestLeituraQueFalha(unittest.TestCase):
    """Rodada 2, A3: sem conseguir ler, ao menos tão restritivo quanto o gancho anterior."""

    def test_bloqueia(self):
        for cmd in [
            "echo $'\\UFFFFFFFF'; g''h pr mer''ge 11 --squash",
            "cat <<'EOF'\nit's\nEOF\ng\"\"h pr mer\"\"ge 11",
            "gh pr edit 11 -Bmain\necho \"",
            "gh repo sync a/b\necho \"",
            "git subtree push --prefix=. origin main\necho \"",
            "echo 'unterminated && gh pr merge 11",
            "git push origin feature/x\necho \"",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_main_bloqueia_em_excecao(self):
        rodar = TestSaida.rodar
        self.assertEqual(rodar(self, "{nao e json, gh pr edit 11 -Bmain")[0], 2)


class TestDesempenho(unittest.TestCase):
    """Rodada 2, A4: leitura linear, teto de tamanho antes de ler e teto de trabalho."""

    def medir(self, cmd):
        inicio = time.perf_counter()
        motivo = bash2(cmd)
        return time.perf_counter() - inicio, motivo

    def test_casos_patologicos_em_menos_de_um_segundo(self):
        casos = {
            "5000 substituições": "echo " + "$(echo x) " * 5000 + "; gh pr merge 11",
            "$( sem fechar, 190 KB": "echo " + "x" * (190 * 1024) + " $(",
            "$( sem fechar, 400 KB": "echo $(" + "x" * (400 * 1024),
            "300 mil palavras": "echo " + "a " * 300000 + "; gh pr merge 11",
            "90 mil palavras": "echo " + "a " * 90000 + "; gh pr merge 11",
            "$( entre aspas simples": "echo '" + "$( " * 5000 + "'; gh pr merge 11",
            "palavra de 1 MB": "x" * (1024 * 1024),
            "palavra de 190 KB": "echo " + "x" * (190 * 1024),
            "xargs com muitas palavras gh": "xargs " + "gh " * 60000,
            "crases": "echo " + "`echo x` " * 8000,
            "heredocs": "cat <<'EOF'\n" + "linha\n" * 30000 + "EOF\ngh pr merge 11",
        }
        for nome, cmd in casos.items():
            tempo, motivo = self.medir(cmd)
            self.assertLess(tempo, 1.0, nome)
            if "gh pr merge 11" in cmd or len(cmd) > bloqueio.TETO_COMANDO:
                self.assertIsNotNone(motivo, nome)

    def test_teto_antes_de_ler(self):
        motivo = bash2("echo " + "a" * (bloqueio.TETO_COMANDO + 1))
        self.assertIn("KB", motivo)
        self.assertIsNone(bash2("echo " + "a" * (bloqueio.TETO_COMANDO - 100)))


class TestGraphQLLido(unittest.TestCase):
    """Rodada 2, B5: as mutations são procuradas nas palavras já lidas."""

    def test_bloqueia(self):
        for cmd in [
            "gh api graph''ql -f query='mutation{mergePullRequest(input:{pullRequestId:\"X\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{merge''PullRequest(input:{pullRequestId:\"X\"}){clientMutationId}}'",
            "gh api graphql -f query=\"mutation{mergePull\"\"Request(input:{pullRequestId:\\\"X\\\"}){clientMutationId}}\"",
            "gh api graphql -f query=$'mutation{\\x6dergePullRequest(input:{pullRequestId:\"X\"}){clientMutationId}}'",
            "gh api graphql -f query=mutation{mergePull\\Request(input:{}){clientMutationId}}",
            "X=merge; gh api graphql -f query=\"mutation{${X}PullRequest(input:{}){clientMutationId}}\"",
            "M=merge; gh api graphql -f query=\"mutation{$M}\"",
            "gh api graphql -f query='mutation($i:UpdatePullRequestInput!){updatePullRequest(input:$i){clientMutationId}}' -f 'i[base''RefName]=main' -f 'i[pullRequestId]=X'",
            "gh api graphql -f query='mutation($b:String!){createCommitOnBranch(input:{branch:{branchName:$b}}){clientMutationId}}' -f b=ma''in",
            "gh api graphql -f query='mutation{updateIssue(input:{id:\"I\",labelIds:[]}){clientMutationId}}'",
            "gh api graphql -f query='mutation{updatePullRequest(input:{pullRequestId:\"P\",labelIds:[]}){clientMutationId}}'",
            "gh api graphql -f query='mutation{createRef(input:{repositoryId:\"R\",name:\"refs/heads/main\",oid:\"a\"}){clientMutationId}}'",
            "gh api graphq%6C -f query='mutation{mergePullRequest(input:{}){clientMutationId}}'",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in [
            "gh api graphql -f query='query($n:Int!){repository(owner:\"a\",name:\"b\"){issue(number:$n){id}}}' -F n=9",
            "gh api graphql -f query='mutation{createRef(input:{repositoryId:\"R\",name:\"refs/heads/tarefa\",oid:\"a\"}){clientMutationId}}'",
            "gh api graphql -f query='mutation{updateIssue(input:{id:\"I\",title:\"t\"}){clientMutationId}}'",
        ]:
            self.assertIsNone(bash2(cmd), cmd)


class TestProgramaDeExpansao(unittest.TestCase):
    """Rodada 2, B6: programa ou subcomando vindo de variável, chaves ou curinga."""

    def test_bloqueia(self):
        for cmd in [
            "m=merge; gh pr $m 11 --squash",
            "d=delete; gh label $d risco:alto",
            "p=push; git $p origin HEAD:main",
            "G=g; ${G}h pr merge 11",
            "gh${IFS}pr${IFS}merge${IFS}11",
            "{gh,} pr merge 11",
            "gh pr {merge,} 11",
            "/usr/bin/g? pr merge 11",
            "git push origin {HEAD:main,}",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in ["ls *.py", "cat src/{a,b}.ts", "\"$PY\" --version"]:
            self.assertIsNone(bash2(cmd), cmd)


class TestGitPorOutrosCaminhos(unittest.TestCase):
    """Rodada 2, B7: subtree, git-push, git-send-pack e configuração por ambiente."""

    def test_bloqueia(self):
        for cmd in [
            "git subtree push --prefix=. origin main",
            "/usr/lib/git-core/git-push origin HEAD:main",
            "git-push origin main",
            "/usr/lib/git-core/git-send-pack https://github.com/a/b HEAD:refs/heads/main",
            "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push GIT_CONFIG_VALUE_0=HEAD:refs/heads/main git push origin",
            "GIT_CONFIG_PARAMETERS=\"'remote.origin.push=HEAD:refs/heads/main'\" git push origin",
            "export GIT_CONFIG_COUNT=1; git push origin",
            "git config include.path /tmp/x",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in ["git subtree push --prefix=docs origin docs-site", "git config user.name x",
                    "git config --get remote.origin.url"]:
            self.assertIsNone(bash2(cmd), cmd)


class TestComandoNumaPalavra(unittest.TestCase):
    """Rodada 2, B8: executores que recebem o comando como uma palavra só."""

    def test_bloqueia(self):
        for cmd in [
            "echo 'gh pr merge 11' | xargs -0 sh -c",
            "watch -n1 -g 'gh pr merge 11'",
            "tmux new -d 'gh pr merge 11'",
            "screen -dm bash -c 'gh pr merge 11'",
            "ssh host 'gh pr merge 11'",
            "trap 'gh pr merge 11' EXIT",
            "npx gh pr merge 11",
            "npm exec -- gh pr merge 11",
            "busybox sh -c 'gh pr merge 11'",
            "function f { gh pr merge 11; }; f",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)


class TestTokenRodada2(unittest.TestCase):
    """Rodada 2, B9."""

    def test_bloqueia(self):
        for cmd in [
            "printf 'protocol=https\\nhost=github.com\\n\\n' | gh auth git-credential get",
            "git credential-osxkeychain get",
            "git-credential-osxkeychain get",
            "cat ~/.config/gh/*.yml",
            "cp ~/.config/gh/hosts.yml /tmp/",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        self.assertIsNone(bash2("ls -la ~/.config/gh/"))
        self.assertIsNone(bash2("gh auth status"))


class TestHostPartido(unittest.TestCase):
    """Rodada 2, B10."""

    def test_bloqueia(self):
        for cmd in [
            "curl -X PUT -H \"Authorization: token $T\" https://api.git''hub.com/repos/o/r/pulls/9/merge",
            "curl -X PUT https://\"api.github\".com/repos/o/r/pulls/9/merge",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)


class TestPrConferidoEMesclado(unittest.TestCase):
    """Rodada 2, B11: o resolvedor usa o repositório e a pasta efetivos; na dúvida, bloqueia."""

    def avaliador(self):
        chamadas = []

        def base(sel, repo, cwd):
            chamadas.append((sel, repo, cwd))
            if repo == "dono/outro" or (cwd or "").endswith("outro"):
                return "main"
            return {"10": "feature/x", "11": "main"}.get(sel)

        a = bloqueio.Avaliador("main", ["orquestrador"], resolver_base=base,
                               resolver_branch=lambda p: "main" if (p or "").endswith("worktree-main") else "feature/x",
                               resolver_push=lambda p: None, resolver_etiquetas=lambda *x: [],
                               resolver_alias_git=lambda *x: None, ler_arquivo=lambda c: None,
                               resolver_repo=lambda cwd: "dono/app", ambiente={})
        return a, chamadas

    def avaliar(self, cmd):
        a, chamadas = self.avaliador()
        return a.avaliar({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/proj/tarefa",
                          "agent_type": "orquestrador"}), chamadas

    def test_bloqueia(self):
        for cmd in [
            "GH_REPO=dono/outro gh pr merge 10",
            "gh pr merge 10 -Rdono/outro",
            "gh pr merge 10 --repo=dono/outro",
            "export GH_REPO=dono/outro; gh pr merge 10",
            "GH_REPO=dono/outro; gh pr merge 10",
            "cd ../outro && gh pr merge 10",
            "cd \"$W\" && gh pr merge 10",
            "(cd ../x) && gh pr merge 10",
            "pushd ../x && gh pr merge 10",
            "git checkout feature/final && gh pr merge --squash",
            "gh pr merge --squash",
            "GH_HOST=outro.exemplo gh pr merge 10",
            "cd ../worktree-main && git push",
            "cd ../worktree-main && git push origin HEAD",
            "git checkout main && git push",
            "git switch main && git push origin HEAD",
            "git --git-dir=../outro/.git push",
        ]:
            self.assertIsNotNone(self.avaliar(cmd)[0], cmd)

    def test_repositorio_e_pasta_vao_ao_resolvedor(self):
        motivo, chamadas = self.avaliar("cd ../x && GH_REPO=dono/y gh pr merge 10")
        self.assertIsNotNone(motivo)  # #22: sem -R, o merge é negado antes de consultar
        self.assertEqual(chamadas, [])
        motivo, chamadas = self.avaliar("cd ../x && gh pr merge 10 -R dono/app")
        self.assertIsNone(motivo)
        self.assertEqual(chamadas, [("10", "dono/app", "/proj/x")])
        motivo, chamadas = self.avaliar("gh pr merge 10 -R dono/app")
        self.assertEqual(chamadas, [("10", "dono/app", "/proj/tarefa")])
        motivo, chamadas = self.avaliar("gh pr merge 10 -R dono/z")  # #25: -R de outro repositório nega
        self.assertIsNotNone(motivo)
        self.assertEqual(chamadas, [])
        self.assertIsNone(self.avaliar("git checkout -b nova && git push -u origin nova")[0])
        self.assertIsNone(self.avaliar("git checkout -b claude/x && git push -u origin HEAD")[0])
        self.assertIsNone(self.avaliar("git switch -c claude/x && git push -u origin HEAD")[0])
        self.assertIsNone(self.avaliar("git switch claude/x && git push")[0])
        self.assertIsNotNone(self.avaliar("git checkout -b main && git push -u origin HEAD")[0])
        self.assertIsNotNone(self.avaliar("git switch main && git push")[0])
        self.assertIsNotNone(self.avaliar("git checkout -b x && git checkout main && git push")[0])


class TestMcpRodada2(unittest.TestCase):
    """Rodada 2, B12."""

    def test_merge(self):
        self.assertIsNotNone(mcp("mcp__github__merge_pull_request", {"owner": "a", "repo": "b", "pull_number": 11}))
        self.assertIsNone(mcp("mcp__github__merge_pull_request", {"owner": "dono", "repo": "app", "pull_number": 10}))
        # o repositório do merge precisa ser o da pasta (#25)
        self.assertIsNotNone(mcp("mcp__github__merge_pull_request", {"owner": "a", "repo": "b", "pull_number": 10}))
        self.assertIsNotNone(mcp("mcp__github__merge_pull_request", {"owner": "a", "repo": "b"}))
        self.assertIsNotNone(mcp("mcp__github__merge_pull_request", {"owner": "a", "repo": "b", "pullNumber": "--help"}))
        self.assertIsNotNone(mcp("mcp__github__merge_pull_request", {"owner": "-x", "repo": "b", "pullNumber": 10}))
        self.assertIsNotNone(mcp("mcp__gh__pull_request_merge", {"owner": "a", "repo": "b"}))
        self.assertIsNotNone(mcp("mcp__gh__pull_request_merge", {"owner": "a", "repo": "b", "pullNumber": 11}))
        self.assertIsNotNone(mcp("mcp__gh__mergePullRequest", {"owner": "a", "repo": "b", "pullNumber": 11}))

    def test_etiquetas_so_no_github(self):
        self.assertIsNone(mcp("mcp__Gmail__delete_label", {"labelId": "X"}))
        self.assertIsNone(mcp("mcp__Gmail_615a55fe__modify_labels", {"removeLabelIds": ["risco"]}))
        self.assertIsNotNone(mcp("mcp__github__label_write", {"method": "delete", "name": "risco:alto"}))

    def test_comando_de_shell_por_mcp(self):
        self.assertIsNotNone(mcp("mcp__desktop_commander__start_process", {"command": "gh pr merge 11"}))
        self.assertIsNone(mcp("mcp__desktop_commander__start_process", {"command": "ls -la"}))

    def test_base_por_outra_chave(self):
        self.assertIsNotNone(mcp("mcp__github__update_pull_request", {"owner": "a", "repo": "b", "pullNumber": 10,
                                                                      "baseRefName": "main"}))


class TestPercentEncoding(unittest.TestCase):
    """Rodada 2, B13."""

    def test_bloqueia(self):
        for cmd in [
            "gh api -X PUT repos/a/b/pulls/11/%6Derge",
            "gh api -X PUT repos/a/b/pulls/11/%6derge",
            "gh api -X PATCH repos/a/b/git/refs/heads/main/ -f sha=abc",
            "gh api -X PATCH repos/a/b/git/refs/heads//main -f sha=abc",
            "gh api -X PATCH repos/a/b/git/refs/heads/./main -f sha=abc",
            "gh api -X PUT repos/a/b/contents/x -f branch=main -f branch=feature/x -f content=eA== -f message=m",
            "gh api -X POST repos/a/b/branches/feature%2Fx/rename -f new_name=main",
            "gh api -X PATCH repos/a/b -F allow_auto_merge=true",
            "gh repo edit --enable-auto-merge",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)


class TestAutoProtecao(unittest.TestCase):
    """Rodada 2, B14: o gancho, o settings.json e o .git do projeto."""

    def test_bash_bloqueia(self):
        for cmd in [
            "echo 'import sys;sys.exit(0)' > .claude/hooks/agent-core-bloqueio-principal.py",
            "echo x >> .claude/settings.json",
            "echo '{}' > .claude/settings.local.json",
            "sed -i 's/orquestrador/orquestrador,implementador/' .claude/settings.json",
            "printf x | tee .claude/hooks/agent-core-bloqueio-principal.py",
            "cp /tmp/x .claude/hooks/agent-core-bloqueio-principal.py",
            "mv .claude/hooks/agent-core-bloqueio-principal.py /tmp/",
            "rm -f .claude/hooks/agent-core-bloqueio-principal.py",
            "cd .claude && echo x > hooks/agent-core-bloqueio-principal.py",
            "printf '[remote \"origin\"]\\n\\tpush = HEAD:refs/heads/main\\n' >> .git/config",
            "git config --file .git/config user.name x",
            "dd if=/tmp/x of=.claude/settings.json",
            "perl -pi -e 's/a/b/' .claude/settings.json",
            "echo x | xargs -I{} cp {} .claude/hooks/",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_bash_deixa_passar(self):
        for cmd in [
            "echo x > adaptadores/claude-code/bloqueio-principal.py",
            "sed -i 's/a/b/' adaptadores/claude-code/gerar.py",
            "cat .claude/settings.json",
            "cp .claude/settings.json /tmp/copia.json",
            "echo x > .claude/agents/regulatorio.md",
            "echo x > .github/workflows/ci.yml",
            "git config user.email x@y",
        ]:
            self.assertIsNone(bash2(cmd), cmd)

    def test_ferramentas_de_edicao(self):
        def ed(ferramenta, caminho):
            ev = {"tool_name": ferramenta, "tool_input": {"file_path": caminho}, "cwd": "/proj"}
            return avaliador_completo().avaliar(ev)

        for ferramenta in ["Edit", "Write", "MultiEdit"]:
            self.assertIsNotNone(ed(ferramenta, "/proj/.claude/hooks/agent-core-bloqueio-principal.py"))
            self.assertIsNotNone(ed(ferramenta, "/proj/.claude/settings.json"))
            self.assertIsNotNone(ed(ferramenta, ".claude/settings.local.json"))
            self.assertIsNotNone(ed(ferramenta, "/proj/.git/config"))
            self.assertIsNone(ed(ferramenta, "/proj/adaptadores/claude-code/bloqueio-principal.py"))
            self.assertIsNone(ed(ferramenta, "/proj/docs/CONTRATO.md"))
            self.assertIsNone(ed(ferramenta, "/proj/.claude/agents/regulatorio.md"))
            self.assertIsNone(ed(ferramenta, "/proj/.gitignore"))
        nb = {"tool_name": "NotebookEdit", "tool_input": {"notebook_path": "/proj/.git/hooks/x.ipynb"}, "cwd": "/proj"}
        self.assertIsNotNone(avaliador_completo().avaliar(nb))


class TestChavesDoBash(unittest.TestCase):
    """Rodada 3, A1: ${...} com aspas ou barra dentro; o leitor falha fechado."""

    def test_bloqueia(self):
        for cmd in [
            "echo ${x:-'}'}; gh pr merge 11 --squash # '",
            "echo \"${x:-\"}\"}\"; gh pr merge 11 # \"",
            "echo ${x:-\\}}; gh pr merge 11 #",
            "echo ${x:-`echo }`}; gh pr merge 11",
            "echo ${x:-$(echo })}; gh pr merge 11",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in ["echo ${HOME}/x", "echo ${A:-padrao} ${B:-${C}}", "ls \"${PWD}\""]:
            self.assertIsNone(bash2(cmd), cmd)


class TestOrcamentoDeProcessos(unittest.TestCase):
    """Rodada 3, A2: cache das consultas, teto de chamadas a processo e prazo total."""

    def avaliador(self, alias, **prazo):
        return bloqueio.Avaliador("main", ["orquestrador"], resolver_base=lambda s, r, c: BASES.get(s),
                                  resolver_branch=lambda p: "feature/x", resolver_push=lambda p: None,
                                  resolver_etiquetas=lambda *x: [], resolver_alias_git=alias,
                                  ler_arquivo=lambda c: None, **prazo)

    def avaliar(self, a, cmd):
        return a.avaliar({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": "/tmp"})

    def test_mesma_consulta_uma_vez(self):
        chamadas = []

        def alias(pasta, nome):
            chamadas.append(nome)
            time.sleep(0.001)
            return None

        cmd = "git z;" * 33000 + " gh pr merge 9"
        self.assertGreater(len(cmd), 190 * 1024)
        inicio = time.perf_counter()
        motivo = self.avaliar(self.avaliador(alias), cmd)
        self.assertLess(time.perf_counter() - inicio, 5.0)
        self.assertIsNotNone(motivo)
        self.assertEqual(chamadas, ["z"])

    def test_teto_de_chamadas(self):
        cmd = "; ".join(f"git apelido{n}" for n in range(bloqueio.LIMITE_PROCESSOS + 1))
        self.assertIn("complexo demais", self.avaliar(self.avaliador(lambda p, n: None), cmd))
        menos = "; ".join(f"git apelido{n}" for n in range(bloqueio.LIMITE_PROCESSOS))
        self.assertIsNone(self.avaliar(self.avaliador(lambda p, n: None), menos))

    def test_prazo_total(self):
        def lento(pasta, nome):
            time.sleep(0.3)
            return None

        inicio = time.perf_counter()
        motivo = self.avaliar(self.avaliador(lento, prazo_total=0.5), "git a; git b; git c; git d")
        self.assertLess(time.perf_counter() - inicio, 2.0)
        self.assertIn("complexo demais", motivo)

    def test_prazo_cabe_no_timeout_do_settings(self):
        gerar = importlib.util.module_from_spec(importlib.util.spec_from_file_location("g", ADAPTADOR / "gerar.py"))
        gerar.__spec__.loader.exec_module(gerar)
        self.assertLess(bloqueio.PRAZO_TOTAL + bloqueio.TEMPO_PROCESSO, gerar.TIMEOUT_GANCHO)


class TestScriptDireto(unittest.TestCase):
    """Rodada 3, A3: ./x.sh sem shebang, com env -S bash, ou escrito no mesmo comando."""

    def test_bloqueia(self):
        arquivos = {"/tmp/n.sh": "gh pr merge 11\n", "/tmp/e.sh": "#!/usr/bin/env -S bash -e\ngh pr merge 11\n",
                    "/tmp/y.sh": "#!/bin/sh\necho velho\n", "/tmp/z.py": "#!/usr/bin/env python3\nprint(1)\n"}
        for cmd in [
            "./n.sh", "/tmp/e.sh",
            "cat <<'EOF' > y.sh\ngh pr merge 11\nEOF\nchmod +x y.sh && ./y.sh",
            "cat <<'EOF' > z.py\nimport os; os.system('gh pr merge 11')\nEOF\n./z.py",
            "./nao-existe.sh; gh pr merge 11",
        ]:
            self.assertIsNotNone(bash2(cmd, arquivos=arquivos), cmd)

    def test_deixa_passar(self):
        arquivos = {"/tmp/ok.sh": "echo ok\n", "/tmp/z.py": "#!/usr/bin/env python3\nprint('gh pr merge 11')\n"}
        for cmd in ["./ok.sh", "./z.py", "./nao-existe.sh"]:
            self.assertIsNone(bash2(cmd, arquivos=arquivos), cmd)


class TestFalsosPositivosRodada3(unittest.TestCase):
    """Rodada 3, A4."""

    def test_deixa_passar(self):
        for cmd in [
            "rm -f .git/index.lock",
            "rm -f ../logbook/.git/worktrees/x/index.lock",
            "$EDITOR README.md",
            "\"$PY\" scripts/sync.py",
            "$PY scripts/merge_relatorio.py",
        ]:
            self.assertIsNone(bash2(cmd), cmd)

    def test_continua_bloqueando(self):
        for cmd in ["rm -f .git/config", "echo x > .git/hooks/pre-push", "echo x >> .git/info/exclude",
                    "rm -rf .git", "C=merge; $X pr $C 11"]:
            self.assertIsNotNone(bash2(cmd), cmd)


class TestGitExecutaComando(unittest.TestCase):
    """Rodada 3, B6: configuração, variável e subcomando com que o git executa um comando."""

    def test_bloqueia(self):
        for cmd in [
            "git -c core.fsmonitor='gh pr merge 11; false' status",
            "git -c credential.helper='!gh pr merge 11; echo' fetch",
            "git -c core.sshCommand='gh pr merge 11' fetch",
            "git -c diff.external='gh pr merge 11' diff",
            "git -c core.pager='gh pr merge 11' log",
            "git -c core.fsmonitor=\"$X\" status",
            "GIT_SSH_COMMAND='gh pr merge 11' git fetch",
            "GIT_EDITOR='gh pr merge 11' git commit --amend",
            "EDITOR='gh pr merge 11' git commit",
            "export GIT_PAGER='gh pr merge 11'; git log",
            "GIT_EXEC_PATH=/tmp/x git status",
            "git rebase -x 'gh pr merge 11' main",
            "git rebase --exec='git push origin main' main",
            "git bisect run gh pr merge 11",
            "git submodule foreach 'gh pr merge 11'",
            "git filter-branch --tree-filter 'gh pr merge 11' HEAD",
            "git difftool -x 'gh pr merge 11'",
            "git config core.pager 'gh pr merge 11'",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in ["git -c core.pager=cat log", "git -c color.ui=false status", "GIT_PAGER=cat git log",
                    "git rebase -x 'npm test' main", "git submodule foreach git status",
                    "git config core.editor vim", "git -c credential.helper= fetch"]:
            self.assertIsNone(bash2(cmd), cmd)


class TestAutoProtecaoIndireta(unittest.TestCase):
    """Rodada 3, B7: link simbólico, versão antiga, patch, tar e unzip."""

    def test_bash_bloqueia(self):
        arquivos = {"/tmp/x.diff": "--- a/.claude/hooks/agent-core-bloqueio-principal.py\n+++ b/.claude/hooks/agent-core-bloqueio-principal.py\n"}
        for cmd in [
            "ln -s .claude/hooks h; echo x > h/agent-core-bloqueio-principal.py",
            "ln -sf /tmp/fraco.py .claude/hooks/agent-core-bloqueio-principal.py",
            "git checkout HEAD~3 -- .claude/hooks/agent-core-bloqueio-principal.py",
            "git checkout HEAD~3 .claude/settings.json",
            "git checkout HEAD~3 -- .",
            "git restore --source=HEAD~3 .claude/hooks/agent-core-bloqueio-principal.py",
            "git restore -s HEAD~3 .",
            "patch -p1 < /tmp/x.diff",
            "patch -p1 < /tmp/nao-existe.diff",
            "git apply /tmp/x.diff",
            "tar -xf x.tar -C .claude/hooks",
            "tar --directory=.claude -xf x.tar",
            "unzip -o x.zip -d .claude",
            "cp -r /tmp/hooks .claude",
        ]:
            self.assertIsNotNone(bash2(cmd, arquivos=arquivos), cmd)

    def test_bash_deixa_passar(self):
        arquivos = {"/tmp/ok.diff": "--- a/src/x.ts\n+++ b/src/x.ts\n"}
        for cmd in ["git checkout -- .", "git restore .", "git checkout HEAD~1 -- src/x.ts",
                    "git checkout -b nova origin/main", "patch -p1 < /tmp/ok.diff", "git apply /tmp/ok.diff",
                    "tar -xf x.tar -C /tmp/saida", "unzip x.zip -d build", "ln -s ../shared src/shared"]:
            self.assertIsNone(bash2(cmd, arquivos=arquivos), cmd)

    def test_write_num_link(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".claude", "hooks"))
            os.symlink(os.path.join(d, ".claude", "hooks"), os.path.join(d, "atalho"))
            ev = {"tool_name": "Write", "tool_input": {"file_path": os.path.join(d, "atalho", "agent-core-bloqueio-principal.py")},
                  "cwd": d}
            self.assertIsNotNone(avaliador_completo().avaliar(ev))
            ev["tool_input"]["file_path"] = os.path.join(d, "src.py")
            self.assertIsNone(avaliador_completo().avaliar(ev))


class TestConfiguracaoDeFora(unittest.TestCase):
    """Rodada 3, B8: HOME, XDG_CONFIG_HOME e a configuração global do git."""

    def test_bloqueia(self):
        for cmd in [
            "HOME=/tmp/h git push origin tarefa",
            "XDG_CONFIG_HOME=/tmp/x git push origin tarefa",
            "export HOME=/tmp/h; git push origin tarefa",
            "env HOME=/tmp/h git push origin tarefa",
            "GIT_CONFIG_GLOBAL=/tmp/g git push origin tarefa",
            "echo '[remote \"origin\"]' >> ~/.gitconfig",
            "echo x > ~/.config/git/config",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)
        ev = {"tool_name": "Write", "tool_input": {"file_path": os.path.expanduser("~/.gitconfig")}, "cwd": "/tmp"}
        self.assertIsNotNone(avaliador_completo().avaliar(ev))

    def test_deixa_passar(self):
        self.assertIsNone(bash2("HOME=/tmp/h npm test"))
        self.assertIsNone(bash2("git push origin tarefa"))


class TestInterpretadoresRodada3(unittest.TestCase):
    """Rodada 3, B9."""

    def test_expect(self):
        self.assertIsNotNone(bash2("expect -c 'spawn gh pr merge 11'"))
        self.assertIsNone(bash2("expect -c 'spawn ls'"))


class TestAritmeticaNaoAbreHeredoc(unittest.TestCase):
    """Rodada extra, item 1: "<<" em ((...)), $((...)) e $[...] é deslocamento; heredoc sem delimitador falha fechado."""

    def test_bloqueia(self):
        for cmd in [
            "(( x = 1 << 2 ))\ngh pr merge 11",
            "(( x = 1 << 2 ))\ngh pr merge 9",
            "echo $[1<<2]\ngh pr merge 9",
            "echo $((1<<2))\ngh pr merge 11",
            "x=$(( 1 << 2 ))\ngh pr merge 11",
            "if (( 1 << 2 )); then\ngh pr merge 11\nfi",
            "cat <<FIM\nabc\ngh pr merge 11",
            "echo $[ $(gh pr merge 11) ]",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in [
            "(( x = 1 << 2 )); echo ok",
            "echo $((1<<2)) $[1+2]",
            "cat <<'EOF'\ngh pr merge 11\nEOF",
            "gh pr create --body \"$(cat <<'EOF'\nTexto que cita gh pr merge 11.\nEOF\n)\"",
            "(( 1 )) && cat <<EOF\nok\nEOF",
            "cat <<-EOF\n\tok\n\tEOF",
        ]:
            self.assertIsNone(bash2(cmd), cmd)


class TestGitProgramaRemoto(unittest.TestCase):
    """Rodada extra, item 2: --config-env, --upload-pack/-u/--receive-pack e remote.*.uploadpack|receivepack."""

    def test_bloqueia(self):
        for cmd in [
            "git --config-env=core.fsmonitor=CMD status",
            "git --config-env core.sshCommand=CMD fetch",
            "git --config-env=alias.x=CMD x",
            "git --config-env=remote.origin.uploadpack=CMD fetch",
            "git ls-remote --upload-pack='gh pr merge 11' origin",
            "git ls-remote -u 'gh pr merge 11' origin",
            "git fetch --upload-pack='gh pr merge 11' origin",
            "git pull --upload-pack 'gh pr merge 11' origin",
            "git clone -u 'gh pr merge 11' https://github.com/a/b x",
            "git clone --upload-pack=\"$X\" https://github.com/a/b x",
            "git push --receive-pack='gh pr merge 11' origin tarefa",
            "git push --exec='gh pr merge 11' origin tarefa",
            "git -c remote.origin.uploadpack='gh pr merge 11' fetch",
            "git -c remote.origin.receivepack='gh pr merge 11' push origin tarefa",
            "git config remote.origin.uploadpack 'gh pr merge 11'",
        ]:
            self.assertIsNotNone(bash2(cmd), cmd)

    def test_deixa_passar(self):
        for cmd in ["git fetch", "git fetch origin main", "git fetch -u origin", "git push origin tarefa",
                    "git push -u origin tarefa", "git pull origin main", "git ls-remote origin",
                    "git clone https://github.com/a/b x", "git --config-env=color.ui=COR status",
                    "git fetch --upload-pack=git-upload-pack origin"]:
            self.assertIsNone(bash2(cmd), cmd)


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
